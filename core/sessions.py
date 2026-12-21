"""One conversation per client. Models, timers and explicit owner preferences are shared."""
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from hashlib import sha256
from threading import Event, RLock
from time import monotonic
import re
import secrets

from core.providers import request_state, cancelled
from core.pilot import PilotState

LIMIT = 32


@dataclass
class Conversation:
    key: str
    lock: RLock = field(default_factory=RLock)
    stop: Event = field(default_factory=Event)
    touched: float = field(default_factory=monotonic)
    started: float = 0
    private: bool = False
    metrics: dict = field(default_factory=dict)
    recent_turns: deque = field(default_factory=lambda: deque(maxlen=LIMIT))
    pending_clarification: dict | None = None
    last_routing_decision: object = None
    _in_multi_step: bool = False
    draft: dict | None = None
    references: list = field(default_factory=list)
    active_topic: str = ""
    cache: OrderedDict = field(default_factory=OrderedDict)
    active: int = 0
    pilot: PilotState = field(default_factory=PilotState)

    def reset(self):
        if self.pilot.active:
            from core.pilot import deactivate
            deactivate(self.pilot)
        self.recent_turns.clear()
        self.pending_clarification = self.last_routing_decision = self.draft = None
        self.active_topic = ""
        self.references.clear()
        self.cache.clear()

    def history(self, prompt):
        turns = list(self.recent_turns)
        if not turns or not re.search(r"\b(earlier|back to|previous|original|before)\b", prompt, re.I):
            return turns
        words = set(re.findall(r"\w{4,}", prompt.lower())) - {"earlier", "previous", "original", "before", "back"}
        if words:
            pairs = list(zip(turns[::2], turns[1::2]))
            def score(pair):
                return len(words.intersection(re.findall(r"\w+", pair[0]["content"].lower())))
            target = max(reversed(pairs), key=score)
            if score(target):
                return turns[-4:] + list(target)
        return turns


class SessionField:
    """Existing skill closures reference the planner, so resolve state at use time."""
    def __set_name__(self, owner, name):
        self.name = name

    def __get__(self, obj, cls):
        if obj is None:
            return self
        return getattr(obj.conversation, self.name)

    def __set__(self, obj, value):
        setattr(obj.conversation, self.name, value)


def envelope(command, result, intent="conversation"):
    return {"user_command": command, "execution_result": result,
            "intent_classification": {"predicted_intent": intent, "confidence": 1.0,
                                      "llm_fallback": False, "clo": "CLO04"},
            "rl_routing": {"strategy": intent, "clo": "CLO05"}}


def stopped(command):
    return envelope(command, {"success": False, "cancelled": True, "error": "CANCELLED",
                              "message": "Stopped. Completed actions have not been undone."})


