"""
Phase 7 — the backend can speak, and hear, without the network.

Two seams, `voice/tts.py` and `voice/stt.py`, each with the same obligation:
**say which engine did it.** "MONDAY has a voice" is not a useful claim when
there are three possible sources and two are usually absent, and neither is
"MONDAY heard you" when one recogniser is on this machine and the other is a
Google endpoint.

The tests here run with synthesis faked (see `no_audio_output` in `conftest.py`)
because a suite that drives a sound card is slow and audible — that fixture
exists because this change made the run go from 68 seconds to 482 before it was
added. The engines are exercised for real in the round-trip test at the bottom,
which is skipped unless both are actually installed.
"""

from __future__ import annotations

import sys
import wave
from pathlib import Path
from types import ModuleType

import pytest

from agents.voice_agent import VoiceAgent
from voice import stt, tts


# ── Which engine, and never a claim without one ──────────────────────────────
@pytest.mark.real_audio
def test_no_engine_is_reported_as_unavailable_not_as_silence(monkeypatch, tmp_path):
    """The failure `MondayVoiceModel.synthesize_speech` used to get wrong.

    It returned `success: True` when gTTS had raised *and* pyttsx3 was absent,
    so it reported speech when no audio existed anywhere.
    """
    monkeypatch.setattr(tts, "available_engine", lambda: "")
    result = tts.synthesize("hello", tmp_path / "out.wav")
    assert result.ok is False
    assert result.error == "TTS_UNAVAILABLE"
    assert "install" in result.detail.lower()


@pytest.mark.real_audio
def test_empty_text_is_refused_before_any_engine_is_started(tmp_path):
    assert tts.synthesize("   ", tmp_path / "out.wav").error == "EMPTY_TEXT"


def test_synthesis_can_be_switched_off_entirely(monkeypatch):
    """`MONDAY_TTS=off` exists because the desktop UI speaks in the browser."""
    monkeypatch.setenv("MONDAY_TTS", "off")
    assert tts.available_engine() == ""


def test_humanize_text_adds_pauses_without_status_symbols():
    assert tts.humanize_text("✓ Ready: CPU 12%; RAM 40%") == "Ready. CPU 12%. RAM 40%"


def test_sapi_prefers_a_male_voice_at_a_calm_rate(monkeypatch, tmp_path):
    class _Voice:
        def __init__(self, name, voice_id):
            self.name = name
            self.id = voice_id

    class _Engine:
        def __init__(self):
            self.properties = {}

        def getProperty(self, name):
            return [_Voice("Microsoft Zira Desktop", "zira"),
                    _Voice("Microsoft David Desktop", "david")] if name == "voices" else None

        def setProperty(self, name, value):
            self.properties[name] = value

        def save_to_file(self, text, path):
            Path(path).write_bytes(b"wav")

        def runAndWait(self):
            pass

    pyttsx3 = pytest.importorskip("pyttsx3")
    engine = _Engine()
    monkeypatch.setattr(pyttsx3, "init", lambda: engine)
    monkeypatch.delenv("MONDAY_TTS_RATE", raising=False)
    result = tts._sapi5("hello", tmp_path / "voice.wav")
    assert result.ok
    assert engine.properties["voice"] == "david"
    assert engine.properties["rate"] == 154


@pytest.mark.real_audio
def test_piper_uses_gentler_slightly_slower_pacing(monkeypatch, tmp_path):
    observed = {}

    class _SynthesisConfig:
        def __init__(self, length_scale=None):
            self.length_scale = length_scale

    class _Voice:
        @classmethod
        def load(cls, _path):
            return cls()

        def synthesize_wav(self, _text, wav, config):
            observed["length_scale"] = config.length_scale
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(22050)
            wav.writeframes(b"\x00\x00")

    piper = ModuleType("piper")
    piper.__path__ = []
    piper.PiperVoice = _Voice
    config = ModuleType("piper.config")
    config.SynthesisConfig = _SynthesisConfig
    monkeypatch.setitem(sys.modules, "piper", piper)
    monkeypatch.setitem(sys.modules, "piper.config", config)
    monkeypatch.setattr(tts, "available_engine", lambda: "piper")
    monkeypatch.setattr(tts, "configured_piper_voice", lambda: str(tmp_path / "joe.onnx"))

    result = tts.synthesize("Hello there.", tmp_path / "voice.wav")

    assert result.ok is True
    assert result.engine == "piper"
    assert observed["length_scale"] == 1.1


