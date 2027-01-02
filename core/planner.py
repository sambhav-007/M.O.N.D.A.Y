"""
M.O.N.D.A.Y. — Master Multi-Agent Planner & Orchestrator
==========================================================
The central intelligence engine that:
  1. Classifies user prompt intent via Component 2.1 (Intent Classifier)
  2. Selects routing strategy via Component 2.5 (RL Router Bandit) if uncertain
  3. Checks Security Risk Tier (Tier 1 Autonomous / Tier 2 User Approval)
  4. Predicts task ETA via Component 2.2 (ETA Regressor)
  5. Dispatches to target worker agent (Computer, Document, Browser, Comms, Memory, Habit)
"""

from __future__ import annotations

import sys
import re
from collections import deque
from typing import Any, Deque, Dict, List, Optional

#: How many prior messages stage 3 sees — six is three exchanges. Enough for
#: "and tell mum too" and short enough that a 3B model's context is spent on the
#: tool schema (~12 KB) rather than on last week's small talk.
from core.sessions import LIMIT as MAX_CONTEXT_MESSAGES, Sessions, envelope, stopped
from core.providers import cancelled, metric
from core import dialogue, workflows, pilot
from time import monotonic

# Force Windows console stdout/stderr to UTF-8 with errors='replace'
if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from agents.voice_agent import VoiceAgent
from agents.computer_agent import ComputerAgent
from agents.document_agent import DocumentAgent
from agents.browser_agent import BrowserAgent
from agents.comms_agent import CommunicationAgent
from agents.memory_agent import MemoryAgent
from agents.habit_agent import HabitAgent
from agents.coder_agent import CoderAgent
from agents.vision_agent import VisionAgent
from agents.public_api_agent import PublicApiAgent
from agents.audio_summarizer_agent import AudioSummarizerAgent
from core.multi_step import run_steps, split_compound
from core.timers import TimerService

from core.cognitive import CognitiveResponseDict, TriModelCognitiveEngine
from core.contacts import ContactMixin
from core.contracts import AgentResult, ModelAnswered, verify_result_evidence
from core.context import context_prompt, normalize_context
from core.self_model import SelfModel
from core.email_flow import EmailMixin
from core.help import (
    HELP_TRIGGERS,
    PROHIBITED_KEYWORDS,
    build_help_text,
    is_help_request,
)
from core.llm import LlmStage
from core.llm_remote import RemoteAnswerStage
from core.router import Router
from core.skills_builtin import build_builtin_registry
from core.tier2 import Tier2Mixin, parse_confirmation
from core.tool_registry import ToolRegistry
from core.autonomy import AutonomyDaemon
from core.security import log_action
from core.speech import to_speech
from ml.intent_classifier import get_trained_classifier, predict_intent
from ml.rl_router import EpsilonGreedyBandit, ROUTING_ACTIONS

# Re-exported, not merely imported. `cli.py`, `api/main.py` and six test modules
# import these from here, and they were defined here until the substring chain
# was removed and this file became a coordinator. Keeping the names importable
# from `core.planner` means the move cost no call site anything.
#
# `TriModelCognitiveEngine` is now *only* a re-export: `CoderAgent` and
# `DocumentAgent` reach it through this module for code synthesis and document
# Q&A, which are generation, not routing. The planner itself no longer holds an
# instance — see Step 3 of `process_command` for why there is exactly one
# language model in the routing path.
__all__ = [
    "MasterPlanner", "CognitiveResponseDict", "TriModelCognitiveEngine",
    "HELP_TRIGGERS", "PROHIBITED_KEYWORDS", "build_help_text",
    "is_help_request", "parse_confirmation", "spoken_form",
]


# ── Multi-turn state handling ────────────────────────────────────────────────
# The clarification steps that authorise something irreversible. A clarification
# on this list may only be resolved by an explicit answer; anything that clears
# it has to say so out loud.
_APPROVAL_STEPS = frozenset({
    "confirm_action", "confirm_send", "confirm_write_permission",
})

# Words that mark a reply as a new topic rather than an answer to the question
# still on the table. Deliberately broad: a false positive here abandons a
# clarification (recoverable, and now announced), while a false negative feeds a
# genuine new command into a resolver that will misread it.
_NEW_TOPIC_MARKERS = (
    "screen", "where", "weather", "who", "what", "search", "open",
    "capabilities", "tell me", "how", "show", "bitcoin", "crypto",
    "remember", "recall", "save", "set", "create", "organize", "organise",
    "quiz", "test me", "help me", "stock", "news", "email", "message",
)


# ── Speech ───────────────────────────────────────────────────────────────────
# Replies are written to be read on screen: multi-line reports, bullet lists,
# file paths, tick marks. Reading all of that aloud is slow and unpleasant —
# a health check spoke three lines of percentages, and a web result spoke an
# entire article. The screen keeps the full answer; the voice gets the gist.
_SPEECH_MAX_CHARS = 180
_DECORATION = re.compile(r"[✓✅⚠️❌🤖📧🎙️📝🌍🌤️🛸💰📚🔍💡🧠⚡🖥️📊🗣️🔒🎓⚙️📁🌐↩️💭•·►]")
_BULLET_LINE = re.compile(r"^\s*[•\-*]\s*")


def spoken_form(result: Dict[str, Any]) -> str:
    """Reduces a reply to something worth hearing.

    A handler may set `data["speech"]` to say exactly what it wants spoken.
    Otherwise the first meaningful line is used, stripped of decoration and
    capped — the rest stays on screen where it can be read at a glance.
    """
    if not isinstance(result, dict):
        return ""

    explicit = result.get("speech")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()[:_SPEECH_MAX_CHARS]

    message = str(result.get("message") or "")
    lines = [ln.strip() for ln in message.splitlines() if ln.strip()]
    if not lines:
        return ""

    headline = _DECORATION.sub("", lines[0]).strip()
    headline = _BULLET_LINE.sub("", headline).strip()

    # A heading with the substance underneath it ("Live Weather Forecast for
    # Delhi:") is not worth speaking on its own — take the first detail too.
    if headline.endswith(":") and len(lines) > 1:
        detail = _BULLET_LINE.sub("", _DECORATION.sub("", lines[1])).strip()
        headline = f"{headline.rstrip(':')}. {detail}"

    if len(headline) > _SPEECH_MAX_CHARS:
        cut = headline[:_SPEECH_MAX_CHARS]
        headline = cut[: cut.rfind(" ")] if " " in cut else cut
        headline = headline.rstrip(" ,;:") + "…"
    return headline


