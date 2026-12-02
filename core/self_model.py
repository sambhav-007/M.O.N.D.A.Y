"""Operational self-model and guarded evolution primitives.

This is introspection, not consciousness. It describes observable runtime
state and keeps code evolution proposal-based so an assistant cannot silently
rewrite its own safety boundaries or execute arbitrary host commands.
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath
from typing import Any, Dict, Optional

from core.security import TIER_1_ACTIONS, TIER_2_ACTIONS, get_action_history
from core.capabilities import runtime_capabilities


class SelfModel:
    """Read-only operational state plus explicitly requested change proposals."""

    def __init__(self, planner: Any) -> None:
        self.planner = planner
        self.started_at = datetime.now(timezone.utc).isoformat()

    def snapshot(self) -> Dict[str, Any]:
        """Return a bounded snapshot suitable for UI or LLM context."""
        decision = getattr(self.planner, "last_routing_decision", None)
        return {
            "identity": "M.O.N.D.A.Y.",
            "self_awareness": "operational_introspection_only",
            "started_at": self.started_at,
            "process_id": os.getpid(),
            "python": sys.version.split()[0],
            "autonomy_running": bool(getattr(getattr(self.planner, "autonomy_daemon", None), "running", False)),
            "pending_approval": bool(getattr(self.planner, "pending_clarification", None)),
            "last_route": decision.as_dict() if decision and hasattr(decision, "as_dict") else None,
            "recent_actions": get_action_history(limit=10),
            "capabilities": {
                "tier_1": sorted(TIER_1_ACTIONS),
                "tier_2_gated": sorted(TIER_2_ACTIONS),
                "runtime": runtime_capabilities(),
            },
        }

    def propose_change(self, description: str, paths: list[str]) -> Dict[str, Any]:
        """Create a reviewable change proposal without modifying files."""
        clean_paths = [str(Path(path)) for path in paths if path]
        forbidden = [
            p for p in clean_paths
            if p.startswith("..") or Path(p).is_absolute() or PureWindowsPath(p).is_absolute()
        ]
        if forbidden or not description.strip() or not clean_paths:
            return {"success": False, "error": "INVALID_CHANGE_PROPOSAL"}
        return {
            "success": True,
            "proposal": {
                "description": description.strip()[:500],
                "paths": clean_paths[:20],
                "requires_user_approval": True,
                "can_modify_security_policy": False,
            },
        }

    def verify_workspace(self) -> Dict[str, Any]:
        """Run a bounded syntax check; never executes generated project code."""
        root = Path(__file__).resolve().parent.parent
        result = subprocess.run(
            [sys.executable, "-m", "compileall", "-q", "api", "agents", "core", "voice"],
            cwd=root, capture_output=True, text=True, timeout=60,
        )
        return {
            "success": result.returncode == 0,
            "returncode": result.returncode,
            "stderr": result.stderr[-1000:],
            "verified": "python_syntax",
        }