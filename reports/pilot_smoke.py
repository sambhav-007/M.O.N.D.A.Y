"""Windows-only native Pilot smoke test. Requires pywin32.

Run with py -3.12 -m reports.pilot_smoke. A separate, never-activated Windows
desktop hosts a test button and both real overlays. No input is synthesized.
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

    def wait_for(count):
        # Accessibility or graphics libraries can create other layered windows
        # in this process. Require one visible window from each overlay thread.
        owners = {overlay._thread.native_id, overlay._pill.native_id}
        def collect(hwnd, found):
            thread, pid = win32process.GetWindowThreadProcessId(hwnd)
            if (pid == os.getpid() and thread in owners
                    and win32gui.IsWindowVisible(hwnd)
                    and win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE) & win32con.WS_EX_LAYERED):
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
        overlay.show(20)
        wait_for(2)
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
            print("Passed: native button read, cursor and status shown, both hidden.")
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
