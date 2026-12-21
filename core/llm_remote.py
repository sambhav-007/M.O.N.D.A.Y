"""Opt-in, answer-only hosted inference. Only /cloud sends text to the configured service."""
from __future__ import annotations

import os
from core.providers import remote_allowed
from typing import Any, Dict, List, Optional

from core.pilot.cloud_router import SERVICES, stream_answer
from core.dialogue import ANSWER as SYSTEM_PREAMBLE


def remote_key_configured() -> bool:
    """Whether a hosted model is reachable at all.

    Checked without importing the agent, so `available()` costs nothing on the
    overwhelmingly common path where no key exists.
    """
    provider = os.getenv("MONDAY_REMOTE_PROVIDER", "gemini").lower()
    if provider in SERVICES:
        return bool(os.getenv(SERVICES[provider][1], "").strip())
    if provider != "gemini":
        return False
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        value = os.environ.get(name, "")
        if value and len(value.strip()) > 10:
            return True
    try:
        from agents.vision_agent import load_gemini_api_key

        return bool(load_gemini_api_key())
    except Exception:  # noqa: BLE001
        return False


class RemoteAnswerStage:
    """Stage 4. Optional, off without a key, and incapable of acting.

    Deliberately *not* shaped like `LlmStage`: it has no `choose`, because
    choosing is what it must not do. A reviewer comparing the two files should
    find no route from here to a skill, and there is none to find.
    """

    model = "gemini-1.5-flash"  # legacy class default for integrations
    explicit_only = True
    streams = True

    def __init__(self, enabled: Optional[bool] = None) -> None:
        #: `MONDAY_REMOTE_LLM=off` switches it off even with a key present — the
        #: same escape hatch `MONDAY_LLM=off` gives stage 3, so a demo can
        #: guarantee nothing leaves the machine.
        self.provider = os.getenv("MONDAY_REMOTE_PROVIDER", "gemini").lower()
        self.model = os.getenv("MONDAY_REMOTE_MODEL") or ("gemini-2.5-flash" if self.provider == "gemini" else "")
        self._forced = enabled
        self._reason = ""

    def available(self) -> bool:
        if self._forced is not None:
            self._reason = "" if self._forced else "disabled explicitly"
            return self._forced
        if os.environ.get("MONDAY_REMOTE_LLM", "").strip().lower() in {
            "off", "0", "false", "no"
        }:
            self._reason = "disabled by MONDAY_REMOTE_LLM"
            return False
        if self.provider not in {"gemini", *SERVICES} or not self.model:
            self._reason = "check MONDAY_REMOTE_PROVIDER and MONDAY_REMOTE_MODEL"
            return False
        if not remote_key_configured():
            key = SERVICES[self.provider][1] if self.provider in SERVICES else "GEMINI_API_KEY"
            self._reason = f"no hosted model configured (set {key})"
            return False
        if not remote_allowed():
            self._reason = "hosted answers require MONDAY_REMOTE_LLM=on"
            return False
        self._reason = ""
        return True

    @property
    def unavailable_reason(self) -> str:
        if not self._reason:
            self.available()
        return self._reason

    def answer(
        self,
        command: str,
        memories: Optional[List[Dict[str, Any]]] = None,
        history: Optional[List[Dict[str, str]]] = None,
        on_token=None,
    ) -> Optional[str]:
        """Asks the hosted model. None when it declines, fails, or is off.

        `None` rather than an exception or a placeholder: stage 4 is the last
        stage, and its failure must degrade to the honest refusal that existed
        before it — never to a traceback, and never to a cheerful string that
        reads like an answer.
        """
        if not self.available():
            return None

        from core.cognitive import TriModelCognitiveEngine

        # Only the explicit question is ever eligible for hosted inference.
        prompt = SYSTEM_PREAMBLE + "\nQuestion: " + command
        try:
            if self.provider in SERVICES:
                return stream_answer(self.provider, self.model, SYSTEM_PREAMBLE, command, on_token)
            reply = TriModelCognitiveEngine().generate_cognitive_response(
                prompt
            )
        except Exception:  # noqa: BLE001
            return None

        # `CognitiveResponseDict` is falsy unless a model actually answered —
        # the fix that this repository had to make twice. Trusting it here is
        # the point of routing through that class rather than around it.
        if not reply:
            return None

        text = str(reply.get("response", "")).strip()
        return text or None
