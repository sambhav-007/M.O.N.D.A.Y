# Adapted from OpenUltron server/pilot_mode.py, Copyright 2026 Nitish.
# Apache-2.0. See LICENSE and NOTICE. MONDAY re-observes after each user-approved step.
"""Goal-directed navigation through visible app controls."""
from __future__ import annotations

import re
import time

from . import pilot_mode, targets, perception

_GOAL = re.compile(
    r"(?:(?:(?:/pilot|pilot) )?(?:task|goal) |(?:/pilot|pilot) do |"
    r"(?:take me|get me|navigate|guide me|go) to |help me (?:find|reach|open|get to) |"
    r"help me (?:change|enable|disable|select|configure|adjust|update) |"
    r"show me how to (?:find|reach|open|change|enable|disable|configure|adjust|update) )"
    r"(?:the )?(.{2,})", re.I)
_ROUTES = [
    (r"\b(wallpaper|desktop background)\b", ("background", "personalization", "settings")),
    (r"\b(privacy|preferences|settings|theme|dark mode|appearance|language|permissions|notifications)\b",
     ("settings", "preferences", "options")),
    (r"\b(dark mode|theme|colou?rs?)\b", ("appearance", "personalization", "display")),
    (r"\b(profile|account|billing|subscriptions)\b", ("account", "profile", "my account")),
    (r"\b(history|downloads|bookmarks|extensions)\b", ("library", "favorites")),
]
_MENUS = ("menu", "more options", "settings and more", "customize and control google chrome")


def parse(text):
    match = _GOAL.fullmatch(text)
    if not match:
        return ""
    return match[1].removesuffix(" please")


def _signature(controls):
    # Only keep a comparison value in memory across prompts.
    return hash(tuple((e.type, e.name, e.automation_id) for e in controls if not e.password))


def _candidate(desktop, items, destination, history):
    # A hint in a page cannot request typing, keypresses, an app launch or new tools.
    labels = [(e, targets.key(targets.label(e))) for e in items]
    allowed = [e for e, name in labels if name and name not in history
               and e.type not in {"Edit", "Document", "ComboBox", "Heading"}
               and not e.password and not perception._SECRET.search(name)]
    goal = re.sub(r"^(?:change|open|show|find|configure|adjust|select) (?:the )?", "", targets.key(destination))
    for term in dict.fromkeys((goal, goal.removesuffix(" settings"))):
        match = targets.find(allowed, term)
        if match.items and not match.review:
            return match.items, True
        if len(match.items) == 1 and f" {term} " in f" {targets.key(targets.label(match.items[0]))} ":
            return match.items, True
    routes = [label for pattern, choices in _ROUTES if re.search(pattern, goal) for label in choices]
    for name in routes + list(_MENUS):
        matches = [e for e in allowed if targets.key(targets.label(e)) == name]
        if matches:
            return matches, False
    match = targets.find(allowed, destination)
    if match.items:
        return match.items, True
    visual = perception.visual(desktop, goal)
    if visual.items:
        return visual.items, True
    request = (f"Navigate to {destination}. Select one visible next step. "
               f"Already clicked {', '.join(history) or 'nothing'}. Return unknown if unsure.")
    return pilot_mode.suggest(desktop, allowed, request).items, False


def observe(desktop, destination, previous=None):
    """Return a fresh proposal or a factual status, never a model-written success."""
    history = previous["history"] if previous else ()
    if perception._SECRET.search(destination):
        raise ValueError("Please handle credential settings yourself.")
    controls = desktop.controls()
    if previous:
        for _ in range(8):
            pilot_mode._check(desktop)
            if _signature(controls) != previous["before"]:
                break
            time.sleep(.1)
            controls = desktop.controls()
        if _signature(controls) == previous["before"]:
            return None, f"Clicked {previous['label']}. The controls haven't changed, so I stopped."
        if previous["final"]:
            return None, f"Clicked {previous['label']}. The visible controls changed."
    choices, final = _candidate(desktop, controls, destination, history)
    if len(choices) > 1:
        return tuple(choices), dict(destination=destination, history=history, before=_signature(controls), final=final)
    if not choices:
        raise ValueError(f"I found no clear next step for “{destination}”. Say the next button name.")
    item = choices[0]
    label = targets.key(targets.label(item))
    current = perception.visual(desktop, item.automation_id).items if item.type == "VisualText" else desktop.controls()
    if label in history or item not in current:
        raise ValueError("The suggested step repeated or changed. Please choose the next button.")
    return item, dict(destination=destination, label=targets.label(item)[:80], history=(*history, label),
                      before=_signature(controls), final=final)
