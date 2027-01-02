"""
M.O.N.D.A.Y. — Voice & Speech Engine Agent
==========================================
Specialized agent for zero-shot voice synthesis (Text-to-Speech) using reference speaker sample
(assets/monday_voice.wav / assets/mondayvoice.mp3) and speech recognition processing.
"""

from __future__ import annotations

import threading
import re
from pathlib import Path
from typing import Any, Dict, Optional

from core.contracts import AgentResult, FileWritten, TaskQueued, SystemQuery
from core.security import log_action
from ml.voice_cloner import MondayVoiceModel

# Optional Pygame mixer for non-blocking UI audio playback
try:
    import pygame  # type: ignore
    PYGAME_AVAILABLE = True
except ImportError:
    PYGAME_AVAILABLE = False

# Optional Coqui XTTS v2 zero-shot voice cloning framework
try:
    from TTS.api import TTS  # type: ignore
    XTTS_AVAILABLE = True
except ImportError:
    XTTS_AVAILABLE = False


class VoiceAgent:
    """
    Voice & Speech Processing Agent for M.O.N.D.A.Y.
    Clones reference speaker voice sample (assets/monday_voice.wav) and synthesizes
    speech asynchronously in background threads to avoid freezing the UI thread.
    """

    def __init__(self, sample_path: Optional[str] = None, enable_voice: bool = True) -> None:
        self.name = "VoiceAgent"
        self.enable_voice = enable_voice
        self.root_dir = Path(__file__).resolve().parent.parent

        # Locate reference audio speaker WAV/MP3 sample file
        default_sample = self.root_dir / "assets" / "monday_voice.wav"
        if not default_sample.exists():
            default_sample = self.root_dir / "assets" / "mondayvoice.mp3"
        if not default_sample.exists():
            default_sample = self.root_dir / "ui" / "mondayvoice.mp3"

        self.sample_path = Path(sample_path) if sample_path else default_sample
        self.voice_model = MondayVoiceModel()

        # Initialize pygame mixer for non-blocking playback
        if PYGAME_AVAILABLE:
            try:
                pygame.mixer.init()
            except Exception:
                pass

        # Load Coqui XTTS v2 model if available
        self.xtts_model = None
        if XTTS_AVAILABLE:
            try:
                self.xtts_model = TTS(model_name="tts_models/multilingual/multi-dataset/xtts_v2")
            except Exception:
                self.xtts_model = None

        self._stop_voice = threading.Event()
        self._voice_thread = None

    def set_voice_enabled(self, enabled: bool) -> bool:
        """Toggles voice output on or off."""
        self.enable_voice = enabled
        return self.enable_voice

    def train_voice(self, reference_audio_path: Optional[str] = None) -> Dict[str, Any]:
        """Trains or retrains the voice synthesis model using a reference audio sample."""
        target_path = reference_audio_path or str(self.sample_path)
        return self.voice_model.train_from_reference(target_path)

    def speak(self, text: str) -> Dict[str, Any]:
        """
        Synthesizes text into spoken speech output using reference speaker voice sample.
        Runs generation & audio playback asynchronously in a background thread so UI does not freeze.
        """
        if not text or not text.strip():
            return AgentResult.failed(
                "Speech text cannot be empty.", error="EMPTY_TEXT"
            ).as_dict()

        if not self.enable_voice:
            return AgentResult.failed(
                "Voice output is currently disabled (ENABLE_VOICE=False).",
                error="VOICE_DISABLED",
            ).as_dict()

        # Synthesis is now **waited for**, and that is the change worth reading.
        #
        # This used to start a thread and return on the next line with
        # `audio_synthesized: True, trained_voice_used: True`. Both were claims
        # about work that had not happened yet, and the second was false
        # regardless — nothing here has ever used the reference sample, and
        # cloning it was abandoned (handoff.md §5). The honest version of a
        # fire-and-forget call was `TaskQueued`: "a thread exists", which is
        # true and nearly useless.
        #
        # `voice/tts.py` writes a file, so there is something real to witness.
        # Waiting for it costs a fraction of a second and buys `FileWritten`
        # evidence plus the name of the engine that actually spoke — which
        # matters, because there are three possible engines here and two of them
        # are usually absent. Playback is what runs in the background.
        from voice import tts

        from core.config import STAGING_DIR
        output_path = STAGING_DIR / "temp_speech.wav"
        spoken = tts.synthesize(tts.humanize_text(text), output_path)

        if not spoken.ok:
            log_action("voice_speak", text[:60], 1, "failed", self.name,
                       {"error": spoken.error})
            return AgentResult.failed(
                f"I can't speak that: {spoken.detail or spoken.error}",
                error=spoken.error,
                data={"text": text},
            ).as_dict()

        played = tts.play(spoken.path)
        log_action("voice_speak", text[:60], 1, "success", self.name,
                   {"engine": spoken.engine, "played": played})

        return AgentResult.ok(
            f'[Voice] M.O.N.D.A.Y. Speaking: "{text}"',
            evidence=FileWritten(
                path=spoken.path,
                bytes_written=Path(spoken.path).stat().st_size,
            ),
            data={
                "text": text,
                # The status line belongs on screen; only the requested phrase
                # should be sent to the speech engine on the next surface.
                "speech": text,
                "engine": spoken.engine,
                # Whether audio reached the speakers is a separate claim from
                # whether it was synthesised, and `play` only reports that
                # playback *started*. Both are stated rather than merged.
                "playback_started": played,
                "audio_path": spoken.path,
            },
        ).as_dict()

    def listen(self, timeout_seconds: int = 5, engine: str = "auto", *,
               device: str = "", pause: int | None = None, language: str = "en") -> Dict[str, Any]:
        """One-shot push to talk. Keep the audio in memory and finish at the first pause."""
        from voice import live, stt

        if not live.MIC_LOCK.acquire(blocking=False):
            return AgentResult.failed("Microphone already active.", error="MIC_BUSY").as_dict()
        stop = threading.Event()
        audio = bytearray()
        try:
            online = engine.lower() == "google"
            decoder = None if online else live.Utterances(pause=pause, engine=engine.lower(), language=language)
            transcript = ""
            limit = min(max(int(timeout_seconds), 1), 20) * 1000
            frames = live.microphone_frames(stop, device=device) if device else live.microphone_frames(stop)
            for number, frame in enumerate(frames, start=1):
                if online:
                    audio.extend(frame)
                event = decoder.feed(frame) if decoder else None
                if event and event["type"] == "final":
                    transcript = event["text"]
                    break
                if event and event["type"] == "discard":
                    return AgentResult.failed(event["reason"], error="NO_SPEECH").as_dict()
                # Timeout limits the wait for speech. Finish a sentence already in progress.
                if number * live.FRAME_MS >= limit and (online or not decoder.frames):
                    break
            stop.set()
            if online:
                import speech_recognition as sr
                recog = sr.Recognizer()
                recog.operation_timeout = 6
                transcript = recog.recognize_google(sr.AudioData(bytes(audio), stt.SAMPLE_RATE, 2),
                                                    language="en-US" if language == "en" else language)
            if not transcript:
                return AgentResult.failed("I didn't hear any speech.", error="NO_SPEECH").as_dict()
            label = "google_web_speech" if online else decoder.engine
            return AgentResult.ok(
                transcript, evidence=SystemQuery(source=label, detail="microphone transcript"),
                data={"transcript": transcript, "engine": label, "offline": not online, "listening": False}
            ).as_dict()
        except live.VoiceError as exc:
            return AgentResult.failed(str(exc), error=exc.code).as_dict()
        except Exception as exc:
            return AgentResult.failed(f"Microphone unavailable ({type(exc).__name__}). Check your input device.",
                                      error="SPEECH_RECOGNITION_FAILED").as_dict()
        finally:
            stop.set()
            live.MIC_LOCK.release()

    def start_wake_word_listener(self, callback_fn: Optional[Any] = None) -> Dict[str, Any]:
        from voice.live import listen

        if self._voice_thread and self._voice_thread.is_alive():
            return AgentResult.failed("Already listening.", error="MIC_BUSY").as_dict()
        self._stop_voice = threading.Event()

        def on_voice(event):
            if event["type"] == "final" and callback_fn:
                if re.match(r"^(?:(?:hey|hi|hello|okay) )?m(?:on|un)\s*d(?:ay|ey|y)\b", event["text"], re.I):
                    callback_fn(event["text"])

        self._voice_thread = threading.Thread(target=listen, args=(self._stop_voice, on_voice), daemon=True)
        self._voice_thread.start()
        return AgentResult.ok("Starting local listening.", data={"wake_word": "Monday"},
                              evidence=TaskQueued(worker="voice", detail="local speech stream")).as_dict()

    def stop_wake_word_listener(self):
        self._stop_voice.set()
