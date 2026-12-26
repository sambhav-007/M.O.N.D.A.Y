# Adapted from OpenUltron server/screen_text.py, Copyright 2026 Nitish.
# Apache-2.0. See LICENSE and NOTICE. Local in-memory image transport and bounded recognition.
"""Find words on a screenshot with Windows' own OCR (nothing leaves the PC)."""

from __future__ import annotations

import base64
import io
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

from core.providers import cancelled

_SCRIPT = Path(__file__).with_name("ocr.ps1")
_MAX_SIDE = 10000  # OcrEngine.MaxImageDimension
# Words that describe the kind of thing, not what is written on it.
_KIND = re.compile(
    r"^(the|a|an) | (button|link|tab|menu|menu item|text|label|option|word|icon)$", re.I
)
# The words for it in the languages Ultron speaks; OCR may drop the cedilla.
_SECRET = re.compile(
    r"\b(password|passcode|pass code|pin|cvv|cvc|otp|security code|verification code|api key|parola\w*|[sş]ifre\w*|senha)\b|पासवर्ड",
    re.I,
)


def ocr(img: Any, scale: int = 2) -> list[list[list]] | None:
    """Lines of [word, x, y, width, height] in *img* pixels; None if OCR can't run."""
    # small UI text reads better enlarged
    scale = max(1, min(scale, _MAX_SIDE // max(img.width, img.height)))
    if os.name != "nt" or cancelled():
        return None
    with io.BytesIO() as buf:
        img.resize((img.width * scale, img.height * scale)).save(buf, "PNG")
        data = base64.b64encode(buf.getvalue()).decode("ascii")
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    try:
        r = subprocess.run(
            [str(shell), "-NoProfile", "-NonInteractive", "-File", str(_SCRIPT)],
            input=data, capture_output=True, text=True, encoding="utf-8",
            timeout=6, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode or cancelled():
        return None
    lines = []
    for raw in (r.stdout or "").splitlines():
        if not raw.startswith("["):
            continue
        try:
            words = json.loads(raw)
        except ValueError:
            continue
        if words and isinstance(words[0], str):  # a one-word line isn't nested
            words = [words]
        lines.append(
            [
                [t, x / scale, y / scale, bw / scale, bh / scale]
                for t, x, y, bw, bh in words
            ]
        )
    return lines


def _plain(text: str) -> str:
    return re.sub(r"[^\w]+", " ", text).strip().casefold()


def find(lines: list[list[list]], target: str) -> list[tuple[int, int, str]]:
    """Every place the target's words are written: (x, y of the middle, whole line)."""
    want = target.strip().strip("\"'“”")
    while want:
        hits = _matches(lines, _plain(want))
        if hits:
            return hits
        cut = _KIND.sub("", want)
        if cut == want:
            break
        want = cut
    return []


def _matches(lines, want):
    hits = []
    for words in lines if want else []:
        for i in range(len(words)):
            for j in range(i + 1, min(len(words), i + 24) + 1):
                if _plain(" ".join(w[0] for w in words[i:j])) != want:
                    continue
                left, right = words[i][1], words[j - 1][1] + words[j - 1][3]
                top = min(w[2] for w in words[i:j])
                bottom = max(w[2] + w[4] for w in words[i:j])
                line = " ".join(w[0] for w in words)
                hits.append(
                    (round((left + right) / 2), round((top + bottom) / 2), line)
                )
    return hits


def asks_for_secret(lines: list[list[list]]) -> bool:
    """A password, PIN or card-code label is written there."""
    return any(_SECRET.search(" ".join(w[0] for w in words)) for words in lines)
