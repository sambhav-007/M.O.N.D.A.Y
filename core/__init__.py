"""M.O.N.D.A.Y. core configuration."""
import os
from pathlib import Path


def _read_settings():
    # Limit file-based settings to documented switches. Process settings win.
    keys = {"MONDAY_" + name for name in (
        "LLM", "LLM_HOST", "LLM_MODEL", "ANSWER_MODEL", "VISION_MODEL", "EMBED_MODEL",
        "WEB", "INTELLIGENCE", "REMOTE_LLM", "REMOTE_PROVIDER", "REMOTE_MODEL",
        "SHARE_SCREEN", "PREWARM", "STT", "WHISPER_MODEL", "VOSK_MODEL", "MIC_DEVICE", "VOICE_SILENCE_MS", "PILOT", "GMAIL_DRAFTS")}
    try:
        lines = (Path(__file__).resolve().parents[1] / ".env").read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError):
        return
    for line in lines:
        key, sep, val = line.partition("=")
        if sep and key.strip() in keys and val.strip():
            os.environ.setdefault(key.strip(), val.strip().strip("\"'"))


_read_settings()
