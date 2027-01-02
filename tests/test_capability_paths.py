from pathlib import Path

from core.capabilities import runtime_capabilities


def test_capability_report_uses_configured_vosk_model(monkeypatch, tmp_path: Path) -> None:
    model = tmp_path / "vosk-model"
    model.mkdir()
    monkeypatch.setenv("MONDAY_VOSK_MODEL", str(model))
    monkeypatch.setenv("MONDAY_STT", "vosk")
    assert runtime_capabilities()["audio"]["offline_stt_model"] is True


def test_missing_playwright_browser_is_not_inferred_from_package(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(tmp_path))
    assert runtime_capabilities()["browser"]["playwright_browser"] is False