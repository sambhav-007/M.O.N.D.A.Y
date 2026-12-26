# Adapted from OpenUltron Android Lessons.kt (Act, Spot and count-tolerant matching).
# Copyright 2026 Nitish. Apache-2.0. See LICENSE and NOTICE.
"""Teach by giving Pilot commands. Store only supported symbolic steps in this session."""
from __future__ import annotations

from dataclasses import dataclass, field
import re
import time

from . import perception, pilot_mode, targets

_COUNT = re.compile(r"(?<![\w:.])\d[\d,.]*\+?(?=\s+(?:unread|new|missed|notifications?)\b)", re.I)
_MANAGE = re.compile(r"(?:(teach|learn|start|run|play|forget|delete|show) (?:a |the )?(?:routine|shortcut) "
                     r"(?:called |named )?(.+)|(finish teaching|stop teaching|save routine|cancel teaching|"
                     r"list routines|my routines))", re.I)
_LIMIT = 8


@dataclass(frozen=True)
class Step:
    action: str
    app: str
    label: str = ""
    role: str = ""
    code: str = ""


@dataclass
class Book:
    saved: dict = field(default_factory=dict)
    teaching: str = ""
    steps: list = field(default_factory=list)
    playing: bool = False

    def record(self, step):
        if self.teaching and not self.playing and len(self.steps) < _LIMIT:
            self.steps.append(step)

    def click(self, app, item, verb):
        if (verb == "click" and item.type in {"Button", "MenuItem", "SplitButton", "CheckBox", "RadioButton"}
                and 1 <= len(item.name) <= 75 and not item.password and not perception._SECRET.search(item.name)
                and not re.search(r"\d{5,}|@", item.name)):
            self.record(Step("click", app, item.name, item.type, item.automation_id))

    def manage(self, match):
        verb = (match[1] or match[3]).lower()
        name = " ".join((match[2] or "").lower().split())
        if name and (len(name) > 42 or not re.fullmatch(r"[\w -]+", name) or perception._SECRET.search(name)):
            raise ValueError("Choose a short routine name without sensitive information.")
        if verb in {"my routines", "list routines"}:
            return "Saved routines include " + ", ".join(self.saved) + "." if self.saved else "No routines saved yet."
        if verb in {"teach", "learn", "start"}:
            if self.teaching:
                raise ValueError("Say “finish teaching” or “cancel teaching” first.")
            if name in self.saved:
                raise ValueError("That name is in use. Forget the old routine first.")
            if len(self.saved) >= 12:
                raise ValueError("Forget a routine before teaching another.")
            self.teaching, self.steps = name, []
            return f"Teaching {name}. Give me one command at a time, then say “finish teaching”."
        if verb in {"finish teaching", "stop teaching", "save routine", "cancel teaching"}:
            if not self.teaching:
                raise ValueError("Start with “teach routine” followed by a name.")
            if verb != "cancel teaching" and not self.steps:
                raise ValueError("No supported steps yet. Open an app or click a named button.")
            name, self.teaching = self.teaching, ""
            if verb == "cancel teaching":
                self.steps.clear()
                return "Teaching cancelled."
            self.saved[name] = tuple(self.steps)
            self.steps.clear()
            return f"Saved {name} for this Pilot session. Say “run routine {name}”."
        if name not in self.saved:
            raise ValueError("Unknown routine. Say “list routines”.")
        if verb in {"forget", "delete"}:
            del self.saved[name]
            return f"Forgot {name}."
        if verb == "show":
            return " → ".join(step.action + (" " + step.label if step.label else "") for step in self.saved[name])
        if self.teaching:
            raise ValueError("Finish teaching before running a routine.")
        return self.saved[name]


def _name(text):
    return targets.key(_COUNT.sub("0", text))


def play(steps, state, desktop, emit, attach, execute, act):
    state.book.playing = True
    try:
        for i, step in enumerate(steps):
            pilot_mode._check(desktop)
            if not state.active:
                raise ValueError("Pilot expired. Routine stopped.")
            emit("progress", {"step": f"Routine · {step.action} {step.label}", "number": i + 1})
            if step.action == "open":
                execute(desktop, state, "open " + step.label, emit)
                continue
            attach(desktop, state)
            if state.window[-1] != step.app:
                raise ValueError(f"Routine stopped. Bring {step.app} to the front.")
            if step.action != "click":
                execute(desktop, state, step.action, emit)
                continue
            for _ in range(6):
                hits = [e for e in desktop.controls() if e.type == step.role and not e.password
                        and _name(e.name) == _name(step.label)
                        and (not step.code or step.code == e.automation_id)]
                if hits:
                    break
                time.sleep(.10)
            if len(hits) != 1:
                raise ValueError(f"Routine stopped. I need a unique “{step.label}” in this app.")
            act(desktop, state, hits[0], "click")
        return "Finished the saved steps.", "session routine"
    finally:
        state.book.playing = False


def parse(command):
    return _MANAGE.fullmatch(command)
