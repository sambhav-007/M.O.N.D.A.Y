from __future__ import annotations

from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from api.audio_stream import PcmVad, pcm_duration_seconds
from api.main import app
from core.smart_home import HomeAssistantClient


def test_pcm_vad_and_duration() -> None:
    assert PcmVad(threshold=500).is_speech(b"\xff\x7f" * 320)
    assert not PcmVad(threshold=500).is_speech(b"\x00\x00" * 320)
    assert not PcmVad(threshold=500).is_speech(b"\xff\x7f\x00")
    assert pcm_duration_seconds(b"\x00\x00" * 16000) == 1.0


def test_home_assistant_is_disabled_without_configuration() -> None:
    result = HomeAssistantClient().toggle_light("light.office", "on")
    assert result["success"] is False
    assert result["error"] == "NOT_CONFIGURED"


def test_home_assistant_posts_to_service() -> None:
    response = Mock(status_code=200)
    response.raise_for_status.return_value = None
    with patch("core.smart_home.requests.post", return_value=response) as post:
        result = HomeAssistantClient("http://ha.local", "secret").toggle_light(
            "light.office", "off"
        )
    assert result["success"] is True
    post.assert_called_once_with(
        "http://ha.local/api/services/light/turn_off",
        headers={"Authorization": "Bearer secret"},
        json={"entity_id": "light.office"},
        timeout=5.0, allow_redirects=False,
    )


def test_audio_websocket_reports_speech_activity() -> None:
    with TestClient(app) as client:
        with client.websocket_connect("/agent/audio") as websocket:
            websocket.send_bytes(b"\xff\x7f" * 320)
            event = websocket.receive_json()
            assert event["event"] == "speech_activity"
            assert event["speech"] is True
            websocket.send_text("stop")
            assert websocket.receive_json()["event"] == "stopped"
