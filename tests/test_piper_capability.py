from pathlib import Path

from core.capabilities import runtime_capabilities


def test_piper_requires_model_and_sidecar_config(monkeypatch, tmp_path: Path) -> None:
    voice = tmp_path / "voice.onnx"
    voice.write_bytes(b"model")
    monkeypatch.setenv("MONDAY_PIPER_VOICE", str(voice))
    report = runtime_capabilities()["audio"]
    assert report["piper_voice"] is True
    assert report["piper_voice_config"] is False
    assert report["piper_tts"] is False