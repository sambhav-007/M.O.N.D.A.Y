# Adapted from OpenUltron, Copyright 2026 Nitish. Apache-2.0. See LICENSE and NOTICE.
# M.O.N.D.A.Y. changes: bounded UIA adapter, focus checks, cancellation, private Unicode typing.
"""Windows controls and cancellable input primitives for the Pilot adapter."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import math
import re
import time
from typing import Any, NamedTuple

import psutil

_VK = {
    "ctrl": 0x11,
    "control": 0x11,
    "shift": 0x10,
    "alt": 0x12,
    "win": 0x5B,
    "enter": 0x0D,
    "return": 0x0D,
    "esc": 0x1B,
    "escape": 0x1B,
    "tab": 0x09,
    "plus": 0xBB,
    "minus": 0xBD,
    "space": 0x20,
    "backspace": 0x08,
    "delete": 0x2E,
    "del": 0x2E,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "pageup": 0x21,
    "pagedown": 0x22,
    "home": 0x24,
    "end": 0x23,
    "insert": 0x2D,
    "printscreen": 0x2C,
}
_VK.update({f"f{i}": 0x6F + i for i in range(1, 13)})

_user32 = ctypes.windll.user32
_kernel32 = ctypes.windll.kernel32


# -- real input --------------------------------------------------------------------


def focus(hwnd: int) -> bool:
    """Bring a window to the foreground reliably.

    Windows only lets the app that owns the foreground take focus. Attaching
    our thread's input to the foreground thread for a moment makes us part of
    that owner, so SetForegroundWindow is honoured (no Alt-key trick needed).
    """
    if _user32.IsIconic(hwnd):
        _user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    fg = _user32.GetForegroundWindow()
    if fg == hwnd:
        return True
    me = _kernel32.GetCurrentThreadId()
    fg_thread = _user32.GetWindowThreadProcessId(fg, None)
    target_thread = _user32.GetWindowThreadProcessId(hwnd, None)
    for t in {fg_thread, target_thread} - {me}:
        _user32.AttachThreadInput(me, t, True)
    try:
        _user32.BringWindowToTop(hwnd)
        _user32.SetForegroundWindow(hwnd)
        _user32.SetFocus(hwnd)
    finally:
        for t in {fg_thread, target_thread} - {me}:
            _user32.AttachThreadInput(me, t, False)
    time.sleep(0.15)
    return _user32.GetForegroundWindow() == hwnd


def press(combo: str) -> None:
    """Press e.g. 'f12', 'ctrl+shift+i' with real key events."""
    keys = [k.strip().lower() for k in combo.split("+") if k.strip()]
    vks = []
    for k in keys:
        if k in _VK:
            vks.append(_VK[k])
        elif len(k) == 1 and k.isalnum():
            vks.append(ord(k.upper()))
        else:
            raise ValueError(f"Unknown key: {k}")
    for vk in vks:
        _user32.keybd_event(vk, 0, 0, 0)
    for vk in reversed(vks):
        _user32.keybd_event(vk, 0, 2, 0)


GLIDE = True
# Pilot's floating cursor (drawn by pilot_cursor): where it is and what it shows.
CURSOR: dict[str, Any] = {
    "x": 0.0,
    "y": 0.0,
    "state": "idle",
    "verb": "",
    "label": "",
    "step": 0,
    "typed": "",
    "target": None,
    "target_t": 0.0,
    "click_t": 0.0,
    "hidden": False,
    "linger": 0.0,
}


def aim(el: Any) -> None:
    """Remember the bounds for a brief highlight after pointing at a control."""
    if GLIDE and el.w and el.h:
        CURSOR.update(
            target=(el.x - el.w / 2, el.y - el.h / 2, el.x + el.w / 2, el.y + el.h / 2),
            target_t=time.time(),
        )


def _glide(x: int, y: int, guard) -> None:
    """Glide to the requested point in 250–450 ms, checking for interruption at each step."""
    from .cursor_render import flight

    pt = (ctypes.c_long * 2)()
    _user32.GetCursorPos(pt)
    p0 = (pt[0], pt[1])
    ms = 250 + min(200, math.dist(p0, (x, y)) / 5)
    CURSOR["state"] = "flying"
    steps = 30
    for i in range(1, steps + 1):
        guard(moving=True)
        px, py = (x, y) if i == steps else flight(p0, (x, y), i / steps)
        CURSOR.update(x=px, y=py)
        if not _user32.SetCursorPos(int(px), int(py)):
            raise RuntimeError("Windows refused pointer movement.")
        guard(mark=True)
        time.sleep(ms / 1000 / steps)


def type_text(text: str, guard, *, multiline=False) -> None:
    """Type any Unicode text with real key events (no clipboard involved).
    Line breaks require an explicitly verified multiline target and a focus guard."""

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", w.WORD),
            ("wScan", w.WORD),
            ("dwFlags", w.DWORD),
            ("time", w.DWORD),
            ("dwExtraInfo", ctypes.POINTER(w.ULONG)),
        ]

    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("pad", ctypes.c_byte * 32)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", w.DWORD), ("u", _U)]

    if not (text.replace("\n", "") if multiline else text).isprintable():
        raise ValueError("Only printable text is supported.")
    # Batches stay small so a focus change or a stop interrupts long replies.
    for offset in range(0, len(text), 12):
        guard()
        segment = text[offset:offset+12].replace("\n", "\r")
        units = segment.encode("utf-16-le")
        events = []
        for i in range(0, len(units), 2):
            code = int.from_bytes(units[i:i+2], "little")
            for flags in (0x0004, 0x0004 | 0x0002):
                events.append(INPUT(type=1, u=_U(ki=KEYBDINPUT(0, code, flags, 0, None))))
        batch = (INPUT * len(events))(*events)
        if _user32.SendInput(len(batch), batch, ctypes.sizeof(INPUT)) != len(batch):
            raise RuntimeError("Typing stopped. Check the text before retrying.")
        CURSOR.update(state="typing", typed=f"{offset + len(segment)} chars")
        time.sleep(.012)


def _ours(hwnd: int) -> bool:
    """MONDAY's own window: the HUD (titled "MONDAY"), or the entity and cursor
    (this process)."""
    pid = w.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    buf = ctypes.create_unicode_buffer(64)
    _user32.GetWindowTextW(hwnd, buf, 64)
    return ("m.o.n.d.a.y" in buf.value.lower() or buf.value.lower() == "monday"
            or pid.value == _kernel32.GetCurrentProcessId())


def _front() -> int:
    """The window in front, skipping MONDAY's own: the user just typed into the HUD,
    but means the page behind it."""
    fg = _user32.GetForegroundWindow()
    if not _ours(fg):
        return fg
    found: list[int] = []

    @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def each(hwnd: int, _lp: int) -> bool:  # top to bottom, in z-order
        if (
            _user32.IsWindowVisible(hwnd)
            and not _user32.IsIconic(hwnd)
            and _user32.GetWindowTextLengthW(hwnd)
            and not _user32.GetWindowLongW(hwnd, -20) & 0x80  # WS_EX_TOOLWINDOW
            and not _ours(hwnd)
        ):
            found.append(hwnd)
            return False
        return True

    _user32.EnumWindows(each, 0)
    return found[0] if found else fg


def app_window(app: str) -> int | None:
    """The app's own window if it is already open (never a browser tab that only
    mentions it), so "open Calculator" can reuse it instead of starting another."""
    want = app.lower().strip().removesuffix(".exe")
    return _find_hwnd(want, _APPS.get(want, want)) if want else None


_APPS = {
    "edge": "msedge",
    "microsoft edge": "msedge",
    "chrome": "chrome",
    "file explorer": "explorer",
    "explorer": "explorer",
    "settings": "systemsettings",
    "vs code": "code",
    "vscode": "code",
    "calculator": "calculatorapp",
    "notepad": "notepad",
    "terminal": "windowsterminal",
    "whatsapp": "whatsapp",
}


def _find_hwnd(want: str, alias: str) -> int | None:
    fg = _user32.GetForegroundWindow()
    exes: dict[int, str] = {}
    best: list[tuple[int, int]] = []  # (rank, hwnd)

    @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def each(hwnd: int, _lp: int) -> bool:
        n = _user32.GetWindowTextLengthW(hwnd)
        if not n or not _user32.IsWindowVisible(hwnd):
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        _user32.GetWindowTextW(hwnd, buf, n + 1)
        pid = w.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value not in exes:
            try:
                exes[pid.value] = (
                    psutil.Process(pid.value).name().lower().removesuffix(".exe")
                )
            except psutil.Error:
                exes[pid.value] = ""
        exe = exes[pid.value]
        if _ours(hwnd):
            return True  # MONDAY's own HUD window or its own browser, never "the user's Edge"
        # Match the process first. A browser tab title alone cannot identify an app.
        title = buf.value.lower()
        exe_hit = exe in {alias, want} or (exe == "applicationframehost" and title == want)
        rank = 2 if want in title else 1
        if exe_hit and (not best or rank > best[0][0] or (rank == best[0][0] and hwnd == fg)):
            best[:] = [(rank, hwnd)]
        return True

    _user32.EnumWindows(each, 0)
    if best:
        return best[0][1]
    return None


_CLICKABLE = {
    "ButtonControl",
    "HyperlinkControl",
    "MenuItemControl",
    "TabItemControl",
    "ListItemControl",
    "CheckBoxControl",
    "RadioButtonControl",
    "TreeItemControl",
    "SplitButtonControl",
    "EditControl",
    "ComboBoxControl",
    "DocumentControl",
}


class _El(NamedTuple):
    name: str
    type: str
    x: int  # screen point to click (centre of the control)
    y: int
    password: bool
    w: int = 0  # dimensions for target revalidation
    h: int = 0
    automation_id: str = ""
    runtime_id: tuple = ()
    parent_tab: str = ""


# One UI Automation cache request reads a window. Pilot always sets
# fresh=True when selecting targets and again just before clicking.
_CACHE: dict[int, tuple[float, list[_El]]] = {}
_TTL_S = 15
# Name, ControlType, BoundingRectangle, IsOffscreen, IsPassword, LocalizedControlType
_PROPS = (30000, 30005, 30003, 30001, 30022, 30019, 30004, 30011, 30013)


def _runtime_id(element):
    # Read the cached UIA runtime ID without another cross-process call per item.
    try:
        return tuple(int(n) for n in element.GetCachedPropertyValue(30000))
    except Exception:
        return ()


def _tab_strip(win):
    """Read the native tab strip, ignoring tabs and buttons inside web documents."""
    from uiautomation import uiautomation as U
    from .tabs import Strip

    iu = U._AutomationClient.instance().IUIAutomation
    req = iu.CreateCacheRequest()
    selected_prop = U.PropertyId.SelectionItemIsSelectedProperty
    for prop in (30000, 30003, 30005, 30001, 30022, 30012, selected_prop):
        req.AddProperty(prop)
    req.TreeScope = 7
    req.TreeFilter = iu.RawViewCondition
    box = win.BoundingRectangle
    ids, active, add, close = set(), {}, [], {}
    entries = {}
    active_center = None
    stack = [(win.Element.BuildUpdatedCache(req), None)]
    while stack:
        element, parent_tab = stack.pop()
        kind = element.CachedControlType
        if kind == U.ControlType.DocumentControl:
            continue
        if kind == U.ControlType.TabItemControl:
            parent_tab = _runtime_id(element)
            if parent_tab:
                ids.add(parent_tab)
                # Chrome appends a changing memory estimate to the spoken title.
                title = re.sub(r" - Memory usage - [\d.,]+\s*[KMGT]?B$", "",
                               element.CachedName or "", flags=re.I)
                entries[parent_tab] = (title, element)
                if element.GetCachedPropertyValue(selected_prop) and not element.CachedIsOffscreen:
                    active[parent_tab] = title
                    r = element.CachedBoundingRectangle
                    active_center = ((r.left + r.right) // 2, (r.top + r.bottom) // 2)
        elif kind == U.ControlType.ButtonControl and not element.CachedIsOffscreen:
            name = (element.CachedName or "").split("(")[0].strip().casefold()
            cls = element.CachedClassName
            if parent_tab in active and (cls == "TabCloseButton" or name in {"close", "close tab"}):
                close[parent_tab] = element
            elif not parent_tab and (name == "new tab" or cls == "NewTabButton"):
                r = element.CachedBoundingRectangle
                if (r.right > r.left and r.bottom > r.top
                        and box.left <= (r.left + r.right) // 2 < box.right
                        and box.top <= (r.top + r.bottom) // 2 < box.bottom):
                    add.append((element, (r.left + r.right) // 2, (r.top + r.bottom) // 2))
        children = element.GetCachedChildren()
        if children:
            stack.extend((children.GetElement(i), parent_tab) for i in reversed(range(children.Length)))
    current = next(iter(active)) if len(active) == 1 else None
    # Chromium exposes both its horizontal and vertical New Tab buttons, even
    # with one strip hidden. Use only a button aligned with the selected tab.
    new = None
    if current and active_center:
        x, y = active_center
        aligned = [e for e, cx, cy in add if min(abs(cx - x), abs(cy - y)) <= 8]
        if len(aligned) == 1:
            new = aligned[0]
    return Strip(frozenset(ids), current, active.get(current, ""),
                 new, close.get(current), entries)


def _snapshot(win: Any, fresh: bool = False, unnamed: bool = False, *, reading=None) -> list[_El]:
    """The window's items, page first. *unnamed* also keeps clickable controls with no
    name so Pilot can check their automation IDs. That read is never cached."""
    from uiautomation import uiautomation as U

    hwnd, now = win.NativeWindowHandle, time.monotonic()
    hit = _CACHE.get(hwnd)
    if hit and not fresh and not unnamed and reading is None and now - hit[0] < _TTL_S:
        return hit[1]
    iu = U._AutomationClient.instance().IUIAutomation
    req = iu.CreateCacheRequest()
    for prop in _PROPS:
        req.AddProperty(prop)
    req.TreeScope = 7  # the element and everything under it
    # Raw view: the control view hides Edge's own address bar and Back/Forward.
    req.TreeFilter = iu.CreateAndCondition(
        iu.RawViewCondition, iu.CreatePropertyCondition(30022, False)
    )
    # Edge calls a long page's far-down links "not offscreen": keep what's in the window.
    box = win.BoundingRectangle
    # A browser's page itself isn't a target: clicking its middle hits whatever is
    # there, even if the user asked for an entirely different link.
    browser = win.ClassName == "Chrome_WidgetWin_1"
    els: list[_El] = []
    web: list[_El] = []  # a browser's web page: its links come before tabs and toolbars
    try:  # a window closing mid-read raises a COM error: keep what was read
        stack = [(win.Element.BuildUpdatedCache(req), False, "")]
        while stack and len(els) + len(web) < 400:
            e, in_page, parent_tab = stack.pop()
            kind = U.ControlTypeNames.get(e.CachedControlType, "")
            r = e.CachedBoundingRectangle
            on_screen = (
                r.right > r.left
                and r.bottom > r.top
                and box.left <= (r.left + r.right) // 2 <= box.right
                and box.top <= (r.top + r.bottom) // 2 <= box.bottom
            )
            in_page = in_page or (kind == "DocumentControl" and on_screen)
            name, local = e.CachedName or "", e.CachedLocalizedControlType or ""
            if (reading is not None and on_screen and name and not e.CachedIsPassword
                    and kind in {"TextControl", "HyperlinkControl"} and len(reading) < 100):
                reading.append((in_page, " ".join(name.split())[:300]))
            if not name and kind in {"ButtonControl", "SplitButtonControl", "MenuItemControl"}:
                # Screen readers often get icon labels through UIA HelpText.
                name = (e.CachedHelpText or "").strip()[:120]
            if (
                not name
                and kind == "GroupControl"
                and re.search(r"video|audio", local, re.I)
            ):
                # A video has no name; clicking it plays or pauses (Facebook, YouTube).
                name = local[:1].upper() + local[1:]
            # Headings mark the page's sections ("Results", "Comments"), so "the first
            # result" means the first link after the Results heading, not above it.
            heading = kind == "TextControl" and local == "heading"
            into = web if in_page else els
            if (
                (name or (unnamed and kind in _CLICKABLE))
                and on_screen
                and (kind in _CLICKABLE or heading or name != e.CachedName)
                and not (browser and kind == "DocumentControl")
            ):
                el = _El(
                    name,
                    "Heading" if heading else kind.removesuffix("Control"),
                    (r.left + r.right) // 2,
                    (r.top + r.bottom) // 2,
                    bool(e.CachedIsPassword),
                    r.right - r.left,
                    r.bottom - r.top,
                    e.CachedAutomationId or "",
                    _runtime_id(e),
                    parent_tab,
                )
                if not name or not (into and into[-1].name == name and into[-1].x == el.x and into[-1].y == el.y):
                    into.append(el)
                elif (
                    not heading
                ):  # a list item or heading, then its own link: keep the link
                    into[-1] = el
            kids = e.GetCachedChildren()
            if kids:  # reversed onto the stack, so children come out in page order
                stack += [
                    (kids.GetElement(i), in_page, name if kind == "TabItemControl" else parent_tab)
                    for i in range(kids.Length - 1, -1, -1)
                ]
    except Exception:  # noqa: BLE001, S110 - partial is better than nothing
        pass
    els = web + els
    if not fresh and not unnamed and reading is None:
        _CACHE[hwnd] = (now, els)
    return els


def _texts(win: Any, limit: int = 15) -> list[str]:
    """Short text the window shows (Calculator's "Display is 42", a dialog's message):
    the controls list only has things to click, so results would be invisible."""
    import uiautomation as auto

    if (
        win.ClassName == "Chrome_WidgetWin_1"
    ):  # a browser page: the browser tools read it
        return []
    out: list[str] = []
    # ponytail: an uncached walk, capped at 400 controls; cache it if big windows lag
    for n, (c, _depth) in enumerate(auto.WalkControl(win, maxDepth=15)):
        if n > 400 or len(out) >= limit:
            break
        name = (c.Name or "").strip()
        if (
            c.ControlTypeName == "TextControl"
            and len(name) <= 120
            and any(ch.isalnum() for ch in name)  # not an icon glyph
            and name not in out
        ):
            out.append(name)
    return out


def _elements(win: Any, limit: int = 120) -> list[_El]:
    return _snapshot(win, fresh=True)[:limit]
