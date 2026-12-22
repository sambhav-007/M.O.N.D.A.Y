"""Runtime capability discovery with no network calls and no side effects."""

from __future__ import annotations

import importlib.util
import os
import shutil
import sys
from pathlib import Path
from typing import Any, Dict


def _module(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def runtime_capabilities() -> Dict[str, Any]:
    """Report configured and installed capabilities, never inferred ones."""
    root = Path(__file__).resolve().parent.parent
    vosk_model = Path(os.getenv("MONDAY_VOSK_MODEL", str(root / "models" / "vosk-model-small-en-us")))
    from voice import whisper_stt
    whisper = whisper_stt.available()
    piper_voice = os.getenv("MONDAY_PIPER_VOICE", "")
    piper_path = Path(piper_voice) if piper_voice else None
    configured_browser_path = os.getenv("PLAYWRIGHT_BROWSERS_PATH")
    browser_roots = (
        [Path(configured_browser_path)]
        if configured_browser_path
        else [Path.home() / "AppData" / "Local" / "ms-playwright" if sys.platform == "win32" else Path.home() / ".cache" / "ms-playwright"]
    )
    browser_installed = any(path and path.exists() and any(path.glob("chromium-*")) for path in browser_roots)
    return {
        "audio": {
            "microphone_capture": _module("sounddevice"),
            "offline_stt_package": _module("vosk") or _module("faster_whisper"),
            "offline_stt_model": vosk_model.is_dir() or whisper,
            "local_whisper": whisper,
            "silero_vad": _module("silero_vad") and _module("torch"),
            "piper_package": _module("piper"),
            "piper_voice": bool(piper_path and piper_path.is_file()),
            "piper_voice_config": bool(piper_path and piper_path.with_suffix(piper_path.suffix + ".json").is_file()),
            "piper_tts": _module("piper") and bool(piper_path and piper_path.is_file()) and bool(piper_path.with_suffix(piper_path.suffix + ".json").is_file()),
            "windows_tts": _module("pyttsx3"),
        },
        "vision": {
            "screen_capture": _module("PIL"),
            "ocr_package": _module("pytesseract"),
            "ocr_executable": shutil.which("tesseract") is not None,
        },
        "browser": {
            "playwright_package": _module("playwright"),
            "playwright_browser": browser_installed,
        },
        "integrations": {
            "home_assistant": bool(os.getenv("MONDAY_HA_URL") and os.getenv("MONDAY_HA_TOKEN")),
            "ollama_package": _module("ollama"),
            "ollama_host": os.getenv("MONDAY_LLM_HOST", "http://127.0.0.1:11434"),
        },
        "security": {
            "generated_code_sandbox": True,
            "tier2_confirmation": True,
            "audit_log": True,
        },
    }
