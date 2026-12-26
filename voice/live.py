# Pre-roll and adaptive speech thresholds adapted from OpenUltron ultron_desktop.py,
# Copyright 2026 Nitish, Apache-2.0. See core/pilot/LICENSE and core/pilot/NOTICE.
# MONDAY changes: incremental Vosk decoding, bounded audio queue, explicit mic lifecycle.
"""Continuous 16 kHz local speech recognition. No files and no remote recognition."""

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from queue import Empty, Full, Queue
from threading import Event, Lock
from time import monotonic

import numpy as np

from voice import commands, stt, whisper_stt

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
    language = options.get("language", "en")
    if language not in commands.LANGUAGES:
        raise ValueError("Unsupported voice language")
    return {"device": device, "pause": pause, "language": language, "meter_only": options["command"] == "test"}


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


def rumble_filter():
    """Attenuate steady mains hum and low fan rumble. Carry filter state across frames."""
    from scipy.signal import butter, sosfilt

    sections = butter(3, 90, "highpass", fs=stt.SAMPLE_RATE, output="sos")
    state = np.zeros((len(sections), 2))

    def filter_frame(pcm):
        nonlocal state
        signal, state = sosfilt(sections, np.frombuffer(pcm, dtype="<i2"), zi=state)
        return np.rint(signal).clip(-32768, 32767).astype("<i2").tobytes()

    return filter_frame


def _final(text, path, pause, started):
    if not text:
        return {"type": "discard", "reason": "Speech unclear. Say Monday and try again."}
    return {"type": "final", "text": text, "path": path, "pause_ms": pause,
            "recognition_ms": pause + round((monotonic() - started) * 1000)}


