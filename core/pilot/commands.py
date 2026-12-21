# Adapted from OpenUltron, Copyright 2026 Nitish. Apache-2.0. See LICENSE and NOTICE.
# M.O.N.D.A.Y. changes: isolated command parser, smaller pointer takeover threshold.
"""Pilot command grammar and emergency stop watcher."""
from __future__ import annotations
import ctypes
import re
import threading
import time
from typing import Any

MOVED_PX = 18
IDLE_S = 300

_CMD = re.compile(
    r"^(?P<cmd>open|click|point|type|press|scroll|wait|say|done)\b\s*(?P<rest>.*)$",
    re.I,
)
_QUOTED = re.compile(r'"((?:[^"\\]|\\.)*)"')
_NUM = re.compile(r"#(\d+)")


def parse(line: str) -> tuple[str, dict[str, Any]] | None:
    """One command line -> (verb, args), or None for anything else (ignored)."""
    m = _CMD.match(line.strip().strip("`").strip())
    if not m:
        return None
    cmd, rest = m["cmd"].lower(), m["rest"].strip()
    q = _QUOTED.search(rest)
    text = q[1].replace('\\"', '"') if q else ""
    num = _NUM.search(rest[: q.start()] if q else rest)
    n = int(num[1]) if num else None
    if cmd == "click":
        if n is None and not text:
            return None
        return cmd, {
            "id": n,
            "name": re.sub(r"\s*\(\w+\)$", "", text),  # "Clear (Button)" -> "Clear"
            "double": "double" in rest.lower(),
            "right": "right" in rest.lower(),
        }
    if cmd in ("open", "point", "say", "done"):
        return (cmd, {"text": text or rest}) if (text or rest) else None
    if cmd == "type":
        return (cmd, {"text": text, "id": n}) if text else None
    if cmd == "press":
        keys = rest.strip('"').strip().lower().replace(" ", "")
        return (cmd, {"keys": keys}) if keys else None
    if cmd == "scroll":
        return cmd, {"keys": "pageup" if "up" in rest.lower() else "pagedown"}
    if cmd == "wait":
        ms = re.search(r"\d+", rest)
        return cmd, {"ms": min(int(ms[0]) if ms else 500, 3000)}
    return None


# -- stop switches (Windows) ---------------------------------------------------------


class _Stop:
    """Esc twice within a second, or the user moving the mouse, stops a run."""

    def __init__(self) -> None:
        self.why = ""
        self.quiet_until = 0.0  # our own Esc presses don't count
        self.cursor: tuple[int, int] | None = None
        self._done = threading.Event()
        threading.Thread(target=self._watch, daemon=True, name="pilot-esc").start()

    def _watch(self) -> None:
        user32 = ctypes.windll.user32
        presses: list[float] = []
        was_down = False
        while not self._done.is_set():
            down = bool(user32.GetAsyncKeyState(0x1B) & 0x8000)
            if down and not was_down and time.time() > self.quiet_until:
                presses = [t for t in presses if time.time() - t < 1.0] + [time.time()]
                if len(presses) >= 2:
                    self.why = "You pressed Esc twice, so I stopped."
            was_down = down
            time.sleep(0.025)

    def mark(self) -> None:  # where our last action left the pointer
        self.cursor = _cursor_pos()

    def moved(self) -> bool:
        if self.cursor and not self.why:
            x, y = _cursor_pos()
            if abs(x - self.cursor[0]) + abs(y - self.cursor[1]) > MOVED_PX:
                self.why = "You moved the mouse, so I stopped."
        return bool(self.why)

    def close(self) -> None:
        self._done.set()


def _cursor_pos() -> tuple[int, int]:
    pt = (ctypes.c_long * 2)()
    if not ctypes.windll.user32.GetCursorPos(pt):
        raise RuntimeError("Windows could not read the pointer position.")
    return pt[0], pt[1]
