"""Exercise the local command pass with fake PCM, no microphone, network or weights."""
import json
import sys
import threading
from importlib.machinery import ModuleSpec
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from voice import live, stt, whisper_stt

FRAME = np.tile(np.array([-1200, 1200], dtype="<i2"), live.SAMPLES // 2).tobytes()
AUDIO = FRAME * 10
SILENCE = bytes(len(FRAME))


def segments(text, probability=-.15, no_speech=.01):
    return [SimpleNamespace(text=text, avg_logprob=probability, no_speech_prob=no_speech)], None


def model(*texts):
    return Mock(transcribe=Mock(side_effect=[segments(text) for text in texts]))


def test_wrong_preview_cannot_override_an_independently_confirmed_command():
    whisper = model("Monday, Pilot mode.", "Monday, pilot mode.")
    result = whisper_stt.command(whisper, AUDIO, "monday violet mode")
    assert result == "Monday, Pilot mode"
    a, b = whisper.transcribe.call_args_list
    assert a.kwargs["beam_size"] == 5 and a.kwargs["vad_filter"]
    assert "Pilot mode" in a.kwargs["initial_prompt"]
    assert b.kwargs["initial_prompt"] is None
    assert np.array_equal(a.args[0], b.args[0])
    assert not a.kwargs["condition_on_previous_text"]


@pytest.mark.parametrize("hinted,neutral,preview,expected", [
    ("Pilot mode.", "Violet mode.", "violet mode", "Violet mode"),
    ("Monday, Pilot mode.", "Monday, violet mode.", "monday violent mode", ""),
    ("Pilot mode.", "Violet mode.", "", ""),
    ("Pilot likes to paint.", "Violet likes to paint.", "violet likes to paint", "Violet likes to paint"),
    ("Monday enable Pilot mode.", "Monday, private mode.", "monday violet mode", ""),
    ("Open Pilot mode.", "Open violet mode.", "open violent mode", ""),
])
def test_conflicts_do_not_activate_pilot(hinted, neutral, preview, expected):
    assert whisper_stt.command(model(hinted, neutral), AUDIO, preview) == expected


def test_an_ordinary_request_needs_only_one_final_pass():
    whisper = model("Monday, remind me to call Sam at 5.")
    assert whisper_stt.command(whisper, AUDIO, "monday remind me to call sammy five") == (
        "Monday, remind me to call Sam at 5"
    )
    whisper.transcribe.assert_called_once()


def test_digital_silence_and_unreliable_candidates_are_never_commands():
    whisper = Mock()
    assert not whisper_stt.recognize(whisper, SILENCE * 20)
    whisper.transcribe.assert_not_called()
    for candidate in (segments("Monday, Pilot mode.", no_speech=.96),
                      segments("Monday, Pilot mode.", probability=-1.5),
                      segments("[Music] Monday"), segments(whisper_stt.HINTS)):
        whisper.transcribe.return_value = candidate
        assert not whisper_stt.recognize(whisper, AUDIO)


def test_live_stream_uses_original_audio_and_emits_only_the_checked_final(monkeypatch):
    whisper = model("Monday, Pilot mode.", "Monday, pilot mode.")
    monkeypatch.setattr(whisper_stt, "load", lambda: whisper)
    monkeypatch.setattr(stt, "vosk_available", lambda: True)
    decoder = Mock()
    decoder.AcceptWaveform.return_value = False
    decoder.PartialResult.return_value = json.dumps({"partial": "monday violet"})
    decoder.FinalResult.return_value = json.dumps({"text": "monday violet mode"})
    monkeypatch.setattr(stt, "new_decoder", lambda: decoder)
    events = []
    pcm = [SILENCE] * 3 + [FRAME] * 10 + [SILENCE] * 11
    live.listen(threading.Event(), events.append, source=lambda stop: pcm, pause=440)
    assert events[0]["engine"] == "whisper"
    assert any(e.get("text") == "monday violet" for e in events)
    assert [e["text"] for e in events if e["type"] == "final"] == ["Monday, Pilot mode"]
    assert len(whisper.transcribe.call_args.args[0]) == live.SAMPLES * len(pcm)
    assert not live.MIC_LOCK.locked()


def test_push_to_talk_works_with_whisper_alone_and_finishes_after_timeout(monkeypatch):
    from agents.voice_agent import VoiceAgent
    whisper = model("Open Notepad.")
    monkeypatch.setattr(whisper_stt, "load", lambda: whisper)
    monkeypatch.setattr(stt, "vosk_available", lambda: False)
    pcm = [SILENCE] * 18 + [FRAME] * 10 + [SILENCE] * 11
    monkeypatch.setattr(live, "microphone_frames", lambda stop: iter(pcm))
    result = VoiceAgent().listen(timeout_seconds=1, pause=440)
    assert result["engine"] == "whisper" and result["offline"]
    assert result["transcript"] == "Open Notepad"


def test_runtime_only_loads_a_complete_local_model_once(tmp_path, monkeypatch):
    monkeypatch.setenv("MONDAY_WHISPER_MODEL", str(tmp_path))
    monkeypatch.setenv("MONDAY_STT", "auto")
    fake = Mock()
    fake.__spec__ = ModuleSpec("faster_whisper", loader=None)
    monkeypatch.setattr(whisper_stt, "_loaded", None)
    monkeypatch.setattr(whisper_stt, "_model", None)
    monkeypatch.setitem(sys.modules, "faster_whisper", fake)
    assert whisper_stt.load() is None
    for name in whisper_stt.CHECKSUMS:
        (tmp_path / name).write_bytes(b"test")
    assert whisper_stt.load() is whisper_stt.load() is fake.WhisperModel.return_value
    fake.WhisperModel.assert_called_once()
    assert fake.WhisperModel.call_args.kwargs["local_files_only"]
    monkeypatch.setenv("MONDAY_STT", "vosk")
    assert whisper_stt.load() is None


def test_english_prefers_the_more_accurate_model_and_falls_back_to_base(tmp_path, monkeypatch):
    small = tmp_path / "small"
    base = tmp_path / "base"
    monkeypatch.setattr(whisper_stt, "DEFAULT", small)
    monkeypatch.setattr(whisper_stt, "BASE", base)
    monkeypatch.delenv("MONDAY_WHISPER_MODEL", raising=False)
    for folder in (small, base):
        folder.mkdir()
        for name in whisper_stt.CHECKSUMS:
            (folder / name).touch()

    assert whisper_stt.model_path() == small
    (small / "model.bin").unlink()
    assert whisper_stt.model_path() == base