class Utterances:
    """Hold the quiet lead-in and end speech on silence, independent of a wall clock."""

    def __init__(self, decoder=None, pause=None, *, engine="auto", language="en", context=None, executor=None):
        # An injected decoder is self-contained (used for replay and tests).
        self.context = context
        self.language = language
        self.executor = executor
        self.early = None
        self.whisper = None
        if decoder is None and engine != "vosk":
            self.whisper = whisper_stt.load(language) if language == "hi-IN" else whisper_stt.load()
        if language == "hi-IN" and self.whisper is None:
            raise VoiceError("NO_MODEL", "Hindi needs multilingual Whisper. Run py -3.12 -m voice.whisper_stt --install-multilingual and select Auto speech.")
        self.decoder = decoder
        self.hindi_decoder = None
        regional = stt.regional_model(language)
        if decoder is None and (regional or stt.vosk_available()):
            try:
                self.decoder = stt.new_decoder(path=regional) if regional else stt.new_decoder()
                if self.whisper is not None:
                    self.decoder.SetWords(True)
            except Exception:
                self.decoder = None
                if self.whisper is None:
                    raise
        if language == "hi-IN" and regional and self.decoder is not None:
            try:
                verifier = stt.new_decoder(path=regional)
                verifier.SetGrammar(json.dumps(commands.HINDI_GRAMMAR, ensure_ascii=False))
                self.hindi_decoder = verifier
            except (ValueError, RuntimeError, AttributeError):
                pass  # Some custom acoustic models have a static decoding graph.
        if self.whisper is None and self.decoder is None:
            raise VoiceError("NO_MODEL", "Install the local Whisper or Vosk model, or use browser recognition.")
        self.engine = "whisper" if self.whisper is not None else "vosk"
        self.audio = bytearray()
        self.pre = deque(maxlen=400 // FRAME_MS)
        self.noise = 65.0
        self.levels = deque(maxlen=2000 // FRAME_MS)
        self.quiet = self.frames = 0
        self.end_after = pause or silence_ms()
        self.adaptive = pause is None and not os.getenv("MONDAY_VOICE_SILENCE_MS")
        self.confident = True
        self.pilot = False
        self.level = 0.0
        self.partial = ""
        self.parts = []
        self.hindi_parts = []

    def _part(self, raw):
        result = json.loads(raw)
        text = result.get("text", "").strip()
        if text:
            self.parts.append(text)
            words = result.get("result", [])
            self.confident &= (" ".join(w.get("word", "") for w in words) == text
                               and all(w.get("conf", 0) >= .93 for w in words))

    def _overlap(self, short):
        # Use the silence window for inference, never for dispatch. Capture and
        # endpoint detection keep running. Any resumed speech invalidates this pass.
        if self.early is not None and not self.quiet:
            self.early.cancel()
            self.early = None
        if (not self.executor or not self.adaptive or self.whisper is None or short
                or self.hindi_decoder is not None
                or self.quiet != 200 or self.frames < 15):
            return
        audio = bytes(self.audio) + bytes((self.end_after - self.quiet) * stt.SAMPLE_RATE * 2 // 1000)
        pilot = self.pilot

        def decode():
            labels = self.context.labels() if pilot and self.context else ()
            return whisper_stt.candidate(self.whisper, audio, language=self.language, labels=labels)

        self.early = self.executor.submit(decode)

    def _finish(self):
        started = monotonic()
        if self.decoder is not None:
            self._part(self.decoder.FinalResult())
        text = " ".join(self.parts)
        pause = self.quiet
        restricted = ""
        if self.hindi_decoder is not None:
            self.hindi_parts.append(json.loads(self.hindi_decoder.FinalResult()).get("text", ""))
            restricted = " ".join(self.hindi_parts).strip()
            matched = commands.hindi_consensus(text, restricted)
            if matched and "pilot" not in matched.lower():
                return _final(matched, "hindi", pause, started)
        if self.whisper is None:
            return _final(commands.normalize(text), "vosk", pause, started)
        if (self.language != "hi-IN" and self.confident and self.partial == text
                and commands.fast_command(text, self.pilot)):
            return _final(text, "fast", pause, started)

        # Capture immutable audio before clearing the session for the next request.
        audio = bytes(self.audio)
        pilot = self.pilot
        early, self.early = self.early, None

        def decode():
            try:
                initial = early.result() if early else None
                labels = self.context.labels() if pilot and self.context and not early else ()
                checked = whisper_stt.command(self.whisper, audio, text, language=self.language,
                                              labels=labels, initial=initial, restricted=restricted)
            except Exception as exc:
                raise VoiceError("STT_FAILED", "Local speech recognition failed. Restart Voice and try again.") from exc
            return _final(checked, "whisper", pause, started)

        return self.executor.submit(decode) if self.executor else decode()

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
            self.pilot = bool(self.context and self.context.active())
            pcm = b"".join(self.pre)
            self.pre.clear()
        self.frames += 1
        self.quiet = self.quiet + FRAME_MS if self.level < max(65, self.noise * 1.65) else 0
        if self.whisper is not None:
            self.audio.extend(pcm)
        boundary = self.decoder is not None and self.decoder.AcceptWaveform(pcm)
        if boundary:
            self._part(self.decoder.Result())
        if self.hindi_decoder is not None and self.hindi_decoder.AcceptWaveform(pcm):
            part = json.loads(self.hindi_decoder.Result()).get("text", "")
            if part:
                self.hindi_parts.append(part)
        if self.frames * FRAME_MS >= 20000:
            if self.hindi_decoder is not None:
                self.hindi_decoder.Reset()
            if self.decoder is not None:
                self.decoder.Reset()
            self.clear()
            return {"type": "discard", "reason": "Speech was too long. Try a shorter request."}
        short = (self.adaptive and self.whisper is not None and self.language != "hi-IN"
                 and commands.fast_command(self.partial, self.pilot))
        self._overlap(short)
        if self.quiet >= (320 if short else self.end_after):
            try:
                return self._finish()
            finally:
                self.clear()
        if self.decoder is not None and self.frames % 4 == 0:
            partial = json.loads(self.decoder.PartialResult()).get("partial", "").strip()
            if partial and partial != self.partial:
                self.partial = partial
                return {"type": "partial", "text": commands.normalize(partial, self.language)}

    def clear(self):
        if self.early is not None:
            self.early.cancel()
            self.early = None
        self.frames = self.quiet = 0
        self.audio.clear()
        self.parts.clear()
        self.hindi_parts.clear()
        self.confident = True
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
    filter_frame = rumble_filter()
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
            yield filter_frame(convert(block))


def listen(stop, publish, *, source=None, decoder=None, device="", pause=None, meter_only=False,
           language="en", context=None):
    """One owner per microphone. Only the requesting console sees interim text."""
    if not MIC_LOCK.acquire(blocking=False):
        publish({"type": "error", "code": "BUSY", "message": "The microphone is in use in another window."})
        return
    worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="monday-decode")
    pending = deque()

    def flush(wait=False):
        # Deliver finals in capture order. An interim from a new utterance must
        # never arm the wake word or confirm a prompt for an older one.
        while pending and not stop.is_set():
            item = pending[0]
            if not isinstance(item, dict):
                if not wait and not item.done():
                    break
                item = item.result()
            pending.popleft()
            if not stop.is_set():
                publish(item)

    try:
        session = None if meter_only else Utterances(decoder, pause, language=language, context=context, executor=worker)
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
                flush()
                if isinstance(result, dict) and result["type"] == "partial":
                    if not pending:
                        publish(result)
                elif result:
                    if len(pending) >= 3:
                        raise VoiceError("OVERRUN", "Recognition fell behind. Reconnecting.")
                    pending.append(result)
                    flush()
                rms = session.level
            peak = max(peak, rms)
            now = monotonic()
            if now - last_meter >= (.10 if meter_only else .25):
                publish({"type": "meter", "level": min(100, round(peak / 30))})
                last_meter, peak = now, 0
            if meter_only and index * FRAME_MS >= 8000:
                publish({"type": "complete", "peak": min(100, round(maximum / 30))})
                return
        flush(wait=True)
    except VoiceError as exc:
        publish({"type": "error", "code": exc.code, "message": str(exc)})
    except ImportError:
        publish({"type": "error", "code": "MISSING_PACKAGE", "message": "Install sounddevice and vosk."})
    except Exception as exc:
        publish({"type": "error", "code": "MIC_FAILED",
                 "message": f"Check the default microphone and local voice model ({type(exc).__name__})."})
    finally:
        worker.shutdown(wait=False, cancel_futures=True)
        MIC_LOCK.release()
