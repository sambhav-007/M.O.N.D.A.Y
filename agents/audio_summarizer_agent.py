"""
M.O.N.D.A.Y. — Live Meeting & System Audio Summarizer Agent
===========================================================
Captures active microphone / speaker audio streams during meetings (Google Meet, Zoom, Teams)
and generates real-time structured bullet-point meeting minutes.
"""

from __future__ import annotations

import os
import sys
import time
import json
import threading
import wave
from typing import Any, Dict, List, Optional
from pathlib import Path

from core.contracts import AgentResult, FileRead, SystemQuery
from core.security import log_action


class AudioSummarizerAgent:
    """Captures desktop audio streams and synthesizes meeting minutes."""

    def __init__(self) -> None:
        self.name = "AudioSummarizerAgent"
        self.is_recording = False
        self.recorded_transcripts: List[str] = []
        self._stream: Any = None
        self._wave_file: Optional[wave.Wave_write] = None
        self._recording_path: Optional[Path] = None
        self._lock = threading.Lock()

    def start_meeting_recording(self) -> Dict[str, Any]:
        """Capture microphone PCM until stop is requested."""
        with self._lock:
            if self.is_recording:
                return AgentResult.failed("A meeting recording is already running.", error="ALREADY_RECORDING").as_dict()
            try:
                import sounddevice as sd  # type: ignore
            except ImportError:
                return AgentResult.not_configured("Meeting recording", needs="sounddevice and an available microphone").as_dict()

            output = Path("data") / "staging" / "meeting_recording.wav"
            output.parent.mkdir(parents=True, exist_ok=True)
            try:
                wav_file = wave.open(str(output), "wb")
                wav_file.setnchannels(1)
                wav_file.setsampwidth(2)
                wav_file.setframerate(16_000)

                def callback(indata: Any, frames: int, timing: Any, status: Any) -> None:
                    if status:
                        log_action("meeting_audio_status", str(status), 1, "warning", self.name)
                    with self._lock:
                        if self._wave_file is not None:
                            self._wave_file.writeframes(bytes(indata))

                stream = sd.RawInputStream(
                    samplerate=16_000, channels=1, dtype="int16",
                    callback=callback, blocksize=800,
                )
                stream.start()
            except Exception as exc:
                try:
                    wav_file.close()
                except Exception:
                    pass
                return AgentResult.failed(f"Microphone recording could not start: {exc}", error="AUDIO_CAPTURE_FAILED").as_dict()

            self._wave_file = wav_file
            self._stream = stream
            self._recording_path = output
            self.is_recording = True
            log_action("start_meeting_recording", str(output), 1, "success", self.name)
            return AgentResult.ok(
                f"Meeting recording started at '{output.name}'.",
                evidence=SystemQuery(source="sounddevice microphone", detail="16 kHz mono PCM"),
                data={"recording_path": str(output), "recording": True},
            ).as_dict()

    def stop_meeting_recording_and_summarize(self) -> Dict[str, Any]:
        """Stop capture, transcribe the WAV, and summarise the transcript."""
        with self._lock:
            if not self.is_recording or self._stream is None or self._recording_path is None:
                return AgentResult.failed("No meeting recording is currently running.", error="NO_ACTIVE_RECORDING").as_dict()
            stream, wav_file, path = self._stream, self._wave_file, self._recording_path
            self._stream = None
            self._wave_file = None
            self._recording_path = None
            self.is_recording = False
        try:
            stream.stop()
            stream.close()
            wav_file.close()
            from voice import stt
            pcm = wave.open(str(path), "rb").readframes(-1)
            heard = stt.transcribe_pcm(pcm, 16_000)
            if heard.ok:
                self.recorded_transcripts.append(heard.transcript)
                result = self.summarize_audio_file(heard.transcript)
                result.setdefault("recording_path", str(path))
                return result
            return AgentResult.failed(
                f"Recording saved, but transcription was unavailable: {heard.detail or heard.error}",
                error=heard.error or "TRANSCRIPTION_FAILED",
                data={"recording_path": str(path)},
            ).as_dict()
        except Exception as exc:
            return AgentResult.failed(f"Meeting recording could not be finalised: {exc}", error="AUDIO_FINALIZE_FAILED").as_dict()

    def summarize_audio_file(self, file_path_or_notes: str) -> Dict[str, Any]:
        """Summarises a transcript file, or notes passed directly as text.

        The empty case used to substitute two invented bullets — "Captured audio
        transcript processed." and "Main points extracted cleanly." — which
        described work that had not happened, over content that did not exist.
        Nothing to summarise is now reported as nothing to summarise.
        """
        path_obj = Path(file_path_or_notes)
        from_file = path_obj.exists() and path_obj.is_file()
        if from_file:
            text_content = path_obj.read_text(encoding="utf-8", errors="ignore")
        else:
            text_content = file_path_or_notes

        bullets = [
            line.strip()
            for line in text_content.splitlines()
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
