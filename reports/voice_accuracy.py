"""Compare actual final voice transcripts on identical Windows SAPI recordings.

Run py -3.12 -m reports.voice_accuracy with the two local models installed.
All speech is synthetic. The test sends no commands and never opens an input device.
"""
from pathlib import Path
import re
from statistics import median
import tempfile
from time import perf_counter
import wave

from reports.voice_smoke import synthesize
from voice.live import SAMPLES, Utterances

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
    "Monday, open YouTube and search for cooking videos"
]


def normalize(text):
    words = " ".join(re.findall(r"[a-z0-9']+", text.lower()))
    return re.sub(r"\b5\b", "five", re.sub(r"\ba i\b", "ai", words.replace("you tube", "youtube")))


def replay(session, audio):
    step = SAMPLES * 2
    pcm = bytes(16000) + audio + bytes(32000)
    pcm += bytes(-len(pcm) % step)
    results = []
    times = []
    for i in range(0, len(pcm), step):
        start = perf_counter()
        event = session.feed(pcm[i:i + step])
        if event and event["type"] == "final":
            times.append(1000 * (perf_counter() - start))
            results.append(event["text"])
    return normalize(" ".join(results)), times


def compare(files):
    sessions = [Utterances(engine="vosk"), Utterances()]
    if sessions[1].engine != "whisper":
        raise RuntimeError("Install Whisper with py -3.12 -m voice.whisper_stt --install")
    misleading = []
    for session in sessions:
        correct = pilot = pilot_count = false_pilot = 0
        times = []
        for path in files:
            index = int(path.stem.split("_")[-1])
            expected = normalize(EXAMPLES[index])
            with wave.open(str(path)) as wav:
                transcript, delays = replay(session, wav.readframes(wav.getnframes()))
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
    if misleading:
        raise AssertionError(f"Check ambiguous Pilot transcripts in {misleading}")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="monday-commands-") as folder:
        compare(synthesize(Path(folder), EXAMPLES))
