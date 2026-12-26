"""Windows Pilot backend. Imported only during an explicit interactive Pilot request."""
from __future__ import annotations

import ctypes
from ctypes import wintypes as w
import os
from pathlib import Path
import subprocess
import time

import psutil
import uiautomation as auto

from core.providers import cancelled
from . import commands, desktop_control as dc, pilot_cursor as overlay

u32 = ctypes.windll.user32
u32.WindowFromPoint.argtypes = [w.POINT]
u32.WindowFromPoint.restype = w.HWND
u32.GetAncestor.argtypes = [w.HWND, w.UINT]
u32.GetAncestor.restype = w.HWND
u32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p


def identity(hwnd):
    pid = w.DWORD()
    u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        raise RuntimeError("That window closed.")
    process = psutil.Process(pid.value)
    return (hwnd, pid.value, process.create_time(), process.name().lower())


def _launch(name):
    """Open only known Windows apps. Spoken text never becomes a shell command."""
    root = Path(os.environ["SystemRoot"])
    system = {"calculator": root / "System32" / "calc.exe",
              "notepad": root / "System32" / "notepad.exe", "file explorer": root / "explorer.exe"}
    if name == "settings":
        os.startfile("ms-settings:")
        return
    if name in system:
        subprocess.Popen([str(system[name])])
        return
    import winreg
    binary = {"chrome": "chrome.exe", "edge": "msedge.exe",
              "firefox": "firefox.exe", "vs code": "Code.exe"}.get(name)
    if binary:
        key = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{binary}"
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive, key) as app:
                    value, _ = winreg.QueryValueEx(app, None)
                path = Path(os.path.expandvars(value.strip('"')))
                if path.is_absolute() and path.name.lower() == binary.lower() and path.is_file():
                    subprocess.Popen([str(path)])
                    return
            except OSError:
                continue
    raise ValueError(f"Please open {name} and repeat the action.")


_voice_words = None


def foreground_words():
    """Reuse Pilot's latest control read. Never focus a window or start a new UIA scan."""
    front = identity(dc._front())
    cached = _voice_words
    if cached and cached[0] == front:
        return front[-1], cached[1], cached[2]
    return front[-1], 0, ()


def _visible_controls(target, win):
    global _voice_words
    from voice.context import button_words

    items = [e for e in dc._snapshot(win, fresh=True, unnamed=True)
             if not e.password and e.type != "Heading" and e.w > 0 and e.h > 0]
    _voice_words = (target, time.monotonic(), button_words(items))
    return items


