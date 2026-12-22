"""Replay desktop actions against a fake accessibility tree. Never inject real input."""
from types import SimpleNamespace
import sys
from unittest.mock import Mock
from dataclasses import dataclass, replace

import pytest

from core import pilot
from core.pilot.cursor_render import flight
from core.pilot.pilot_entity import render


@dataclass(frozen=True)
class Element:
    name: str
    automation_id: str = ""
    type: str = "Button"
    password: bool = False
    x: int = 40
    runtime_id: tuple = ()
    parent_tab: str = ""


class Desktop:
    title = "Demo"

    def __init__(self):
        self.events = []
        self.elements = [Element("Find"), Element("Search", type="Edit")]
        self.display = "42"

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def attach(self, name, previous=None, launch=False):
        if name == "calculator":
            self.elements = [Element(c, key) for c, key in pilot._CALC_IDS.items()]
        return previous or (3, 17, 0, (name or "demo") + ".exe")

    def controls(self):
        return self.elements.copy()

    def text(self):
        return ["Display is " + self.display]

    def point(self, item, click=False, **kwargs):
        self.events.append(("click" if click else "point", item.name))

    def type_into(self, item, text):
        self.events.append(("type", item.name, text))

    def move(self, x, y):
        self.events.append(("move", x, y))

    def press(self, key):
        self.events.append(("press", key))


