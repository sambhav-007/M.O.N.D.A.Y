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

from voice.commands import hindi_pilot, normalize

DEFAULT = Path(__file__).resolve().parents[1] / "models" / "faster-whisper-small.en"
BASE = Path(__file__).resolve().parents[1] / "models" / "faster-whisper-base.en"
REVISION = "d1d751a5f8271d482d14ca55d9e2deeebbae577f"
CHECKSUMS = {
    "config.json": "666a9605530ac1f61fa8177f3702b4dacec9966749e42610839fcc32661d5fae",
    "tokenizer.json": "929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df",
    "vocabulary.txt": "ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf",
    "model.bin": "62b2a45b05ee59acb4a5341b33ee35e041395d378d418a18acfe4c9e768ee37a",
}
BASE_CHECKSUMS = {
    "config.json": "f3bc3821e9fc76a27bae538e11ae5b677dcdd352b4600429ce7951d398569aeb",
    "tokenizer.json": "929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df",
    "vocabulary.txt": "ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf",
    "model.bin": "2a166925539a16005f14ff328359f9b9adb9dc4fb631bb3b227526862e93e2ef",
}
MULTILINGUAL = DEFAULT.with_name("faster-whisper-base")
MULTILINGUAL_REVISION = "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66"
MULTILINGUAL_CHECKSUMS = {
    "config.json": "56a6d8110d311f19c8f0471e562832c7527f146b567275bfca59fcf7c184da9a",
    "tokenizer.json": "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab",
    "vocabulary.txt": "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913",
    "model.bin": "d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9",
}
HINTS = "Monday, Pilot mode, Notepad, Calculator, WhatsApp, YouTube, Gmail, Chrome, AI."
_lock = threading.Lock()
_model = None
_loaded = None
_log = logging.getLogger(__name__)


def install(multilingual=False):
    """Download a pinned, local-only model. Never overwrite unrelated model files."""
    import httpx

    folder = MULTILINGUAL if multilingual else DEFAULT
    revision = MULTILINGUAL_REVISION if multilingual else REVISION
    checksums = MULTILINGUAL_CHECKSUMS if multilingual else CHECKSUMS
    folder.mkdir(parents=True, exist_ok=True)
    with httpx.Client(follow_redirects=True, timeout=90) as client:
        for name, checksum in checksums.items():
            target = folder / name
            if target.exists():
                with target.open("rb") as handle:
                    if hashlib.file_digest(handle, "sha256").hexdigest() == checksum:
                        continue
                raise RuntimeError(f"Unexpected contents at {target}. Move the file aside before installing.")
            print(f"Installing {name}…", flush=True)
            url = f"https://huggingface.co/Systran/{folder.name}/resolve/{revision}/{name}"
            digest = hashlib.sha256()
            with tempfile.TemporaryDirectory(dir=folder) as directory:
                part = Path(directory) / name
                with client.stream("GET", url) as response, part.open("wb") as handle:
                    response.raise_for_status()
                    for block in response.iter_bytes(262144):
                        handle.write(block)
                        digest.update(block)
                if digest.hexdigest() != checksum:
                    raise RuntimeError(f"Checksum mismatch for {name}. Run the installer again.")
                part.rename(target)
    print(f"Verified local Whisper model in {folder}.")


def model_path(language="en"):
    if language == "hi-IN":
        return Path(os.getenv("MONDAY_WHISPER_MULTILINGUAL") or MULTILINGUAL).expanduser().resolve()
    configured = os.getenv("MONDAY_WHISPER_MODEL")
    if configured:
        return Path(configured).expanduser().resolve()
    if _complete(DEFAULT):
        return DEFAULT
    if _complete(BASE):
        return BASE
    return DEFAULT


def _complete(path):
    return all((path / name).is_file() for name in CHECKSUMS)


def available(language="en"):
    if os.getenv("MONDAY_STT", "auto").lower() == "vosk":
        return False
    path = model_path(language)
    return _complete(path) and importlib.util.find_spec("faster_whisper") is not None


def load(language="en"):
    """Reuse the CPU model, leave the GPU available for Ollama and never fetch during use."""
    global _model, _loaded
    if not available(language):
        return None
    path = model_path(language)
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


def _items(text):
    return [item.strip(" .!?।") for item in text.casefold().split(",")]


def recognize(model, audio, *, hints=HINTS, language="en"):
    """Decode one complete utterance with no transcript history or filesystem audio."""
    pcm = np.frombuffer(audio, dtype="<i2").astype(np.float32) / 32768.0
    if len(pcm) < 1600 or np.max(np.abs(pcm)) < .002:
        return ""
    # Do not feed a preliminary transcript back into the prompt. It may be wrong.
    segments, _ = model.transcribe(
        pcm, language=None if language == "hi-IN" else "en", beam_size=5, temperature=0.0, without_timestamps=True,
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
    if not text or not any(c.isalnum() for c in text):
        return ""
    # A short or noisy input can cause the model to recite part of its initial
    # prompt. A list of hinted applications is never a desktop instruction.
    if hints:
        items = _items(text)
        copied = any(f"{a}, {b}" in hints.casefold() for a, b in zip(items, items[1:])
                     if a and b and a not in {"monday", "मंडे"})
        if copied or text.casefold().rstrip(". ") == hints.casefold().rstrip(". "):
            return ""
    if re.search(r"(.{2,24}?)\1{3,}", text.casefold()):
        return ""
    text = re.sub(r"(?<=[.!?])\s+//+$", "", text).replace("’", "'")
    if text.startswith(("[", "(")):
        return ""  # Avoid acting on non-speech annotations such as [Music].
    return text.rstrip(" .!?")


_PILOT = re.compile(r"^(?:(?:hey|hi|ok(?:ay)?|hello) )?(?:monday )?(?:(?:turn on|enable|enter|start|open) )?pilot\b")


def _words(text):
    return " ".join(re.findall(r"[a-z]+", text.lower()))


def candidate(model, audio, *, language="en", labels=()):
    """Local first pass. The caller must check the result against the final preview."""
    hints = HINTS
    if language == "en-IN":
        hints += " Indian English, Bengaluru, Delhi, Mumbai, rupees, UPI, Hindi."
    elif language == "hi-IN":
        hints = "हिंदी और English. मंडे, पायलट मोड, क्रोम, कैलकुलेटर, नोटपैड, सेटिंग्स।"
    if labels:
        hints += " " + ", ".join(labels) + "."
    return normalize(recognize(model, audio, hints=hints, language=language), language)


def command(model, audio, preview, *, language="en", labels=(), initial=None, restricted=""):
    """An ambiguous desktop enablement needs independent acoustic support."""
    text = candidate(model, audio, language=language, labels=labels) if initial is None else initial
    if language == "hi-IN":
        verified = hindi_pilot(preview, restricted, text)
        if verified:
            return verified
        preview = normalize(preview, language)
    if _PILOT.match(_words(text)) and not _PILOT.match(_words(preview)):
        neutral = normalize(recognize(model, audio, hints=None, language=language), language)
        if not _PILOT.match(_words(neutral)):
            # Preserve ordinary dictation if both independent readings agree.
            if _words(neutral) == _words(preview):
                return neutral
            return ""
    return text


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--install", action="store_true")
    group.add_argument("--install-multilingual", action="store_true")
    install(parser.parse_args().install_multilingual)
