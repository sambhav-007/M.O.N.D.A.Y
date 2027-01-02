"""Compare actual final voice transcripts on identical Windows SAPI recordings.

Run py -3.12 -m reports.voice_accuracy with the two local models installed.
All speech is synthetic. The test sends no commands and never opens an input device.
"""
import argparse
from pathlib import Path
import re
from statistics import median
import tempfile
from threading import Event
from time import perf_counter, sleep
import wave

from reports.voice_smoke import synthesize
from voice.live import SAMPLES, Utterances, listen, rumble_filter

EXAMPLES = [
    "Monday pilot mode",
    "Pilot mode",
    "Monday turn on pilot mode",
    "Monday, pilot mode, open Notepad",
    "Monday pilot off",
    "Monday, open Notepad",
    "Monday write this in Notepad",
    "Monday write a few lines about A I",
    "Monday, tell me the time",
    "Monday, remind me to call Sam at five",
    "Monday, what is the capital of France",
    "Monday, search for machine learning tutorials",
    "Monday, violet mode",
    "Violet mode",
    "Monday, show me violet flowers",
    "We should meet on Monday",
    "Can you lend me some money",
    "One day I will be a pilot",
    "Violet likes to paint",
    "Monday, flight mode",
    "Monday",
    "Monday, what's my battery percentage",
    "Monday explain artificial intelligence in simple words",
    "Monday, open YouTube and search for cooking videos",
    "Monday what time is it", "Monday, battery", "Monday, stop", "next tab", "go back",
    "open a new tab", "close this tab", "Monday, open Calculator", "Monday, what is the date",
    "Monday, open Chrome", "Monday, tell me a joke", "click on settings",
    "Monday, do not open Notepad", "no", "yes", "Monday, stop listening",
]


class SimulatedPilot:
    """Allow unaddressed tab commands only on the five in-Pilot fixtures."""
    index = -1

    def active(self):
        return self.index in {27, 28, 29, 30, 35}

    def labels(self):
        return ()



def normalize(text):
    words = " ".join(re.findall(r"[a-z0-9']+", text.lower()))
    return re.sub(r"\b5\b", "five", re.sub(r"\ba i\b", "ai", words.replace("you tube", "youtube")))


def replay(session, audio, clean, fast):
    step = SAMPLES * 2
    pcm = bytes(16000) + audio + bytes(32000)
    pcm += bytes(-len(pcm) % step)
    results = []
    times = []
    for i in range(0, len(pcm), step):
        start = perf_counter()
        event = session.feed(clean(pcm[i:i + step]))
        if event and event["type"] == "final":
            times.append(1000 * (perf_counter() - start))
            results.append(event["text"])
            if event["path"] == "fast":
                fast.append(event["recognition_ms"])
    return normalize(" ".join(results)), times


def compare(files):
    context = SimulatedPilot()
    sessions = [Utterances(engine="vosk"), Utterances(context=context)]
    if sessions[1].engine != "whisper":
        raise RuntimeError("Install Whisper with py -3.12 -m voice.whisper_stt --install")
    misleading = []
    for session in sessions:
        correct = pilot = pilot_count = false_pilot = 0
        times, fast = [], []
        clean = rumble_filter()
        for path in files:
            context.index = index = int(path.stem.split("_")[-1])
            expected = normalize(EXAMPLES[index])
            with wave.open(str(path)) as wav:
                transcript, delays = replay(session, wav.readframes(wav.getnframes()), clean, fast)
            times.extend(delays)
            correct += int(expected == transcript)
            if index < 5:
                pilot_count += 1
                pilot += int(expected == transcript)
            if index in {12, 13, 14, 18, 19} and "pilot" in transcript.split():
                false_pilot += 1
                if session.engine == "whisper":
                    misleading.append(path.stem)
            if expected != transcript:
                print(f"{session.engine} {path.stem} {expected!r} -> {transcript!r}")
        print(f"{session.engine} normalized exact matches {correct}/{len(files)}, "
              f"Pilot requests {pilot}/{pilot_count}, false Pilot substitutions {false_pilot}, "
              f"median final frame processing {median(times):.0f} ms")
        if fast:
            print(f"Fast path {len(fast)} final transcripts, median {median(fast):.0f} ms including pause")
    if misleading:
        raise AssertionError(f"Check ambiguous Pilot transcripts in {misleading}")


def paced(folder):
    """Replay an English subset at microphone speed, with the real async worker."""
    selected = [24, 31, 25, 20, 29, 28, 30, 27, 0, 1, 12, 13, 2, 11, 10, 22]
    files = synthesize(folder, [EXAMPLES[i] for i in selected])
    pilot = SimulatedPilot()
    received = []

    def blocks(stop):
        clean = rumble_filter()
        for i, index in enumerate(selected):
            path = next(p for p in files if p.stem == f"1_1_{i}")
            pilot.index = index
            with wave.open(str(path)) as wav:
                buf = bytes(16000) + wav.readframes(wav.getnframes()) + bytes(80000)
            start = perf_counter()
            for pos in range(0, len(buf) - 2 * SAMPLES + 1, 2 * SAMPLES):
                sleep(max(0, start + pos / 32000 - perf_counter()))
                yield clean(buf[pos:pos + 2 * SAMPLES])

    def publish(event):
        if event["type"] == "error":
            raise RuntimeError(event["message"])
        if event["type"] == "final":
            received.append(normalize(event["text"]))
            print(event["path"], event["recognition_ms"], "ms including pause", event["text"])

    listen(Event(), publish, source=blocks, context=pilot)
    if received != [normalize(EXAMPLES[i]) for i in selected]:
        raise AssertionError("Review the paced transcripts for mismatches or split utterances.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paced", action="store_true")
    with tempfile.TemporaryDirectory(prefix="monday-commands-") as folder:
        if parser.parse_args().paced:
            paced(Path(folder))
        else:
            compare(synthesize(Path(folder), EXAMPLES))
