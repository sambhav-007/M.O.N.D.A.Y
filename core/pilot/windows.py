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
                         target=None, typed="", x=self.stop.cursor[0], y=self.stop.cursor[1])
        return self

    def __exit__(self, exc, value, tb):
        self.stop.close()
        dc.CURSOR.update(state="stopped" if cancelled() or self.stop.why else "error" if exc else "done",
                         label="", verb="Stopped" if exc else "Done", target=None, typed="",
                         linger=time.time()+1.5)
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

    def attach(self, name="", previous=None, launch=False):
        self.guard()
        name = name.lower().strip()
        hwnd = previous[0] if previous else dc.app_window(name) if name else dc._front()
        if not hwnd and launch and name in {"calculator", "notepad"}:
            binary = "calc.exe" if name == "calculator" else "notepad.exe"
            subprocess.Popen([str(Path(os.environ["SystemRoot"]) / "System32" / binary)])
            for _ in range(50):
                time.sleep(.1)
                self.guard()
                hwnd = dc.app_window(name)
                if hwnd:
                    break
        if not hwnd or dc._ours(hwnd):
            raise RuntimeError("Open the target app first, then name it in Pilot.")
        actual = identity(hwnd)
        if previous and previous != actual:
            raise RuntimeError("That window changed. List its controls again.")
        if name == "calculator" and actual[-1] not in {"calculatorapp.exe", "calculator.exe", "applicationframehost.exe"}:
            raise RuntimeError("I couldn't verify the Windows Calculator window.")
        if not dc.focus(hwnd):
            raise RuntimeError("Windows did not give the target focus.")
        self.window = actual
        self.guard()
        self.win = auto.ControlFromHandle(hwnd)
        self.title = self.win.Name
        return actual

    def controls(self):
        self.guard()
        return [e for e in dc._snapshot(self.win, fresh=True, unnamed=True)
                if not e.password and e.type != "Heading" and e.w > 0 and e.h > 0]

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
        dc.aim(item)
        dc.CURSOR.update(step=step, verb="Click" if click else "Point", label=item.name[:27])
        self.move(item.x, item.y)
        if not click:
            return
        # Re-read after the flight. A page, popup or overlay may have moved.
        if item not in self.controls():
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

    def press(self, key):
        self.guard()
        dc.press(key)
