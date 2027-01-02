"""Deterministic capture tests without access to a real microphone."""
import sys
from types import SimpleNamespace

import pytest

from core.planner import MasterPlanner


@pytest.fixture
def mic(tmp_path, monkeypatch):
    events = []

    class Stream:
        def __init__(self, **kwargs):
            self.callback = kwargs["callback"]

        def start(self):
            events.append("start")
            self.callback(b"\0\1" * 16000, 16000, None, False)

        def stop(self):
            events.append("stop")

        def close(self):
            events.append("close")

    monkeypatch.setitem(sys.modules, "sounddevice", SimpleNamespace(RawInputStream=Stream))
    monkeypatch.setattr("core.config.STAGING_DIR", tmp_path)
    monkeypatch.setattr("voice.whisper_stt.load", lambda: object())
    monkeypatch.setattr("voice.whisper_stt.recognize",
                        lambda model, pcm, **kw: f"Discussed the schedule with {len(pcm)} bytes.")
    planner = MasterPlanner()
    planner.enable_voice = False

    def ask(cmd, sid="owner"):
        return planner.process_command(cmd, session_id=sid)["execution_result"]

    return ask, events


@pytest.mark.no_write_autoconfirm
def test_recording_is_private_and_ephemeral(mic, tmp_path):
    ask, events = mic
    prompt = ask("start meeting recording")
    assert prompt["awaiting_write_approval"] and "consent" in prompt["message"]
    assert not events
    assert ask("yes")["recording"]
    assert not ask("stop meeting recording", "other")["success"]
    assert events == ["start"]
    result = ask("stop meeting recording")
    assert "32000 bytes" in result["summary"]
    assert events == ["start", "stop", "close"]
    assert not list(tmp_path.glob("*.wav"))


@pytest.mark.no_write_autoconfirm
@pytest.mark.parametrize("stop", ["discard meeting recording", "/stop", "stop meeting recording"])
def test_retention_and_discard(mic, tmp_path, stop):
    ask, events = mic
    prompt = ask("start meeting recording and keep audio")
    assert "save the WAV" in prompt["message"]
    assert ask("yes")["recording"]
    result = ask(stop)
    assert result["success"]
    assert events == ["start", "stop", "close"]
    keep = stop == "stop meeting recording"
    assert len(list(tmp_path.glob("*.wav"))) == int(keep)
    assert ("recording_path" in result) == keep
