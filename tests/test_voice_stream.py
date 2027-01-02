"""Local speech, using in-memory PCM and a fake decoder. Never opens a microphone."""
import json
import sys
import threading
from unittest.mock import Mock

import numpy as np
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from voice import live, stt


def sound(amplitude):
    return np.tile(np.array([-amplitude, amplitude], dtype="<i2"), live.SAMPLES // 2).tobytes()


QUIET = sound(0)
VOICE = sound(1000)


def decoder():
    return Mock(**{
        "AcceptWaveform.return_value": False,
        "PartialResult.return_value": json.dumps({"partial": "monday"}),
        "FinalResult.return_value": json.dumps({"text": "monday battery"}),
    })


def test_pause_ends_utterance_without_polling_or_consuming_the_next(monkeypatch):
    monkeypatch.setenv("MONDAY_VOICE_SILENCE_MS", "440")
    recognizer = decoder()
    session = live.Utterances(recognizer)
    frames = [QUIET] * 25 + ([VOICE] * 6 + [QUIET] * 11) * 2
    events = [(i, event["type"]) for i, pcm in enumerate(frames) if (event := session.feed(pcm))]
    assert events == [(28, "partial"), (41, "final"), (45, "partial"), (58, "final")]
    assert recognizer.AcceptWaveform.call_args_list[0].args[0] == QUIET * 9 + VOICE
    assert session.frames == 0


def test_sustained_background_and_soft_voice_after_silence():
    session = live.Utterances(decoder())
    for _ in range(60):
        session.feed(sound(300))
    assert not session.frames
    for _ in range(60):
        session.feed(QUIET)
    session.feed(sound(100))
    assert session.frames == 1


def test_mic_readiness_exclusivity_and_release():
    events = []
    stop = threading.Event()

    def frames(_):
        assert not events
        live.listen(stop, events.append, source=Mock(), decoder=decoder())
        yield VOICE
        stop.set()
        yield VOICE

    live.listen(stop, events.append, source=frames, decoder=decoder())
    assert events[0]["code"] == "BUSY"
    assert events[1]["type"] == "ready"
    assert not live.MIC_LOCK.locked()


def test_no_model_no_microphone_or_network(monkeypatch):
    monkeypatch.setenv("MONDAY_STT", "vosk")
    monkeypatch.setattr(stt, "vosk_available", lambda: False)
    source = Mock()
    events = []
    live.listen(threading.Event(), events.append, source=source)
    assert events[0]["code"] == "NO_MODEL"
    source.assert_not_called()
    assert not live.MIC_LOCK.locked()


def test_model_shared_but_decoders_are_independent(monkeypatch):
    fake = Mock(KaldiRecognizer=Mock(side_effect=[object(), object()]))
    monkeypatch.setitem(sys.modules, "vosk", fake)
    monkeypatch.setattr(stt, "_model", None)
    monkeypatch.setattr(stt, "_loaded_path", None)
    assert stt.new_decoder() is not stt.new_decoder()
    fake.Model.assert_called_once_with(stt.VOSK_MODEL)


def test_push_to_talk_stops_at_first_pause(monkeypatch):
    from agents.voice_agent import VoiceAgent
    monkeypatch.setenv("MONDAY_VOICE_SILENCE_MS", "440")
    monkeypatch.setattr(stt, "vosk_available", lambda: True)
    monkeypatch.setattr(stt, "new_decoder", decoder)

    def frames(stop):
        yield from [VOICE] * 8 + [QUIET] * 11
        pytest.fail("recording continued after a complete request")

    monkeypatch.setattr(live, "microphone_frames", frames)
    result = VoiceAgent().listen(timeout_seconds=6, engine="vosk")
    assert result["transcript"] == "monday battery" and result["offline"]
    assert not live.MIC_LOCK.locked()


def test_loopback_stream_rejects_foreign_origins_and_stops_on_close(monkeypatch):
    from api.main import app
    finished = threading.Event()

    def fake(stop, publish):
        publish({"type": "ready"})
        publish({"type": "final", "text": "monday"})
        if stop.wait(3):
            finished.set()

    listener = Mock(side_effect=fake)
    monkeypatch.setattr(live, "listen", listener)
    client = TestClient(app, base_url="http://127.0.0.1:8384")
    url = "ws://127.0.0.1:8384/agent/voice/live"
    for origin in ("https://outside.invalid", "http://127.0.0.1:9999"):
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(url, headers={"origin": origin}):
                pytest.fail("Accepted an external origin")
    with client.websocket_connect(url, headers={"origin": "http://127.0.0.1:8384"}) as ws:
        listener.assert_not_called()
        ws.send_text("start")
        assert ws.receive_json()["type"] == "ready"
        assert ws.receive_json()["text"] == "monday"
    assert finished.wait(2)
    listener.assert_called_once()


def test_only_complete_plain_sentences_are_offered_early():
    from core.speech import first_spoken_sentence

    opening = "A queue is first in first out."
    assert first_spoken_sentence(opening + " A stack") == opening[:-1]
    assert not first_spoken_sentence(opening)
    assert not first_spoken_sentence("```python\n# a code snippet. Other")
    assert not first_spoken_sentence("This appears in the text by Dr. Miller.")


def test_meter_only_uses_selected_device_and_never_decodes(monkeypatch):
    no_model = Mock(side_effect=AssertionError("Test mode must not load any recognizer"))
    monkeypatch.setattr(stt, "new_decoder", no_model)
    monkeypatch.setattr(stt, "vosk_available", no_model)
    key = "a" * 24
    source = Mock(return_value=iter([sound(1500)] * 201))
    stop = threading.Event()
    events = []
    live.listen(stop, events.append, source=source,
                **live.stream_options(json.dumps({"command": "test", "device": key})))
    source.assert_called_once_with(stop, device=key)
    assert events[0] == {"type": "ready", "engine": "meter"}
    assert events[-1] == {"type": "complete", "peak": 50}
    assert all(e["type"] == "meter" for e in events[1:-1])
    assert next(source.return_value) == sound(1500)
    no_model.assert_not_called()
    assert not live.MIC_LOCK.locked()


@pytest.mark.parametrize("data", ["stop", "[]", '{"command":"play"}', '{"command":"start","pause":1}',
                                   '{"command":"test","device":true}', '{"command":"start","pause":"500"}'])
def test_invalid_settings_never_start_capture(data):
    with pytest.raises(ValueError):
        live.stream_options(data)


def test_pause_setting_is_specific_to_stream(monkeypatch):
    monkeypatch.setenv("MONDAY_VOICE_SILENCE_MS", "440")
    params = live.stream_options('{"command":"start","pause":680}')
    assert live.Utterances(decoder(), pause=params["pause"]).end_after == 680
    assert live.Utterances(decoder()).end_after == 440


def test_input_catalog_never_opens_a_device_and_survives_reordering(monkeypatch):
    audio = Mock()
    audio.default.device = [1, 0]
    audio.query_hostapis.return_value = [{"name": "MME"}]
    devices = [dict(name=name, max_input_channels=count, hostapi=0, default_samplerate=8000)
               for name, count in [("Speaker", 0), ("Main", 1), ("USB", 2)]]
    audio.query_devices.return_value = devices
    monkeypatch.setitem(sys.modules, "sounddevice", audio)
    from api.main import app
    client = TestClient(app)
    assert client.get("/agent/voice/devices", headers={"origin": "https://outside.invalid"}).status_code == 403
    data = client.get("/agent/voice/devices").json()
    assert [item["name"] for item in data["inputs"]] == ["Main", "USB"]
    assert data["inputs"][1]["sample_rate"] == 8000
    key = data["inputs"][1]["key"]
    assert live.input_device(key) == 2
    devices.reverse()
    assert live.input_device(key) == 0
    devices.pop(0)
    with pytest.raises(live.VoiceError, match="unavailable"):
        live.input_device(key)
    audio.RawInputStream.assert_not_called()


def test_local_neural_voice_audio_is_loopback_only_and_cleans_up(monkeypatch, tmp_path):
    from pathlib import Path

    from api import main
    from voice import tts

    monkeypatch.setattr(main, "STAGING_DIR", tmp_path)
    monkeypatch.setattr(tts, "available_engine", lambda: "piper")

    def synthesize(text, output):
        Path(output).write_bytes(b"RIFF")
        return tts.Spoken(ok=True, engine="piper", path=str(output))

    monkeypatch.setattr(tts, "synthesize", synthesize)
    monkeypatch.setattr(tts, "iter_pcm_chunks", lambda path: iter([Path(path).read_bytes()]))
    client = TestClient(main.app, base_url="http://127.0.0.1:8390")
    assert client.get("/agent/voice/engine").json() == {"engine": "piper"}
    denied = client.post("/agent/voice/audio", json={"text": "hello"},
                         headers={"origin": "https://outside.invalid"})
    assert denied.status_code == 403
    response = client.post("/agent/voice/audio", json={"text": "hello"})
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/wav"
    assert response.content == b"RIFF"
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("rate,channels", [(8000, 1), (16000, 1), (44100, 1), (48000, 2)])
def test_native_input_rates_preserve_pitch_length_and_level(rate, channels):
    count = rate * live.FRAME_MS // 1000
    tone = 5000 * np.sin(2 * np.pi * 500 * np.arange(count) / rate)
    block = np.repeat(tone.astype("<i2"), channels).tobytes()
    converted = live.frame_converter(rate, channels)(block)
    assert len(converted) == live.SAMPLES * 2
    assert 3400 < live.level(converted) < 3700
    spectrum = np.fft.rfft(np.frombuffer(converted, dtype="<i2"))
    assert np.abs(spectrum).argmax() * stt.SAMPLE_RATE / live.SAMPLES == 500


def test_driver_requiring_native_stereo_falls_back_without_switching_device():
    class DriverError(Exception):
        pass

    driver = Mock(PortAudioError=DriverError)
    driver.query_devices.return_value = {"default_samplerate": 48000, "max_input_channels": 2}
    driver.check_input_settings.side_effect = [DriverError, DriverError, None]
    assert live.input_format(driver, 9) == (48000, 2)
    assert all(call.kwargs["device"] == 9 for call in driver.check_input_settings.call_args_list)
