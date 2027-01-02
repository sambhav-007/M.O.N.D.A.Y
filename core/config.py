"""
M.O.N.D.A.Y. — System Configuration & Environment Settings
===========================================================
Central configuration for directories, keys, security thresholds, and settings.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

# Shipped source, datasets, and pre-trained assets.
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=False)
# Prefer an explicitly installed virtual-environment browser over a global cache.
_local_browsers = Path(sys.prefix) / "browsers"
if _local_browsers.is_dir() and sys.prefix != sys.base_prefix:
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(_local_browsers))
DATA_DIR = BASE_DIR / "data"
MODELS_DIR = BASE_DIR / "models"
# Runtime state belongs to the current user profile, outside the checkout.
# MONDAY_USER_DATA_DIR can point tests or portable installs to another location.
if os.name == "nt":
    _user_data_root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
else:
    _user_data_root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
USER_DATA_DIR = Path(os.environ.get("MONDAY_USER_DATA_DIR", str(_user_data_root / "MONDAY"))).expanduser()
LOGS_DIR = USER_DATA_DIR / "logs"
STAGING_DIR = USER_DATA_DIR / "staging"
SCRATCH_DIR = USER_DATA_DIR / "scratch"
MEMORIES_DB_PATH = USER_DATA_DIR / "memory.db"
CALENDAR_PATH = USER_DATA_DIR / "calendar.json"
TIMERS_PATH = USER_DATA_DIR / "timers.json"
VOICE_PROFILE_PATH = USER_DATA_DIR / "models" / "monday_voice_profile.joblib"
# The audit log is append-only JSON Lines: one record per line, never rewritten.
# It was a single JSON array, which `log_action` had to read, extend and write
# back on *every* action — O(file) per call against a file that only grows. By
# 2026-08-10 it held 19,837 entries / 6.5 MB, and the cost was showing up as a
# general slowdown in everything the assistant did.
ACTION_LOG_PATH = USER_DATA_DIR / "action_history.jsonl"

# Legacy array-format logs can be migrated into this private per-user directory.
LEGACY_ACTION_LOG_PATH = USER_DATA_DIR / "action_history.json"

# Create directories if they don't exist
for d in [DATA_DIR, MODELS_DIR, USER_DATA_DIR, LOGS_DIR, STAGING_DIR, SCRATCH_DIR, VOICE_PROFILE_PATH.parent]:
    d.mkdir(parents=True, exist_ok=True)

# API Keys (optional for enhanced LLM reasoning, fallback to rule/ML engine if missing)
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

# Security Thresholds
CONFIDENCE_THRESHOLD = float(os.getenv("CONFIDENCE_THRESHOLD", "0.65"))
AUTO_EXECUTE_TIER_1 = True

# Server Settings
API_HOST = os.getenv("API_HOST", "127.0.0.1")
API_PORT = int(os.getenv("API_PORT", "8000"))

# Default country code for phone numbers typed without one. WhatsApp always
# needs a country code, and requiring the user to type +91 every time is friction
# they will not tolerate. Override with DEFAULT_COUNTRY_CODE in .env.
DEFAULT_COUNTRY_CODE = os.getenv("DEFAULT_COUNTRY_CODE", "91")
#