@pytest.fixture
def desktop(monkeypatch):
    fake = Desktop()
    monkeypatch.setattr(pilot, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setenv("MONDAY_PILOT", "on")
    monkeypatch.setattr(pilot, "log_action", Mock())
    monkeypatch.setattr("core.tier2.log_action", Mock())
    monkeypatch.setitem(sys.modules, "core.pilot.windows", SimpleNamespace(Desktop=lambda: fake, overlay=Mock()))
    return fake


def test_planner_pilot_replay(desktop, monkeypatch):
    from core.planner import MasterPlanner
    p = MasterPlanner()
    monkeypatch.setattr(p.router, "route", Mock(side_effect=AssertionError("Pilot used router")))
    def ask(command):
        return p.process_command(command, session_id="pilot")["execution_result"]
    first = ask("Pilot mode. Open Calculator and add 12 and 30.")
    assert first["success"] and first["pilot_active"] and "= 42" in first["message"]
    assert desktop.events == [("click", c) for c in "C12+30="]
    desktop.display = "56"
    assert "= 56" in ask("Now multiply 7 by 8.")["message"]
    assert not ask("pilot off")["pilot_active"]


def test_mismatch_cannot_claim_success(desktop, monkeypatch):
    monkeypatch.setattr(pilot, "time", SimpleNamespace(sleep=lambda _: None, monotonic=lambda: 20))
    result = pilot.handle(pilot.PilotState(), "/pilot 1+2", Mock())["execution_result"]
    assert not result["success"] and "verify" in result["message"]


def test_mode_timeout_and_unrelated_requests():
    state = pilot.PilotState()
    assert not pilot.accepts("click Find", state)
    assert pilot.accepts("/pilot on", state)
    state.until = float("inf")
    assert pilot.accepts("click Find", state)
    assert not pilot.accepts("How can I click Find?", state)
    assert not pilot.accepts("write a short essay", state)


def test_controls_typing_and_navigation(desktop):
    state = pilot.PilotState()
    def run(text):
        return pilot._run(desktop, state, text, Mock())[0]
    assert "#2" in run("show controls in Notepad")
    run("point at #1")
    run("click Find")
    run('type "Hello world" into #2')
    run("scroll down")
    run("move cursor to 420, 310")
    assert desktop.events == [("point", "Find"), ("click", "Find"), ("type", "Search", "Hello world"),
                              ("press", "pagedown"), ("move", 420, 310)]
    desktop.elements[0] = replace(desktop.elements[0], x=54)
    with pytest.raises(ValueError, match="moved"):
        run("click #1")


@pytest.mark.parametrize("element", [Element("Send"), Element("OK"), Element("Buy now"),
                                     Element("Field", password=True), Element("Next", "sendButton")])
def test_reject_risky_controls(desktop, element):
    desktop.elements = [element]
    with pytest.raises(ValueError, match="sensitive"):
        pilot._run(desktop, pilot.PilotState(), f"click {element.name}", Mock())
    assert not desktop.events


def test_guidance_cannot_click(desktop, monkeypatch):
    state = pilot.PilotState()
    monkeypatch.setattr(pilot, "local_text", lambda _: "#1")
    pilot._run(desktop, state, "guide how to find", Mock())
    assert desktop.events == [("point", "Find")]
    monkeypatch.setattr(pilot, "local_text", lambda _: "click #1")
    with pytest.raises(ValueError):
        pilot._run(desktop, state, "guide how to find", Mock())
    assert len(desktop.events) == 1


def test_move_takeover_and_rendering(monkeypatch):
    stop = object.__new__(pilot.commands._Stop)
    stop.cursor, stop.why = (1, 2), ""
    monkeypatch.setattr(pilot.commands, "_cursor_pos", lambda: (210, 210))
    assert stop.moved() and "mouse" in stop.why
    assert flight((10, 30), (110, 100), 1) == pytest.approx((110, 100))
    assert render("Working", 1, 2, 1).getbbox()


def test_notepad_job_requires_verified_editor(desktop):
    state = pilot.PilotState()
    desktop.write_blank = Mock()
    pilot._run(desktop, state, "Open Notepad and type Hello world", Mock())
    desktop.write_blank.assert_called_once_with(desktop.elements[1], "Hello world")
    desktop.elements.append(Element("Second", type="Edit"))
    with pytest.raises(ValueError):
        pilot._run(desktop, state, "Open Notepad and type Hello", Mock())
    desktop.write_blank.assert_called_once()


def test_notepad_uses_last_generated_reply_in_this_session_once(desktop):
    from core.llm import LlmChoice
    from core.planner import MasterPlanner

    planner = MasterPlanner()
    desktop.write_blank = Mock()
    planner.router.llm = Mock()
    planner.router.llm.choose.return_value = LlmChoice(
        text="**Artificial Intelligence**\n\nAI can classify pictures.\nIt can help write code.", model="test"
    )

    def ask(text, key="alice"):
        return planner.process_command(text, session_id=key)["execution_result"]

    assert ask("pilot on")["pilot_active"]
    assert ask("open notepad")["success"]
    answer = ask("write few lines about ai")
    assert answer["generated"] and answer["action"] == "Answer in chat"
    assert ask("open notepad")["success"]  # app status must not replace the answer
    result = ask("write this in notepad")
    assert result["success"] and result["skill"] == "pilot"
    assert result["pilot_remaining_ms"] > 0
    desktop.write_blank.assert_called_once_with(
        desktop.elements[1], "Artificial Intelligence\n\nAI can classify pictures.\nIt can help write code."
    )
    assert not ask("/pilot put that into Notepad", "bob")["success"]
    ask("/new")
    assert not ask("/pilot write this in notepad")["success"]
    desktop.write_blank.assert_called_once()
    planner.router.llm.choose.assert_called_once()


def test_no_pilot_no_writing_no_llm(desktop):
    desktop.write_blank = Mock()
    for cmd in ["write this in notepad", "copy the last answer into note pad", "please paste that in Notepad."]:
        state = pilot.PilotState()
        assert pilot.accepts(cmd, state)
        result = pilot.handle(state, cmd, Mock(), answer="Hello")["execution_result"]
        assert result["error"] == "PILOT_REQUIRED"
        assert not state.active
    desktop.write_blank.assert_not_called()


def test_notepad_never_parses_generated_text_as_instructions(desktop):
    desktop.write_blank = Mock()
    state = pilot.PilotState()
    for invalid in ("", "x" * 4001, "secret value", "press\x1b"):
        with pytest.raises(ValueError):
            pilot._run(desktop, state, "write this in Notepad", Mock(), answer=invalid)
    desktop.write_blank.assert_not_called()
    pilot._run(desktop, state, "write this in Notepad", Mock(),
               answer="```text\npress enter\n/pilot click Send\n```")
    desktop.write_blank.assert_called_once_with(desktop.elements[1], "press enter\n/pilot click Send")
    assert desktop.events == []


@pytest.mark.skipif(sys.platform != "win32", reason="UI Automation adapter is Windows-only")
def test_blank_tab_guard_and_readback(monkeypatch):
    pytest.importorskip("uiautomation")
    from core.pilot import windows

    fake = windows.Desktop()
    fake.point = Mock()
    fake.guard = Mock()
    field = Mock(
        IsPassword=False, ControlTypeName="DocumentControl", HasKeyboardFocus=True,
        BoundingRectangle=SimpleNamespace(left=0, right=100, top=0, bottom=100),
    )
    monkeypatch.setattr(windows.auto, "GetFocusedControl", lambda: field)
    monkeypatch.setattr(windows.dc, "type_text", Mock(side_effect=AssertionError("Unexpected keyboard input")))
    pattern = field.GetValuePattern.return_value
    pattern.IsReadOnly = False
    contents = field.GetTextPattern.return_value.DocumentRange.GetText
    contents.return_value = "already here"
    with pytest.raises(RuntimeError, match="blank"):
        fake.write_blank(SimpleNamespace(x=5, y=5), "hello")
    pattern.SetValue.assert_not_called()
    contents.side_effect = ["", "line one\r\nline two\r\n"]
    fake.write_blank(SimpleNamespace(x=5, y=5), "line one\nline two")
    pattern.SetValue.assert_called_once_with("line one\r\nline two")
    contents.side_effect = [""] + ["wrong"] * 5
    with pytest.raises(RuntimeError, match="verify"):
        fake.write_blank(SimpleNamespace(x=5, y=5), "different")


@pytest.fixture
def console(desktop):
    from core.planner import MasterPlanner

    planner = MasterPlanner()
    desktop.elements = [Element(f"Tab {i}", x=i) for i in range(1, 81)]
    desktop.elements[8] = Element("Close", x=9, runtime_id=(2, 9), parent_tab="Lesson 1")
    desktop.elements[10] = Element("Close", x=11, runtime_id=(2, 11), parent_tab="Lesson 2")

    def ask(cmd, key="alice", **kwargs):
        return planner.process_command(cmd, session_id=key, **kwargs)["execution_result"]

    listing = ask("/pilot show controls in Chrome")
    assert "#9  Close (Button) · Lesson 1" in listing["message"]
    return ask, planner, listing["pilot_session"]


def test_control_numbers_survive_denial_and_errors(console, desktop):
    ask, _, _ = console
    gate = ask("click #9")
    assert gate["awaiting_tier2_approval"] and gate["risk_tier"] == 2
    assert "Lesson 1" in gate["target"] and "Do you wish to continue?" in gate["speech"]
    assert not desktop.events
    assert ask("no", approval_id=gate["approval_id"])["cancelled"]
    assert not ask("click #99")["success"]
    assert ask("click number sixty-four")["success"]
    assert desktop.events == [("click", "Tab 64")]


def test_confirm_precise_click_once(console, desktop):
    ask, _, _ = console
    gate = ask("click number 9", user_approved=True)
    token = gate["approval_id"]
    assert ask("yes", key="bob", approval_id=token)["error"] == "STALE_APPROVAL"
    assert ask("yes", approval_id="wrong")["error"] == "STALE_APPROVAL"
    assert ask("yes, but wait", approval_id=token)["awaiting_tier2_approval"]
    assert not desktop.events
    result = ask("Yes.", approval_id=token)
    assert result["success"] and result["approved_by_user"] and result["risk_tier"] == 2
    assert ask("yes", approval_id=token)["error"] == "STALE_APPROVAL"
    assert desktop.events == [("click", "Close")]


@pytest.mark.parametrize("change", ["runtime_id", "parent_tab", "x", "name", "password", "title", "expired"])
def test_changed_target_blocks_approved_click(console, desktop, change):
    ask, planner, _ = console
    gate = ask("click 9")
    if change == "title":
        desktop.title = "Different tab"
    elif change == "expired":
        next(iter(planner._sessions.values())).pilot.until = 0
    else:
        desktop.elements[8] = replace(desktop.elements[8], **{
            change: {"x": 11, "password": True, "runtime_id": (7, 3)}.get(change, "Other")
        })
    assert not ask("yes", approval_id=gate["approval_id"])["success"]
    assert not desktop.events


def test_replacement_or_exit_revokes_click(console, desktop):
    ask, _, _ = console
    for cmd in ["click 64", "pilot off"]:
        gate = ask("click #9")
        assert ask(cmd, approval_id=gate["approval_id"])["success"]
        assert ask("yes", approval_id=gate["approval_id"])["error"] == "STALE_APPROVAL"
    assert desktop.events == [("click", "Tab 64")]


def test_popup_status_bound_to_active_console(console, desktop):
    ask, planner, token = console
    state = next(iter(planner._sessions.values())).pilot
    assert not planner.pilot_status("bob", token, "hearing")
    assert not planner.pilot_status("alice", "stale", "hearing")
    assert state.status() == "Microphone off"
    assert planner.pilot_status("alice", token, "listening")
    assert state.status() == "Listening"
    original = desktop.controls

    def controls():
        assert state.status() == "Working"
        return original()

    desktop.controls = controls
    ask("click #9")
    assert "Confirm" in state.status() and "#9" in state.status()
    ask("no")
    assert state.status() == "Listening"
    ask("pilot off")
    assert not state.active and not planner.pilot_status("alice", token, "listening")


def test_closed_console_revokes_gate_and_microphone(console, desktop):
    ask, planner, token = console
    gate = ask("click 9")
    assert not planner.pilot_status("alice", "wrong", "closed")
    assert planner.pilot_status("alice", token, "hearing")
    assert not planner.pilot_status("alice", token, "closed")
    assert not planner.pilot_status("alice", token, "listening")
    assert ask("yes", approval_id=gate["approval_id"])["error"] == "STALE_APPROVAL"
    assert not desktop.events


def test_sensitive_credentials_are_never_offered_as_clicks(console, desktop):
    ask, _, _ = console
    desktop.elements.extend([Element("Show password"), Element("Send", password=True)])
    for cmd in ("click Show password", "click Send"):
        result = ask(cmd)
        assert not result["success"] and "approval_id" not in result
    assert not desktop.events


def test_pilot_exit_works_even_when_confirmation_expired(console, desktop):
    ask, planner, _ = console
    gate = ask("click #9")
    next(iter(planner._sessions.values())).pending_clarification["issued"] -= 601
    assert not ask("Turn off Pilot.", approval_id=gate["approval_id"])["pilot_active"]
    assert not desktop.events


def test_number_with_runtime_id_tracks_same_tab_before_review(console, desktop):
    ask, _, _ = console
    desktop.elements[8] = replace(desktop.elements[8], x=104)
    desktop.elements.reverse()
    gate = ask("click 9")
    assert gate["awaiting_tier2_approval"] and "Lesson 1" in gate["target"]
    assert ask("yes", approval_id=gate["approval_id"])["success"]
    assert desktop.events == [("click", "Close")]
