"""Offline recognition and delivery invariants. No desktop, microphone or model weights."""

import json
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from core.speech import first_spoken_sentence
from voice import commands, live, stt, whisper_stt
from voice.context import PilotContext, button_words

SILENCE = bytes(live.SAMPLES * 2)
TONE = np.tile(np.array([-1100, 1100], dtype="<i2"), live.SAMPLES // 2).tobytes()


def fake_recognition(monkeypatch, text="monday battery", confidence=.97):
    monkeypatch.delenv("MONDAY_VOICE_SILENCE_MS", raising=False)
    monkeypatch.setattr(stt, "vosk_available", lambda: True)
    decoder = Mock()
    decoder.AcceptWaveform.return_value = False
    decoder.PartialResult.return_value = json.dumps({"partial": text})
    decoder.FinalResult.return_value = json.dumps({
        "text": text, "result": [{"word": word, "conf": confidence} for word in text.split()]})
    monkeypatch.setattr(stt, "new_decoder", lambda: decoder)
    monkeypatch.setattr(whisper_stt, "load", lambda: object())
    checked = Mock(return_value="full transcript")
    monkeypatch.setattr(whisper_stt, "candidate", checked)
    return decoder, checked


def replay(session):
    return [event for block in [TONE] * 12 + [SILENCE] * 12
            if (event := session.feed(block)) and event["type"] == "final"]


def test_fast_path_needs_final_words_and_honors_a_fixed_pause(monkeypatch):
    decoder, checked = fake_recognition(monkeypatch)
    event, = replay(live.Utterances())
    assert (event["text"], event["path"], event["pause_ms"]) == ("monday battery", "fast", 320)
    decoder.SetWords.assert_called_with(True)
    event, = replay(live.Utterances(pause=440))
    assert event["pause_ms"] == 440
    checked.assert_not_called()
    decoder.FinalResult.return_value = '{"text":"monday battery"}'
    assert replay(live.Utterances())[0]["path"] == "whisper"
    decoder, _ = fake_recognition(monkeypatch, confidence=.6)
    assert replay(live.Utterances())[0]["path"] == "whisper"


@pytest.mark.parametrize("phrase", ["yes", "monday approve", "monday close this tab", "no", "pilot mode",
                                    "monday pilot mode", "monday click send", "monday do not open notepad",
                                    "monday type open chrome", "monday violet mode", "monday delete it"])
def test_never_accelerate_ambiguous_or_consequential_commands(phrase):
    assert not commands.fast_command(phrase, True)


def test_unaddressed_commands_need_active_pilot(monkeypatch):
    fake_recognition(monkeypatch, "open a new tab")
    context = PilotContext()
    state = SimpleNamespace(active=True, token="token")
    context.binding = (state, "token")
    assert replay(live.Utterances(context=context))[0]["path"] == "fast"
    state.token = "replacement"
    assert replay(live.Utterances(context=context))[0]["path"] == "whisper"


def test_partial_or_conflicting_segment_cannot_take_shortcut(monkeypatch):
    decoder, _ = fake_recognition(monkeypatch)
    decoder.PartialResult.return_value = '{"partial": "monday something"}'
    assert replay(live.Utterances())[0]["path"] == "whisper"
    decoder, _ = fake_recognition(monkeypatch)
    decoder.AcceptWaveform.side_effect = [True] + [False] * 32
    decoder.Result.return_value = '{"text":"do not"}'
    assert replay(live.Utterances())[0]["path"] == "whisper"


def test_drain_microphone_during_slow_decode_and_deliver_finals_in_order(monkeypatch):
    decoder, checked = fake_recognition(monkeypatch, "monday explain rain")
    started, resume = Event(), Event()

    def wait(*args, **kwargs):
        started.set()
        assert resume.wait(2)
        return "first request"

    checked.side_effect = wait
    results = []

    def capture(stop):
        yield from [TONE] * 12 + [SILENCE] * 12
        assert started.wait(2)
        decoder.PartialResult.return_value = '{"partial":"monday battery"}'
        decoder.FinalResult.return_value = json.dumps({"text": "monday battery", "result": [
            {"word": "monday", "conf": 1}, {"word": "battery", "conf": 1}]})
        yield from [TONE] * 12 + [SILENCE] * 12
        assert not any(e["type"] == "final" for e in results)
        resume.set()

    live.listen(Event(), results.append, source=capture)
    assert [e["text"] for e in results if e["type"] == "final"] == ["first request", "monday battery"]
    checked.assert_called_once()


def test_resume_after_a_short_pause_invalidates_speculative_text(monkeypatch):
    _, checked = fake_recognition(monkeypatch, "monday explain rain")
    checked.side_effect = lambda model, audio, **kw: "complete" if audio.count(TONE) == 24 else "stale"
    events = []
    source = [TONE] * 12 + [SILENCE] * 6 + [TONE] * 12 + [SILENCE] * 12
    live.listen(Event(), events.append, source=lambda stop: source)
    assert [e["text"] for e in events if e["type"] == "final"] == ["complete"]


def test_stop_while_decoding_drops_pending_results(monkeypatch):
    _, checked = fake_recognition(monkeypatch, "monday what is rain")
    resume = Event()
    checked.side_effect = lambda *a, **kw: resume.wait(2) and "late"
    events = []

    def source(stop):
        yield from [TONE] * 12 + [SILENCE] * 12
        stop.set()

    try:
        live.listen(Event(), events.append, source=source)
        assert not live.MIC_LOCK.locked()
        assert not any(e["type"] == "final" for e in events)
    finally:
        resume.set()


def test_filter_rejects_low_rumble_without_erasing_voice_frequencies():
    def ratio(frequency):
        reduce_noise = live.rumble_filter()
        signal = 4000 * np.sin(2 * np.pi * frequency * np.arange(live.SAMPLES) / 16000)
        raw = signal.astype("<i2").tobytes()
        reduce_noise(raw)
        return live.level(reduce_noise(raw)) / live.level(raw)

    assert ratio(50) < .2 and ratio(500) > .98


@pytest.mark.parametrize("phrase, intent", [
    ("मंडे नया टैब खोलो", "Monday open a new tab"), ("मंडे अभी कितने बजे हैं", "Monday what time is it"),
    ("मंडे पायलट मोड चालू करो", "Monday Pilot mode"), ("क्रोम खोलो", "open chrome"),
    ("Monday, settings pe click karo", "Monday click settings"), ("yeh tab band karo", "close this tab"),
    ("पायलट मोड बंद करो", "Pilot off"), ("neeche scroll karo", "scroll down"),
    ("Monday, type naya tab kholo", "Monday, type naya tab kholo"),
    ("क्रोम मत खोलो", "क्रोम मत खोलो"), ("सोमवार", "सोमवार"), ("हाँ", "हाँ"),
])
def test_hinglish_aliases_only_cover_complete_commands(phrase, intent):
    assert commands.normalize(phrase, "hi-IN") == intent


def test_missing_multilingual_weights_never_fall_back_to_english_or_remote(monkeypatch):
    monkeypatch.setattr(whisper_stt, "load", lambda *args: None)
    events, capture = [], Mock()
    live.listen(Event(), events.append, source=capture, language="hi-IN")
    assert events[0]["code"] == "NO_MODEL"
    capture.assert_not_called()
    with pytest.raises(ValueError):
        live.stream_options('{"command":"start","language":"arbitrary"}')


def test_only_known_visible_buttons_are_eligible_for_recognition():
    def item(label, kind="Button", password=False):
        return SimpleNamespace(type=kind, name=label, password=password)
    assert button_words([item("Downloads"), item("Home", "Edit"), item("Search", password=True),
                         item("Secret document"), item("Downloads"), item("Settings", "MenuItem"),
                         item("approve"), item("yes")]) == ("downloads", "settings")


def test_streaming_speech_grows_only_after_complete_sentences():
    first = "A stack returns the last item first."
    second = "A queue returns the first item first."
    assert first_spoken_sentence(first + " A", cumulative=True) == first[:-1]
    assert first_spoken_sentence(first + " " + second + " Next", cumulative=True) == first + " " + second[:-1]
    assert not first_spoken_sentence(first + " <markup>", cumulative=True)


@pytest.mark.parametrize("free, constrained, expected", [
    ("मंडी नया टैब खोलो", "मंडे नया टैब खोलो", "Monday open a new tab"),
    ("सेटिंग्स पर क्लिक करो", "सेटिंग्स पे क्लिक करो", "click settings"),
    ("ये टैब बंद करो", "टैब बंद करो", "close this tab"),
    ("नया टैब मत खोलो", "नया टैब खोलो", ""),
    ("क्रोम खोलो", "[unk] खोलो", ""),
    ("बंद करो", "टैब बंद करो", ""),
    ("हाँ", "हाँ", ""),
    ("मंडी पायलट मोड चालू करो", "मंडे पायलट मोड चालू करो", ""),
])
def test_hindi_grammar_never_acts_on_its_own(free, constrained, expected):
    assert commands.hindi_consensus(free, constrained) == expected


def test_native_pilot_needs_independent_corroboration():
    free = "मंडी पायलट मोड चालू करो"
    prompt = "मंडे पायलट मोड चालू करो"
    confirmed = "मंदे, पायलट, मोड, चालू, करो"
    assert commands.hindi_pilot(free, prompt, confirmed) == "Monday Pilot mode"
    assert not commands.hindi_pilot(free, prompt, "पायलट मोड")
    assert not commands.hindi_pilot(free, prompt, "मंदे पायलट मोड चालू मत करो")
    assert not commands.hindi_pilot("मंडे वायलेट मोड", prompt, confirmed)


@pytest.mark.parametrize("transcript", ["Monday, Notepad, Calculator", "अदे अदे अदे अदे अदे", "、、、"])
def test_discard_prompt_fragments_and_repetitive_hallucinations(transcript):
    segment = SimpleNamespace(text=transcript, avg_logprob=-.2, no_speech_prob=.1)
    model = Mock()
    model.transcribe.return_value = [segment], None
    assert not whisper_stt.recognize(model, TONE * 8)


def test_indian_english_uses_its_acoustic_model_and_preserves_english_dictation(tmp_path, monkeypatch):
    decoder, _ = fake_recognition(monkeypatch)
    acoustic = tmp_path / "am"
    acoustic.mkdir()
    (acoustic / "final.mdl").touch()
    monkeypatch.setenv("MONDAY_VOSK_EN_IN", str(tmp_path))
    make = Mock(return_value=decoder)
    monkeypatch.setattr(stt, "new_decoder", make)
    session = live.Utterances(language="en-IN")
    make.assert_called_once_with(path=str(tmp_path))
    assert session.language == "en-IN"
    assert commands.normalize("type open a new tap", "en-IN") == "type open a new tap"
    assert commands.normalize("Monday, open a new tap", "en-IN") == "Monday open a new tab"


def test_only_authenticated_pilot_can_supply_hints(monkeypatch):
    from fastapi.testclient import TestClient
    from api import main

    state = SimpleNamespace(active=True, token="b" * 32)
    planner = Mock()
    monkeypatch.setattr(main, "get_planner", lambda: planner)
    context = []
    ready = Event()

    def listen(stop, publish, **options):
        context.append(options["context"])
        assert not context[0].active()
        publish({"type": "ready"})
        ready.wait(4)
        publish({"type": "complete"})

    monkeypatch.setattr(live, "listen", listen)
    client = TestClient(main.app, base_url="http://127.0.0.1:8384")
    client.cookies.set("monday_session", "a" * 64)
    bound = Event()

    def bind(session_id, token):
        bound.set()
        return SimpleNamespace(pilot=state)

    planner.pilot_console.side_effect = bind
    with client.websocket_connect("ws://127.0.0.1:8384/agent/voice/live",
                                  headers={"origin": "http://127.0.0.1:8384"}) as ws:
        ws.send_json({"command": "start", "language": "en-IN"})
        assert ws.receive_json()["type"] == "ready"
        ws.send_json({"conversation_id": "chat", "pilot_session": state.token})
        assert bound.wait(3)
        ready.set()
        assert ws.receive_json()["type"] == "complete"
    planner.pilot_console.assert_called_once_with("a" * 64 + "chat", state.token)
    assert context[0].active()
    state.active = False
    assert not context[0].active()


def test_local_answer_stream_delivers_each_complete_prefix_only_once(monkeypatch):
    from fastapi.testclient import TestClient
    from api import main

    monkeypatch.setenv("MONDAY_INTELLIGENCE", "on")
    first = "A queue serves the earliest arrival first."
    second = "A stack serves the latest arrival first."

    def process(command, on_event, **kwargs):
        on_event("consulting_model", {})
        for token in [first, " A", " stack", second[7:], " Next", " example"]:
            on_event("token", {"text": token})
        on_event("consulting_remote", {})
        on_event("token", {"text": ". A different answer."})
        return {"success": True}

    monkeypatch.setattr(main, "get_planner", lambda: SimpleNamespace(process_command=process))
    response = TestClient(main.app).post("/agent/stream", json={"command": "Explain queues and stacks"})
    frames = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    assert [event["speech"] for event in frames if "speech" in event] == [first[:-1], first + " " + second[:-1]]


def test_stream_bold_opening_without_speaking_unfinished_markup_or_code():
    from core.speech import to_speech
    first = "**What is Artificial Intelligence (AI)?**"
    second = "Computers can learn from examples."
    prefix = first + "\n\n" + second + " Next"
    spoken = first_spoken_sentence(prefix, cumulative=True)
    assert spoken == "What is Artificial Intelligence (AI)? " + second[:-1]
    assert to_speech(prefix).startswith(spoken)
    assert not first_spoken_sentence(first[:-1] + " Next", cumulative=True)
    assert not first_spoken_sentence(first + "\nhttps://example.org", cumulative=True)
    assert not first_spoken_sentence(first + "\n" + chr(96) * 3 + "python", cumulative=True)