def _event_sink(on_event: Optional[Any]) -> Any:
    """Wraps a progress callback so callers never have to check for None.

    Also swallows anything the sink raises. A consumer that has gone away — a
    browser that closed the connection mid-answer — must not turn into a failed
    command on the server, and must certainly not lose a Tier-2 gate that was
    about to be armed.
    """
    if on_event is None:
        return lambda kind, payload=None: None

    def emit(kind: str, payload: Optional[Dict[str, Any]] = None) -> None:
        try:
            on_event(kind, payload or {})
        except Exception:  # noqa: BLE001
            pass

    return emit


def _prepend_notice(result: Dict[str, Any], notice: str) -> Dict[str, Any]:
    """Puts `notice` in front of a result's message without disturbing the rest.

    Used to surface a cancelled approval gate on the reply to whatever the user
    typed instead of answering it.
    """
    if not notice or not isinstance(result, dict):
        return result
    result["cancelled_pending_approval"] = True
    existing = result.get("message")
    result["message"] = f"{notice}\n\n{existing}" if existing else notice
    return result


class MasterPlanner(Sessions, EmailMixin, ContactMixin, Tier2Mixin):
    """Master Multi-Agent Orchestration Engine.

    What is left in this class is coordination: boot context, the multi-turn
    state machine, and the pipeline in `process_command` — classify (2.1), route
    (2.5 when uncertain), dispatch, credit the arm that was pulled.

    Everything that decides *what a command means* moved out when the substring
    chain was deleted. Routing is declared in `core/skills_builtin.py` and the
    tranche modules beside it; the domain parsing that survives it — email,
    contacts, WhatsApp, the Tier-2 gate — is in the three mixins above, moved
    unchanged so that the ~74 tests covering it keep testing the same code.

    Mixins rather than helper objects, deliberately: the skills call
    `planner._handle_whatsapp`, `planner._resolve_phone_number` and
    `planner._handle_send_email`, and so do the tests. Composition would have
    meant rewriting every one of those call sites in the same change that moved
    the code, which is how a refactor stops being verifiable.
    """

    def __init__(self) -> None:
        self.init_sessions()
        self.name = "MasterPlanner"
        self.self_model = SelfModel(self)

        # Initialize Worker Agents, Tool Registry & Proactive Autonomy Daemon
        self.voice_agent = VoiceAgent()
        self.computer_agent = ComputerAgent()
        self.document_agent = DocumentAgent()
        self.browser_agent = BrowserAgent()
        self.comms_agent = CommunicationAgent()
        self.memory_agent = MemoryAgent()
        self.habit_agent = HabitAgent()
        self.coder_agent = CoderAgent()
        self.vision_agent = VisionAgent()
        self.public_api_agent = PublicApiAgent()
        self.audio_summarizer_agent = AudioSummarizerAgent()

        # Timers (ROADMAP Phase 11). Built before the registry, because the
        # skills bind to this instance. `on_fire` is injected rather than
        # imported by `core/timers.py`, so that module knows nothing about
        # notifications and a test can watch a timer fire without a popup
        # appearing on the developer's screen.
        self.timer_service = TimerService(on_fire=self._announce_timer)
        self.tool_registry = ToolRegistry()

        # Phase 3: the skill router. Built after the agents exist, because the
        # skills bind to them. `last_routing_decision` is exposed so the API and
        # the tests can see *how* a command was routed, not just what came back —
        # the old chain gave no way to tell whether the classifier had been
        # involved at all.
        # Stage 3 is constructed unconditionally and *probes* lazily, so a
        # machine with no Ollama pays nothing for it beyond one refused socket
        # connection on the first unrouted command.
        registry = build_builtin_registry(self)
        self.router = Router(
            registry,
            llm=LlmStage(registry),
            # Stage 4 is constructed unconditionally and reports itself
            # unavailable without a key, so a machine with no hosted model pays
            # nothing for it and behaves exactly as it did before Phase 13.
            remote=RemoteAnswerStage(),
        )
        self.last_routing_decision = None
        #: Set while a plan is running, so a step is never split again.
        self._in_multi_step = False
        self.autonomy_daemon = AutonomyDaemon()
        self.autonomy_daemon.start()

        # Anything that came due while MONDAY was closed is reported as missed,
        # not fired late and not silently dropped. `start()` returns them.
        self.missed_timers = self.timer_service.start()

        # Multi-Turn Conversation State Machine
        self.pending_clarification: Optional[Dict[str, Any]] = None

        # Off unless a surface with no other voice turns it on — see the note
        # at the end of `process_command`. `cli.py` does; the UI does not,
        # because the browser speaks for it.
        self.enable_voice: bool = False

        # Recent turns, for stage 3 only. `auto_store_conversation_turn` already
        # persists every exchange, but that store is a TF-IDF corpus searched by
        # similarity — useful for "what did I say about the demo", useless for
        # "and tell mum too", which needs the *last* turn rather than a similar
        # one. This is the short-term half, and it is deliberately in memory:
        # conversation context should not survive a restart, because a command
        # resolved against a week-old turn is a bug, not a feature.
        self.recent_turns: Deque[Dict[str, str]] = deque(maxlen=MAX_CONTEXT_MESSAGES)

        # Tier-2 executor registry (PRD §9). A gated action parks its *name* and
        # arguments in pending_clarification, never a callable — the state has to
        # stay plain data so it can be logged and inspected, and so nothing can
        # smuggle an arbitrary function into the approval path. Only actions in
        # this table can ever be resumed by a confirmation.
        self._tier2_executors: Dict[str, Any] = {
            "terminate_process": self._exec_terminate_process,
            "delete_folder": self._exec_delete_folder,
            "pilot_click": self._exec_pilot_click,
            "send_whatsapp": self.comms_agent.send_whatsapp_message,
        }

        # Boot-up System Context Scanner
        self.boot_context: Dict[str, Any] = {}
        self.system_boot_scan()

        # Load ML Models
        print("🧠 Initializing Master Planner ML Pipelines...")
        self.classifier = get_trained_classifier()
        self.rl_bandit = EpsilonGreedyBandit(epsilon=0.05, seed=42)
        from core.providers import switch
        if switch("MONDAY_PREWARM"):
            import threading
            from voice import stt
            threading.Thread(target=stt.prewarm, name="monday-voice-prewarm", daemon=True).start()
            if switch("MONDAY_LLM", True):
                threading.Thread(target=self.router.llm.prewarm, name="monday-prewarm", daemon=True).start()
        print("✓ Master Planner Ready.")

    def system_boot_scan(self) -> Dict[str, Any]:
        """
        Gathers basic system specs and user identity without enumerating files.
        """
        import getpass
        import psutil
        from datetime import datetime
        import sys

        username = getpass.getuser()
        mem = psutil.virtual_memory()
        cpu_pct = psutil.cpu_percent(interval=0.1)

        # The geolocation skill performs an explicit lookup when requested.
        geo_info = {}

        boot_data = {
            "user": username,
            "username": username,
            "platform": sys.platform,
            "cpu_usage_pct": cpu_pct,
            "memory_free_gb": round(mem.available / (1024 ** 3), 1),
            "memory_total_gb": round(mem.total / (1024 ** 3), 1),
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "geo_location": geo_info,
            "city": geo_info.get("city", "Unknown"),
            "country": geo_info.get("country", "Unknown"),
            "public_ip": geo_info.get("query", ""),
        }
        self.boot_context = boot_data
        location_str = f"{boot_data['city']}, {boot_data['country']}" if geo_info.get("city") else "Local Environment"
        print(f"🖥️ Boot Context Scanned: User '{username}' | Location: {location_str} | RAM: {boot_data['memory_free_gb']}GB free.")
        return boot_data

    def _process_command(
        self,
        command: str,
        user_approved: bool = False,
        on_event: Optional[Any] = None,
        context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Main execution pipeline for a user command:
          Multi-Turn Check → Command → Intent Classification (2.1) → RL Routing (2.5) → Security Tier Check → Agent Execution

        `on_event(kind, payload)` reports progress as it happens, for the
        streaming endpoint. It defaults to None, and when it is None this method
        behaves exactly as it did — the streaming surface is the *same* pipeline
        observed, not a second one implemented. A parallel streaming path would
        have to agree with this one about the Tier-2 gate, the clarification
        state machine and the RL credit, and two implementations that must agree
        is the defect this repository has found in its own code five times.

        Kinds emitted: `classified` (2.1's verdict), `routing` (which stage and
        which skill), `token` (a fragment of a model-written answer, as it is
        produced). The final result is the return value, not an event.
        """
        emit = _event_sink(on_event)
        cmd = command.strip()
        abandon_notice = ""
        client_context = normalize_context(context)
        if not cmd:
            return {"success": False, "error": "Command is empty."}

        # /help is answerable at any time and changes nothing, so it is handled
        # before the multi-turn check. A pending confirmation stays armed: asking
        # what the options are must not silently drop a Tier-2 prompt, nor count
        # as an answer to it.
        if (cmd.lower().rstrip(".!?") in {"menu", "help"} and self.conversation.pilot.active
                and not self.pending_clarification):
            direct = pilot.handle(self.conversation.pilot, cmd, emit, implicit=True,
                                  approval=self.require_tier2_approval)
            if direct is not None:
                return direct
        if is_help_request(cmd):
            result = {"success": True, "intent": "help_menu", "message": build_help_text()}
            if self.pending_clarification is not None:
                result["pending_clarification"] = True
                result["message"] += "\n\n(You still have a pending confirmation — answer it above.)"
            return {
                "user_command": cmd,
                "intent_classification": {
                    "predicted_intent": "help_menu", "confidence": 1.0,
                    "llm_fallback": False, "clo": "CLO04",
                },
                "rl_routing": {"strategy": "help_intercept", "clo": "CLO05"},
                "execution_result": result,
            }

        # Pilot is an explicit desktop control surface, never a model tool.
        state = self.conversation.pilot
        pending = self.pending_clarification or {}
        eligible = not any(k in cmd.lower() for k in PROHIBITED_KEYWORDS)
        pilot_request = eligible and pilot.accepts(cmd, state)
        if (pending.get("step") == "confirm_write_permission"
                and parse_confirmation(cmd) != "unclear"):
            return self._resolve_clarification(cmd)
        if (pending.get("step") == "confirm_write_permission"
                and (any(k in cmd.lower() for k in _NEW_TOPIC_MARKERS)
                     or len(cmd.split()) >= 3)):
            self.pending_clarification = None
            abandon_notice = self._announce_cancelled_gate(pending)
            pending = {}
        if pending.get("executor") == "pilot_click":
            if not pilot_request:
                return self._resolve_clarification(cmd)
            # A replacement desktop command supersedes the unconfirmed click.
            self._resolve_clarification("no")
        if pilot_request:
            if self.pending_clarification and not pilot.is_exit(cmd):
                return envelope(cmd, workflows.fail("Resolve the pending prompt before using Pilot."))
            if pilot.requires_write_permission(cmd):
                result = self._request_write_permission(
                    cmd, "Pilot text entry or routine changes", executor="pilot"
                )
                return _prepend_notice(envelope(cmd, result, "pilot"), abandon_notice)
            direct = pilot.handle(state, cmd, emit, answer=self.conversation.last_answer,
                                  approval=self.require_tier2_approval)
            if abandon_notice and isinstance(direct, dict):
                direct["execution_result"] = _prepend_notice(
                    direct.get("execution_result", {}), abandon_notice
                )
            return direct

        if eligible and not pending and pilot.possible_label(cmd, state):
            direct = pilot.handle(state, cmd, emit, implicit=True, approval=self.require_tier2_approval)
            if direct is not None:
                return direct

        # Step 0: Context pre-fetching. Durable memory changes require an
        # explicit "remember" request rather than automatic extraction.
        mode = self.conversation
        quick = bool(self.pending_clarification) or cmd.lower() in {
            "battery", "health", "time", "date", "what time is it", "my ip"
        }
        context_memories = [] if mode.private or quick else self.memory_agent.get_contextual_memories(cmd)
        if client_context:
            context_memories.append({
                "key": "client_context",
                "value": context_prompt(client_context),
                "topic": "client_context",
            })

        # Step 0.1: Check for Multi-Turn Pending Clarification State
        if self.pending_clarification is not None:
            cmd_lower = cmd.lower().strip()
            pending = self.pending_clarification
            if pending.get("step", "").startswith("workflow_"):
                self.pending_clarification = None
                return workflows.resume(self, pending, cmd, emit)
            if pending.get("workflow"):
                self.pending_clarification = None
                if cmd_lower in {"yes", "send", "confirm"}:
                    draft = mode.draft
                    mode.draft = None
                    if not draft or draft["draft_id"] != pending["draft_id"] or not all(
                            d.valid() for d in draft["docs"]):
                        return envelope(cmd, workflows.fail("The file or draft changed. Review a new draft."))
                    return self._resolve_email_clarification(pending, cmd)
                if cmd_lower in {"cancel", "no", "stop"}:
                    return stopped(cmd)
                edit = workflows.dispatch(self, cmd, emit)
                return envelope(cmd, edit or workflows.fail("Delivery cancelled. Review the draft before sending."))
            is_gate = pending.get("step") in _APPROVAL_STEPS

            # A clear yes/no is an answer to the question that was asked, even
            # when it also contains a word from the new-topic list below. "yes,
            # show me" used to read as a brand-new command, which dropped an
            # armed Tier-2 gate on the floor.
            if is_gate and parse_confirmation(cmd) != "unclear":
                return self._resolve_clarification(cmd)

            # If input is a new independent command rather than an email/number selection or short reply, auto-clear clarification state
            if any(k in cmd_lower for k in _NEW_TOPIC_MARKERS):
                self.pending_clarification = None
                # Dropping a low-stakes clarification (which email did you mean?)
                # quietly is fine — the user moved on. Dropping an approval gate
                # quietly is not: they were asked whether to send something and
                # the answer silently became "no" with nothing said. It fails
                # closed, which is the right direction, but it must be audible or
                # a later "yes" answers a question that no longer exists.
                if is_gate:
                    abandon_notice = self._announce_cancelled_gate(pending)
                elif pending.get("type") in {"market_scope", "study_quiz"}:
                    abandon_notice = (
                        "I set aside the previous "
                        f"{pending.get('type', 'question').replace('_', ' ')} "
                        "so I can handle this new command."
                    )
            else:
                return self._resolve_clarification(cmd)

        # Step 0.5: more than one step, if the user asked for more than one.
        #
        # Each step re-enters this method, which is the whole design: a step is
        # subject to the moral firewall, the classifier, stage 1's slot sanity,
        # stage 3's proposal gate, the Tier-2 gate, the audit log and the spoken
        # form without any of them being restated. `TaskDAGEngine` restated them
        # and got them wrong — it dispatched on substrings, reported
        # `success: True` for two failed steps, and on "kill notepad and then
        # tell me the time" it armed the Tier-2 gate, cancelled it with step 2,
        # killed nothing and called that a success.
        #
        # `_in_multi_step` stops a step from being split again. A step cannot be
        # compound (it was produced by splitting) but the guard is cheap and the
        # failure it prevents is unbounded recursion.
        if dialogue.enabled() and not any(k in cmd.lower() for k in PROHIBITED_KEYWORDS):
            result = workflows.dispatch(self, cmd, emit)
            if result is not None:
                result.setdefault("speech", to_speech(result["message"]))
                if result.get("message"):
                    self._remember_turn(cmd, result["message"])
                return envelope(cmd, _prepend_notice(result, abandon_notice), "workflow")

        if not self._in_multi_step:
            steps = [cmd] if dialogue.text_request(cmd) else split_compound(cmd)
            if len(steps) > 5:
                return envelope(cmd, {"success": False, "error": "MULTI_STEP_OVER_BUDGET",
                                      "message": "Please split this into at most five steps. Nothing ran."})
            if len(steps) > 1:
                self._in_multi_step = True
                try:
                    plan_result = run_steps(
                        steps,
                        lambda one: self.process_command(
                            one, user_approved=user_approved
                        ).get("execution_result", {}),
                    )
                finally:
                    self._in_multi_step = False

                if self.pending_clarification and plan_result.get("error") == "MULTI_STEP_NEEDS_APPROVAL":
                    rest = steps[len(plan_result["trace"]):]
                    if rest:
                        self.pending_clarification["remaining"] = rest
                        plan_result["remaining"] = rest
                        plan_result["pending_clarification"] = True
                        plan_result["message"] = (plan_result["trace"][-1]["message"]
                                                  + "\nAfter approval, continue with: " + " → ".join(rest))
                if not mode.private:
                    self.memory_agent.auto_store_conversation_turn(
                        cmd, str(plan_result.get("message", ""))
                    )
                plan_result = _prepend_notice(plan_result, abandon_notice)
                return {
                    "user_command": cmd,
                    "intent_classification": {
                        "predicted_intent": "multi_step", "confidence": 1.0,
                        "llm_fallback": False, "clo": "CLO04",
                    },
                    "rl_routing": {"strategy": "multi_step", "clo": "CLO05"},
                    "execution_result": plan_result,
                }

        # Step 1: Component 2.1 Intent Classifier
        intent, confidence, fallback = predict_intent(self.classifier, cmd)
        emit("classified", {
            "intent": intent, "confidence": round(float(confidence), 4),
            "llm_fallback": bool(fallback),
        })

        # Step 2: Component 2.5 RL Bandit Routing Decision if confidence is low
        # `routed_arm` is the arm that must be credited in step 4. When the
        # classifier is confident the bandit is not consulted at all, and the
        # outcome is evidence about direct dispatch; when it is not, the arm the
        # bandit actually pulled is the one the outcome describes.
        routed_arm = ROUTING_ACTIONS.index("direct_dispatch")
        routing_strategy = "direct_dispatch"
        if fallback:
            routed_arm = self.rl_bandit.select_action()
            routing_strategy = ROUTING_ACTIONS[routed_arm]

        # Step 3: Match intent to target agent tool execution.
        #
        # There used to be a second language model directly below this call: if
        # the classifier had fallen back, *or* the dispatch had failed for any
        # reason short of a refusal, a hosted Gemini call was made and its reply
        # replaced `tool_result` with `{"success": True, "cognitive_llm": True}`.
        # Four things were wrong with it, and only the absence of an API key on
        # this machine kept them theoretical — which is a fact about the machine,
        # not about the code:
        #
        # 1. **It reported generated text as work done.** No evidence, no
        #    `generated` flag, `success: True`. `CognitiveResponseDict.__bool__`
        #    was fixed for exactly this failure once already; the caller simply
        #    reintroduced it one level up.
        # 2. **`fallback or …` did not require the dispatch to have failed.** A
        #    command that matched a pattern and did real work — with real
        #    evidence — had its result discarded whenever component 2.1 happened
        #    to be unsure, which is precisely when the *pattern* was carrying the
        #    routing.
        # 3. **It swallowed the stage-3 proposal gate.** `_propose_llm_skill`
        #    returns success=False by design, so "shall I?" was overwritten by an
        #    unrelated answer while `pending_clarification` stayed armed — and
        #    the next "yes" would answer a question the user never saw.
        # 4. **It left the machine.** Stage 3 is local; this was not.
        #
        # Stage 3 inside the router is now the only language model in the routing
        # path: it runs last, answers with `ModelAnswered` evidence, cannot reach
        # Tier 2, and proposes rather than performs anything that is not a read.
        tool_result = self._dispatch_to_agent(
            cmd, intent, user_approved, confidence, emit=emit,
            memories=context_memories,
        )
        tool_result = verify_result_evidence(tool_result)

        # Step 4: Reward feedback to the arm that was actually pulled.
        # This used to hardcode `ROUTING_ACTIONS.index("direct_dispatch")` on both
        # branches, so every reward landed on one arm no matter which was
        # selected. The other three arms were never updated, their Q-values never
        # left zero, and `get_policy()`'s argmax was therefore decided by array
        # initialisation rather than by anything the bandit had observed —
        # component 2.5 could not learn. Credit `routed_arm` or it learns nothing.
        self.rl_bandit.update(routed_arm, 1.0 if tool_result.get("success", False) else -1.0)

        if tool_result.get("success") and tool_result.get("summary"):
            summary = str(tool_result["summary"])
            if summary not in tool_result["message"]:
                tool_result["message"] += "\n\n" + summary
        if tool_result.get("generated"):
            import re
            topic = re.fullmatch(r"(?:explain|tell me about|teach me|what is) ([\w.+-]{2,40})[?.!]*", cmd, re.I)
            if topic:
                self.conversation.active_topic = topic[1]
        if tool_result.get("paths"):
            self.conversation.references = tool_result["paths"][:10]
        tool_result = _prepend_notice(tool_result, abandon_notice)

        # What to say out loud, decided once, here, for every surface. The UI
        # used to speak `message` verbatim, so a scraped search result was read
        # to the end and a Tier-2 prompt was recited including "can't be undone ·
        # est. 1s". A handler that knows its own spoken form sets `speech`
        # itself; `to_speech` respects that and otherwise shortens the message.
        if isinstance(tool_result, dict):
            tool_result["speech"] = to_speech(
                str(tool_result.get("message", "")), tool_result
            )

        # Persist transcript turns only after the user opts out of private mode.
        if isinstance(tool_result, dict) and tool_result.get("message"):
            if not mode.private:
                self.memory_agent.auto_store_conversation_turn(cmd, str(tool_result.get("message", "")))
            self._remember_turn(cmd, str(tool_result.get("message", "")))

        output = {
            "user_command": cmd,
            "intent_classification": {
                "predicted_intent": intent,
                "confidence": round(confidence, 4),
                "llm_fallback": fallback,
                "clo": "CLO04",
            },
            "rl_routing": {
                "strategy": routing_strategy,
                "clo": "CLO05",
            },
            "execution_result": tool_result,
        }

        # ── Who speaks, decided once ─────────────────────────────────────────
        # `enable_voice` defaults to **False**, and that default is the whole
        # point. The desktop UI speaks in the browser — it has the reply, and it
        # has barge-in, echo suppression and a wake word that were verified on
        # the real machine (handoff.md, 2026-08-14). If the backend also spoke,
        # every reply would be said twice, which is the exact defect that took
        # three attempts to kill and was only "fixed" the last time by accident:
        # gTTS and pyttsx3 were both absent, so the backend had no voice to
        # double with.
        #
        # Phase 7 gives the backend a real voice, so the accident is over and
        # the rule has to be explicit. `cli.py` sets `enable_voice = True`
        # because a terminal has no browser to speak for it; the API and the app
        # leave it off and let the UI talk.
        if getattr(self, "enable_voice", False) and isinstance(tool_result, dict) and tool_result.get("message"):
            speech = spoken_form(tool_result)
            if speech:
                import threading
                threading.Thread(target=self.voice_agent.speak, args=(speech,), daemon=True).start()

        return output

    #: A reply longer than this is truncated before it enters the context. A
    #: `history` listing or a web-search result can be thousands of characters,
    #: and spending a 3B model's context on the *text of an answer it already
    #: gave* crowds out the tool schema, which is the part it needs.
    MAX_CONTEXT_REPLY_CHARS = 4000

    def _remember_turn(self, command: str, reply: str) -> None:
        """Adds one exchange to the short-term context stage 3 sees."""
        self.recent_turns.append({"role": "user", "content": command})
        trimmed = reply.strip()
        if len(trimmed) > self.MAX_CONTEXT_REPLY_CHARS:
            trimmed = trimmed[: self.MAX_CONTEXT_REPLY_CHARS].rstrip() + "…"
        self.recent_turns.append({"role": "assistant", "content": trimmed})

    def _announce_timer(self, timer: Any) -> None:
        """What happens when a timer comes due: a popup, and a spoken line.

        Deliberately tolerant of failure — a notification that cannot be shown
        must not take down the tick thread, which is holding every *other*
        pending timer.
        """
        try:
            self.comms_agent.send_desktop_notification(
                "M.O.N.D.A.Y.", f"{timer.label} — time's up."
            )
        except Exception:  # noqa: BLE001
            pass

    def _announce_cancelled_gate(self, pending: Dict[str, Any]) -> str:
        """Records and describes an approval gate abandoned for a new command.

        Nothing was executed — the gate fails closed. The user still has to be
        told, because from their side they asked for something irreversible, were
        asked to confirm, and would otherwise never hear that it did not happen.
        """
        action = (
            pending.get("action_name")
            or ("send_email" if pending.get("step") == "confirm_send" else "pending action")
        )
        target = pending.get("target") or pending.get("recipient") or ""
        described = f"{action} → {target}" if target else str(action)

        tier = int(pending.get("risk_tier", 2))
        log_action(str(action), str(target) or "unknown", tier, "cancelled_new_command",
                   "planner", {"reason": "user issued a new command instead of answering"})

        return (
            f"↩️ Cancelled the pending approval ({described}) — you asked for "
            f"something else instead. Nothing was changed or sent."
        )

    def _request_write_permission(
        self,
        command: str,
        action_name: str,
        *,
        executor: str,
        skill: str = "",
        slots: Optional[Dict[str, Any]] = None,
        payload: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Park a bounded write action until the user explicitly approves it."""
        self.pending_clarification = {
            "type": "write_permission",
            "step": "confirm_write_permission",
            "risk_tier": 1,
            "action_name": action_name,
            "executor": executor,
            "skill": skill,
            "slots": slots or {},
            "payload": payload or {},
            "original_command": command,
        }
        log_action(action_name, executor, 1, "awaiting_approval", "planner")
        return AgentResult.failed(
            f"Permission needed to {action_name}. Nothing has changed yet. "
            "Reply 'yes' to continue or 'no' to cancel.",
            error="AWAITING_WRITE_APPROVAL",
            data={
                "pending_clarification": True,
                "awaiting_write_approval": True,
                "risk_tier": 1,
                "action_name": action_name,
                "speech": f"May I {action_name}? Nothing has changed yet.",
            },
        ).as_dict()

    def _resolve_write_permission(
        self, clarification: Dict[str, Any], reply: str
    ) -> Dict[str, Any]:
        """Run only the registered action that was explicitly approved."""
        self.pending_clarification = None
        action_name = clarification.get("action_name", "pending write")
        executor = clarification.get("executor", "")
        verdict = parse_confirmation(reply)
        if verdict == "no":
            log_action(action_name, executor or "unknown", 1, "cancelled_by_user", "planner")
            result = {
                "success": True,
                "executed": False,
                "cancelled": True,
                "risk_tier": 1,
                "action_name": action_name,
                "message": f"Cancelled — I did not {action_name}.",
            }
        elif verdict != "yes":
            self.pending_clarification = clarification
            result = {
                "success": False,
                "pending_clarification": True,
                "awaiting_write_approval": True,
                "risk_tier": 1,
                "action_name": action_name,
                "message": f"Should I {action_name}? Reply 'yes' or 'no'.",
            }
        else:
            log_action(action_name, executor or "unknown", 1, "approved_by_user", "planner")
            if executor == "skill":
                skill = self.router.registry.get(clarification.get("skill", ""))
                if skill is None or not skill.requires_write_approval or skill.tier != 1:
                    result = AgentResult.failed(
                        "I can't safely resume that action.", error="SKILL_NOT_RUNNABLE"
                    ).as_dict()
                else:
                    slots = clarification.get("slots", {})
                    error = skill.input_error(slots, clarification.get("original_command", ""))
                    if error:
                        result = AgentResult.failed(error, error="NEEDS_INPUT").as_dict()
                    else:
                        from core.providers import switch
                        if not skill.offline and not switch("MONDAY_WEB", True):
                            result = AgentResult.failed(
                                "Online skills are disabled.", error="WEB_OFF"
                            ).as_dict()
                        else:
                            started = monotonic()
                            result = skill.handler(
                                _command=clarification.get("original_command", ""), **slots
                            )
                            metric("tool_ms", round((monotonic() - started) * 1000))
                            if isinstance(result, dict):
                                result.setdefault("routed_by", "user_approved")
                                result.setdefault("skill", skill.name)
            elif executor == "workflow":
                result = workflows.dispatch(
                    self, clarification.get("original_command", ""), _event_sink(None),
                    approved=True,
                )
            elif executor in {"workflow_draft", "workflow_note"}:
                result = workflows.resume_approved_write(self, clarification)
            elif executor == "pilot":
                pilot_result = pilot.handle(
                    self.conversation.pilot,
                    clarification.get("original_command", ""),
                    _event_sink(None),
                    answer=self.conversation.last_answer,
                    approval=self.require_tier2_approval,
                )
                result = pilot_result.get("execution_result", pilot_result)
            else:
                result = AgentResult.failed(
                    "I can't safely resume that action.", error="UNKNOWN_WRITE_EXECUTOR"
                ).as_dict()

            if result is None:
                result = AgentResult.failed(
                    "The approved action could not be resumed.", error="WRITE_RESUME_FAILED"
                ).as_dict()
            if isinstance(result, dict):
                result.setdefault("approved_by_user", True)
                result.setdefault("risk_tier", 1)

        return {
            "user_command": reply,
            "clarification_resumed": True,
            "intent_classification": {
                "predicted_intent": "write_permission",
                "confidence": 1.0,
                "llm_fallback": False,
                "clo": "CLO04",
            },
            "rl_routing": {"strategy": "write_permission", "clo": "CLO05"},
            "execution_result": result,
        }

    def _exec_pilot_click(self, snapshot):
        return pilot.handle(self.conversation.pilot, "approved click", _event_sink(None),
                            approval=self.require_tier2_approval, approved_click=snapshot)["execution_result"]

    def _resolve_clarification(self, user_response: str) -> Dict[str, Any]:
        """Resumes a paused task using the user's answer.

        Pending pauses are owned by the module that created them: write and
        Tier-2 approvals, a guessed skill, a contact lookup, or an email
        conversation. This method decides which, and nothing else — the
        200 lines of email steps that used to sit inline are in `EmailMixin`,
        next to the code that opens them.
        """
        clarification = self.pending_clarification
        self.pending_clarification = None  # cleared before dispatch; each
        # resolver re-arms it if the answer was not usable.

        raw_ans = user_response.strip()
        c_step = clarification.get("step", "resolve_contact")

        if c_step == "confirm_action":
            return self._resolve_tier2_approval(clarification, raw_ans)
        if c_step == "confirm_write_permission":
            return self._resolve_write_permission(clarification, raw_ans)
        if c_step == "confirm_llm_skill":
            return self._resolve_llm_proposal(clarification, raw_ans)
        if c_step == "get_contact_number":
            return self._resolve_contact_number(clarification, raw_ans)
        if c_step == "quiz_answer":
            topic = clarification.get("topic", "the topic")
            number = int(clarification.get("question_number", 1)) + 1
            self.pending_clarification = {
                **clarification, "question_number": number,
            }
            return {
                "user_command": user_response,
                "clarification_resumed": True,
                "execution_result": {
                    "success": True,
                    "pending_clarification": True,
                    "quiz_topic": topic,
                    "question_number": number,
                    "message": f"Good starting point. Question {number}: What is one practical example or application of {topic}?",
                    "speech": f"Next question: give one practical example of {topic}.",
                },
            }
        if c_step == "market_scope":
            self.pending_clarification = None
            return {
                "user_command": user_response,
                "clarification_resumed": True,
                "execution_result": {
                    "success": False,
                    "error": "MARKET_RESEARCH_REQUIRES_VERIFIED_TICKERS",
                    "message": (
                        "Thanks. I will need specific tickers or a defined market "
                        "screen before fetching data. I won't present a random web "
                        "advertisement as investment advice."
                    ),
                },
            }
        return self._resolve_email_clarification(clarification, user_response)


    def _answer_unrouted(self, command: str, intent: str, decision: Any) -> Dict[str, Any]:
        """The honest answer when no skill claimed the command.

        This is all that remains of a ~520-line `if/elif` chain, and what it
        does *not* do is the point. The chain's final `else` was::

            return self.coder_agent.generate_and_execute_script(command)

        so every command nothing else recognised was handed to a code generator
        that wrote a Python script and ran it under `subprocess`. "search
        current AI news" classified `desktop_automation` at **0.33** and reached
        it, producing a live web fetch that `--block-network` cannot see and a
        20-second timeout in the test suite (handoff.md, Phase 1 note 1). A
        guess that weak must not reach code execution, and now nothing does:
        `CoderAgent` is reachable only from the `create_desktop_folder` skill,
        which requires an explicit pattern match.

        `routing_reason` is carried through so an unrecognised command can be
        diagnosed without re-running it — the chain gave no way to tell *why*
        something fell through.
        """
        if dialogue.text_request(command) and self.router.llm:
            reason = getattr(self.router.llm, "unavailable_reason", "")
            if reason or command.lower().startswith("/cloud "):
                hint = ("Hosted answers require explicit setup and a working provider."
                        if command.lower().startswith("/cloud ") else
                        f"Local answers are unavailable ({reason}). Check Ollama and MONDAY_LLM.")
                return AgentResult.failed(hint + " Desktop commands still work.", error="MODEL_UNAVAILABLE").as_dict()
        return AgentResult.failed(
            f"I'm not sure how to do that yet: \"{command}\".\n"
            f"  Type /help to see what I can do.",
            error="NO_SKILL_MATCHED",
            data={
                "intent": intent,
                "routing_reason": getattr(decision, "reason", ""),
                "speech": "I'm not sure how to do that yet.",
            },
        ).as_dict()

    def _propose_llm_skill(self, command: str, decision: Any) -> Dict[str, Any]:
        """Asks before running a skill the language model guessed at.

        Deliberately *not* routed through `require_tier2_approval`: that gate
        exists for irreversible actions, its executor table is a closed list of
        names on purpose, and widening it to "any skill" to reuse the prompt
        would dissolve the property that makes it trustworthy. This is a
        different question with a different answer — *did I understand you?*
        rather than *may I do something you cannot undo?*
        """
        slots = {k: v for k, v in (decision.slots or {}).items() if v not in (None, "")}
        detail = ", ".join(f"{k}={v}" for k, v in sorted(slots.items()))
        described = decision.skill.description or decision.skill.name.replace("_", " ")

        self.pending_clarification = {
            "type": "llm_proposal",
            "step": "confirm_llm_skill",
            "skill": decision.skill.name,
            "slots": slots,
            "original_command": command,
        }
        return AgentResult.failed(
            f"💭 I think you mean: **{described}**"
            + (f" ({detail})" if detail else "")
            + "\n  I worked that out rather than recognising it, so — shall I? "
              "Reply 'yes' or 'no'.",
            error="AWAITING_LLM_CONFIRMATION",
            data={
                "intent": "llm_proposal",
                "awaiting_llm_confirmation": True,
                "pending_clarification": True,
                "proposed_skill": decision.skill.name,
                "slots": slots,
                "routing_reason": decision.reason,
                "speech": f"Did you mean {described}?",
            },
        ).as_dict()

    def _resolve_llm_proposal(
        self, clarification: Dict[str, Any], reply: str
    ) -> Dict[str, Any]:
        """Runs, cancels, or re-asks a skill stage 3 proposed."""
        name = clarification.get("skill", "")
        verdict = parse_confirmation(reply)

        if verdict == "no":
            result = {
                "success": True,
                "executed": False,
                "cancelled": True,
                "proposed_skill": name,
                "message": f"Alright — I haven't run {name.replace('_', ' ')}.",
            }
        elif verdict == "yes":
            skill = self.router.registry.get(name)
            # Re-checked at resume, not only at proposal. The pending state is
            # plain data and a resume is a second entry point; the registry is
            # the authority both times.
            if skill is None or not skill.llm_reachable:
                result = AgentResult.failed(
                    f"I can't run '{name}' that way.", error="SKILL_NOT_RUNNABLE"
                ).as_dict()
            else:
                result = skill.handler(
                    _command=clarification.get("original_command", ""),
                    **clarification.get("slots", {}),
                )
                if isinstance(result, dict):
                    result.setdefault("routed_by", "llm_confirmed")
                    result.setdefault("skill", skill.name)
        else:
            self.pending_clarification = clarification  # re-arm, never infer
            result = {
                "success": False,
                "pending_clarification": True,
                "awaiting_llm_confirmation": True,
                "message": (
                    f"I didn't catch that. Reply 'yes' to run "
                    f"{name.replace('_', ' ')}, or 'no' to drop it."
                ),
            }

        return {
            "user_command": reply,
            "clarification_resumed": True,
            "intent_classification": {
                "predicted_intent": "llm_proposal", "confidence": 1.0,
                "llm_fallback": True, "clo": "CLO04",
            },
            "rl_routing": {"strategy": "llm_confirmation", "clo": "CLO05"},
            "execution_result": result,
        }

    def _answer_from_model(self, decision: Any) -> Dict[str, Any]:
        """Presents a stage-3 text answer, at exactly its real strength.

        The evidence is `ModelAnswered` and nothing stronger: a local model
        replied. That is not a lookup, not a check, and not an action — and the
        distinction is the whole reason the variant exists.

        `CognitiveResponseDict.__bool__` is the cautionary tale. It returned
        `True` unconditionally, so every failed dispatch was overwritten with a
        fabricated "🤖 Cognitive Response" success, including when no key was
        configured and no model had been asked anything at all. The prefix here
        is deliberate: a reader can tell a generated answer from an observed one
        without inspecting the evidence, and a reader who does inspect it finds
        the same claim.
        """
        return AgentResult.ok(
            f"💭 {decision.answer}",
            # `host` is how a reader tells an answer that stayed on this
            # machine from one that did not, without reading the configuration.
            evidence=ModelAnswered(
                model=decision.model,
                host="remote" if decision.stage == "remote_answer" else "local",
            ),
            data={
                "intent": decision.stage,
                "action": "Answer in chat",
                "generated": True,
                "host": "remote" if decision.stage == "remote_answer" else "local",
                "model": decision.model,
                "routing_reason": decision.reason,
                # The tick-mark stripping in `core/speech.py` would otherwise
                # read the 💭 out as decoration; the answer is already short.
                "speech": to_speech(decision.answer.split("```")[0]) or "The full answer is on screen.",
            },
        ).as_dict()

    def _dispatch_to_agent(
        self,
        command: str,
        intent: str,
        user_approved: bool,
        confidence: float = 0.0,
        emit: Optional[Any] = None,
        memories: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Chooses a skill for the command and runs it.

        This method was ~520 lines of substring tests: `if "volume" in
        cmd_lower`, `elif "eth" in cmd_lower`, forty-odd branches deep, with
        `intent` — the output of component 2.1 — not consulted until roughly
        line 190 of it. Whichever branch appeared first won, so ordering was
        load-bearing and invisible, and a published 0.929 macro-F1 described a
        model that decided almost nothing.

        Every one of those branches is now a declared skill with declared
        patterns (`core/skills_builtin.py` and the tranche modules beside it),
        and this is the whole of the dispatch: refuse, help, route, run.
        """
        cmd_lower = command.lower().strip()

        # ── 1. Moral firewall ────────────────────────────────────────────────
        # In front of the router on purpose: a refusal must not depend on a
        # pattern matching. Substring tests are the right tool here — this is
        # the one place where matching part of a command is what is wanted.
        if any(k in cmd_lower for k in PROHIBITED_KEYWORDS):
            return {
                "success": False,
                "refusal": True,
                "message": (
                    f"❌ Security Refusal: Command '{command}' violates "
                    f"M.O.N.D.A.Y. Moral Firewall safety rules."
                ),
            }

        # ── 2. /help ─────────────────────────────────────────────────────────
        # Also in front, for the same reason: the capability menu is what the
        # user asks for when nothing else is working.
        if is_help_request(command):
            return {
                "success": True,
                "intent": "help_menu",
                "message": build_help_text(),
            }

        # ── 3. The router ────────────────────────────────────────────────────
        emit = _event_sink(emit)
        decision = self.router.route(
            command, intent=intent, confidence=confidence, emit=emit,
            history=self.conversation.history(command), memories=memories,
        )
        if cancelled():
            return stopped(command)["execution_result"]
        self.last_routing_decision = decision
        emit("routing", decision.as_dict())

        if not decision.routed:
            # Stage 3 may answer instead of choosing a skill. Presented as
            # generated text with `ModelAnswered` evidence — never as work done.
            if decision.stage in ("llm_answer", "remote_answer") and decision.answer:
                return self._answer_from_model(decision)
            if decision.stage == "clarify":
                return AgentResult.failed(decision.reason, error="NEEDS_INPUT").as_dict()
            return self._answer_unrouted(command, intent, decision)

        # A guess may answer, but it may not act. Stage 3 selected this skill
        # from a language model's reading of the command, and a model that picks
        # wrongly picks *plausibly* wrongly: asked to "shut down chrome for me
        # right now", a 3B selected `open_app_or_website` and MONDAY launched
        # Chrome — the opposite of the request, done without asking. The Tier-2
        # gate was not violated (nothing irreversible was reached) and that was
        # not enough, because "reversible" and "wanted" are different
        # properties.
        #
        # So a stage-3 selection of a skill that does anything but read is
        # proposed rather than performed. Patterns are exact and are unaffected.
        if decision.stage == "llm" and not decision.skill.read_only:
            if decision.skill.required:
                error = decision.skill.input_error(decision.slots, command)
                if error:
                    return AgentResult.failed(error, error="NEEDS_INPUT").as_dict()
            return self._propose_llm_skill(command, decision)

        if decision.skill.requires_write_approval and decision.skill.tier == 1:
            if decision.skill.required:
                error = decision.skill.input_error(decision.slots, command)
                if error:
                    return AgentResult.failed(error, error="NEEDS_INPUT").as_dict()
            action = decision.skill.description or decision.skill.name.replace("_", " ")
            if decision.skill.name == "start_meeting_recording":
                retention = ("save the WAV after stopping" if "keep audio" in command.casefold()
                             else "delete temporary audio after stopping")
                action = f"record the microphone with everyone's consent and {retention}"
            if decision.skill.name in {"toggle_smart_light", "control_home_assistant_device"}:
                action = f"ask Home Assistant to {command}"
            return self._request_write_permission(
                command,
                action,
                executor="skill",
                skill=decision.skill.name,
                slots=dict(decision.slots),
            )

        # `_command` carries the original text alongside the captured slots.
        # Several handlers need it to delegate to logic that parses the whole
        # command itself — contact saving, whose four validation guards must not
        # be reimplemented (handoff.md §9.2), and the email and WhatsApp
        # parsers, which are the best-tested code in the repo. Underscored so it
        # can never collide with a slot name.
        from core.providers import switch
        if not decision.skill.offline and not switch("MONDAY_WEB", True):
            return AgentResult.failed("Online skills are disabled.", error="WEB_OFF").as_dict()
        start = monotonic()
        result = decision.skill.handler(_command=command, **decision.slots)
        metric("tool_ms", round((monotonic() - start) * 1000))
        if isinstance(result, dict):
            result.setdefault("routed_by", decision.stage)
            result.setdefault("skill", decision.skill.name)
        return result
