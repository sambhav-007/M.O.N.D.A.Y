"""Exercise the API in process, with no external writes or device control."""
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from api import main


WRITES = [
    ("computer/organize", {"directory": "D:/review"}, "computer_agent.organize_directory"),
    ("computer/screenshot", {}, "computer_agent.take_screenshot"),
    ("memory/remember", {"key": "team", "value": "blue"}, "memory_agent.remember"),
    ("voice/train", {}, "voice_agent.train_voice"),
    ("voice/toggle", {"enabled": False}, "voice_agent.set_voice_enabled"),
    ("voice/speak", {"text": "test"}, "voice_agent.speak"),
]


@pytest.mark.parametrize("route,payload,target", WRITES)
def test_session_bound_write(monkeypatch, route, payload, target):
    planner = Mock()
    monkeypatch.setattr(main, "_PLANNER", planner)
    agent, method = target.split(".")
    worker = getattr(getattr(planner, agent), method)
    worker.return_value = False if method == "set_voice_enabled" else {"success": True}
    first, second = TestClient(main.app), TestClient(main.app)
    path = "/agent/" + route
    challenge = first.post(path, json={**payload, "user_approved": True})
    assert challenge.status_code == 202
    headers = {"X-Monday-Approval": challenge.json()["approval_id"]}
    assert second.post(path, headers=headers, json=payload).status_code == 409
    other = "/agent/voice/train" if route != "voice/train" else "/agent/computer/screenshot"
    assert first.post(other, headers=headers, json={}).status_code == 409
    if route == "memory/remember":
        assert first.post(path, headers=headers, json=dict(payload, value="changed")).status_code == 409
    worker.assert_not_called()
    assert first.post(path, headers=headers, json=payload).status_code == 200
    assert first.post(path, headers=headers, json=payload).status_code == 409
    worker.assert_called_once()


def test_expired_approval(monkeypatch):
    from types import SimpleNamespace
    now = Mock(return_value=1)
    monkeypatch.setattr(main, "time", SimpleNamespace(monotonic=now))
    client = TestClient(main.app)
    path = "/agent/computer/screenshot"
    header = {"X-Monday-Approval": client.post(path).json()["approval_id"]}
    now.return_value = 122
    assert client.post(path, headers=header).status_code == 409


def test_origin_and_peer_for_each_http_operation():
    paths = main.app.openapi()["paths"]
    local = TestClient(main.app, base_url="http://127.0.0.1:8000")
    remote = TestClient(main.app, base_url="http://127.0.0.1:8000", client=("192.0.2.7", 9001))
    for path, operations in paths.items():
        for method in operations.keys() & {"get", "post", "patch", "delete", "put"}:
            assert local.request(method, path, headers={"Origin": "https://other.example"}).status_code == 403, path
            assert local.request(method, path, headers={"Host": "other.example"}).status_code == 403, path
            assert remote.request(method, path).status_code == 403, path
    assert local.get("/health", headers={"Origin": "http://127.0.0.1:8000"}).status_code == 200


def test_status_uses_registered_skills_and_only_probes_on_request(monkeypatch):
    from core import capabilities
    from core.skills_builtin import build_builtin_registry

    registry = build_builtin_registry(Mock())
    planner = Mock()
    planner.router.registry = registry
    monkeypatch.setattr(main, "_PLANNER", planner)
    monkeypatch.setenv("MONDAY_HA_URL", "http://hub.local:8123")
    monkeypatch.setenv("MONDAY_HA_TOKEN", "test-bearer-secret")
    monkeypatch.setenv("MONDAY_LLM_HOST", "http://127.0.0.1:11434")
    check = Mock(side_effect=[True, False])
    monkeypatch.setattr(capabilities, "_probe", check)
    client = TestClient(main.app)
    assert "/agent/capabilities" in client.get("/status").text
    report = client.get("/agent/capabilities").json()
    assert {s["name"] for s in report["skills"]} == {s.name for s in registry.skills}
    assert report["availability"]["Home Assistant client"]["reachable"] is None
    check.assert_not_called()
    result = client.get("/agent/capabilities?probe=true")
    assert "test-bearer-secret" not in result.text
    states = result.json()["availability"]
    assert states["Home Assistant client"]["reachable"] is True
    assert states["Ollama client"]["reachable"] is False
    assert states["WhatsApp protocol handler"]["reachable"] is None
    assert all(not state["end_to_end_tested"] for state in states.values())
    assert check.call_count == 2
