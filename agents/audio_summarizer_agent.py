"""Microphone capture and extractive notes using local speech recognition."""

from __future__ import annotations

import re
import tempfile
import threading
import wave
from contextlib import ExitStack
from typing import Any, Dict
from pathlib import Path

from core.contracts import AgentResult, FileRead, SystemQuery
from core.security import log_action


class AudioSummarizerAgent:
    """One active microphone recording, owned by the initiating conversation."""

    def __init__(self) -> None:
        self.name = "AudioSummarizerAgent"
        self.is_recording = False
        self._lock = threading.Lock()
        self._owner = None

    @staticmethod
    def _session():
        from core.providers import request_state
        return getattr(request_state.get(), "key", "")

    def start_meeting_recording(self, *, keep_audio=False) -> Dict[str, Any]:
        from core.config import STAGING_DIR
        with self._lock:
            if self.is_recording:
                return AgentResult.failed("A meeting recording is already running.", error="ALREADY_RECORDING").as_dict()
            try:
                import sounddevice as sd
            except (ImportError, OSError):
                return AgentResult.not_configured("Meeting recording", needs="sounddevice and a microphone").as_dict()

            path = None
            try:
                with ExitStack() as resources:
                    STAGING_DIR.mkdir(parents=True, exist_ok=True)
                    # The default file is deleted by the OS on close, even after a crash.
                    audio = resources.enter_context(tempfile.NamedTemporaryFile(
                        dir=STAGING_DIR, prefix="meeting-", suffix=".wav", delete=not keep_audio))
                    if keep_audio:
                        path = Path(audio.name)
                    with_stream = ExitStack()
                    resources.enter_context(with_stream)
                    writer = with_stream.enter_context(wave.open(audio, "wb"))
                    writer.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                    issues = threading.Event()

                    def callback(indata, frames, timing, status):
                        # PortAudio waits for callbacks at stop. Never take the control lock here.
                        if status:
                            issues.set()
                        try:
                            writer.writeframesraw(bytes(indata))
                        except Exception:
                            issues.set()
                            raise

                    stream = sd.RawInputStream(samplerate=16000, channels=1, dtype="int16",
                                               callback=callback, blocksize=800)
                    with_stream.callback(stream.close)
                    stream.start()
                    with_stream.callback(stream.stop)
                    self._stream_resources = with_stream
                    self._resources = resources.pop_all()
                    self._audio, self._path, self._issues = audio, path, issues
            except Exception as exc:
                if path:
                    path.unlink(missing_ok=True)
                return AgentResult.failed(f"Microphone recording could not start ({type(exc).__name__}).",
                                          error="AUDIO_CAPTURE_FAILED").as_dict()
            self._owner = self._session()
            self.is_recording = True
        retention = f"Keeping audio at {path}." if path else "Temporary audio will be deleted on stop."
        return AgentResult.ok(
            f"Recording the microphone. {retention} Say 'stop meeting recording' or 'discard meeting recording'.",
            evidence=SystemQuery(source="sounddevice microphone", detail="16 kHz mono PCM"),
            data={"recording": True, "keep_audio": keep_audio},
        ).as_dict()

    def shutdown(self):
        """Release input and temporary audio on server shutdown. Finalize any retained WAV."""
        with self._lock:
            if self.is_recording:
                self.is_recording = False
                self._resources.close()

    @staticmethod
    def _transcribe(audio):
        from voice import stt
        with wave.open(audio, "rb") as wav:
            while pcm := wav.readframes(16000 * 25):
                heard = stt.transcribe_pcm(pcm, preserve_case=True)
                if heard.ok:
                    yield heard.transcript
                elif heard.error != "NO_SPEECH":
                    raise RuntimeError(heard.error)

    def stop_meeting_recording_and_summarize(self, *, discard=False) -> Dict[str, Any]:
        with self._lock:
            if not self.is_recording or self._session() != self._owner:
                return AgentResult.failed("No meeting recording is active in this conversation.",
                                          error="NO_ACTIVE_RECORDING").as_dict()
            self.is_recording = False
            audio, path, resources, issues = self._audio, self._path, self._resources, self._issues
            try:
                self._stream_resources.close()
            except Exception:
                issues.set()
        try:
            with resources:
                if discard:
                    result = AgentResult.ok("Recording discarded.", evidence=SystemQuery(
                        source="microphone", detail="capture stopped")).as_dict()
                else:
                    audio.seek(0)
                    transcript = "\n".join(filter(None, self._transcribe(audio)))
                    result = self.summarize_audio_file(transcript, inline=True)
                    if issues.is_set():
                        result["message"] += " Capture reported an error. Some audio may be missing."
        except Exception:
            result = AgentResult.failed("Capture stopped. Check the local speech model and audio device.",
                                        error="TRANSCRIPTION_FAILED").as_dict()
        if path and discard:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                return AgentResult.failed(f"Capture stopped. Could not delete {path}.", error="DELETE_FAILED").as_dict()
        elif path:
            result["recording_path"] = str(path)
            result["message"] += f" Recording saved to {path}."
        return result

    def summarize_audio_file(self, file_path_or_notes: str, *, inline=False) -> Dict[str, Any]:
        """Transcribed speech must never be interpreted as a file path."""
        path_obj = Path(file_path_or_notes) if not inline else None
        try:
            from_file = path_obj is not None and path_obj.is_file()
        except (OSError, ValueError):
            from_file = False
        text_content = path_obj.read_text(encoding="utf-8", errors="ignore") if from_file else file_path_or_notes

        bullets = [
            line.strip()
            for line in re.split(r"(?<=[.!?])\s+|\n", text_content)
            if line.strip() and len(line.strip()) > 10
        ]
        if not bullets:
            return AgentResult.failed(
                "There was nothing summarisable in that — I look for lines of "
                "more than ten characters.",
                error="NO_CONTENT_TO_SUMMARIZE",
            ).as_dict()

        summary_msg = "🎙️ Audio Summary & Meeting Minutes:\n" + "\n".join(
            f"  • {b}" for b in bullets[:5]
        )
        evidence = (
            FileRead(path=str(path_obj), bytes_read=len(text_content))
            if from_file
            else SystemQuery(source="inline text", detail=f"{len(bullets)} lines")
        )
        return AgentResult.ok(
            summary_msg, evidence=evidence, data={"summary": summary_msg}
        ).as_dict()

    def inspect_audio_metadata(self, file_path: str) -> Dict[str, Any]:
        """Inspects WAV or MP3 audio file metadata including file size, duration, and sampling rate."""
        path = Path(file_path).resolve()
        if not path.exists():
            return AgentResult.failed(
                f"Audio file '{file_path}' not found.", error="FILE_NOT_FOUND"
            ).as_dict()

        file_size = path.stat().st_size

        # Only a WAV header is actually read. For anything else the numbers below
        # are arithmetic on the file size and a fixed 16 kHz assumption, so they
        # are labelled as an estimate rather than reported as metadata — an MP3's
        # real sample rate is not 16000 just because that is what the variable was
        # initialised to.
        import wave

        measured = False
        channels, sample_rate = 1, 16000
        duration = max(1.0, round(file_size / 32000.0, 2))
        if path.suffix.lower() == ".wav":
            try:
                with wave.open(str(path), "rb") as wf:
                    channels = wf.getnchannels()
                    sample_rate = wf.getframerate()
                    duration = round(wf.getnframes() / float(sample_rate), 2)
                    measured = True
            except Exception:
                pass

        log_action("inspect_audio_metadata", path.name, 1, "success", self.name)
        if measured:
            message = (
                f"✓ Audio Metadata for '{path.name}': {duration}s duration | "
                f"{sample_rate}Hz | {channels} ch."
            )
        else:
            message = (
                f"✓ '{path.name}' is {file_size:,} bytes. I can only read headers "
                f"from WAV files, so for this format I can estimate roughly "
                f"{duration}s of audio and nothing more — the sample rate and "
                f"channel count are unknown."
            )

        return AgentResult.ok(
            message,
            evidence=FileRead(path=str(path), bytes_read=file_size),
            data={
                "filename": path.name,
                "file_size_bytes": file_size,
                "header_parsed": measured,
                "estimated_duration_sec": duration,
                **({"sample_rate_hz": sample_rate, "channels": channels} if measured else {}),
            },
        ).as_dict()
