from pathlib import Path

from core.sandbox import run_python_script


def test_sandbox_uses_isolated_working_directory(tmp_path: Path) -> None:
    script = tmp_path / "check.py"
    script.write_text("from pathlib import Path\nprint(Path.cwd().name.startswith('monday-sandbox-'))\n", encoding="utf-8")
    result = run_python_script(script)
    assert result.returncode == 0
    assert result.stdout.strip() == "True"


def test_sandbox_does_not_inherit_application_secrets(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MONDAY_TEST_SECRET", "hidden")
    script = tmp_path / "env.py"
    script.write_text("import os\nprint(os.getenv('MONDAY_TEST_SECRET', 'missing'))\n", encoding="utf-8")
    result = run_python_script(script)
    assert result.stdout.strip() == "missing"