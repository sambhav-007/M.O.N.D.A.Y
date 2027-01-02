"""The pointer remains a native Windows cursor. Exercise its artwork without input."""

import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core.pilot import cursor_render as cursor


def frame(state, now, *, position=(35, 80), **updates):
    data = dict(state=state, x=35, y=80, click_t=0, target=None, target_t=9.5, linger=11.2)
    data.update(updates)
    return cursor.feedback(data, position, now, 1)


def test_motion_is_direct_with_no_lift_or_overshoot():
    start, end = (-450, 8), (700, 8)
    samples = [cursor.flight(start, end, i / 20) for i in range(21)]
    assert samples[0] == start and samples[-1] == end
    assert all(y == 8 for x, y in samples)
    steps = [b[0] - a[0] for a, b in zip(samples, samples[1:])]
    assert min(steps) > 0 and steps[0] < steps[9] > steps[-1]
    assert cursor.flight(start, end, -.1) == start
    assert cursor.flight(start, end, 1.1) == end


@pytest.mark.parametrize("scale", [1, 1.25, 1.5, 2])
def test_idle_marker_does_not_pulse_or_cover_the_hotspot(scale):
    idle = cursor.render(scale)
    assert idle.size == tuple(round(side * scale) for side in cursor.BOX)
    x, y = [round(v * scale) for v in cursor.TIP]
    left, top, right, bottom = idle.getbbox()
    assert left > x and top > y
    assert right - left <= 22 * scale and bottom - top <= 22 * scale
    for state in ("thinking", "flying", "typing", "idle"):
        assert frame(state, 10) == frame(state, 15) == ("pilot", -1.0, None)


def test_one_soft_click_stays_at_its_origin_and_expires():
    middle = frame("done", 10 + cursor.CLICK_S / 2, click_t=10)
    symbol, progress, outline = middle
    assert symbol == "done" and progress == pytest.approx(.5) and outline is None
    x, y = cursor.TIP
    ring = cursor.render(1, *middle).getchannel("A").crop((x-10, y-10, x+10, y+10))
    assert 0 < ring.getextrema()[1] < 150
    assert frame("done", 10.15, click_t=10, position=(55, 100))[1] == -1
    assert frame("done", 10.4, click_t=10)[1] == -1
    assert frame("done", 12, click_t=10) == frame("idle", 12)


def test_point_highlight_has_fixed_bounds_and_fades_out():
    target = (5, 70, 65, 90)
    w, h, opacity = frame("done", 10, target=target)[2]
    assert (w, h) == (33, 13)
    assert frame("done", 9.6, target=target)[2] == (w, h, pytest.approx(opacity / 2, abs=1))
    assert frame("done", 11.1, target=target)[2] == (w, h, pytest.approx(opacity / 2, abs=1))
    assert frame("done", 10, target=target, position=(150, 70))[2] is None
    assert frame("done", 10, target=(-500, -500, 500, 500))[2] is None
    assert frame("error", 10, target=target) == frame("error", 10.9, target=target)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows cursor adapter")
def test_point_highlight_starts_only_after_arrival(monkeypatch):
    from core.pilot import desktop_control, windows

    monkeypatch.setattr(desktop_control, "CURSOR", desktop_control.CURSOR.copy())
    control = SimpleNamespace(name="Find", x=35, y=80, w=60, h=20)
    adapter = windows.Desktop()
    adapter.guard = Mock()
    actions = Mock()
    adapter.move = actions.move
    monkeypatch.setattr(desktop_control, "aim", actions.aim)
    adapter.point(control)
    assert [call[0] for call in actions.mock_calls] == ["move", "aim"]
