"""Replay desktop actions against a fake accessibility tree. Never inject real input."""
from types import SimpleNamespace
import sys
from unittest.mock import Mock
from dataclasses import dataclass, replace

import pytest

from core import pilot
from core.pilot.cursor_render import flight
from core.pilot.pilot_pill import render


@dataclass(frozen=True)
class Element:
    name: str
    automation_id: str = ""
    type: str = "Button"
    password: bool = False
    x: int = 40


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
    assert render("thinking", 1, 2, 3, 1).getbbox()


def test_notepad_job_requires_verified_editor(desktop):
    state = pilot.PilotState()
    desktop.write_blank = Mock()
    pilot._run(desktop, state, "Open Notepad and type Hello world", Mock())
    desktop.write_blank.assert_called_once_with(desktop.elements[1], "Hello world")
    desktop.elements.append(Element("Second", type="Edit"))
    with pytest.raises(ValueError):
        pilot._run(desktop, state, "Open Notepad and type Hello", Mock())
    desktop.write_blank.assert_called_once()
