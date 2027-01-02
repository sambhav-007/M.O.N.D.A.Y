"""
M.O.N.D.A.Y. — Real Multimodal Screen Vision Agent
===================================================
Provides real-time screen awareness by capturing active desktop screenshots,
converting to Base64 payloads, and evaluating visual content via Multimodal
a local vision model, opt-in Gemini or active window inspection.
"""

from __future__ import annotations

import os
import sys
import json
import base64
import ctypes
import subprocess
import urllib.request
from ctypes import wintypes
from pathlib import Path
from typing import Any, Dict, Optional

from core.contracts import AgentResult, FileRead, FileWritten, HttpResponse
from core.security import log_action

try:
    from PIL import Image, ImageGrab, ImageStat
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False


#: One definition of where the Gemini REST API lives. `core/cognitive.py` sends
#: to the same endpoint and imports it from here rather than writing it out a
#: second time.
GEMINI_ENDPOINT = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    + ((os.getenv("MONDAY_REMOTE_MODEL") or "gemini-2.5-flash")
       if os.getenv("MONDAY_REMOTE_PROVIDER", "gemini").lower() == "gemini" else "gemini-2.5-flash")
    + ":generateContent"
)


def load_gemini_api_key() -> Optional[str]:
    """Locates a Google API key in the environment or a `.env` file.

    `OPENAI_API_KEY` used to be third in this list, and every caller sends what
    this returns to `generativelanguage.googleapis.com` — so a machine with an
    OpenAI key and no Gemini key would have handed that key to Google. A
    credential for one provider is not a credential for another, however much
    the call site would like one to exist.
    """
    for k in ["GEMINI_API_KEY", "GOOGLE_API_KEY"]:
        val = os.environ.get(k)
        if val and len(val.strip()) > 10:
            return val.strip()

    # Never inherit a credential from a sibling checkout or an unrelated parent folder.
    possible_env_files = [Path(__file__).resolve().parent.parent / ".env"]

    for env_path in possible_env_files:
        if env_path.exists():
            try:
                with open(env_path, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line.startswith("GEMINI_API_KEY=") or line.startswith("GOOGLE_API_KEY="):
                            key_val = line.split("=", 1)[1].strip('"\'')
                            if key_val and len(key_val) > 10:
                                os.environ["GEMINI_API_KEY"] = key_val
                                return key_val
            except Exception:
                pass
    return None


class VisionAgent:
    """Real Multimodal Computer Vision & Screen Awareness Agent."""

    def __init__(self) -> None:
        self.name = "VisionAgent"
        self.api_key = load_gemini_api_key()

    def get_active_window_title(self) -> str:
        """Retrieves the title of the currently active foreground window on OS."""
        if sys.platform == "win32":
            try:
                hwnd = ctypes.windll.user32.GetForegroundWindow()
                length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
                buff = ctypes.create_unicode_buffer(length + 1)
                ctypes.windll.user32.GetWindowTextW(hwnd, buff, length + 1)
                if buff.value:
                    return buff.value
            except Exception:
                pass
            try:
                ps_cmd = "(Get-Process | Where-Object {$_.MainWindowTitle -ne ''} | Select-Object -First 1).MainWindowTitle"
                res = subprocess.run(["powershell", "-Command", ps_cmd], capture_output=True, text=True, timeout=3)
                if res.stdout.strip():
                    return res.stdout.strip()
            except Exception:
                pass
        return "M.O.N.D.A.Y. Console Active Window"

    def get_active_window_metadata(self) -> Dict[str, Any]:
        """Return safe, non-content metadata for the foreground window."""
        metadata: Dict[str, Any] = {"title": self.get_active_window_title()}
        if sys.platform != "win32":
            return metadata
        try:
            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            rect = wintypes.RECT()
            if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                metadata["bounds"] = {
                    "left": rect.left, "top": rect.top,
                    "right": rect.right, "bottom": rect.bottom,
                }
        except Exception:
            pass
        return metadata

    def extract_local_ocr(self, image_path: str) -> Dict[str, Any]:
        """Read visible text locally with Windows OCR or optional Tesseract."""
        if not PIL_AVAILABLE:
            return AgentResult.not_configured("Offline OCR", needs="the Pillow package").as_dict()
        try:
            from core.pilot import screen_text

            with Image.open(image_path) as image:
                lines = screen_text.ocr(image)
            if lines:
                if screen_text.asks_for_secret(lines):
                    return AgentResult.failed(
                        "A credential prompt is visible. I won't read that screen aloud.",
                        error="SCREEN_CONTAINS_SECRET",
                    ).as_dict()
                text = "\n".join(" ".join(str(word[0]) for word in line) for line in lines).strip()
                if text:
                    return AgentResult.ok(
                        "Windows OCR completed locally.",
                        evidence=FileRead(path=image_path, bytes_read=Path(image_path).stat().st_size),
                        data={"text": text, "characters": len(text), "engine": "windows-ocr"},
                    ).as_dict()
        except (OSError, ValueError):
            pass
        try:
            import pytesseract  # type: ignore
            text = pytesseract.image_to_string(Image.open(image_path)).strip()
        except ImportError:
            return AgentResult.not_configured("Offline OCR", needs="pytesseract and Tesseract OCR").as_dict()
        except Exception as exc:
            return AgentResult.failed(f"Offline OCR failed: {exc}", error="OCR_FAILED").as_dict()
        return AgentResult.ok(
            "Offline OCR completed.",
            evidence=FileRead(path=image_path, bytes_read=Path(image_path).stat().st_size),
            data={"text": text, "characters": len(text), "engine": "tesseract"},
        ).as_dict()

    def capture_active_screen(self) -> Dict[str, Any]:
        """Captures screenshot of active screen and saves to scratch directory."""
        if not PIL_AVAILABLE:
            return AgentResult.not_configured(
                "Screen capture", needs="the Pillow package"
            ).as_dict()

        try:
            try:
                screenshot = ImageGrab.grab()
            except Exception as grab_err:
                # This used to fall back to `Image.new("RGB", (1920, 1080),
                # color=(15, 15, 25))` — a blank dark rectangle — and then report
                # "✓ Screen captured (1920x1080)" and hand its base64 to the
                # vision analyser. Every downstream answer about "what's on my
                # screen" would then describe an image that was never on it.
                return AgentResult.failed(
                    f"I couldn't capture the screen: {grab_err}",
                    error="SCREEN_CAPTURE_FAILED",
                ).as_dict()

            from core.config import SCRATCH_DIR
            out_dir = SCRATCH_DIR
            out_dir.mkdir(parents=True, exist_ok=True)
            out_path = out_dir / "active_screen.png"
            screenshot.save(out_path, format="PNG")

            # Convert screenshot to Base64
            with open(out_path, "rb") as f:
                base64_data = base64.b64encode(f.read()).decode("utf-8")

            log_action("capture_screen", str(out_path), 1, "success", self.name)
            return AgentResult.ok(
                f"✓ Screen captured ({screenshot.width}x{screenshot.height}).",
                evidence=FileWritten(
                    path=str(out_path), bytes_written=out_path.stat().st_size
                ),
                data={
                    "path": str(out_path),
                    "width": screenshot.width,
                    "height": screenshot.height,
                    "base64": base64_data,
                },
            ).as_dict()
        except Exception as e:
            return AgentResult.failed(
                f"Screen capture failed: {e}", error="SCREEN_CAPTURE_FAILED"
            ).as_dict()

    def _query_multimodal_api(self, prompt: str, base64_img: str) -> Optional[str]:
        """
        Sends Base64 screenshot payload and user prompt to real Multimodal Gemini Vision API endpoint.
        """
        from core.providers import remote_allowed
        if not remote_allowed("screen") or os.getenv("MONDAY_REMOTE_PROVIDER", "gemini").lower() != "gemini":
            return None
        api_key = self.api_key or load_gemini_api_key()
        if not api_key:
            return None

        # Call the configured Gemini Vision REST endpoint. The key goes in a header, not
        # in the query string: URLs are the part of a request that gets logged,
        # kept in proxy history and pasted into bug reports.
        url = GEMINI_ENDPOINT
        payload = {
            "contents": [{
                "parts": [
                    {"text": f"You are M.O.N.D.A.Y. Multimodal Vision Engine. Examine this active screen screenshot image and answer the user query in detail: '{prompt}'"},
                    {
                        "inline_data": {
                            "mime_type": "image/png",
                            "data": base64_img
                        }
                    }
                ]
            }]
        }

        try:
            req_data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(url, data=req_data, headers={
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
            })
            with urllib.request.urlopen(req, timeout=15) as resp:
                result = json.loads(resp.read().decode("utf-8"))
                candidates = result.get("candidates", [])
                if candidates and "content" in candidates[0]:
                    parts = candidates[0]["content"].get("parts", [])
                    if parts:
                        return parts[0].get("text")
        except Exception:
            pass
        return None

    def analyze_screen_context(self, user_query: str) -> Dict[str, Any]:
        """
        Captures the active screen and uses local vision, opted-in Gemini, or local OCR.
        """
        capture_res = self.capture_active_screen()
        if not capture_res.get("success"):
            return capture_res

        screen_path = capture_res.get("path")
        base64_img = capture_res.get("base64", "")
        width = capture_res.get("width", 1920)
        height = capture_res.get("height", 1080)
        window_metadata = self.get_active_window_metadata()
        win_title = str(window_metadata.get("title", ""))

        from core.pilot.assistant_tools import local_screen
        from core.contracts import ModelAnswered
        answer = local_screen(user_query, base64_img)
        if answer:
            model = os.environ["MONDAY_VISION_MODEL"]
            log_action("analyze_screen_context", "local", 1, "success", self.name)
            return AgentResult.ok(
                answer, evidence=ModelAnswered(model=model, host="local"),
                data={"vision_model_used": True, "model": model, "image_path": screen_path},
            ).as_dict()

        # Hosted image processing has a separate opt-in.
        api_response = self._query_multimodal_api(user_query, base64_img)
        if api_response:
            msg = f"✓ Screen Vision Analysis (Gemini Multimodal) for '{user_query}':\n  • Active Foreground Window: \"{win_title}\"\n  • Analysis: {api_response.strip()}"
            log_action("analyze_screen_context", user_query, 1, "success", self.name, {"image": screen_path, "mode": "gemini_multimodal_vision"})
            return AgentResult.ok(
                msg,
                evidence=HttpResponse(
                    status=200,
                    url=GEMINI_ENDPOINT,
                ),
                data={
                    "query": user_query,
                    "image_path": screen_path,
                    "multimodal_llm": True,
                },
            ).as_dict()

        # Step 2: use local OCR when available before reporting limited context.
        ocr = self.extract_local_ocr(str(screen_path))
        if ocr.get("error") == "SCREEN_CONTAINS_SECRET":
            return ocr
        ocr_data = ocr.get("data")
        if not isinstance(ocr_data, dict):
            ocr_data = {key: ocr[key] for key in ("text", "characters", "engine") if key in ocr}
        if ocr.get("success") and ocr_data.get("text"):
            text = ocr_data["text"]
            return AgentResult.ok(
                f"✓ Local OCR read the active screen for '{user_query}'.\n  • Active window: \"{win_title}\"\n  • Text:\n{text}",
                evidence=ocr.get("evidence"),
                data={"query": user_query, "image_path": screen_path,
                      "active_window": window_metadata, "ocr": ocr_data},
            ).as_dict()

        # Step 3: no vision model or local OCR — report what can actually be observed.
        #
        # This branch used to be headed "✓ Screen Vision Analysis" and end with
        # "Visual Inspection: Onscreen content identified under active title",
        # having identified no content whatsoever. It reads the window title from
        # the OS and computes mean pixel brightness; nothing looks at what is on
        # the screen. Asked "what's the error on my screen", it answered with a
        # luminance figure dressed as an analysis. Without a Gemini key there is
        # no vision here, and saying so is more useful than a confident
        # non-answer.
        try:
            img = Image.open(screen_path)
            stat = ImageStat.Stat(img)
            brightness = sum(stat.mean) / len(stat.mean)
            aspect_ratio = round(width / height, 2)
            detail = (
                f"  • Active window title: \"{win_title}\"\n"
                f"  • Dimensions: {width}x{height} (aspect {aspect_ratio})\n"
                f"  • Mean brightness: {brightness:.1f}/255"
            )
        except Exception:
            detail = f"  • Active window title: \"{win_title}\" ({width}x{height})"

        vision_desc = (
            f"I captured the screen but can't read what's on it — that needs a "
            f"local vision model (MONDAY_VISION_MODEL) or enabled Gemini screen sharing. Here's what I can tell you "
            f"about it:\n{detail}\n"
            f"  • Saved to: {screen_path}"
        )

        log_action("analyze_screen_context", user_query, 1, "partial", self.name, {"image": screen_path, "mode": "active_window_only"})
        return AgentResult.ok(
            vision_desc,
            evidence=FileRead(path=str(screen_path), bytes_read=len(base64_img)),
            data={
                "query": user_query,
                "image_path": screen_path,
                "active_window": win_title,
                "active_window_metadata": window_metadata,
                "vision_model_used": False,
            },
        ).as_dict()
