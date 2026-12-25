# Adapted from OpenUltron's server/desktop_control.py (_find) and server/pilot_mode.py.
# Copyright 2026 Nitish, Apache-2.0. See LICENSE and NOTICE. MONDAY resolves spoken
# labels locally, asks about duplicate controls and never picks a substring blindly.
"""Match spoken names to a single fresh Windows accessibility snapshot."""
from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
import html
import re
import time
import unicodedata


_POLITE = re.compile(r"^(?:(?:can|could|would|will) you|please|now|just|kindly|quickly|do you mind)[, ]+", re.I)
_CLICK = re.compile(r"^(?:(double|right|left)[ -])?(?:click|tap|hit|select|choose|activate|push)"
                    r"\s+(?:on\s+)?(.+)$", re.I)
_LOCATION = re.compile(r"^(?:the )?(?:(?:one |button )?(?:on |at |to )?(?:the )?)?"
                       r"(top left|top right|bottom left|bottom right|leftmost|rightmost|"
                       r"first|second|third|last|left|right|top|bottom|upper|lower)(?: one| button)?$")
_ROLES = {
    "icon": {"Button", "SplitButton", "MenuItem", "ListItem", "Hyperlink"},
    "button": {"Button", "SplitButton"}, "tab": {"TabItem"}, "link": {"Hyperlink"},
    "menu": {"MenuItem", "Button", "SplitButton"}, "menu item": {"MenuItem"}, "checkbox": {"CheckBox"}, "check box": {"CheckBox"},
    "text field": {"Edit", "ComboBox", "Document"}, "field": {"Edit", "ComboBox", "Document"},
    "box": {"Edit", "ComboBox"}, "toggle": {"CheckBox", "Button"},
    "radio button": {"RadioButton"}, "item": {"ListItem", "MenuItem", "TreeItem"},
}
_ROLE = "|".join(sorted(_ROLES, key=len, reverse=True))
_ROLES_END = re.compile(rf"(.+?) ({_ROLE})$")
_ROLES_START = re.compile(rf"({_ROLE}) (?:called |named |labeled |labelled )?(.+)$")
_CONTROL_TYPES = set().union(*_ROLES.values())
_ALIASES = {
    "preferences": {"settings"}, "settings": {"preferences"},
    "reload": {"refresh", "reload this page"}, "refresh": {"reload", "reload this page"},
    "back": {"go back"}, "forward": {"go forward"}, "more options": {"more", "settings and more"},
    "search bar": {"search", "address and search bar", "search or enter web address"},
    "address bar": {"address and search bar", "search or enter web address"},
    "log in": {"sign in", "login"}, "sign in": {"log in", "login"},
    "new window": {"open new window"}, "gear": {"settings", "preferences"},
    "three dots": {"settings and more", "customize and control google chrome", "more options"},
    "okay": {"ok"}, "go back": {"back"},
    "plus": {"+"}, "minus": {"−", "-"}, "equals": {"="},
}


def normalize(text):
    """Remove order prefixes only. Preserve text inside a dictation or a label."""
    text = text.strip().rstrip(".!?").strip()
    while match := _POLITE.match(text):
        text = text[match.end():]
    text = re.sub(r"^switch to (?:the )?(.+ tab)$", r"click \1", text, flags=re.I)
    text = re.sub(r"^show (?:the )?controlls\b", "show controls", text, flags=re.I)
    text = re.sub(r"^(?:press|open) (?:on )?(.+ (?:button|link|checkbox|menu item))$", r"click \1", text, flags=re.I)
    if match := _CLICK.fullmatch(text):
        verb = (match[1] or "").lower()
        target = re.sub(r",? please$", "", match[2], flags=re.I)
        return (verb + " " if verb in {"double", "right"} else "") + "click " + target
    return text


def key(text):
    text = unicodedata.normalize("NFKC", html.unescape(text)).casefold().strip()
    # Access keys, keyboard accelerators and trailing UI ellipses are not spoken.
    text = re.sub(r"\s*(?:\(|\t|\s+)(?:ctrl|alt|shift|win|cmd)\s*\+.*$", "", text)
    text = re.sub(r"\s*\(&\w\)$", "", text)
    text = re.sub(r"(?<!\w)&(?=\w)", "", text).replace("&", " and ")
    text = re.sub(r"(?<=\w)[-_/](?=\w)", " ", text)
    return " ".join(re.sub(r"[.…,!?;:\"“”()\[\]]+", " ", text).split())


def label(item):
    if item.name.strip():
        return " ".join(html.unescape(item.name).split())
    # Expose meaningful stable automation IDs for unlabeled icon buttons only.
    aid = re.sub(r"(?<=[a-z])(?=[A-Z])|[_-]+", " ", item.automation_id).strip()
    aid = re.sub(r"\s+(?:button|btn|control)$", "", aid, flags=re.I)
    return aid if re.fullmatch(r"[A-Za-z][A-Za-z ]{1,44}", aid) else ""


def bare(text):
    """A short label may be a command. Questions and ordinary chat keep their routing."""
    if text.lower() == "open":
        return True
    return (bool(text) and len(text.split()) <= 7 and len(text) <= 72 and not text.endswith("?")
            and not re.match(
                r"^(?:/|(?:what|who|where|when|why|how|which|is|are|do|does|did|will|can|could|would|"
                r"write|explain|tell|give|summarize|draft|remind|search for|send a|remember|open|"
                r"launch|stop|help|ok|okay|yes|no|thanks|thank you|hello|hey|hi|"
                r"approve|confirm|pilot|continue with|go ahead|exit pilot)\b)", text, re.I))


