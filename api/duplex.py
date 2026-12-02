"""Protocol helpers for the unified audio and screen WebSocket."""

from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from api.audio_stream import PcmVad, pcm_duration_seconds


@dataclass
class DuplexSession:
    """State for one client connection; no media is retained after disconnect."""

    vad: PcmVad = field(default_factory=PcmVad)
    audio_seconds: float = 0.0
    latest_frame: Optional[bytes] = None
    context: Dict[str, Any] = field(default_factory=dict)
    cancelled: bool = False

    def audio(self, pcm: bytes) -> Dict[str, Any]:
        self.audio_seconds += pcm_duration_seconds(pcm)
        return {
            "event": "speech_activity",
            "speech": self.vad.is_speech(pcm),
            "duration_seconds": round(self.audio_seconds, 3),
        }

    def frame(self, encoded: str) -> Dict[str, Any]:
        try:
            payload = encoded.split(",", 1)[-1]
            self.latest_frame = base64.b64decode(payload, validate=True)
        except (ValueError, binascii.Error):
            return {"event": "error", "error": "INVALID_FRAME"}
        return {"event": "frame_received", "bytes": len(self.latest_frame)}

    def update_context(self, context: Dict[str, Any]) -> Dict[str, Any]:
        self.context = {
            key: value for key, value in context.items()
            if key in {"active_window", "focused_element", "display_layout", "cursor"}
        }
        return {"event": "context_updated", "context": self.context}

    def context_for_command(self) -> Dict[str, Any]:
        """Return a copy suitable for a planner request envelope."""
        return dict(self.context)