"""Windows smoke check. Generate synthetic speech and exercise the shipped JS wake gate.

Run py -3.12 -m reports.voice_smoke with local Vosk, Node and pytest installed.
No microphone, speakers, network or desktop input. Temporary audio is deleted on exit.
"""
import json
import os
from pathlib import Path
import runpy
import statistics
import subprocess
import tempfile
import wave

import numpy as np

from voice.live import FRAME_MS, SAMPLES, Utterances

PHRASES = [
    "Monday",
    "Hey Monday",
    "Monday open notepad",
    "Monday write this in notepad",
    "Monday what time is it",
    "Monday write a few lines about AI",
    "Hey Monday what's my battery percentage",
    "Monday pilot mode",
    "Monday stop",
    "We should meet on Monday",
    "Open Notepad",
    "Good morning everyone",
    "Can you lend me some money",
    "I would like a cup of tea",
    "today is Monday afternoon",
    "Monday turn the volume down",
    "Write this in Notepad",
    "Monday please tell me the time",
    "Money",
    "Good Monday morning",
    "Thank you very much",
    "Monday how are you"
]

SYNTHESIZE = r"""
$ErrorActionPreference='Stop'
$speaker=0
Add-Type -AssemblyName System.Speech
$tts=[System.Speech.Synthesis.SpeechSynthesizer]::new()
$format=[System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
$phrases=ConvertFrom-Json $env:MONDAY_TEST_PHRASES
$folder=$env:MONDAY_SAMPLES
foreach ($voice in $tts.GetInstalledVoices()) {
 if (-not $voice.Enabled -or $voice.VoiceInfo.Culture.TwoLetterISOLanguageName -ne 'en') {continue}
 $tts.SelectVoice($voice.VoiceInfo.Name)
 $speaker++
 foreach ($rate in @(-1,1,3)) {
  $tts.Rate=$rate
  for ($idx=0; $idx -lt $phrases.Count; $idx++) {
   $tts.SetOutputToWaveFile((Join-Path $folder ([string]$speaker+'_'+$rate+'_'+$idx+'.wav')), $format)
   $tts.Speak($phrases[$idx])
   $tts.SetOutputToNull()
  }
 }
}
$tts.Dispose()
"""
POSITIVE = {0, 1, 2, 3, 4, 5, 6, 7, 8, 15, 17, 21}


def synthesize(directory, phrases):
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", SYNTHESIZE],
                   env={**os.environ, "MONDAY_SAMPLES": str(directory),
                        "MONDAY_TEST_PHRASES": json.dumps(phrases)}, check=True, timeout=120)
    files = sorted(directory.glob("*.wav"))
    if not files:
        raise RuntimeError("No English SAPI voices installed.")
    return files


def run(directory):
    files = synthesize(directory, PHRASES)
    samples, pauses = [], []
    stream = Utterances()
    size = SAMPLES * 2
    for path in files:
        with wave.open(str(path)) as clip:
            audio = clip.readframes(clip.getnframes())
        pcm = bytes(16000) + audio + bytes(25600)
        pcm += bytes(-len(pcm) % size)
        events, last_speech = [], 0
        for i in range(0, len(pcm), size):
            frame = pcm[i:i + size]
            if np.std(np.frombuffer(frame, dtype="<i2")) > 100:
                last_speech = i
            event = stream.feed(frame)
            if event:
                events.append(event)
                if event["type"] == "final":
                    pauses.append((i - last_speech) // size * FRAME_MS)
        samples.append(events)

    execute = runpy.run_path(str(Path(__file__).resolve().parents[1] / "tests/test_voice_ui.py"))["_run_js"]
    results = execute("const samples = " + json.dumps(samples) + r""";
        const output = [];
        const input = {value: ''};
        global.getCommandInput = () => input;
        global.setTimeout = () => 0;
        Voice.live = true;
        for (const sample of samples) {
            Voice.disarm();
            const commands = [];
            global.sendCommand = () => commands.push(input.value);
            for (const event of sample) {
                if (event.type === 'discard') Voice.disarm();
                else Voice.processOfflineTranscript(event.text, event.type === 'final');
            }
            output.push([Voice.awake || commands.length > 0, commands]);
        }
        console.log(JSON.stringify(output));
    """)
    hits = false_alarms = writes = 0
    for path, (detected, commands) in zip(files, results, strict=True):
        index = int(path.stem.split("_")[-1])
        if index in POSITIVE:
            hits += int(detected)
        else:
            false_alarms += int(detected)
        if index == 3:
            writes += int([cmd.lower() for cmd in commands] == ["write this in notepad"])
        if detected != (index in POSITIVE):
            print("Unexpected wake decision", path.stem, commands)
    groups = len(files) // len(PHRASES)
    print(f"Wake detected {hits}/{groups * len(POSITIVE)}, false wakes {false_alarms}/{groups * (len(PHRASES) - len(POSITIVE))}")
    print(f"Notepad follow-up recognized {writes}/{groups}")
    if pauses:
        print(f"Median endpoint delay {statistics.median(pauses):g} ms of audio after last frame above 100 RMS")
    print("Synthetic wake check only. This does not measure human dictation accuracy or device latency.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="monday-voice-") as root:
        run(Path(root))
