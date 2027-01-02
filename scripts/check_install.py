"""Run with the clean environment's python -I after installing the wheel."""
import os
import sys
import subprocess
from importlib.metadata import distribution
from pathlib import Path
from tempfile import TemporaryDirectory

dist = distribution("monday-ai")
files = {str(f).replace("\\", "/") for f in dist.files}
required = {
    "core/pilot/ocr.ps1", "core/pilot/NOTICE", "core/pilot/LICENSE",
    "ui/index.html", "ui/status.html", "ui/vendor/three.min.js", "ui/vendor/fonts.css",
    "models/intent_classifier.joblib", "models/intent_classifier.corpus.txt",
    "models/task_eta_regressor.joblib", "data/synthetic/commands.csv",
    "data/synthetic/action_tasks.csv", "data/synthetic/action_sessions.csv",
    "voice/tts.py", "api/main.py", "datagen/commands.py",
}
assert required <= files, sorted(required - files)
assert any(f.endswith(".woff2") for f in files)
assert not any(f.startswith(("routes/", "skills/", "codec_", "tests/"))
               or f.endswith((".env", ".db", "google_token.json")) for f in files)
assert sys.flags.isolated, "Use python -I to avoid importing from the checkout"
with TemporaryDirectory() as scratch:
    os.environ.update(MONDAY_USER_DATA_DIR=scratch, MONDAY_LLM="off", MONDAY_WEB="off",
                      MONDAY_TTS="off", MONDAY_REMOTE_LLM="off")
    entries = {e.name: e.load() for e in dist.entry_points if e.group == "console_scripts"}
    for name in ("monday", "monday-desktop"):
        assert callable(entries[name])
        source = Path(sys.modules[entries[name].__module__].__file__).resolve()
        assert source.is_relative_to(Path(sys.prefix).resolve()), source
    from api.main import app
    from ml.intent_classifier import get_trained_classifier
    from ml.task_eta_regression import get_trained_regressor
    from core.skills_builtin import build_builtin_registry
    from unittest.mock import Mock

    assert "/agent/execute" in app.openapi()["paths"]
    assert get_trained_classifier().predict(["what time is it"])[0]
    assert hasattr(get_trained_regressor(), "predict")
    registry = build_builtin_registry(Mock())
    assert registry.get("send_whatsapp_message")
    # Start the installed console scripts from an unrelated working directory.
    # The desktop test serves a loopback health check without opening a window.
    bin_dir = Path(sys.executable).parent
    for name, args, reply, expected in [
        ("monday", [], "exit\n", "Goodbye"),
        ("monday-desktop", ["--test", "--port", "0"], "", "verified cleanly"),
    ]:
        command = bin_dir / (name + ".exe" if os.name == "nt" else name)
        run = subprocess.run([str(command), *args], cwd=scratch, input=reply, capture_output=True,
                             encoding="utf-8", errors="replace", timeout=90,
                             env={**os.environ, "MONDAY_PREWARM": "off", "PYTHONUTF8": "1",
                                  "PYTHONPATH": "", "NO_COLOR": "1"})
        assert run.returncode == 0 and expected in run.stdout, (name, run.stdout[-600:], run.stderr[-600:])
    print(f"Installed {dist.version}, both entry points loaded, {len(registry.skills)} skills.")
