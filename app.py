"""
M.O.N.D.A.Y. — Living 3D AI Entity Native Desktop GUI App
=========================================================
Launches a native OS desktop GUI application window displaying
the 3D WebGL Living Entity connected live to the Master Planner engine.
"""

from __future__ import annotations

import argparse
import socket
import os
import sys
import time
import threading

# Force Windows console stdout/stderr to UTF-8 with errors='replace'
if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import uvicorn
from pathlib import Path
from typing import Optional

# Ensure M.O.N.D.A.Y root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def reserve_local_port(host: str, port: int) -> socket.socket:
    """Hold the socket until Uvicorn takes it so the UI connects to our own process."""
    import errno
    if host not in {"localhost", "127.0.0.1"}:
        raise ValueError("Desktop mode requires localhost or 127.0.0.1.")
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            listener.bind((host, port))
        except OSError as exc:
            if exc.errno not in {errno.EADDRINUSE, errno.EACCES, 10048, 10013} or not port:
                raise
            listener.bind((host, 0))
        return listener
    except Exception:
        listener.close()
        raise


# Set by the server thread when it dies, so main() can report the real cause
# instead of opening a window onto an engine that never started.
SERVER_STARTUP_ERROR: Optional[BaseException] = None


def start_fastapi_server(listener: socket.socket) -> None:
    """Serve on the reserved socket without disturbing other applications."""
    global SERVER_STARTUP_ERROR
    try:
        from api.main import app
        # Core loads .env during import. Respect an explicit opt-out.
        os.environ.setdefault("MONDAY_PREWARM", "on")
        server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
        server.run(sockets=[listener])
    except BaseException as ex:  # noqa: BLE001 - must not vanish into the thread
        SERVER_STARTUP_ERROR = ex
        listener.close()
        raise


def launch_browser_fallback(app_url: str) -> bool:
    """Open the full WebGL interface if the native webview cannot start."""
    import webbrowser

    try:
        opened = webbrowser.open(app_url)
    except (OSError, webbrowser.Error) as exc:
        print(f"❌ Could not open the M.O.N.D.A.Y. UI in a browser: {exc}")
        return False
    if not opened:
        print(f"❌ The default browser did not open the M.O.N.D.A.Y. UI: {app_url}")
        return False
    print(f"✓ Opened the full M.O.N.D.A.Y. UI in your browser: {app_url}")
    print("  Keep this terminal open while using the UI; press Ctrl+C to stop.")
    return True


# Global Configuration Flags
ENABLE_VOICE = True


class DesktopWindowApi:
    """JS-to-Python Bridge for Frameless Window controls."""

    def close_app(self):
        try:
            import webview
            if webview.windows:
                webview.windows[0].destroy()
        except Exception:
            pass
        os._exit(0)

    def minimize_app(self):
        try:
            import webview
            if webview.windows:
                webview.windows[0].minimize()
        except Exception:
            pass

    def toggle_tray(self):
        """Toggles window visibility for System Tray & Alt+Space overlay."""
        try:
            import webview
            if webview.windows:
                w = webview.windows[0]
                if w.is_minimized:
                    w.restore()
                else:
                    w.minimize()
        except Exception:
            pass

    def toggle_voice(self, enabled: bool):
        """Toggles voice synthesis output on or off."""
        global ENABLE_VOICE
        ENABLE_VOICE = bool(enabled)
        from api.main import get_planner
        planner = get_planner()
        planner.voice_agent.set_voice_enabled(ENABLE_VOICE)
        planner.enable_voice = ENABLE_VOICE
        return {"success": True, "enable_voice": ENABLE_VOICE}

    def execute_command(self, command: str):
        """Direct JS-to-Python bridge method for PyWebView native execution."""
        from api.main import get_planner
        planner = get_planner()
        return planner.process_command(command)


def main() -> None:
    ap = argparse.ArgumentParser(description="M.O.N.D.A.Y. Living 3D AI Entity Native Desktop Application")
    ap.add_argument("--host", default="127.0.0.1", help="Host address")
    ap.add_argument("--port", type=int, default=8000, help="Port number")
    ap.add_argument("--test", action="store_true", help="Non-blocking test mode")
    args = ap.parse_args()
    try:
        listener = reserve_local_port(args.host, args.port)
    except (ValueError, OSError, OverflowError) as exc:
        ap.error(str(exc))
    args.port = listener.getsockname()[1]

    print("=" * 65)
    print("      M.O.N.D.A.Y. — NATIVE DESKTOP GUI APPLICATION")
    print("=" * 65)
    print(f"🚀 Initializing Engine at http://{args.host}:{args.port}...")

    # Start FastAPI server thread
    server_thread = threading.Thread(
        target=start_fastapi_server,
        args=(listener,),
        daemon=True
    )
    server_thread.start()

    # Wait until FastAPI engine server is active and serving requests
    import urllib.request
    app_url = f"http://{args.host}:{args.port}/app"
    engine_up = False
    startup_timeout = 60.0
    startup_deadline = time.monotonic() + startup_timeout
    while time.monotonic() < startup_deadline:
        if SERVER_STARTUP_ERROR is not None:
            break
        try:
            remaining = startup_deadline - time.monotonic()
            with urllib.request.urlopen(
                f"http://{args.host}:{args.port}/health",
                timeout=min(1.0, remaining),
            ) as resp:
                if resp.status == 200:
                    engine_up = True
                    break
        except Exception:
            time.sleep(min(0.3, max(0.0, startup_deadline - time.monotonic())))

    # Never open a window onto a dead engine — that looks like the app works
    # while every command silently fails.
    if not engine_up:
        print("\n❌ The M.O.N.D.A.Y. engine failed to start; not opening the UI.")
        if SERVER_STARTUP_ERROR is not None:
            print(f"   Cause: {type(SERVER_STARTUP_ERROR).__name__}: {SERVER_STARTUP_ERROR}")
            if "Application Control policy" in str(SERVER_STARTUP_ERROR):
                print(
                    "   Windows Smart App Control blocked a dependency's binary. This "
                    "usually hits freshly-published wheels;\n   reinstalling that package "
                    "at a slightly older version normally clears it."
                )
        else:
            print(
                f"   No response from http://{args.host}:{args.port}/health "
                f"after {startup_timeout:.0f}s."
            )
        sys.exit(1)

    if args.test:
        print("✓ Native Desktop Application verified cleanly.")
        return

    # Try PyWebView Native OS App Window
    try:
        import webview
        print("🖥️  Launching Frameless Native WebGL Desktop App Window via PyWebView...")
        api_bridge = DesktopWindowApi()
        webview.create_window(
            title="M.O.N.D.A.Y. — Living 3D AI Entity Assistant",
            url=app_url,
            width=1280,
            height=850,
            frameless=True,
            easy_drag=True,
            background_color="#060608",
            js_api=api_bridge
        )
        webview.start()
    except Exception as ex:
        print(f"⚠️  Native WebView could not start ({ex}); trying your default browser.")
        if not launch_browser_fallback(app_url):
            sys.exit(1)
        try:
            server_thread.join()
        except KeyboardInterrupt:
            print("\nStopping the M.O.N.D.A.Y. server.")
            return
        if SERVER_STARTUP_ERROR is not None:
            print(
                f"\n❌ The M.O.N.D.A.Y. server stopped: "
                f"{type(SERVER_STARTUP_ERROR).__name__}: {SERVER_STARTUP_ERROR}"
            )
        else:
            print("\n❌ The M.O.N.D.A.Y. server stopped unexpectedly.")
        sys.exit(1)


if __name__ == "__main__":
    main()
#
