"""Local capability discovery with opt-in read-only service checks."""

from __future__ import annotations

import importlib.util
import os
import shutil
import sys
from pathlib import Path
from typing import Any, Dict


def _module(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def _whatsapp_protocol():
    """A registered protocol is evidence of a handler only. Sign-in is unknown."""
    if sys.platform != "win32":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "whatsapp") as key:
            winreg.QueryValueEx(key, "URL Protocol")
        return True
    except (ImportError, OSError):
        return None


def _probe(url, key, token=None):
    import httpx

    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        with httpx.Client(trust_env=False, timeout=2, follow_redirects=False) as client:
            response = client.get(url, headers=headers)
            if response.status_code != 200:
                return False
            data = response.json()
            return isinstance(data, dict) and key in data
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        return False


def _availability(features, hub, host, probe):
    audio, vision = features["audio"], features["vision"]
    integrations = features["integrations"]
    google = integrations["google_contacts"]
    browser = features["browser"]

    def state(installed, configured=None, reachable=None):
        return dict(installed=installed, configured=configured, reachable=reachable,
                    connection_tested=reachable is not None, end_to_end_tested=False)

    local = integrations["ollama_host"]
    hub_ok = _probe(hub.base_url + "/api/", "message", hub.token) if probe and hub.configured else None
    model_ok = _probe(host.rstrip("/") + "/api/tags", "models") if probe and local else None
    integrations["home_assistant"]["live_reachability_checked"] = hub_ok is not None
    return {
        "Home Assistant client": state(True, hub.configured, hub_ok),
        "Ollama client": state(integrations["ollama_package"], bool(local), model_ok),
        "WhatsApp protocol handler": state(_whatsapp_protocol()),
        "WhatsApp UI Automation": state(integrations["whatsapp"]["uia_package_installed"]),
        "Google contacts": state(google["installed"], google["token_present"]),
        "Outlook contacts": state(integrations["outlook_contacts"]["installed"]),
        "Piper": state(audio["piper_package"], audio["piper_voice"] and audio["piper_voice_config"]),
        "Microphone capture": state(audio["microphone_capture"]),
        "Offline transcription": state(audio["offline_stt_package"], audio["offline_stt_model"]),
        "Windows OCR helper": state(vision["windows_ocr_helper"]),
        "Tesseract": state(vision["ocr_package"], vision["ocr_executable"]),
        "Local vision": state(integrations["ollama_package"], vision["local_model_configured"]),
        "Playwright": state(browser["playwright_package"], browser["playwright_browser"]),
    }


def runtime_capabilities(registry=None, *, probe=False) -> Dict[str, Any]:
    """Report configured and installed capabilities, never inferred ones."""
    root = Path(__file__).resolve().parent.parent
    vosk_model = Path(os.getenv("MONDAY_VOSK_MODEL", str(root / "models" / "vosk-model-small-en-us")))
    from voice import whisper_stt
    whisper = whisper_stt.available()
    from voice import tts
    piper_voice = tts.configured_piper_voice()
    piper_path = Path(piper_voice) if piper_voice else None
    configured_browser_path = os.getenv("PLAYWRIGHT_BROWSERS_PATH")
    browser_roots = (
        [Path(configured_browser_path)]
        if configured_browser_path
        else [Path.home() / "AppData" / "Local" / "ms-playwright" if sys.platform == "win32" else Path.home() / ".cache" / "ms-playwright"]
    )
    browser_installed = any(
        path.name in {"chrome", "chrome.exe", "chrome-headless-shell", "chrome-headless-shell.exe",
                                        "headless_shell", "headless_shell.exe", "Chromium"} and path.is_file()
        for root_path in browser_roots if root_path.is_dir() for path in root_path.glob("chromium*/**/*")
    )
    from core.smart_home import HomeAssistantClient
    from core.providers import local_host
    host = os.getenv("MONDAY_LLM_HOST", "http://127.0.0.1:11434")
    hub = HomeAssistantClient()
    features = {
        "skills": [{"name": s.name, "description": s.description, "tier": s.tier,
                    **s.permissions} for s in registry.skills] if registry is not None else None,
        "audio": {
            "selected_tts": tts.available_engine() or None,
            "voice_cloning": False,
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
            "local_model_configured": bool(os.getenv("MONDAY_VISION_MODEL") and local_host(host)),
            "screen_capture": _module("PIL"),
            "ocr_package": _module("pytesseract"),
            "ocr_executable": shutil.which("tesseract") is not None,
            "windows_ocr_helper": (
                sys.platform == "win32"
                and (root / "core" / "pilot" / "ocr.ps1").is_file()
                and (
                    Path(os.environ.get("SystemRoot", "C:\\Windows"))
                    / "System32"
                    / "WindowsPowerShell"
                    / "v1.0"
                    / "powershell.exe"
                ).is_file()
            ),
        },
        "browser": {
            "playwright_package": _module("playwright"),
            "playwright_browser": browser_installed,
        },
        "integrations": {
            "home_assistant": {
                "configured": hub.configured,
                "live_reachability_checked": False,
                "implemented_device_families": list(HomeAssistantClient._SERVICES),
            },
            "whatsapp": {
                "desktop_deep_link": sys.platform == "win32",
                "web_fallback": True,
                "desktop_send_implemented": registry is None or registry.get("send_whatsapp_message") is not None,
                "desktop_send_platform": "windows",
                "uia_package_installed": _module("uiautomation"),
                "desktop_app_session_checked": False,
                "web_send_implemented": False,
            },
            "ollama_package": _module("ollama"),
            "ollama_host": host if local_host(host) else None,
            "google_contacts": {"installed": _module("googleapiclient") and _module("google_auth_oauthlib"),
                                "token_present": (root / "data" / "google_token.json").is_file()},
            "outlook_contacts": {"installed": _module("win32com")},
        },
        "security": {
            "generated_code_sandbox": True,
            "tier2_confirmation": True,
            "audit_log": True,
        },
    }
    features["availability"] = _availability(features, hub, host, probe)
    return features
