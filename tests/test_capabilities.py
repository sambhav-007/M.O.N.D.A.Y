from core.capabilities import runtime_capabilities


def test_capability_report_is_explicit_and_side_effect_free() -> None:
    report = runtime_capabilities()
    assert report["security"]["tier2_confirmation"] is True
    assert "audio" in report
    assert "vision" in report
    assert "browser" in report
    assert "windows_ocr_helper" in report["vision"]
    assert report["integrations"]["whatsapp"]["web_fallback"] is True
    assert report["integrations"]["whatsapp"]["desktop_send_implemented"] is True
    assert report["integrations"]["whatsapp"]["web_send_implemented"] is False
    assert report["integrations"]["whatsapp"]["desktop_app_session_checked"] is False
    assert report["integrations"]["home_assistant"]["implemented_device_families"] == [
        "light", "switch", "fan", "media_player", "cover", "lock"
    ]
