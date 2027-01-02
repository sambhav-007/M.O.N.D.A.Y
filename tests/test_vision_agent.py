from PIL import Image

from agents.vision_agent import VisionAgent
from core.pilot import screen_text


def _agent_without_credentials():
    agent = VisionAgent.__new__(VisionAgent)
    agent.name = "VisionAgent"
    return agent


def test_screen_ocr_uses_windows_reader_before_optional_tesseract(tmp_path, monkeypatch):
    image_path = tmp_path / "screen.png"
    Image.new("RGB", (8, 8)).save(image_path)
    monkeypatch.setattr(
        screen_text,
        "ocr",
        lambda _image: [[["Account", 0, 0, 30, 10], ["balance", 32, 0, 35, 10]]],
    )
    monkeypatch.setattr(screen_text, "asks_for_secret", lambda _lines: False)

    result = VisionAgent.extract_local_ocr(_agent_without_credentials(), str(image_path))

    assert result["success"]
    assert result["text"] == "Account balance"
    assert result["engine"] == "windows-ocr"


def test_screen_ocr_refuses_visible_credential_prompts(tmp_path, monkeypatch):
    image_path = tmp_path / "screen.png"
    Image.new("RGB", (8, 8)).save(image_path)
    monkeypatch.setattr(
        screen_text,
        "ocr",
        lambda _image: [[["Password", 0, 0, 40, 10]]],
    )
    monkeypatch.setattr(screen_text, "asks_for_secret", lambda _lines: True)

    result = VisionAgent.extract_local_ocr(_agent_without_credentials(), str(image_path))

    assert not result["success"]
    assert result["error"] == "SCREEN_CONTAINS_SECRET"
    assert "text" not in result


def test_screen_analysis_returns_local_ocr_without_a_vision_model(tmp_path, monkeypatch):
    image_path = tmp_path / "screen.png"
    Image.new("RGB", (8, 8)).save(image_path)
    agent = _agent_without_credentials()
    monkeypatch.setattr(
        agent,
        "capture_active_screen",
        lambda: {
            "success": True,
            "path": str(image_path),
            "base64": "local-test-image",
            "width": 8,
            "height": 8,
        },
    )
    monkeypatch.setattr(agent, "get_active_window_metadata", lambda: {"title": "Chrome"})
    monkeypatch.setattr(agent, "_query_multimodal_api", lambda *_args: None)
    monkeypatch.setattr("core.pilot.assistant_tools.local_screen", lambda *_args: None)
    monkeypatch.setattr(
        screen_text,
        "ocr",
        lambda _image: [[["Account", 0, 0, 30, 10], ["balance", 32, 0, 35, 10]]],
    )
    monkeypatch.setattr(screen_text, "asks_for_secret", lambda _lines: False)

    result = agent.analyze_screen_context("On the screen")

    assert result["success"]
    assert "Account balance" in result["message"]
    assert result["ocr"]["engine"] == "windows-ocr"
