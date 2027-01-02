"""One conversation per client. Models, timers and explicit owner preferences are shared."""
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from hashlib import sha256
from threading import Event, RLock
from time import monotonic
import re
import secrets

from core.providers import request_state, cancelled
from core.contracts import AgentResult, SystemQuery
from core.pilot import PilotState, deactivate, is_exit
from core.pilot.commands import IDLE_S

LIMIT = 32


@dataclass
class Conversation:
    key: str
    lock: RLock = field(default_factory=RLock)
    stop: Event = field(default_factory=Event)
    touched: float = field(default_factory=monotonic)
    started: float = 0
    # Conversation persistence and hosted services stay off unless the user opts
    # out of private mode for this session.
    private: bool = True
    metrics: dict = field(default_factory=dict)
    recent_turns: deque = field(default_factory=lambda: deque(maxlen=LIMIT))
    pending_clarification: dict | None = None
    last_routing_decision: object = None
    _in_multi_step: bool = False
    draft: dict | None = None
    references: list = field(default_factory=list)
    active_topic: str = ""
    last_answer: str = ""
    cache: OrderedDict = field(default_factory=OrderedDict)
    active: int = 0
    pilot: PilotState = field(default_factory=PilotState)

    def reset(self):
        if self.pilot.active or self.pilot.token:
            deactivate(self.pilot)
        self.recent_turns.clear()
        self.pending_clarification = self.last_routing_decision = self.draft = None
        self.active_topic = self.last_answer = ""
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

    def pilot_console(self, session_id, token):
        """Look up an active console without starting Pilot or renewing its lifetime."""
        key = sha256(session_id.encode()).hexdigest()
        with self._session_lock:
            session = self._sessions.get(key)
            if session and token and session.pilot.token == token and session.pilot.active:
                return session
        return None

    def pilot_status(self, session_id, token, microphone):
        """Only an already-active Pilot console may update its own microphone indicator."""
        session = self.pilot_console(session_id, token)
        if session is None:
            return False
        session.touched = monotonic()
        if microphone == "closed":
            # Signal a running desktop action before waiting for the turn lock.
            session.stop.set()
        with session.lock:
            state = session.pilot
            if not state.active or token != state.token:
                return False
            if microphone == "closed":
                deactivate(state)
                if (session.pending_clarification or {}).get("executor") == "pilot_click":
                    session.pending_clarification = None
                return False
            state.last_voice_update = monotonic()
            state.microphone = microphone
            # The console refreshes this while open, even between commands.
            state.until = state.last_voice_update + IDLE_S
            return True

    def process_command(self, command, user_approved=False, on_event=None, *, context=None, session_id="",
                        request_id="", approval_id=""):
        if request_state.get() is not None:
            if cancelled():
                return stopped(command)
            return self._process_command(command, user_approved, on_event, context=context)
        state = self._acquire_session(session_id)
        try:
            if state.active > 1 and (command.strip().lower() in {"/stop", "cancel", "stop"} or
                                     (state.pilot.active and is_exit(command))):
                state.stop.set()
                return stopped(command)
            with state.lock:
                token = request_state.set(state)
                state.pilot.working = True
                try:
                    return self._turn(state, command, user_approved, on_event, request_id, approval_id, context)
                finally:
                    state.pilot.working = False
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
        # Stop the owner's microphone promptly even when another approval is pending.
        meeting = re.fullmatch(r"(stop|end|finish|discard) (?:the )?meeting recording[.!]?", cmd, re.I)
        if meeting and self.audio_summarizer_agent.is_recording:
            state.pending_clarification = None
            result = self.audio_summarizer_agent.stop_meeting_recording_and_summarize(
                discard=meeting[1].casefold() == "discard")
            return envelope(cmd, result)
        # A stale confirmation must never prevent stopping the microphone.
        stopping = is_exit(cmd) or cmd.lower() in {"/stop", "/new"}
        if not stopping and pending.get("issued") and monotonic() - pending["issued"] > 600:
            state.pending_clarification = None
            state.pilot.question = ""
            return envelope(cmd, {"success": False, "error": "STALE_APPROVAL",
                                  "message": "That confirmation expired. Please make the request again."})
        if not stopping and approval_id and approval_id != pending.get("approval_id"):
            return envelope(cmd, {"success": False, "error": "STALE_APPROVAL",
                                  "message": "This confirmation has expired. Review the latest prompt."})
        if cmd.lower() in {"/private", "/private on", "/private off", "/new", "/stop"}:
            recorder = getattr(self, "audio_summarizer_agent", None)
            discarded = None
            if recorder and recorder.is_recording and cmd.lower() in {"/stop", "/new"}:
                discarded = recorder.stop_meeting_recording_and_summarize(discard=True)
            state.reset()
            if cmd.lower().startswith("/private"):
                state.private = cmd.lower() != "/private off"
            notice = ("Private conversation. Automatic memory and hosted inference are off. "
                      "Explicit actions and their audit records still persist." if state.private
                      else "Conversation reset. Saved memories are unchanged.")
            if discarded and discarded.get("error") != "NO_ACTIVE_RECORDING":
                notice += " " + discarded["message"]
                if not discarded["success"]:
                    return envelope(cmd, discarded)
            return envelope(cmd, {"success": True, "message": notice, "private": state.private})
        if cmd.lower() == "/status":
            from core.capabilities import runtime_capabilities
            status = runtime_capabilities(self.router.registry)
            audio, vision = status["audio"], status["vision"]
            hub = status["integrations"]["home_assistant"]
            message = (f"{len(status['skills'])} registered skills. "
                       f"Speech output: {audio['selected_tts'] or 'unavailable'}. "
                       f"Whisper: {'installed' if audio['local_whisper'] else 'unavailable'}. "
                       f"Windows OCR helper: {'present' if vision['windows_ocr_helper'] else 'missing'}. "
                       f"Home Assistant: {'configured' if hub['configured'] else 'needs setup'}. "
                       "Live connectivity and WhatsApp sign-in haven't been checked.")
            return envelope(cmd, AgentResult.ok(message, evidence=SystemQuery(
                source="runtime capability report", detail="local inventory"), data={"capabilities": status}).as_dict())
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
        if result.get("generated") and result.get("success") and not cancelled():
            # Keep the complete answer separate from the trimmed dialogue and UI metadata.
            answer = result.get("message", "").removeprefix("💭").strip()
            state.last_answer = answer if len(answer) <= 16000 else ""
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
            if not state.pending_clarification:
                state.pilot.question = ""
            elif state.pending_clarification.get("step") == "confirm_action" and not state.pilot.question:
                state.pilot.question = state.pending_clarification["action_name"][:26] + "?"
            result["pilot_active"] = True
            if state.pilot.book.teaching:
                result["pilot_teaching"] = state.pilot.book.teaching
            result["pilot_session"] = state.pilot.token
            result["pilot_remaining_ms"] = max(0, int((state.pilot.until - monotonic()) * 1000))
        output["metrics"] = dict(state.metrics)
        if rid:
            state.cache[rid] = output
            if len(state.cache) > 32:
                state.cache.popitem(last=False)
        return output