@pytest.mark.real_audio
def test_a_file_that_was_not_written_is_not_reported_as_speech(monkeypatch, tmp_path):
    """`pyttsx3.save_to_file` reports nothing, so the file is the evidence.

    Without checking it, a failed write would be announced as speech — which is
    precisely the bug this module was written to end.
    """
    class _Engine:
        def save_to_file(self, text: str, path: str) -> None:
            pass  # writes nothing at all

        def runAndWait(self) -> None:
            pass

    pyttsx3 = pytest.importorskip("pyttsx3")
    monkeypatch.setattr(pyttsx3, "init", lambda *a, **k: _Engine())
    result = tts._sapi5("hello", tmp_path / "missing.wav")
    assert result.ok is False
    assert result.error == "TTS_WROTE_NOTHING"


@pytest.mark.real_audio
def test_playing_a_file_that_does_not_exist_is_false(tmp_path):
    assert tts.play(tmp_path / "nope.wav") is False


# ── The agent reports what actually happened ─────────────────────────────────
def test_speaking_witnesses_a_file_not_a_thread(no_audio_output):
    """`speak` waited on a thread and returned `TaskQueued` — "a thread exists",
    which is true and nearly useless. It writes a file now, so there is
    something real to witness."""
    agent = VoiceAgent()
    result = agent.speak("testing one two")

    assert result["success"] is True
    assert result["evidence"]["kind"] == "file_written"
    assert result["engine"] == "fake"
    assert no_audio_output == ["testing one two"]


def test_speech_and_playback_are_separate_claims(no_audio_output):
    """Whether audio was synthesised and whether it reached the speakers are
    different facts, and `play` only reports that playback *started*."""
    result = VoiceAgent().speak("hello")
    assert "playback_started" in result
    assert result["audio_path"]


def test_a_failed_synthesis_is_a_failure(monkeypatch):
    monkeypatch.setattr(
        tts, "synthesize",
        lambda text, out: tts.Spoken(ok=False, error="TTS_UNAVAILABLE", detail="none installed"),
    )
    result = VoiceAgent().speak("hello")
    assert result["success"] is False
    assert result["error"] == "TTS_UNAVAILABLE"


def test_disabled_voice_says_so(monkeypatch):
    agent = VoiceAgent()
    agent.set_voice_enabled(False)
    assert agent.speak("hello")["error"] == "VOICE_DISABLED"


# ── Hearing, offline ─────────────────────────────────────────────────────────
def test_no_model_is_reported_as_not_configured(monkeypatch):
    """A missing 50 MB download is a setup state, not a recognition failure."""
    monkeypatch.setenv("MONDAY_STT", "vosk")
    monkeypatch.setattr(stt, "vosk_available", lambda: False)
    heard = stt.transcribe_pcm(b"\x00\x00" * 100)
    assert heard.ok is False
    assert heard.error == "VOSK_UNAVAILABLE"
    assert "MONDAY_VOSK_MODEL" in heard.detail


def test_no_audio_is_distinguished_from_no_speech(monkeypatch):
    assert stt.transcribe_pcm(b"").error == "NO_AUDIO"


def test_silence_is_not_a_recogniser_failure(monkeypatch):
    """Reporting "recognition failed" when the user simply did not speak sends
    them to debug a microphone that is fine."""
    monkeypatch.setenv("MONDAY_STT", "vosk")
    if not stt.vosk_available():
        pytest.skip("no Vosk model installed")
    heard = stt.transcribe_pcm(b"\x00\x00" * 16000)  # one second of digital silence
    assert heard.ok is False
    assert heard.error == "NO_SPEECH"
    assert heard.engine == "vosk"


# ── Who speaks — the double-speak rule ───────────────────────────────────────
def test_the_backend_is_silent_by_default(no_audio_output):
    """The desktop UI speaks in the browser, with barge-in. If the backend also
    spoke, every reply would be said twice — the defect that took three attempts
    to kill, and was only "fixed" last time by the accident of no engine being
    installed. Phase 7 ends that accident, so the rule is now explicit."""
    from core.planner import MasterPlanner

    planner = MasterPlanner()
    assert planner.enable_voice is False, (
        "MasterPlanner speaks by default again — the UI will double every reply"
    )
    planner.process_command("what time is it")
    assert no_audio_output == [], f"the backend spoke unasked: {no_audio_output}"


