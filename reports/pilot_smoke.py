"""Windows-only native Pilot smoke test. Requires pywin32.

Run with py -3.12 -m reports.pilot_smoke. A separate, never-activated Windows
desktop hosts a test button, a multiline editor and both real overlays. No input is synthesized.
"""
from pathlib import Path
import os
import sys
import time


def verify(name):
    import win32api
    import win32con
    import win32gui
    import win32process
    import win32service

    desktop = win32service.GetThreadDesktop(win32api.GetCurrentThreadId())
    import ctypes
    buf = ctypes.create_unicode_buffer(256)
    size = ctypes.c_ulong()
    ok = ctypes.windll.user32.GetUserObjectInformationW(
        ctypes.c_void_p(int(desktop)), 2, buf, ctypes.sizeof(buf), ctypes.byref(size))
    if not ok or buf.value != name or not name.startswith("MondayTest-"):
        raise RuntimeError("The test process did not start on the isolated desktop.")
    import uiautomation as auto
    from core.pilot import desktop_control as dc, pilot_cursor as overlay

    parent = win32gui.CreateWindow("STATIC", "Pilot test", win32con.WS_OVERLAPPEDWINDOW | win32con.WS_VISIBLE,
                                   100, 100, 450, 250, 0, 0, 0, None)
    win32gui.CreateWindow("BUTTON", "Find", win32con.WS_VISIBLE | win32con.WS_CHILD,
                          20, 20, 120, 45, parent, 1, 0, None)
    buttons = dc._snapshot(auto.ControlFromHandle(parent), fresh=True, unnamed=True)
    if not any(e.name == "Find" and e.type == "Button" for e in buttons):
        raise RuntimeError("UI Automation could not read the native button.")

    # Use the real UI Automation patterns while isolating the mouse and keyboard.
    from unittest.mock import Mock, patch
    from core import pilot
    from core.pilot.windows import Desktop

    hwnd = win32gui.CreateWindow("EDIT", "", win32con.WS_VISIBLE | win32con.WS_CHILD | win32con.ES_MULTILINE,
                                 20, 80, 360, 90, parent, 2, 0, None)
    win32gui.SetFocus(hwnd)
    controls = dc._snapshot(auto.ControlFromHandle(parent), fresh=True, unnamed=True)
    editor = next(item for item in controls if item.type == "Edit")
    adapter = Desktop()
    adapter.point = Mock()
    adapter.guard = Mock()
    adapter.win = auto.ControlFromHandle(parent)
    adapter.title = "Pilot test"
    window = (parent, os.getpid(), 0, "demo.exe")
    adapter.attach = Mock(return_value=window)
    adapter.peek = Mock(return_value=(window, buttons))
    adapter.check_target = Mock()
    adapter.window = window
    adapter.press = Mock()
    state = pilot.PilotState(until=time.monotonic() + 20)
    pilot._try_label(adapter, state, "Find")
    pilot._run(adapter, state, "click on the Find button", Mock())
    if (adapter.point.call_count != 2 or any(call.args[0].name != "Find" or not call.kwargs["click"]
                                            for call in adapter.point.call_args_list)):
        raise RuntimeError("Pilot did not resolve the named button from live Windows controls.")
    text = "Monday can type multiple lines.\nSecond line with café and 日本語."
    # GetFocusedControl normally queries the active desktop. Bind this isolated
    # worker to its thread's own focused HWND instead.
    class LocalEditor:
        def __init__(self):
            self.control = auto.ControlFromHandle(hwnd)

        @property
        def HasKeyboardFocus(self):
            return win32gui.GetFocus() == hwnd

        def __getattr__(self, name):
            return getattr(self.control, name)

    with (patch.object(dc, "type_text", side_effect=AssertionError("No keyboard input allowed")),
          patch.object(auto, "GetFocusedControl", LocalEditor)):

        try:
            adapter.visit("https://example.com")
        except ValueError as exc:
            if "address bar" not in str(exc):
                raise
        else:
            raise RuntimeError("An ordinary editor was accepted as the browser address bar.")
        adapter.press.assert_called_once_with("ctrl+l")
        adapter.write_blank(editor, text)
        if win32gui.GetWindowText(hwnd).replace("\r\n", "\n") != text:
            raise RuntimeError("Editor contents did not match the supplied text.")
        try:
            adapter.write_blank(editor, "Must not overwrite this tab.")
        except RuntimeError as exc:
            if "blank" not in str(exc):
                raise
        else:
            raise RuntimeError("An occupied tab accepted a second write.")

    def wait_for(count, hotspot=None):
        # Accessibility or graphics libraries can create other layered windows
        # in this process. Require one visible window from each overlay thread.
        owners = {overlay._thread.native_id, overlay._entity.native_id}
        def collect(hwnd, found):
            thread, pid = win32process.GetWindowThreadProcessId(hwnd)
            if (pid == os.getpid() and thread in owners
                    and win32gui.IsWindowVisible(hwnd)
                    and win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE) & win32con.WS_EX_LAYERED):
                style = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
                if not (style & win32con.WS_EX_TRANSPARENT and style & win32con.WS_EX_TOPMOST
                        and style & 0x08000000):  # WS_EX_NOACTIVATE
                    raise RuntimeError("Pilot overlay can interfere with desktop input.")
                if thread == overlay._entity.native_id:
                    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
                    if abs(left + right - win32api.GetSystemMetrics(0)) > 2 or top > 24 or bottom - top < 110:
                        raise RuntimeError("Pilot entity is missing from the top centre.")
                elif hotspot is not None:
                    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
                    if abs(left + right - 2 * hotspot[0]) > 2 or abs(top + bottom - 2 * hotspot[1]) > 2:
                        return True  # Wait for the next native cursor frame.
                found.add(thread)
            return True
        end = time.monotonic() + 8
        while time.monotonic() < end:
            found = set()
            win32gui.PumpWaitingMessages()
            win32gui.EnumWindows(collect, found)
            if len(found) == count and (count == 0 or found == owners):
                return
            time.sleep(.04)
        raise RuntimeError(f"Expected {count} visible overlays, found {len(found)}.")

    try:
        from core.pilot import PilotState
        state = PilotState(until=time.monotonic() + 20, microphone="listening")
        # An inactive desktop cannot read GetCursorPos. Supply two known
        # hotspots to the real click-through window without moving the mouse.
        with (patch.object(overlay, "_pointer_position", return_value=(220, 180)) as pointer,
              patch.object(overlay.pilot_entity, "render", wraps=overlay.pilot_entity.render) as draw):
            overlay.show(20, state=state)
            wait_for(2, pointer.return_value)
            pointer.return_value = (420, 310)
            wait_for(2, pointer.return_value)
            for working, question in ((False, ""), (True, ""), (False, "Click Close?")):
                state.working, state.question = working, question
                end = time.monotonic() + 4
                while not any(call.args[0] == state.status() for call in draw.call_args_list):
                    if time.monotonic() >= end:
                        raise RuntimeError(f"Missing Pilot status {state.status()}")
                    win32gui.PumpWaitingMessages()
                    time.sleep(.04)
    finally:
        overlay.hide()
        win32gui.DestroyWindow(parent)
    wait_for(0)


