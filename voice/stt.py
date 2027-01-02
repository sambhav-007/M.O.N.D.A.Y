"""Local PCM transcription with shared Whisper and Vosk acoustic models."""

from __future__ import annotations

import json
import os
from threading import Lock
from dataclasses import dataclass
from pathlib import Path

#: Where the Vosk model lives. Vosk ships no model with the package; it is a
#: separate ~50 MB download, so an unset path means "not configured" rather than
#: a guess that fails somewhere less obvious.
#:
#:     https://alphacephei.com/vosk/models  →  vosk-model-small-en-us-0.15
VOSK_MODEL = os.environ.get(
    "MONDAY_VOSK_MODEL", str(Path(__file__).resolve().parents[1] / "models" / "vosk-model-small-en-us")
)

#: 16 kHz mono is what the small model expects and what `sounddevice` records.
SAMPLE_RATE = 16000


@dataclass(frozen=True)
class Heard:
    """What was transcribed, and by what."""

    ok: bool
    transcript: str = ""
    engine: str = ""
    offline: bool = False
    error: str = ""
    detail: str = ""


_REGIONAL = {
    "en-IN": ("MONDAY_VOSK_EN_IN", "vosk-model-small-en-in-0.4"),
    "hi-IN": ("MONDAY_VOSK_HI_IN", "vosk-model-small-hi-0.22"),
}


def regional_model(language):
    """Optional regional acoustic models, installed alongside the default model."""
    if language in _REGIONAL:
        variable, folder = _REGIONAL[language]
        path = Path(os.getenv(variable) or Path(__file__).resolve().parents[1] / "models" / folder)
        if (path / "am" / "final.mdl").is_file():
            return str(path)
    return None


def vosk_available() -> bool:
    """Whether offline transcription is actually possible right now."""
    if not Path(VOSK_MODEL).exists():
        return False
    try:
        import vosk  # noqa: F401

        return True
    except ImportError:
        return False


_model_lock = Lock()
_model = None
_loaded_path = None


def _acoustic_model(path=None):
    """Share only the read-only acoustic model across streams."""
    import vosk

    global _model, _loaded_path
    path = path or VOSK_MODEL
    with _model_lock:
        if _model is None or _loaded_path != path:
            vosk.SetLogLevel(-1)
            _model = vosk.Model(path)
            _loaded_path = path
        return _model


def prewarm():
    """Load weights without opening an input device or creating a stream."""
    try:
        from voice import whisper_stt
        whisper_stt.load()
        if vosk_available():
            _acoustic_model()
    except Exception:
        # Voice activation will surface an unavailable or invalid installation.
        return


def new_decoder(sample_rate=SAMPLE_RATE, *, path=None):
    import vosk

    return vosk.KaldiRecognizer(_acoustic_model(path), sample_rate)


def transcribe_pcm(pcm: bytes, sample_rate: int = SAMPLE_RATE, *, preserve_case: bool = False) -> Heard:
    """Transcribes 16-bit mono PCM offline. Never raises.

    Takes bytes rather than a path on purpose: the recording already exists in
    memory as a numpy array, and writing a WAV only to read it back is how a
    decoder — and therefore FFmpeg — creeps into the dependency list.
    """
    if not pcm:
        return Heard(ok=False, error="NO_AUDIO", detail="nothing was recorded")
    if len(pcm) % 2 or not isinstance(sample_rate, int) or not 8000 <= sample_rate <= 192000:
        return Heard(ok=False, error="INVALID_PCM", detail="expected 16-bit mono PCM at 8 to 192 kHz")
    # Match the completed-utterance path in live voice. No command vocabulary
    # hints for arbitrary audio. MONDAY_STT=vosk keeps the Vosk-only path.
    try:
        from voice import whisper_stt
        model = whisper_stt.load()
        if model is not None:
            audio = pcm
            if sample_rate != SAMPLE_RATE:
                import numpy as np
                from scipy.signal import resample_poly
                signal = np.frombuffer(pcm, dtype="<i2").astype(float)
                samples = resample_poly(signal, SAMPLE_RATE, sample_rate)
                audio = samples.clip(-32768, 32767).astype("<i2").tobytes()
            text = whisper_stt.recognize(model, audio, hints="")
            if not text:
                return Heard(ok=False, engine="whisper", offline=True, error="NO_SPEECH",
                             detail="no clear speech detected")
            return Heard(ok=True, transcript=text if preserve_case else text.casefold(),
                         engine="whisper", offline=True)
    except Exception as exc:
        if not vosk_available():
            return Heard(ok=False, error="WHISPER_FAILED", detail=type(exc).__name__)

    if not vosk_available():
        return Heard(
            ok=False,
            error="VOSK_UNAVAILABLE",
            detail=(
                f"No offline model at '{VOSK_MODEL}'. Download "
                "vosk-model-small-en-us-0.15 and set MONDAY_VOSK_MODEL."
            ),
        )

    try:
        recognizer = new_decoder(sample_rate)
        recognizer.AcceptWaveform(pcm)
        result = json.loads(recognizer.FinalResult() or "{}")
    except Exception as exc:  # noqa: BLE001
        return Heard(ok=False, error="VOSK_FAILED", detail=f"{type(exc).__name__}: {exc}")

    text = str(result.get("text", "")).strip()
    if not text:
        # Silence is not a failure of the recogniser, and saying "recognition
        # failed" when the user simply did not speak sends them debugging the
        # wrong thing.
        return Heard(ok=False, engine="vosk", offline=True, error="NO_SPEECH",
                     detail="the recording contained no recognisable speech")
    return Heard(ok=True, transcript=text, engine="vosk", offline=True)


def install_regional():
    """Install two optional, pinned speech previews. Never download during capture."""
    import hashlib
    import tempfile
    import zipfile

    import httpx

    checksums = {
        "hi-IN": "7c50a10866889f0ac21d912c20537a055a597ed09fc1d3e5bcd798f9f0017e48",
        "en-IN": "20663dcac4d5cb783a579c54d98339344a688e4ec6e1b4a4b059fd1235454cc7",
    }
    root = Path(__file__).resolve().parents[1] / "models"
    root.mkdir(exist_ok=True)
    with httpx.Client(follow_redirects=True, timeout=90) as client:
        for language, checksum in checksums.items():
            _, name = _REGIONAL[language]
            target = root / name
            if regional_model(language):
                print(f"Using existing {language} preview.")
                continue
            if target.exists():
                raise FileExistsError(f"Move the incomplete model at {target} before installing.")
            print(f"Installing {name}…", flush=True)
            with tempfile.TemporaryDirectory(dir=root) as directory:
                archive = Path(directory) / "model.zip"
                digest = hashlib.sha256()
                url = f"https://alphacephei.com/vosk/models/{name}.zip"
                with client.stream("GET", url) as response, archive.open("wb") as out:
                    response.raise_for_status()
                    for block in response.iter_bytes(262144):
                        digest.update(block)
                        out.write(block)
                if digest.hexdigest() != checksum:
                    raise RuntimeError(f"Checksum mismatch for {name}.")
                with zipfile.ZipFile(archive) as bundle:
                    bundle.extractall(directory)
                (Path(directory) / name).rename(target)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install-regional", action="store_true", required=True)
    parser.parse_args()
    install_regional()