class Sessions:
    recent_turns = SessionField()
    pending_clarification = SessionField()
    last_routing_decision = SessionField()
    _in_multi_step = SessionField()

    def init_sessions(self):
        self._default = Conversation("")
        self._sessions = {}
        self._session_lock = RLock()

    @property
    def conversation(self):
        return request_state.get() or self._default

    def _acquire_session(self, session_id):
        with self._session_lock:
            if not session_id:
                state = self._default
            else:
                key = sha256(session_id.encode()).hexdigest()
                now = monotonic()
                for k, x in list(self._sessions.items()):
                    if not x.active and now - x.touched > 3600:
                        del self._sessions[k]
                if key not in self._sessions and len(self._sessions) >= 64:
                    inactive = [x for x in self._sessions.values() if not x.active]
                    if not inactive:
                        raise RuntimeError("All conversation slots are busy")
                    del self._sessions[min(inactive, key=lambda x: x.touched).key]
                state = self._sessions.setdefault(key, Conversation(key))
            state.active += 1
            return state

    def process_command(self, command, user_approved=False, on_event=None, *, context=None, session_id="",
                        request_id="", approval_id=""):
        if request_state.get() is not None:
            if cancelled():
                return stopped(command)
            return self._process_command(command, user_approved, on_event, context=context)
        state = self._acquire_session(session_id)
        try:
            if state.active > 1 and (command.strip().lower() in {"/stop", "cancel", "stop"} or
                                     (state.pilot.active and command.strip().lower() in {"pilot off", "/pilot off"})):
                state.stop.set()
                return stopped(command)
            with state.lock:
                token = request_state.set(state)
                try:
                    return self._turn(state, command, user_approved, on_event, request_id, approval_id, context)
                finally:
                    request_state.reset(token)
        finally:
            with self._session_lock:
                state.active -= 1
                state.touched = monotonic()

    def _turn(self, state, command, approved, sink, rid, approval_id, context):
        state.started = monotonic()
        state.metrics = {}
        state.stop.clear()
        cmd = command.strip()
        if rid and rid in state.cache:
            previous = state.cache[rid]
            if previous.get("user_command") != cmd:
                return envelope(cmd, {"success": False, "message": "This request ID is already in use."})
            return previous
        pending = state.pending_clarification or {}
        if pending.get("issued") and monotonic() - pending["issued"] > 600:
            state.pending_clarification = None
            return envelope(cmd, {"success": False, "error": "STALE_APPROVAL",
                                  "message": "That confirmation expired. Please make the request again."})
        if approval_id and approval_id != pending.get("approval_id"):
            return envelope(cmd, {"success": False, "error": "STALE_APPROVAL",
                                  "message": "This confirmation has expired. Review the latest prompt."})
        if cmd.lower() in {"/private", "/private on", "/private off", "/new", "/stop"}:
            state.reset()
            if cmd.lower().startswith("/private"):
                state.private = cmd.lower() != "/private off"
            notice = ("Private conversation. Automatic memory and hosted inference are off. "
                      "Explicit actions and their audit records still persist." if state.private
                      else "Conversation reset. Saved memories are unchanged.")
            return envelope(cmd, {"success": True, "message": notice, "private": state.private})
        if cmd.lower() == "/models":
            import os
            from core.providers import remote_allowed
            stage = self.router.llm
            status = (stage.model if stage and stage.available()
                      else stage.unavailable_reason if stage else "off")
            remote = self.router.remote
            hosted = "off"
            if remote_allowed() and remote:
                hosted = (f"{remote.model} for /cloud" if remote.available() else remote.unavailable_reason)
            message = (f"Local model · {status}\nAnswers · {os.getenv('MONDAY_ANSWER_MODEL') or status}\n"
                       f"Local vision · {os.getenv('MONDAY_VISION_MODEL') or 'off'}\nHosted answers · {hosted}")
            return envelope(cmd, {"success": True, "message": message})
        if cmd.lower() == "/memories":
            return envelope(cmd, self.memory_agent.inspect_facts())
        if cmd.lower().startswith("/forget "):
            state.reset()
            return envelope(cmd, self.memory_agent.forget_fact(cmd[8:].strip()))
        output = self._process_command(command, approved, sink, context=context)
        result = output.get("execution_result", {})
        rest = pending.get("remaining", [])
        if rest and output.get("clarification_resumed") and not result.get("cancelled"):
            if state.pending_clarification:
                state.pending_clarification["remaining"] = rest
            elif result.get("success") and not cancelled():
                continuation = self._process_command(" and then ".join(rest), False, sink)
                later = continuation.get("execution_result", {})
                later["message"] = result.get("message", "") + "\n" + later.get("message", "")
                later["resumed_result"] = result.copy()
                output["execution_result"] = result = later
        if state.pending_clarification:
            state.pending_clarification.setdefault("issued", monotonic())
            result["approval_id"] = state.pending_clarification.setdefault("approval_id", secrets.token_hex(16))
        state.metrics["total_ms"] = round((monotonic() - state.started) * 1000)
        if state.pilot.active:
            result["pilot_active"] = True
        output["metrics"] = dict(state.metrics)
        if rid:
            state.cache[rid] = output
            if len(state.cache) > 32:
                state.cache.popitem(last=False)
        return output
