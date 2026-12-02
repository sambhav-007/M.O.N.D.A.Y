from core.capabilities import runtime_capabilities


def test_capability_report_is_explicit_and_side_effect_free() -> None:
    report = runtime_capabilities()
    assert report["security"]["tier2_confirmation"] is True
    assert "audio" in report
    assert "vision" in report
    assert "browser" in report