"""Local recognition hints from an authenticated Pilot console, never from dictation."""

from time import monotonic

# Only these UI words can leave the Pilot adapter. Never pass arbitrary screen
# text, page titles, typed values or executable instructions to a recognizer.
_BUTTONS = frozenset((
    "settings", "downloads", "history", "bookmarks", "extensions", "new tab",
    "refresh", "reload", "back", "forward", "home", "search", "address bar",
    "next", "previous", "details", "view", "file", "edit", "format", "help",
    "zoom in", "zoom out", "minimize", "maximize", "full screen", "favorites",
    "find", "sidebar", "filter", "sort", "more options", "play", "pause",
))
_APPS = {
    "chrome.exe": "Chrome", "msedge.exe": "Edge", "firefox.exe": "Firefox",
    "notepad.exe": "Notepad", "code.exe": "VS Code", "explorer.exe": "File Explorer",
    "calculatorapp.exe": "Calculator", "calculator.exe": "Calculator",
}


def button_words(controls):
    words = []
    for control in controls:
        if control.password or control.type not in {"Button", "MenuItem", "SplitButton"}:
            continue
        name = control.name.strip().casefold()
        if name in _BUTTONS and name not in words:
            words.append(name)
            if len(words) == 8:
                break
    return tuple(words)


class PilotContext:
    def __init__(self):
        self.binding = None

    def active(self):
        bound = self.binding
        return bool(bound and bound[0].active and bound[0].token == bound[1])

    def labels(self):
        if not self.active():
            return ()
        try:
            from core.pilot.windows import foreground_words

            process, seen, words = foreground_words()
            app = _APPS.get(process)
            if not self.active() or not app:
                return ()
            return (app, *words) if monotonic() - seen < 12 else (app,)
        except Exception:
            # Focus may change or UI Automation may be unavailable.
            return ()
