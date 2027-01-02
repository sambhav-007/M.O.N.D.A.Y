from types import SimpleNamespace

import pytest
import requests

from core.planner import MasterPlanner
from core.smart_home import HomeAssistantClient


def test_home_assistant_light_requires_configuration(monkeypatch):
    monkeypatch.delenv("MONDAY_HA_URL", raising=False)
    monkeypatch.delenv("MONDAY_HA_TOKEN", raising=False)
    result = HomeAssistantClient().toggle_light("light.kitchen", "on")

    assert result["success"] is False
    assert result["error"] == "NOT_CONFIGURED"


def test_home_assistant_calls_light_service_and_reports_response(monkeypatch):
    monkeypatch.setenv("MONDAY_HA_URL", "http://homeassistant.local:8123/")
    monkeypatch.setenv("MONDAY_HA_TOKEN", "test-token")
    calls = []
    response = SimpleNamespace(status_code=200, raise_for_status=lambda: None)
    monkeypatch.setattr(
        requests, "post",
        lambda url, **kwargs: calls.append((url, kwargs)) or response,
    )

    result = HomeAssistantClient().toggle_light("light.kitchen", "on")

    assert result["success"] is True
    assert result["entity_id"] == "light.kitchen"
    assert result["state"] == "on"
    assert calls == [(
        "http://homeassistant.local:8123/api/services/light/turn_on",
        {
            "headers": {"Authorization": "Bearer test-token"},
            "json": {"entity_id": "light.kitchen"},
            "timeout": 5.0, "allow_redirects": False,
        },
    )]


def test_home_assistant_supports_allowlisted_cover_action(monkeypatch):
    client = HomeAssistantClient("http://homeassistant.local:8123", "test-token")
    calls = []
    response = SimpleNamespace(status_code=200, raise_for_status=lambda: None)
    monkeypatch.setattr(
        requests, "post",
        lambda url, **kwargs: calls.append((url, kwargs)) or response,
    )

    result = client.control("cover", "cover.garage", "close_cover")

    assert result["success"] is True
    assert result["entity_id"] == "cover.garage"
    assert result["service"] == "close_cover"
    assert calls[0][0].endswith("/api/services/cover/close_cover")
    assert calls[0][1]["json"] == {"entity_id": "cover.garage"}


def test_home_assistant_rejects_unlisted_service_before_network(monkeypatch):
    calls = []
    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: calls.append(args))
    client = HomeAssistantClient("http://homeassistant.local:8123", "test-token")

    result = client.control("lock", "lock.front_door", "open_cover")

    assert result["success"] is False
    assert result["error"] == "UNSUPPORTED_SERVICE"
    assert calls == []


@pytest.mark.no_write_autoconfirm
def test_smart_home_skill_waits_for_permission_before_calling_hub(monkeypatch):
    monkeypatch.setenv("MONDAY_HA_URL", "http://homeassistant.local:8123")
    monkeypatch.setenv("MONDAY_HA_TOKEN", "test-token")
    calls = []
    response = SimpleNamespace(status_code=200, raise_for_status=lambda: None)
    monkeypatch.setattr(
        requests, "post",
        lambda url, **kwargs: calls.append((url, kwargs)) or response,
    )
    planner = MasterPlanner()
    planner.enable_voice = False

    waiting = planner.process_command("turn on kitchen light")["execution_result"]
    assert waiting["awaiting_write_approval"] is True
    assert calls == []

    result = planner.process_command("yes")["execution_result"]
    assert result["success"] is True
    assert calls[0][1]["json"] == {"entity_id": "light.kitchen"}


@pytest.mark.no_write_autoconfirm
def test_smart_home_fan_action_is_confirmed_before_hub_call(monkeypatch):
    monkeypatch.setenv("MONDAY_HA_URL", "http://homeassistant.local:8123")
    monkeypatch.setenv("MONDAY_HA_TOKEN", "test-token")
    calls = []
    response = SimpleNamespace(status_code=200, raise_for_status=lambda: None)
    monkeypatch.setattr(
        requests, "post",
        lambda url, **kwargs: calls.append((url, kwargs)) or response,
    )
    planner = MasterPlanner()
    planner.enable_voice = False

    waiting = planner.process_command("turn on bedroom fan")["execution_result"]
    assert waiting["awaiting_write_approval"] is True
    assert calls == []

    result = planner.process_command("yes")["execution_result"]
    assert result["success"] is True
    assert calls[0][0].endswith("/api/services/fan/turn_on")
    assert calls[0][1]["json"] == {"entity_id": "fan.bedroom"}


def test_invalid_and_failed_device_requests(monkeypatch):
    def unavailable(*a, **kw):
        raise requests.Timeout("offline")

    monkeypatch.setattr(requests, "post", unavailable)
    hub = HomeAssistantClient("http://homeassistant.local:8123", "test-token")
    assert hub.control("lock", "lock.a,lock.b", "unlock")["error"] == "INVALID_ENTITY_ID"
    assert hub.control("lock", "lock.front", "lock")["error"] == "HOME_ASSISTANT_REQUEST_FAILED"


@pytest.mark.no_write_autoconfirm
@pytest.mark.parametrize("command, entity, action", [
    ("switch on reading lamp", "light.reading", "turn_on"),
    ("turn off desk plug", "switch.desk", "turn_off"),
    ("unlock front door", "lock.front", "unlock"),
    ("open bedroom blinds", "cover.bedroom", "open_cover"),
    ("switch off bedroom speaker", "media_player.bedroom", "turn_off"),
])
def test_device_routing(monkeypatch, command, entity, action):
    monkeypatch.setenv("MONDAY_HA_URL", "http://homeassistant.local:8123")
    monkeypatch.setenv("MONDAY_HA_TOKEN", "test-token")
    calls = []
    response = SimpleNamespace(status_code=200, raise_for_status=lambda: None)
    monkeypatch.setattr(requests, "post", lambda url, **kw: calls.append((url, kw["json"])) or response)
    planner = MasterPlanner()
    planner.enable_voice = False
    assert planner.process_command(command)["execution_result"]["awaiting_write_approval"]
    assert not calls
    assert planner.process_command("yes")["execution_result"]["success"]
    assert calls == [(f"http://homeassistant.local:8123/api/services/{entity.split('.')[0]}/{action}",
                      {"entity_id": entity})]