def test_the_cli_turns_it_on_because_a_terminal_has_no_browser():
    """Asserted against the source: the CLI is the one surface that must speak,
    and a refactor that quietly dropped the line would leave it mute with no
    test failing anywhere else."""
    source = (Path(__file__).resolve().parent.parent / "cli.py").read_text(encoding="utf-8")
    assert "enable_voice = True" in source


def test_voice_status_is_not_part_of_the_spoken_phrase(monkeypatch, tmp_path):
    from voice.tts import Spoken

    def fake_synthesize(text, path):
        output_path = Path(path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"test wav")
        return Spoken(True, engine="test", path=str(output_path))

    monkeypatch.setattr(tts, "synthesize", fake_synthesize)
    monkeypatch.setattr(tts, "play", lambda path: True)
    agent = VoiceAgent(enable_voice=True)
    agent.root_dir = tmp_path
    result = agent.speak('hi i am monday')

    assert result["message"] == '[Voice] M.O.N.D.A.Y. Speaking: "hi i am monday"'
    assert result["speech"] == "hi i am monday"
    assert result["evidence"]["bytes_written"] == len(b"test wav")


def test_say_command_does_not_synthesize_inside_its_handler(monkeypatch):
    from core.planner import MasterPlanner

    planner = MasterPlanner()
    planner.enable_voice = False
    called = []
    monkeypatch.setattr(planner.voice_agent, "speak", lambda text: called.append(text))

    result = planner.process_command('say it exactly "hi i am monday"')

    assert result["execution_result"]["speech"] == "hi i am monday"
    assert called == []


def test_voice_enabled_say_command_synthesizes_once(monkeypatch):
    from core.planner import MasterPlanner

    planner = MasterPlanner()
    planner.enable_voice = True
    called = []
    monkeypatch.setattr(
        planner.voice_agent,
        "speak",
        lambda text: called.append(text) or {"success": True},
    )

    planner.process_command('say it exactly "hi i am monday"')

    assert called == ["hi i am monday"]


# ── End to end, for real ─────────────────────────────────────────────────────
@pytest.mark.real_audio
@pytest.mark.parametrize("phrase", ["what is the battery level"])
def test_speak_then_hear_it_back_with_no_network(tmp_path, phrase, monkeypatch):
    """The Phase 7 claim, end to end: MONDAY says something and understands it
    back, with nothing leaving the machine.

    Unfaked on purpose — this is the one test that exercises the real engines,
    and it is skipped where they are not installed rather than asserting a
    capability the machine does not have.
    """
    monkeypatch.delenv("MONDAY_TTS", raising=False)
    # Undo the suite-wide interception for this test only.
    import importlib

    real_tts = importlib.reload(tts)
    if not real_tts.available_engine():
        pytest.skip("no TTS engine installed")
    from voice import whisper_stt
    if not stt.vosk_available() and not whisper_stt.available():
        pytest.skip("no local speech model installed")

    wav = tmp_path / "roundtrip.wav"
    spoken = real_tts.synthesize(phrase, wav)
    assert spoken.ok, f"synthesis failed: {spoken.error} {spoken.detail}"

    with wave.open(str(wav), "rb") as handle:
        pcm = handle.readframes(handle.getnframes())
        rate = handle.getframerate()

    heard = stt.transcribe_pcm(pcm, rate)
    assert heard.ok, f"transcription failed: {heard.error} {heard.detail}"
    assert heard.offline is True
    assert heard.transcript == phrase


def test_offline_pcm_uses_whisper_at_16khz_without_command_hints(monkeypatch):
    from voice import whisper_stt
    model = object()
    monkeypatch.setattr(whisper_stt, "load", lambda: model)
    calls = []

    def recognize(actual, audio, hints):
        calls.append((actual, len(audio), hints))
        return "One Test Sentence"

    monkeypatch.setattr(whisper_stt, "recognize", recognize)
    heard = stt.transcribe_pcm(b"\x01\x00" * 22050, 22050)
    assert heard.ok and heard.engine == "whisper" and heard.offline
    assert heard.transcript == "one test sentence"
    assert calls == [(model, 32000, "")]


def test_pcm_rejects_invalid_sample_layout():
    assert stt.transcribe_pcm(b"\x01").error == "INVALID_PCM"
    assert stt.transcribe_pcm(b"\x01\x00", 0).error == "INVALID_PCM"
