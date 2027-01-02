"""Realtime PCM framing and lightweight voice-activity detection."""

from __future__ import annotations

import math
import os
import sys
import threading
from array import array
from dataclasses import dataclass


@dataclass
class PcmVad:
    """Detect speech from 16-bit mono PCM without requiring a model download.

    Silero can be layered in later through the optional dependency, but this
    deterministic fallback keeps the WebSocket useful on an offline install.
    """

    threshold: int = 500
    _silero_model: object = None
    _silero_loader_failed: bool = False
    _model_lock = threading.Lock()

    def _silero_speech(self, pcm: bytes) -> bool | None:
        """Use Silero when explicitly enabled and installed."""
        if os.getenv("MONDAY_VAD", "").strip().lower() not in {"silero", "neural"}:
            return None
        try:
            import torch  # type: ignore
            from silero_vad import get_speech_timestamps, load_silero_vad  # type: ignore

            with self._model_lock:
                if self._silero_model is None and not self._silero_loader_failed:
                    try:
                        self._silero_model = load_silero_vad(onnx=True)
                    except Exception:
                        self._silero_loader_failed = True
                model = self._silero_model
            if model is None:
                return None
            samples = torch.frombuffer(memoryview(pcm), dtype=torch.int16).float() / 32768.0
            return bool(get_speech_timestamps(samples, model, sampling_rate=16_000))
        except Exception:
            return None

    def is_speech(self, pcm: bytes) -> bool:
        if not pcm or len(pcm) < 2:
            return False
        neural = self._silero_speech(pcm)
        if neural is not None:
            return neural
        if len(pcm) % 2:
            return False
        samples = array("h")
        samples.frombytes(pcm)
        if sys.byteorder != "little":
            samples.byteswap()
        mean_square = sum(sample * sample for sample in samples) // len(samples)
        return math.isqrt(mean_square) >= self.threshold


def pcm_duration_seconds(pcm: bytes, sample_rate: int = 16_000) -> float:
    """Return the duration of mono 16-bit PCM bytes."""
    return len(pcm) / float(sample_rate * 2)
