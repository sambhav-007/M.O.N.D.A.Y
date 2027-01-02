"""OpenUltron integrations with local fixtures and no external calls."""
import base64
from datetime import datetime
import io
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import httpx
from PIL import Image
import pytest

from core import pilot
from core.llm_remote import RemoteAnswerStage
from core.pilot import assistant_tools as tools
from core.timers import TimerService


@pytest.fixture
def planner(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "log_action", Mock())
    now = datetime.now().isoformat()
    return SimpleNamespace(timer_service=TimerService(store_path=tmp_path / "timers.json"),
                           comms_agent=SimpleNamespace(get_upcoming_events=Mock(return_value={
                               "success": True, "events": [{"title": "Review", "start_time": now}]})),
                           public_api_agent=Mock())


def test_reminders_are_named_and_persisted(planner):
    result = tools.dispatch(planner, "Remind me to call Joan in 5 minutes.", approved=True)
    assert result["success"] and result["label"] == "call Joan"
    assert tools.dispatch(planner, "Remind me to read at 7 pm", approved=True)["success"]
    after = TimerService(store_path=planner.timer_service.store_path)
    after.load()
    assert {t.label for t in after.pending()} == {"call Joan", "read"}
    assert not tools.dispatch(planner, "Remind me to eat at 78:00", approved=True)["success"]
    assert not tools.dispatch(planner, "Remind me to eat in 999 hours", approved=True)["success"]
    assert not tools.dispatch(planner, "Remind me to eat in 3 minutes and open Chrome", approved=True)["success"]
    assert tools.dispatch(planner, "Explain how to set brightness to 40") is None


def test_brief_requires_explicit_network(planner, monkeypatch):
    assert "Review" in tools.dispatch(planner, "/brief")["message"]
    monkeypatch.setenv("MONDAY_WEB", "off")
    assert not tools.dispatch(planner, "/brief online")["success"]
    assert not planner.public_api_agent.mock_calls
    monkeypatch.setenv("MONDAY_WEB", "on")
    planner.public_api_agent.get_weather.return_value = dict(success=True, message="Sunny")
    planner.public_api_agent.get_latest_news.side_effect = OSError
    message = tools.dispatch(planner, "morning brief in New Delhi")["message"]
    assert "Sunny" in message and "News unavailable" in message
    planner.public_api_agent.get_weather.assert_called_once_with("New Delhi")


def test_brightness_requires_readback(planner, monkeypatch):
    monkeypatch.setattr(tools, "sys", SimpleNamespace(platform="win32"))
    run = Mock(return_value=SimpleNamespace(returncode=0, stdout="30\n"))
    monkeypatch.setattr(tools, "subprocess", SimpleNamespace(run=run))
    assert not tools.dispatch(planner, "Set brightness to 105%", approved=True)["success"]
    run.assert_not_called()
    assert not tools.dispatch(planner, "Set brightness to 50%", approved=True)["success"]
    assert tools.dispatch(planner, "Set brightness to 30 percent", approved=True)["success"]


def test_reminder_dispatch_requests_permission_before_persisting(planner):
    request = Mock(return_value={"awaiting_write_approval": True})
    planner._request_write_permission = request

    result = tools.dispatch(planner, "Remind me to call Joan in 5 minutes.")

    assert result["awaiting_write_approval"] is True
    request.assert_called_once_with(
        "Remind me to call Joan in 5 minutes.",
        "set a reminder",
        executor="workflow",
    )
    assert planner.timer_service.pending() == []


def test_spoken_numbers():
    assert pilot.arithmetic("add twelve and thirty") == ("12", "+", "30")
    assert pilot.arithmetic("Now multiply seven by eight.") == ("7", "*", "8")
    assert pilot._select([1, 2], "number two", [1, 2]) == 2
    assert pilot._select([1, 2], "control 1", [1, 2]) == 1


@pytest.mark.parametrize("provider", ["openai", "openrouter"])
def test_only_explicit_text_leaves_and_stream_must_complete(monkeypatch, provider):
    factory = MagicMock()
    monkeypatch.setattr(httpx, "Client", factory)
    monkeypatch.setenv("MONDAY_REMOTE_PROVIDER", provider)
    monkeypatch.setenv("MONDAY_REMOTE_MODEL", "test-model")
    monkeypatch.setenv(provider.upper() + "_API_KEY", "test-key")
    monkeypatch.setenv("MONDAY_REMOTE_LLM", "off")
    stage = RemoteAnswerStage()
    assert stage.answer("prompt") is None
    factory.assert_not_called()
    monkeypatch.setenv("MONDAY_REMOTE_LLM", "on")
    stream = factory.return_value.__enter__.return_value.stream
    response = stream.return_value.__enter__.return_value
    line = 'data: {"choices":[{"delta":{"content":"Hello"}}]}'
    response.iter_lines.return_value = [line, "data: [DONE]"]
    chunks = []
    assert stage.answer("prompt", history=[{"content": "private"}], on_token=chunks.append) == "Hello"
    assert chunks == ["Hello"]
    payload = stream.call_args.kwargs["json"]
    assert payload["messages"][-1] == {"role": "user", "content": "prompt"}
    assert len(payload["messages"]) == 2 and "tools" not in payload
    assert "test-key" not in str(stream.call_args.args)
    response.iter_lines.return_value = [line]
    assert stage.answer("prompt") is None


def test_local_vision_only_on_installed_loopback_model(monkeypatch):
    factory = MagicMock()
    monkeypatch.setattr(httpx, "Client", factory)
    monkeypatch.setenv("MONDAY_LLM", "on")
    monkeypatch.setenv("MONDAY_VISION_MODEL", "local:vision")
    monkeypatch.setenv("MONDAY_LLM_HOST", "http://external.invalid")
    assert not tools.local_screen("describe", "")
    factory.assert_not_called()
    monkeypatch.setenv("MONDAY_LLM_HOST", "http://127.0.0.1:11434")
    client = factory.return_value.__enter__.return_value
    client.get.return_value.json.return_value = {"models": [{"model": "local:vision"}]}
    client.post.return_value.json.return_value = {"message": {"content": "blue"}}
    png = io.BytesIO()
    Image.new("RGB", (1400, 1050), "blue").save(png, format="PNG")
    assert tools.local_screen("describe", base64.b64encode(png.getvalue())) == "blue"
    body = client.post.call_args.kwargs["json"]
    entry = body["messages"][0]["images"][0]
    assert Image.open(io.BytesIO(base64.b64decode(entry))).size == (896, 672)
    assert client.post.call_args.args[0] == "http://127.0.0.1:11434/api/chat"


def test_reject_remote_desktop_clients():
    from api.main import _session
    from fastapi import HTTPException
    for host, source in [("192.0.2.1", None), ("127.0.0.1", "https://example.org")]:
        request = SimpleNamespace(client=SimpleNamespace(host=host), url=SimpleNamespace(hostname="127.0.0.1"),
                                  headers={"origin": source})
        with pytest.raises(HTTPException) as exc:
            _session(request, None)
        assert exc.value.status_code == 403


def test_desktop_startup_leaves_existing_listener_untouched():
    from app import reserve_local_port
    import socket

    with socket.socket() as existing:
        existing.bind(("127.0.0.1", 0))
        existing.listen(1)
        existing.settimeout(2)
        host, port = existing.getsockname()
        with reserve_local_port(host, port) as reserved:
            assert reserved.getsockname()[1] != port
            with socket.create_connection((host, port), timeout=2) as client:
                connection, _ = existing.accept()
                with connection:
                    connection.sendall(b"ok")
                    assert client.recv(2) == b"ok"
