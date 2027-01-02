"""Regression coverage for the native desktop launcher bridge."""

import app
import api.main as api_main


def test_pywebview_bridge_does_not_supply_tier2_approval(monkeypatch):
    captured = {}

    class FakePlanner:
        def process_command(self, command, user_approved=False):
            captured["command"] = command
            captured["user_approved"] = user_approved
            return {"success": True}

    monkeypatch.setattr(api_main, "get_planner", lambda: FakePlanner())

    result = app.DesktopWindowApi().execute_command("kill notepad")

    assert result == {"success": True}
    assert captured == {"command": "kill notepad", "user_approved": False}


def test_native_webview_fallback_opens_the_full_browser_ui(monkeypatch, capsys):
    opened = []
    monkeypatch.setattr("webbrowser.open", lambda url: opened.append(url) or True)

    assert app.launch_browser_fallback("http://127.0.0.1:8123/app") is True

    assert opened == ["http://127.0.0.1:8123/app"]
    assert "Keep this terminal open" in capsys.readouterr().out


def test_browser_ui_fallback_reports_failure(monkeypatch, capsys):
    monkeypatch.setattr("webbrowser.open", lambda _url: False)

    assert app.launch_browser_fallback("http://127.0.0.1:8123/app") is False

    assert "did not open" in capsys.readouterr().out
