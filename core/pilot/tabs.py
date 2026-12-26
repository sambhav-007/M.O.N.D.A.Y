"""Native tab commands for Windows Pilot. Keep UI Automation objects in one turn."""
from __future__ import annotations

from dataclasses import dataclass, field
import re
import time

from core.providers import cancelled


_BROWSERS = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe"}
_TAB = re.compile(
    r"(?:(?P<close>close (?:this |my |(?:the )?(?:current |active |selected )?)?)"
    r"|(?:open(?: up)?|create|add|start) (?:me )?(?:(?:a |the )?new |another |a )?"
    r"|(?:a |the )?new )"
    r"(?:browser )?tab(?: (?:in|on) (?:the )?(?:google |microsoft |mozilla )?"
    r"(?P<app>chrome|edge|firefox))?(?:,? please)?", re.I)


def parse(text):
    """Recognize whole requests, never a fragment of a page title or dictation."""
    match = _TAB.fullmatch(text.strip())
    if match:
        return ("close" if match["close"] else "open", (match["app"] or "").lower())
    return None


@dataclass(frozen=True)
class Strip:
    ids: frozenset[tuple]
    selected: tuple | None
    name: str = ""
    add_button: object = None
    close_button: object = None
    entries: dict = field(default_factory=dict, repr=False, compare=False)


class ReviewClose(ValueError):
    def __init__(self, strip):
        super().__init__("Closing the current tab needs confirmation.")
        self.strip = strip


def request_close(state, strip, command, approval):
    # Only value types survive the turn. Re-read the active tab after approval.
    last = len(strip.ids) == 1
    target = " ".join((strip.name or state.title or state.window[-1]).split())[:100]
    snapshot = dict(window=state.window, title=state.title, token=state.token, verb="close tab",
                    tab=strip.selected, tab_name=strip.name, last=last)
    question = "Do you wish to continue?"
    result = approval("Close tab", target, "pilot_click", {"snapshot": snapshot}, command,
                      question=question + " Say yes or no.")
    if result.get("awaiting_tier2_approval"):
        prompt = f'Close the tab “{target}”?'
        if last:
            prompt += " This may also close the window."
        result["message"] = f"{prompt}\n{question} Say yes or no."
        result["speech"] = f"{prompt} {question}"
        state.question = f"Close {'last ' if last else ''}tab · {target[:38]}?"
    return result


def act(desktop, state, action, approved=None):
    if state.window[-1] not in _BROWSERS:
        raise ValueError("Bring your browser to the front or name it, for example “open a new tab in Chrome”.")
    before = desktop.tab_strip()
    opening = action == "open"
    if not opening:
        if not before.selected or before.selected not in before.ids:
            raise ValueError("I couldn't identify the active browser tab. Nothing was closed.")
        if approved is None:
            raise ReviewClose(before)
        if (before.selected != approved["tab"] or before.name != approved["tab_name"]
                or (len(before.ids) == 1 and not approved["last"])):
            raise ValueError("The active tab changed. Nothing was closed. Please repeat the request.")
    if cancelled() or not state.active:
        raise ValueError("Pilot stopped before changing tabs.")

    desktop.change_tab(before.add_button if opening else before.close_button, opening=opening)
    state.controls.clear()
    # Browser UIA events arrive asynchronously. Never repeat the action on a slow response.
    deadline = time.monotonic() + 1.8
    while time.monotonic() < deadline:
        time.sleep(.065)
        if cancelled():
            raise ValueError("Pilot stopped while checking the browser.")
        if not opening and approved["last"] and desktop.window_closed():
            state.window, state.title = None, ""
            return "Closed the last tab and its window.", "browser window closed"
        after = desktop.tab_strip()
        if opening and after.selected and after.selected not in before.ids and len(after.ids) > len(before.ids):
            return "Opened a new tab.", "new browser tab verified"
        if (not opening and before.selected not in after.ids and after.selected
                and after.selected in before.ids):
            return "Closed the tab.", "browser tab closure verified"
    raise ValueError("I couldn't verify the tab change. Check the browser for a prompt before trying again.")