class Desktop:
    def __enter__(self):
        self.dpi = u32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
        try:
            initial = commands._cursor_pos()
            self.com = auto.UIAutomationInitializerInThread()
            self.com.__enter__()
        except Exception:
            if self.dpi:
                u32.SetThreadDpiAwarenessContext(ctypes.c_void_p(self.dpi))
            raise
        self.window = None
        self.stop = commands._Stop()
        self.stop.cursor = initial
        overlay.running = True
        dc.CURSOR.update(state="thinking", verb="PILOT", label="Reading controls", step=0,
                         target=None, typed="", click_t=0.0, x=self.stop.cursor[0], y=self.stop.cursor[1])
        return self

    def __exit__(self, exc, value, tb):
        self.stop.close()
        state = "stopped" if cancelled() or self.stop.why else "error" if exc else "done"
        pointed = state == "done" and dc.CURSOR["verb"] == "Point"
        dc.CURSOR.update(state=state, label="", verb=state.title(), typed="",
                         target=dc.CURSOR["target"] if pointed else None, linger=time.time() + 1.2)
        overlay.running = False
        self.com.__exit__(exc, value, tb)
        if self.dpi:
            u32.SetThreadDpiAwarenessContext(ctypes.c_void_p(self.dpi))

    def guard(self, *, moving=False, mark=False, hit=None):
        if mark:
            self.stop.mark()
            return
        if self.stop.moved() or cancelled():
            raise RuntimeError(self.stop.why or "Pilot stopped.")
        if self.window and (u32.GetForegroundWindow() != self.window[0]
                            or identity(self.window[0]) != self.window):
            raise RuntimeError("Focus changed. Pilot stopped.")
        if any(u32.GetAsyncKeyState(v) & 0x8000 for v in (1, 2, 16, 17, 18, 91, 92)):
            raise RuntimeError("Mouse button or modifier held. Pilot stopped.")
        if hit:
            point = commands._cursor_pos()
            if point != hit:
                raise RuntimeError("The pointer moved before the click.")
            hwnd = u32.WindowFromPoint(w.POINT(*hit))
            if not hwnd or u32.GetAncestor(hwnd, 2) != self.window[0]:
                raise RuntimeError("Another window is covering the target.")

    def peek(self, blocked):
        """Inspect a possible short label without focusing another app during chat."""
        hwnd = dc._front()
        if not hwnd or dc._ours(hwnd):
            return None, []
        target = identity(hwnd)
        if target[-1] in blocked:
            return None, []
        win = auto.ControlFromHandle(hwnd)
        return target, _visible_controls(target, win)

    def check_target(self, previous):
        self.guard()
        front = u32.GetForegroundWindow()
        if front and front != previous[0] and not dc._ours(front):
            raise ValueError("The active window changed. Please repeat the button name.")

    def attach(self, name="", previous=None, launch=False):
        self.guard()
        name = name.lower().strip()
        hwnd = previous[0] if previous else dc.app_window(name) if name else dc._front()
        if not hwnd and launch:
            _launch(name)
            for _ in range(50):
                time.sleep(.1)
                self.guard()
                hwnd = dc.app_window(name)
                if hwnd:
                    break
        if not hwnd or dc._ours(hwnd):
            raise RuntimeError("I couldn’t find the target window. Bring the app to the front and repeat the action.")
        actual = identity(hwnd)
        if previous and previous != actual:
            raise RuntimeError("That window changed. Please repeat the button name.")
        if name == "calculator" and actual[-1] not in {"calculatorapp.exe", "calculator.exe", "applicationframehost.exe"}:
            raise RuntimeError("I couldn't verify the Windows Calculator window.")
        if not dc.focus(hwnd):
            raise RuntimeError("Windows did not give the target focus.")
        self.window = actual
        self.guard()
        self.win = auto.ControlFromHandle(hwnd)
        self.title = self.win.Name
        return actual

    def current_title(self):
        self.guard()
        self.title = self.win.Name
        return self.title

    def controls(self):
        self.guard()
        return _visible_controls(self.window, self.win)

    def list_items(self):
        self.guard()
        return [e for e in dc._snapshot(self.win, fresh=True) if not e.password]

    def visible_text(self):
        self.guard()
        reading = []
        controls = dc._snapshot(self.win, fresh=True, unnamed=True, reading=reading)
        self.guard()
        if any(e.password for e in controls):
            raise ValueError("A password field is visible. I won't read this window aloud.")
        page = [line for in_page, line in reading if in_page]
        return list(dict.fromkeys(page or [line for _, line in reading]))

    def _words(self):
        from PIL import ImageGrab
        from . import screen_text

        self.guard()
        if any(e.password for e in dc._snapshot(self.win, fresh=True, unnamed=True)):
            raise ValueError("A password field is visible. I won't scan this window.")
        box = self.win.BoundingRectangle
        bounds = box.left, box.top, box.right, box.bottom
        if not 0 < (box.right - box.left) * (box.bottom - box.top) <= 16000000:
            return [], 0, 0
        self.guard()
        with ImageGrab.grab(bbox=bounds, all_screens=True) as image:
            lines = screen_text.ocr(image) or []
        self.guard()
        box = self.win.BoundingRectangle
        if bounds != (box.left, box.top, box.right, box.bottom):
            raise ValueError("The window moved. Please try again.")
        if screen_text.asks_for_secret(lines):
            raise ValueError("I found a credential prompt. Please handle it yourself.")
        return lines, box.left, box.top

    def read_image_text(self):
        lines, _, _ = self._words()
        return [" ".join(word[0] for word in line) for line in lines]

    def visual_matches(self, target):
        from . import screen_text
        lines, left, top = self._words()
        matches = []
        for x, y, line in screen_text.find(lines, target):
            point = w.POINT(x + left, y + top)
            hwnd = u32.WindowFromPoint(point)
            if hwnd and u32.GetAncestor(hwnd, 2) == self.window[0]:
                matches.append(dc._El(line, "VisualText", point.x, point.y, False,
                                      automation_id=target))
        return matches

    def tab_strip(self):
        self.guard()
        return dc._tab_strip(self.win)

    def select_tab(self, element):
        pattern = auto.TabItemControl(element=element).GetSelectionItemPattern()
        self.guard()
        if not pattern:
            raise ValueError("This browser doesn't expose tab selection.")
        pattern.Select()

    def use_default_browser(self, url):
        """A site request made outside a browser can use Windows' registered web handler."""
        from .tabs import _BROWSERS
        self.guard()
        front = dc._front()
        if front and identity(front)[-1] in _BROWSERS:
            return False
        if not url.startswith(("https://", "http://")):
            raise ValueError("Expected a web address.")
        os.startfile(url)
        return True

    def visit(self, url):
        """Submit only a verified browser address, without using the clipboard."""
        self.press("ctrl+l")
        for _ in range(12):
            time.sleep(.045)
            self.guard()
            field = auto.GetFocusedControl()
            if (field and field.ProcessId == self.window[1] and not field.IsPassword
                    and field.ControlTypeName == "EditControl"
                    and (field.ClassName in {"OmniboxViewViews", "Chrome_OmniboxView"}
                         or field.AutomationId in {"addressEditBox", "urlbar-input"})):
                break
        else:
            raise ValueError("I couldn't verify the address bar. Nothing was typed.")
        pattern = field.GetValuePattern()
        if not pattern or pattern.IsReadOnly:
            raise ValueError("I couldn't verify the browser address field.")

        def check():
            self.guard()
            if not field.HasKeyboardFocus or field.IsPassword:
                raise ValueError("The address bar lost focus. Navigation stopped.")

        dc.CURSOR.update(verb="Open", label="website")
        check()
        pattern.SetValue(url)
        check()
        if pattern.Value != url:
            raise ValueError("The browser address changed. I didn't submit it.")
        check()
        self.press("enter")

    def window_closed(self):
        return not u32.IsWindow(self.window[0])

    def change_tab(self, button, *, opening):
        """Prefer the exact native control. Use a browser shortcut only before any invocation."""
        self.guard()
        dc.CURSOR.update(verb="Open" if opening else "Close", label="tab")
        pattern = auto.ButtonControl(element=button).GetInvokePattern() if button is not None else None
        if pattern:
            self.guard()
            pattern.Invoke(waitTime=0)
        else:
            self.press("ctrl+t" if opening else "ctrl+w")

    def text(self):
        self.guard()
        return dc._texts(self.win, limit=30)

    def move(self, x, y):
        point = w.POINT(x, y)
        if not u32.MonitorFromPoint(point, 0):
            raise ValueError("That point is outside the visible monitors.")
        dc._glide(x, y, self.guard)

    def point(self, item, *, click=False, double=False, right=False, step=1):
        self.guard()
        dc.CURSOR.update(step=step, verb="Click" if click else "Point", label=item.name[:27])
        self.move(item.x, item.y)
        if not click:
            dc.aim(item)  # Start the fade when the pointer reaches the control.
            return
        # Re-read after the flight. A page, popup or overlay may have moved.
        fresh = self.visual_matches(item.automation_id) if item.type == "VisualText" else self.controls()
        if item not in fresh:
            raise RuntimeError("The target changed while I was moving. Please try again.")
        dc.CURSOR.update(state="click", click_t=time.time())
        for _ in range(2 if double else 1):
            self.guard(hit=(item.x, item.y))
            down, up = (8, 16) if right else (2, 4)
            u32.mouse_event(down, 0, 0, 0, 0)
            u32.mouse_event(up, 0, 0, 0, 0)
            time.sleep(.08)

    def write_blank(self, item, value):
        self.type_into(item, value, require_blank=True)

    def type_into(self, item, value, require_blank=False):
        self.point(item, click=True)
        focus = auto.GetFocusedControl()
        if not focus or focus.IsPassword or focus.ControlTypeName not in {"EditControl", "DocumentControl", "ComboBoxControl"}:
            raise RuntimeError("The target is not a regular text field.")
        rect = focus.BoundingRectangle
        if not (rect.left <= item.x < rect.right and rect.top <= item.y < rect.bottom):
            raise RuntimeError("The expected field did not get focus.")

        def check():
            self.guard()
            if not focus.HasKeyboardFocus or focus.IsPassword:
                raise RuntimeError("The text field changed. Typing stopped.")

        def contents():
            check()
            try:
                pattern = getattr(focus, "GetTextPattern", lambda: None)()
                if pattern:
                    text = pattern.DocumentRange.GetText(4100)
                else:
                    text = focus.GetValuePattern().Value
                return text.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")
            except Exception as exc:
                raise RuntimeError("I couldn't verify the Notepad text. Check the tab.") from exc

        if require_blank and contents() != "":
            raise RuntimeError("This tab already has text. Open a blank Notepad tab first.")
        # The dedicated Notepad path has a verified empty editor. Insert plain text
        # via the accessibility value pattern when available, without a clipboard.
        setter = getattr(focus, "GetValuePattern", lambda: None)() if require_blank else None
        if setter and not setter.IsReadOnly:
            check()
            try:
                setter.SetValue(value.replace("\n", "\r\n"))
            except Exception as exc:
                raise RuntimeError("Notepad could not confirm text entry. Check the tab before retrying.") from exc
        else:
            dc.type_text(value, check, multiline=require_blank)
        if require_blank:
            for _ in range(5):
                if contents() == value:
                    return
                time.sleep(.08)
            raise RuntimeError("I sent the text but couldn't verify it. Check the tab before retrying.")

    def type_focused(self, value):
        """Type only while the same editable control in the target window owns focus."""
        focus = auto.GetFocusedControl()
        if (not focus or focus.IsPassword or focus.ControlTypeName not in
                {"EditControl", "DocumentControl", "ComboBoxControl"}):
            raise RuntimeError("Click the text field first or tell me its name.")
        # Web content can be hosted by a renderer in another process.
        if focus.ProcessId != self.window[1]:
            top = focus.GetTopLevelControl()
            if not top or top.NativeWindowHandle != self.window[0]:
                raise RuntimeError("The focused field belongs to another application.")
        from . import _safe
        _safe(dc._El(focus.Name or "", focus.ControlTypeName.removesuffix("Control"),
                     0, 0, focus.IsPassword, automation_id=focus.AutomationId or ""))

        def check():
            self.guard()
            if not focus.HasKeyboardFocus or focus.IsPassword:
                raise RuntimeError("The text field changed. Typing stopped.")

        dc.type_text(value, check)

    def press(self, key):
        self.guard()
        if key == "escape":
            self.stop.quiet_until = time.time() + .5
        dc.press(key)