@dataclass(frozen=True)
class Match:
    items: tuple
    review: bool = False


def _direction(items, direction):
    if direction in ("first", "second", "third", "last"):
        index = {"first": 0, "second": 1, "third": 2, "last": -1}[direction]
        ordered = sorted(items, key=lambda e: (getattr(e, "y", 0), e.x))
        return (ordered[index],) if index < len(items) else ()
    def position(e):
        x, y = e.x, getattr(e, "y", 0)
        return ((-x if "right" in direction else x if "left" in direction else 0)
                + (-y if direction.startswith(("bottom", "lower")) else
                   y if direction.startswith(("top", "upper")) else 0))
    best = min(map(position, items))
    return tuple(e for e in items if position(e) == best)


def opposite(want, name):
    # "Mute" is never a match for "Unmute", even after fuzzy matching.
    return (name == "un" + want or want == "un" + name or
            {want, name} in ({"enable", "disable"}, {"sign in", "sign out"}, {"log in", "log out"}))


def find(items, target, *, implicit=False):
    """Prefer literal matches, then role, word boundaries and finally suggestions."""
    want = key(target.strip('"'))
    entries = [(e, key(name)) for e in items if e.type in _CONTROL_TYPES and not e.password
               and (name := label(e)) and not (implicit and e.type == "Document")]
    if not want:
        return Match(())
    if not implicit and any(e.password and key(e.name) == want for e in items):
        raise ValueError("Enter sensitive credentials yourself. I did not click.")
    literal = tuple(e for e, name in entries if name == want)
    if literal:
        return Match(literal)
    want = re.sub(r"^the ", "", want)
    literal = tuple(e for e, name in entries if name == want)
    if literal:
        return Match(literal)
    position = ""
    if m := re.match(r"^(top left|top right|bottom left|bottom right|leftmost|rightmost|"
                     r"left|right|first|second|third|last|top|bottom) (.+)$", want):
        position, want = m.groups()
    if m := re.fullmatch(r"(.+) (?:on|at) (?:the )?(left|right|top|bottom|top right|top left)", want):
        want, position = m.groups()
    # A tab's close button often has exactly the same accessible name as every sibling.
    if m := re.fullmatch(r"close (?:button )?(?:for |on |in )?(?:the )?(.+?)(?: tab)?", want):
        tabs = tuple(e for e, name in entries if name in {"close", "close tab"}
                     and f" {m[1]} " in f" {key(getattr(e, 'parent_tab', ''))} ")
        if tabs:
            return Match(tabs)
    if m := _ROLES_END.fullmatch(want):
        want, role = m.groups()
        entries = [(e, name) for e, name in entries if e.type in _ROLES[role]]
    elif m := _ROLES_START.fullmatch(want):
        role, want = m.groups()
        entries = [(e, name) for e, name in entries if e.type in _ROLES[role]]
    exact = tuple(e for e, name in entries if name == want)
    if exact:
        return Match(_direction(exact, position) if position else exact)
    aliases = _ALIASES.get(want, set())
    hits = tuple(e for e, name in entries if name in aliases)
    if implicit and hits:
        return Match(_direction(hits, position) if position else hits, review=True)
    if not hits and not implicit and len(want) >= 3:
        hits = tuple(e for e, name in entries if f" {want} " in f" {name} ")
    if hits:
        # A longer label can change the meaning ("Save" vs "Save as").
        return Match(_direction(hits, position) if position else hits,
                     review=not all(key(label(e)) in aliases for e in hits))
    # A close transcription of a short name can also be offered for approval.
    # Keep unsolicited suggestions narrow to avoid stealing unrelated chat.
    if len(want) >= (6 if implicit else 4) and (not implicit or len(want.split()) <= 2):
        ranked = sorted(((SequenceMatcher(None, want, name[:90]).ratio(), e) for e, name in entries
                         if len(name) >= 4 and not opposite(want, name)), key=lambda pair: -pair[0])
        if ranked and ranked[0][0] >= (.89 if implicit else .78):
            return Match(tuple(e for score, e in ranked if score >= ranked[0][0] - .04), review=True)
    return Match(())


@dataclass
class Choice:
    window: tuple
    title: str
    candidates: tuple
    verb: str
    deadline: float
    review: bool = False

    def question(self):
        items = self.candidates
        names = [getattr(e, "parent_tab", "") or label(e) for e in items]
        if len(set(names)) == len(items) and len(names) <= 4:
            options = " or ".join(f"“{name[:48]}”" for name in names)
        else:
            x = [e.x for e in items]
            y = [getattr(e, "y", 0) for e in items]
            if len(items) == 2 and (max(x) > min(x) or max(y) > min(y)):
                options = "Left or right" if max(x) - min(x) >= max(y) - min(y) else "Top or bottom"
            else:
                options = "Say its name, tab, or position"
        if len(set(names)) == 1:
            return f"Which {names[0][:34]} do you mean? {options}."
        return f"Which one do you mean? {options}."

    def is_direction(self, reply):
        return time.monotonic() < self.deadline and bool(_LOCATION.fullmatch(key(reply)))

    def choose(self, reply):
        if time.monotonic() >= self.deadline:
            return None
        want = key(reply)
        if m := _LOCATION.fullmatch(want):
            selected = _direction(self.candidates, m[1])
        else:
            if not want:
                return None
            selected = [e for e in self.candidates if want == key(label(e))]
            if not selected:
                tab = want.removeprefix("the ").removesuffix(" tab")
                selected = [e for e in self.candidates
                            if tab and f" {tab} " in f" {key(getattr(e, 'parent_tab', ''))} "]
        return selected[0] if len(selected) == 1 else None
