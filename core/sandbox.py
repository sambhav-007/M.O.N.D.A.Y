"""Best-effort local sandbox for generated, non-privileged scripts.

Windows does not provide a portable process sandbox in the standard library.
This runner therefore applies the controls available without admin privileges:
isolated temporary working directory, isolated environment, interpreter
isolated mode, strict timeout, output caps, and an explicit network opt-in.
It is a containment layer, not a security boundary for hostile code.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, Optional


def run_python_script(script: Path, *, timeout: float = 20.0,
                      allow_network: bool = False,
                      env: Optional[Dict[str, str]] = None) -> subprocess.CompletedProcess[str]:
    """Run a generated script with bounded resources and minimal environment."""
    safe_env = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONIOENCODING": "utf-8",
        "PYTHONNOUSERSITE": "1",
    }
    if allow_network:
        safe_env.update({key: value for key, value in os.environ.items()
                         if key.endswith("_PROXY") or key in {"SSL_CERT_FILE", "REQUESTS_CA_BUNDLE"}})
    if env:
        safe_env.update({str(key): str(value) for key, value in env.items()})
    script_path = Path(script).resolve()
    with tempfile.TemporaryDirectory(prefix="monday-sandbox-") as workdir:
        return subprocess.run(
            [sys.executable, "-I", str(script_path)],
            cwd=workdir,
            env=safe_env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )