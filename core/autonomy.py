"""Read-only, bounded background observations for M.O.N.D.A.Y."""

from __future__ import annotations

import time
import threading
from pathlib import Path
from typing import Any, Dict, List

from core.security import log_action


class AutonomyDaemon:
    """Proactive Background Autonomy Daemon for M.O.N.D.A.Y."""

    def __init__(self, check_interval_seconds: float = 30.0) -> None:
        self.name = "AutonomyDaemon"
        self.check_interval = check_interval_seconds
        self.running = False
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self.notifications: List[Dict[str, Any]] = []

    def start(self) -> None:
        """Starts the background autonomy thread."""
        if not self.running:
            self.running = True
            self._stop_event.clear()
            self._thread = threading.Thread(target=self._run_daemon, daemon=True)
            self._thread.start()
            print("🤖 Proactive Background Autonomy Daemon Started.")

    def stop(self) -> None:
        """Stops the background autonomy thread."""
        self.running = False
        self._stop_event.set()

    def scan_and_organize_downloads(self) -> Dict[str, Any]:
        """List invoice-like PDF metadata without opening or moving files."""
        downloads = Path.home() / "Downloads"
        candidates: List[Dict[str, Any]] = []
        if downloads.is_dir():
            try:
                for path in downloads.iterdir():
                    if (path.is_file() and not path.is_symlink()
                            and path.suffix.lower() == ".pdf"
                            and any(word in path.name.casefold() for word in ("invoice", "receipt"))):
                        try:
                            candidates.append({"name": path.name, "size": path.stat().st_size})
                        except OSError:
                            continue
            except OSError as exc:
                message = f"I couldn't inspect Downloads: {exc}"
                log_action("proactive_autonomy_scan", "Downloads", 1, "failure", self.name,
                           {"error": str(exc)})
                return {"processed": 0, "candidates": 0, "message": message, "error": str(exc)}

        count = len(candidates)
        notif_msg = (
            f"I found {count} invoice or receipt PDF(s) in Downloads. "
            "I did not open or move any files."
        )
        notif = {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "processed": 0,
            "candidates": count,
            "files": candidates,
            "message": notif_msg,
        }
        self.notifications.append(notif)
        log_action("proactive_autonomy_scan", "Downloads", 1, "observed", self.name,
                   {"candidates": count})
        return notif

    def _run_daemon(self) -> None:
        """Daemon worker loop running in background."""
        while self.running:
            try:
                self.scan_and_organize_downloads()
            except (OSError, RuntimeError) as exc:
                log_action("proactive_autonomy_scan", "Downloads", 1, "failure", self.name,
                           {"error": str(exc)})
            self._stop_event.wait(self.check_interval)

    def recent_notifications(self, limit: int = 20) -> List[Dict[str, Any]]:
        """Return recent notifications without exposing mutable internal state."""
        return [dict(item) for item in self.notifications[-max(0, limit):]]