def main():
    if sys.platform != "win32":
        raise SystemExit("Requires Windows.")
    import ctypes
    import subprocess
    import tempfile
    from uuid import uuid4
    import win32event
    import win32process

    name = "MondayTest-" + uuid4().hex
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.CreateDesktopW.restype = ctypes.c_void_p
    user.CloseDesktop.argtypes = [ctypes.c_void_p]
    desktop = user.CreateDesktopW(name, None, None, 0, 0xF01FF, None)
    if not desktop:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        with tempfile.TemporaryDirectory() as temp:
            result = Path(temp) / "result.txt"
            args = [sys.executable, "-m", "reports.pilot_smoke", "--worker", name, str(result)]
            info = win32process.STARTUPINFO()
            info.lpDesktop = name
            process, thread, *_ = win32process.CreateProcess(
                sys.executable, subprocess.list2cmdline(args), None, None, False,
                subprocess.CREATE_NO_WINDOW, None, str(Path(__file__).resolve().parents[1]), info)
            if win32event.WaitForSingleObject(process, 35000) != win32event.WAIT_OBJECT_0:
                win32process.TerminateProcess(process, 1)
                raise RuntimeError("Isolated Pilot test timed out.")
            if win32process.GetExitCodeProcess(process):
                raise RuntimeError(result.read_text(encoding="utf8") if result.exists() else "Worker failed.")
            print("Passed named button, address field, editor readback, overwrite guard, cursor and entity checks.")
    finally:
        user.CloseDesktop(desktop)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--worker":
        import traceback
        try:
            verify(sys.argv[2])
        except Exception:
            Path(sys.argv[3]).write_text(traceback.format_exc(), encoding="utf8")
            raise
    else:
        main()
