"""Local compatibility probe. Does not capture the desktop, record, click, or play audio."""
import json
import platform
from pathlib import Path
from tempfile import TemporaryDirectory

from core import config  # Load the same project environment as the desktop app.
from core.pilot import screen_text
from voice import tts, live, whisper_stt


def probe():
    results = dict(platform=platform.platform(), python=platform.python_version())
    try:
        from PIL import Image, ImageDraw, ImageFont
        with Image.new("RGB", (520, 100), "white") as img:
            ImageDraw.Draw(img).text((16, 10), "Monday 42", fill="black", font=ImageFont.truetype("arial.ttf", 48))
            results["windows_ocr"] = bool(screen_text.find(screen_text.ocr(img) or [], "Monday 42"))
    except Exception as exc:
        results["windows_ocr"] = type(exc).__name__
    try:
        import io
        import os
        import base64
        from PIL import Image
        from core.pilot.assistant_tools import local_screen

        if os.getenv("MONDAY_VISION_MODEL"):
            sample = io.BytesIO()
            Image.new("RGB", (320, 240), (0, 0, 255)).save(sample, format="PNG")
            answer = local_screen("What is the main color? Respond with one word.",
                                  base64.b64encode(sample.getvalue()))
            results["local_vision_color"] = answer.strip().casefold().rstrip(".") == "blue"
        else:
            results["local_vision_color"] = "unconfigured"
    except Exception as exc:
        results["local_vision_color"] = type(exc).__name__
    try:
        devices = live.input_devices()
        results["inputs"] = len(devices)
        results["input_apis"] = sorted({device["host"] for device in devices})
    except Exception as exc:
        results["inputs"] = type(exc).__name__
    try:
        import uiautomation as auto
        results["uia_desktop_root"] = bool(auto.GetRootControl().ControlTypeName)
    except Exception as exc:
        results["uia_desktop_root"] = type(exc).__name__
    with TemporaryDirectory(dir=Path.cwd()) as tmp:
        output = Path(tmp) / "speech.wav"
        speech = tts.synthesize("Please open a new tab in the browser.", output)
        results["synthesized"] = speech.engine if speech.ok else speech.error
        if speech.ok:
            try:
                model = whisper_stt.load()
                if model:
                    import wave
                    import numpy as np
                    from scipy.signal import resample_poly
                    with wave.open(str(output), "rb") as wav:
                        samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
                        pcm = resample_poly(samples.astype(float), 16000, wav.getframerate())
                    results["whisper"] = whisper_stt.recognize(model, pcm.clip(-32768, 32767).astype("<i2").tobytes())
                else:
                    results["whisper"] = "unavailable"
            except Exception as exc:
                results["whisper"] = f"{type(exc).__name__}: {exc}"
    return results


if __name__ == "__main__":
    print(json.dumps(probe(), indent=2))
