# Pre-roll and adaptive speech thresholds adapted from OpenUltron ultron_desktop.py,
# Copyright 2026 Nitish, Apache-2.0. See core/pilot/LICENSE and core/pilot/NOTICE.
# MONDAY changes: incremental Vosk decoding, bounded audio queue, explicit mic lifecycle.
"""Continuous 16 kHz local speech recognition. No files and no remote recognition."""

from collections import deque
from hashlib import sha256
import json
import os
from queue import Empty, Full, Queue
from threading import Event, Lock
from time import monotonic

import numpy as np

from voice import stt, whisper_stt

FRAME_MS = 40
SAMPLES = stt.SAMPLE_RATE * FRAME_MS // 1000
MIC_LOCK = Lock()


class VoiceError(RuntimeError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def input_devices():
    """Enumerate inputs without opening them. PortAudio indices can change on restart."""
    import sounddevice as sd

    hosts = sd.query_hostapis()
    default = sd.default.device[0]
    devices, duplicates = [], {}
    for index, device in enumerate(sd.query_devices()):
        if not device["max_input_channels"]:
            continue
        host = hosts[device["hostapi"]]["name"]
        name = device["name"]
        pair = (host, name)
        duplicates[pair] = number = duplicates.get(pair, 0) + 1
        key = sha256(json.dumps([host, name, number]).encode()).hexdigest()[:24]
        devices.append({"key": key, "index": index, "name": name, "host": host,
                        "sample_rate": int(device.get("default_samplerate", 0)), "default": index == default})
    return sorted(devices, key=lambda d: not d["default"])


def input_device(key):
    if key:
        for device in input_devices():
            if device["key"] == key:
                return device["index"]
        raise VoiceError("MISSING_INPUT", "Selected input is unavailable. Choose another microphone.")
    configured = os.getenv("MONDAY_MIC_DEVICE", "").strip() or None
    return int(configured) if configured and configured.isdigit() else configured


def stream_options(start):
    """Accept the original start message or an explicit local recognition or meter request."""
    if start == "start":
        return {}
    if len(start) > 256:
        raise ValueError("Voice settings too long")
    options = json.loads(start)
    if not isinstance(options, dict) or options.get("command") not in ("start", "test"):
        raise ValueError("Unsupported microphone command")
    device = options.get("device", "")
    pause = options.get("pause")
    if not isinstance(device, str) or (device and (len(device) != 24 or not device.isalnum())):
        raise ValueError("Invalid input")
    if pause is not None and (type(pause) is not int or not 280 <= pause <= 1100):
        raise ValueError("Invalid end-of-speech pause")
    return {"device": device, "pause": pause, "meter_only": options["command"] == "test"}


def level(pcm):
    if len(pcm) != 2 * SAMPLES:
        raise ValueError("Unexpected audio frame size")
    audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
    return float(np.std(audio))


def silence_ms():
    try:
        return min(1100, max(280, int(os.getenv("MONDAY_VOICE_SILENCE_MS", "440"))))
    except ValueError:
        return 440


class Utterances:
    """Hold the quiet lead-in and end speech on silence, independent of a wall clock."""

    def __init__(self, decoder=None, pause=None, *, engine="auto"):
        # An injected decoder is self-contained (used for replay and tests).
        self.whisper = whisper_stt.load() if decoder is None and engine != "vosk" else None
        self.decoder = decoder
        if decoder is None and stt.vosk_available():
            try:
                self.decoder = stt.new_decoder()
            except Exception:
                if self.whisper is None:
                    raise
        if self.whisper is None and self.decoder is None:
            raise VoiceError("NO_MODEL", "Install the local Whisper or Vosk model, or use browser recognition.")
        self.engine = "whisper" if self.whisper is not None else "vosk"
        self.audio = bytearray()
        self.pre = deque(maxlen=400 // FRAME_MS)
        self.noise = 65.0
        self.levels = deque(maxlen=2000 // FRAME_MS)
        self.quiet = self.frames = 0
        self.end_after = pause or silence_ms()
        self.level = 0.0
        self.partial = ""
        self.parts = []

    def feed(self, pcm):
        self.level = level(pcm)
        # Re-estimate the floor during sustained background noise as well. A fan
        # already running on startup would otherwise keep the gate open forever.
        self.levels.append(self.level)
        if len(self.levels) >= 15 and max(self.levels) < min(self.levels) * 2.1:
            self.noise = max(35.0, sum(self.levels) / len(self.levels))
        if not self.frames:
            self.pre.append(pcm)
            if self.level < max(85, self.noise * 2.4):
                self.noise = self.noise * .95 + self.level * .05
                return
            pcm = b"".join(self.pre)
            self.pre.clear()
        self.frames += 1
        self.quiet = self.quiet + FRAME_MS if self.level < max(65, self.noise * 1.65) else 0
        if self.whisper is not None:
            self.audio.extend(pcm)
        boundary = self.decoder is not None and self.decoder.AcceptWaveform(pcm)
        if boundary:
            part = json.loads(self.decoder.Result()).get("text", "").strip()
            if part:
                self.parts.append(part)
        if self.frames * FRAME_MS >= 20000:
            if self.decoder is not None:
                self.decoder.Reset()
            self.clear()
            return {"type": "discard", "reason": "Speech was too long. Try a shorter request."}
        if self.quiet >= self.end_after:
            tail = json.loads(self.decoder.FinalResult()).get("text", "") if self.decoder is not None else ""
            text = " ".join([*self.parts, tail]).strip()
            try:
                if self.whisper is not None:
                    text = whisper_stt.command(self.whisper, self.audio, text)
            except Exception as exc:
                raise VoiceError("STT_FAILED", "Local speech recognition failed. Restart Voice and try again.") from exc
            finally:
                self.clear()
            if text:
                return {"type": "final", "text": text}
            return {"type": "discard", "reason": "Speech unclear. Say Monday and try again."}
        elif self.decoder is not None and self.frames % 4 == 0:
            partial = json.loads(self.decoder.PartialResult()).get("partial", "").strip()
            if partial and partial != self.partial:
                self.partial = partial
                return {"type": "partial", "text": partial}

    def clear(self):
        self.frames = self.quiet = 0
        self.audio.clear()
        self.parts.clear()
        self.pre.clear()
        self.partial = ""


def input_format(sd, device):
    """Prefer native 16 kHz mono. Some shared Windows endpoints only accept their mix format."""
    info = sd.query_devices(device, "input")
    native_rate = int(info["default_samplerate"])
    formats = [(stt.SAMPLE_RATE, 1), (native_rate, 1)]
    if info["max_input_channels"] >= 2:
        formats.append((native_rate, 2))
    for rate, channels in dict.fromkeys(formats):
        if not 8000 <= rate <= 192000 or rate * FRAME_MS % 1000:
            continue
        try:
            sd.check_input_settings(device=device, samplerate=rate, channels=channels, dtype="int16")
        except sd.PortAudioError:
            continue
        return rate, channels
    raise VoiceError("UNSUPPORTED_FORMAT", "This driver cannot capture speech. Try a different input or driver.")


def frame_converter(rate, channels):
    """Return a converter to exactly one Vosk frame. Run DSP outside the PortAudio callback."""
    count = rate * FRAME_MS // 1000
    if count == SAMPLES and channels == 1:
        return bytes

    from scipy.signal import resample_poly

    def convert(block):
        audio = np.frombuffer(block, dtype="<i2").astype(np.float32)
        if channels == 2:
            audio = audio.reshape(-1, 2).mean(axis=1)
        if count != SAMPLES:
            audio = resample_poly(audio, SAMPLES, count)
        return np.rint(audio).clip(-32768, 32767).astype("<i2").tobytes()

    return convert


def microphone_frames(stop, device=""):
    """PortAudio callbacks only copy data. Decoding cannot block the audio callback."""
    import sounddevice as sd

    device = input_device(device)
    rate, channels = input_format(sd, device)
    convert = frame_converter(rate, channels)
    blocksize = rate * FRAME_MS // 1000
    frames = Queue(maxsize=100)  # Capture continues during the final local decode.
    dropped = Event()

    def capture(data, count, timing, status):
        if status or count != blocksize:
            dropped.set()
            return
        try:
            frames.put_nowait(bytes(data))
        except Full:
            dropped.set()

    if stop.is_set():
        return
    with sd.RawInputStream(samplerate=rate, blocksize=blocksize, device=device,
                           channels=channels, dtype="int16", callback=capture) as stream:
        last = monotonic()
        while not stop.is_set():
            if dropped.is_set():
                raise VoiceError("OVERRUN", "The microphone lost audio. Reconnecting.")
            try:
                block = frames.get(timeout=.15)
            except Empty:
                if not stream.active or monotonic() - last > 2:
                    raise VoiceError("LOST_DEVICE", "Microphone disconnected. Reconnecting.")
                continue
            last = monotonic()
            yield convert(block)


def listen(stop, publish, *, source=None, decoder=None, device="", pause=None, meter_only=False):
    """One owner per microphone. Only the requesting console sees interim text."""
    if not MIC_LOCK.acquire(blocking=False):
        publish({"type": "error", "code": "BUSY", "message": "The microphone is in use in another window."})
        return
    try:
        session = None if meter_only else Utterances(decoder, pause)
        if stop.is_set():
            return
        ready = False
        peak = 0
        last_meter = 0
        read = source or microphone_frames
        blocks = read(stop, device=device) if device else read(stop)
        maximum = 0
        for index, block in enumerate(blocks, start=1):
            if stop.is_set():
                return
            if not ready:
                publish({"type": "ready", "engine": "meter" if meter_only else session.engine})
                ready = True
            if session is None:
                rms = level(block)
                maximum = max(maximum, rms)
            else:
                result = session.feed(block)
                if stop.is_set():
                    return
                if result:
                    publish(result)
                rms = session.level
            peak = max(peak, rms)
            now = monotonic()
            if now - last_meter >= (.10 if meter_only else .25):
                publish({"type": "meter", "level": min(100, round(peak / 30))})
                last_meter, peak = now, 0
            if meter_only and index * FRAME_MS >= 8000:
                publish({"type": "complete", "peak": min(100, round(maximum / 30))})
                return
    except VoiceError as exc:
        publish({"type": "error", "code": exc.code, "message": str(exc)})
    except ImportError:
        publish({"type": "error", "code": "MISSING_PACKAGE", "message": "Install sounddevice and vosk."})
    except Exception as exc:
        publish({"type": "error", "code": "MIC_FAILED",
                 "message": f"Check the default microphone and local voice model ({type(exc).__name__})."})
    finally:
        MIC_LOCK.release()
