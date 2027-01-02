"""Run the local status page in a fresh headless Chromium test profile."""
import socket
import threading
import time
from unittest.mock import Mock

import uvicorn
from playwright.sync_api import sync_playwright

from api import main
from core.skills_builtin import build_builtin_registry


def check():
    # Serve only the two inventory endpoints. No desktop commands or personal profile.
    from fastapi import FastAPI
    app = FastAPI()
    registry = build_builtin_registry(Mock())
    planner = Mock()
    planner.router.registry = registry
    main._PLANNER = planner
    app.get("/status")(main.status_page)
    app.get("/agent/capabilities")(main.capabilities)
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}/status"
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.05)
            assert server.started
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True)
                for width in (390, 1280):
                    page = browser.new_page(viewport={"width": width, "height": 840})
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.goto(url)
                    page.wait_for_selector("#skills tr", timeout=5000)
                    count = page.locator("#skills tr").count()
                    assert count == len(registry.skills)
                    assert page.locator("#components tr").count() >= 10
                    assert page.evaluate("document.body.scrollWidth <= innerWidth")
                    page.fill("#filter", "send_whatsapp_message")
                    assert page.locator("#skills tr").count() == 1
                    assert page.locator("#skills td").nth(2).inner_text() == "2"
                    assert not errors, errors
                    print(browser.version, width, "px,", count, "skills, filter and layout passed")
                    page.close()
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=5)


if __name__ == "__main__":
    check()
