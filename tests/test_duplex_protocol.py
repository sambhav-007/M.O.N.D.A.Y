from api.duplex import DuplexSession
from fastapi.testclient import TestClient

from api.main import app


def test_duplex_accepts_audio_frames_and_tracks_duration() -> None:
    session = DuplexSession()
    result = session.audio(b"\xff\x7f" * 320)
    assert result["event"] == "speech_activity"
    assert result["speech"] is True
    assert result["duration_seconds"] == 0.02


def test_duplex_decodes_frames_and_filters_context() -> None:
    session = DuplexSession()
    assert session.frame("data:image/jpeg;base64,aGVsbG8=")["bytes"] == 5
    result = session.update_context({
        "active_window": {"title": "Editor"},
        "display_layout": {"width": 1920},
        "secret": "discarded",
    })
    assert "secret" not in result["context"]
    assert result["context"]["active_window"]["title"] == "Editor"


def test_duplex_rejects_bad_frames() -> None:
    assert DuplexSession().frame("not-base64")["error"] == "INVALID_FRAME"


def test_duplex_rejects_oversized_audio_frame() -> None:
    from fastapi.testclient import TestClient
    from api.main import app

    with TestClient(app) as client:
        with client.websocket_connect("/agent/duplex") as websocket:
            websocket.send_bytes(b"\x00" * (256 * 1024 + 1))
            assert websocket.receive_json()["error"] == "AUDIO_FRAME_TOO_LARGE"


def test_duplex_executes_a_context_aware_command() -> None:
    with TestClient(app) as client:
        with client.websocket_connect("/agent/duplex") as websocket:
            websocket.send_json({
                "type": "context",
                "data": {"active_window": {"title": "Python editor"}},
            })
            assert websocket.receive_json()["event"] == "context_updated"
            websocket.send_json({"type": "command", "command": "what time is it"})
            assert websocket.receive_json()["event"] == "command_started"
            result = websocket.receive_json()
            assert result["event"] == "result"
            assert result["data"]["execution_result"]["success"] is True