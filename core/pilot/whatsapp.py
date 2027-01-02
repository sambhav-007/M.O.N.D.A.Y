"""WhatsApp Desktop UIA adapter. Only the approved planner executor invokes Send."""
from __future__ import annotations

import re
import time


def _value(control):
    value = getattr(control, "GetValuePattern", lambda: None)()
    if value:
        text = value.Value
    else:
        text = control.GetTextPattern().DocumentRange.GetText(-1)
    return text.replace("\r\n", "\n").rstrip("\r\n")


def _chat(desktop, number):
    """Require a chat header, never a phone number from the sidebar or conversation."""
    desktop.guard()
    if desktop.window[-1] not in {"whatsapp.exe", "whatsapp.root.exe"}:
        raise ValueError("I couldn't verify the WhatsApp Desktop process.")
    pending = [desktop.win]
    headers, composers, buttons = [], [], []
    while pending:
        c = pending.pop()
        if c.IsOffscreen or c.IsPassword:
            continue
        name, role = c.Name or "", c.ControlTypeName
        aid = re.sub("[^a-z0-9]", "", (c.AutomationId or "").lower())
        if role == "HeaderControl" or aid in {
            "chatheader", "chattitle", "chatheadertitle", "conversationheader", "conversationtitle",
            "conversationheadertitle", "conversationinfobutton", "chatinfobutton",
        }:
            if re.fullmatch(r"\s*\+?[\d ()\-]+\s*", name):
                headers.append(re.sub(r"\D", "", name))
        if role in {"EditControl", "DocumentControl"} and c.IsEnabled:
            if (re.search(r"message(input|box|editor|text|composer)|composebox|chatinput", aid)
                    or re.fullmatch(r"(?:type a message|message)(?:…|\.{3})?", name, re.I)):
                composers.append(c)
        if role == "ButtonControl" and name.strip().casefold() == "send" and c.IsEnabled:
            buttons.append(c)
        if role not in {"ListItemControl", "EditControl"}:
            pending.extend(c.GetChildren())
    desktop.guard()
    if headers != [number]:
        raise ValueError("The active chat header doesn't expose the approved number. Review and send manually.")
    if len(composers) != 1:
        raise ValueError("I couldn't identify a unique message field.")
    return composers[0], buttons


def submit(desktop, number, message):
    field, buttons = _chat(desktop, number)
    if len(buttons) != 1 or _value(field) != message:
        raise ValueError("I couldn't verify the exact draft and one Send button.")
    button = buttons[0]
    invoke = button.GetInvokePattern()
    if not invoke:
        raise ValueError("WhatsApp doesn't expose an accessible Send action.")
    before = desktop.visible_text()
    # Recheck after the read, using the same controls. Never use global keyboard input.
    current, actions = _chat(desktop, number)
    if (len(actions) != 1 or actions[0].GetRuntimeId() != button.GetRuntimeId()
            or current.GetRuntimeId() != field.GetRuntimeId() or _value(current) != message):
        raise ValueError("The chat or message changed during review.")
    desktop.guard()
    try:
        invoke.Invoke(waitTime=0)
        for _ in range(5):
            time.sleep(.15)
            current, _ = _chat(desktop, number)
            if (_value(current) == "" and message not in before
                    and message in desktop.visible_text()):
                return True
    except Exception:
        # Even a COM error from Invoke can arrive after WhatsApp accepted the click.
        return False
    return False
