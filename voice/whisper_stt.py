"""Final command recognition on local audio. Download only with an explicit --install.

Adapted from OpenUltron's ultron_desktop.py (ecba272), Copyright 2026 Nitish.
Apache-2.0, see core/pilot/LICENSE and core/pilot/NOTICE. MONDAY keeps streaming
previews, applies a local speech filter and checks ambiguous desktop commands.
"""
from __future__ import annotations

import hashlib
import importlib.util
import logging
import os
from pathlib import Path
import re
import tempfile
import threading

import numpy as np

DEFAULT = Path(__file__).resolve().parents[1] / "models" / "faster-whisper-base.en"
REVISION = "3d3d5dee26484f91867d81cb899cfcf72b96be6c"
CHECKSUMS = {
    "config.json": "f3bc3821e9fc76a27bae538e11ae5b677dcdd352b4600429ce7951d398569aeb",
    "tokenizer.json": "929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df",
    "vocabulary.txt": "ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf",
    "model.bin": "2a166925539a16005f14ff328359f9b9adb9dc4fb631bb3b227526862e93e2ef",
}
HINTS = "Monday, Pilot mode, Notepad, Calculator, WhatsApp, YouTube, Gmail, Chrome, AI."
_lock = threading.Lock()
_model = None
_loaded = None
_log = logging.getLogger(__name__)


def install():
    """Download a pinned, local-only model. Never overwrite unrelated model files."""
    import httpx

    DEFAULT.mkdir(parents=True, exist_ok=True)
    with httpx.Client(follow_redirects=True, timeout=90) as client:
        for name, checksum in CHECKSUMS.items():
            target = DEFAULT / name
            if target.exists():
                with target.open("rb") as handle:
                    if hashlib.file_digest(handle, "sha256").hexdigest() == checksum:
                        continue
                raise RuntimeError(f"Unexpected contents at {target}. Move the file aside before installing.")
            print(f"Installing {name}…", flush=True)
            url = f"https://huggingface.co/Systran/faster-whisper-base.en/resolve/{REVISION}/{name}"
            digest = hashlib.sha256()
            with tempfile.TemporaryDirectory(dir=DEFAULT) as directory:
                part = Path(directory) / name
                with client.stream("GET", url) as response, part.open("wb") as handle:
                    response.raise_for_status()
                    for block in response.iter_bytes(262144):
                        handle.write(block)
                        digest.update(block)
                if digest.hexdigest() != checksum:
                    raise RuntimeError(f"Checksum mismatch for {name}. Run the installer again.")
                part.rename(target)
    print(f"Verified local English Whisper model in {DEFAULT}.")


def model_path():
    return Path(os.getenv("MONDAY_WHISPER_MODEL") or DEFAULT).expanduser().resolve()


def available():
    if os.getenv("MONDAY_STT", "auto").lower() == "vosk":
        return False
    path = model_path()
    return (all((path / name).is_file() for name in CHECKSUMS)
            and importlib.util.find_spec("faster_whisper") is not None)


def load():
    """Reuse the CPU model, leave the GPU available for Ollama and never fetch during use."""
    global _model, _loaded
    if not available():
        return None
    path = model_path()
    with _lock:
        if _loaded == path and _model is not None:
            return _model
        try:
            from faster_whisper import WhisperModel

            _model = WhisperModel(str(path), device="cpu", compute_type="int8",
                                  cpu_threads=min(4, os.cpu_count() or 2), local_files_only=True)
            _loaded = path
            return _model
        except Exception as exc:
            _log.warning("Local speech model unavailable (%s)", type(exc).__name__)
            return None


def recognize(model, audio, *, hints=HINTS):
    """Decode one complete utterance with no transcript history or filesystem audio."""
    pcm = np.frombuffer(audio, dtype="<i2").astype(np.float32) / 32768.0
    if len(pcm) < 1600 or np.max(np.abs(pcm)) < .002:
        return ""
    # Do not feed a preliminary transcript back into the prompt. It may be wrong.
    segments, _ = model.transcribe(
        pcm, language="en", beam_size=5, temperature=0.0, without_timestamps=True,
        condition_on_previous_text=False, initial_prompt=hints,
        vad_filter=True, vad_parameters={"min_silence_duration_ms": 500,
                                        "min_speech_duration_ms": 120, "speech_pad_ms": 240},
    )
    parts = []
    for segment in segments:
        # Never splice a low-confidence portion out of an instruction.
        if segment.avg_logprob < -1 or segment.no_speech_prob > .75:
            return ""
        parts.append(segment.text.strip())
    text = " ".join(parts).strip()
    if not text or text.casefold() == HINTS.casefold():
        return ""
    text = re.sub(r"(?<=[.!?])\s+//+$", "", text).replace("’", "'")
    if text.startswith(("[", "(")):
        return ""  # Avoid acting on non-speech annotations such as [Music].
    return text.rstrip(" .!?")


_PILOT = re.compile(r"^(?:(?:hey|hi|ok(?:ay)?|hello) )?(?:monday )?(?:(?:turn on|enable|enter|start|open) )?pilot\b")


def _words(text):
    return " ".join(re.findall(r"[a-z]+", text.lower()))


def command(model, audio, preview):
    """An ambiguous desktop enablement needs independent acoustic support."""
    text = recognize(model, audio)
    if _PILOT.match(_words(text)) and not _PILOT.match(_words(preview)):
        neutral = recognize(model, audio, hints=None)
        if not _PILOT.match(_words(neutral)):
            # Preserve ordinary dictation if both independent readings agree.
            if _words(neutral) == _words(preview):
                return neutral
            return ""
    return text


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true", required=True)
    parser.parse_args()
    install()
