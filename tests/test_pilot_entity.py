"""Pilot's floating entity uses only the active console's WebGL scene."""
from pathlib import Path
from time import monotonic

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from core.pilot import pilot_entity as entity
from core.sessions import Sessions

ORIGIN = "http://127.0.0.1:8384"
URL = "ws://127.0.0.1:8384/agent/pilot/entity"
TOKEN = "1" * 32
COOKIE = "a" * 64


@pytest.fixture
def console(monkeypatch):
    from api import main

    planner = Sessions()
    planner.init_sessions()
    state = planner._acquire_session(COOKIE + "tab").pilot
    state.until = monotonic() + 60
    state.token = TOKEN
    monkeypatch.setattr(main, "_PLANNER", planner)
    client = TestClient(main.app, base_url=ORIGIN, headers={"origin": ORIGIN})
    client.cookies.set("monday_session", COOKIE)
    return client, state


def test_frame_stream_follows_one_activation_and_cannot_keep_pilot_alive(console):
    client, state = console
    expires = state.until
    with client.websocket_connect(URL) as ws:
        ws.send_json(dict(conversation_id="tab", pilot_session=TOKEN))
        size = int(ws.receive_text())
        assert size == entity.FRAME_SIZE
        raw = bytes((255, 126, 21, 255)) * size**2
        ws.send_bytes(raw)
        assert int(ws.receive_text()) == size
        assert state.entity_frame[1] == raw
        assert state.until == expires
        state.token = "7" * 32
        ws.send_bytes(bytes(len(raw)))
        with pytest.raises(WebSocketDisconnect):
            ws.receive_text()
        assert state.entity_frame[1] == raw


@pytest.mark.parametrize("tab,token", [("other", TOKEN), ("tab", "9" * 32)])
def test_another_tab_cannot_replace_the_entity(console, tab, token):
    client, state = console
    with client.websocket_connect(URL) as ws:
        ws.send_json(dict(conversation_id=tab, pilot_session=token))
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_text()
        assert closed.value.code == 1008
    assert state.entity_frame is None


def test_entity_rejects_foreign_origin_and_malformed_frames(console):
    client, state = console
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(URL, headers={"origin": "https://outside.invalid"}):
            pytest.fail("Accepted a foreign origin")
    with client.websocket_connect(URL) as ws:
        ws.send_json(dict(conversation_id="tab", pilot_session=TOKEN))
        ws.receive_text()
        ws.send_bytes(b"short")
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_text()
        assert closed.value.code == 1003
    assert state.entity_frame is None


@pytest.mark.parametrize("scale", [1, 1.25, 1.5, 2])
def test_transparent_webgl_view_and_native_motion_when_frames_stop(scale):
    size = entity.FRAME_SIZE
    pixels = bytearray(size * size * 4)
    # The first WebGL row is the bottom of the image.
    for y in range(size // 4, size // 4 + 8):
        i = (y * size + size // 2) * 4
        pixels[i:i + 32] = bytes((255, 160, 0, 255)) * 8
    frame = (1, bytes(pixels))
    view = entity.render("Listening", 0, 1, scale, frame)
    assert view.size == (round(entity.W * scale), round(entity.H * scale))
    assert view.getpixel((0, 0))[3] == 0
    bounds = view.getbbox()
    assert bounds[1] > scale * 70 and bounds[3] > scale * 120
    assert bounds[0] > 0 and bounds[2] < view.width
    fallback = entity.render("Listening", 0, 2, scale, frame)
    assert fallback.tobytes() == entity.render("Listening", 0, 2, scale).tobytes()
    assert fallback.tobytes() != entity.render("Listening", 0, 3, scale).tobytes()


def test_browser_renders_same_scene_when_the_main_view_stops_animating():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as pw:
        try:
            options = dict(headless=True, args=["--enable-unsafe-swiftshader"])
            try:
                # Playwright can install just the headless shell.
                browser = pw.chromium.launch(**options)
            except playwright.Error:
                browser = pw.chromium.launch(channel="chrome", **options)
        except playwright.Error as exc:
            pytest.skip(f"Local Chromium is unavailable: {exc}")
        try:
            page = browser.new_page(viewport={"width": 1100, "height": 760})
            page.goto((Path(__file__).resolve().parents[1] / "ui/index.html").as_uri())
            if not page.evaluate("!!document.createElement('canvas').getContext('webgl2')"):
                pytest.skip("WebGL unavailable")
            result = page.evaluate('''size => {
                uiVisible = false;
                const frames = [];
                window.WebSocket = class {
                    readyState = 1;
                    send(bytes) {
                        let lit = 0;
                        for (let i = 0; i < bytes.length; i += 4)
                            if (bytes[i] || bytes[i+1] || bytes[i+2]) lit++;
                        frames.push(lit);
                    }
                    close() { this.readyState = 3; }
                };
                // Offline page load, local socket stub. No desktop command or microphone.
                PilotEntity.connect('test');
                for (const mode of ['listening', 'talking']) {
                    setEntityMode(mode);
                    PilotEntity.socket.onmessage({data: String(size)});
                }
                const restored = particles.material.size === .045 &&
                    particles.geometry.drawRange.count === Infinity &&
                    renderer.getRenderTarget() === null;
                PilotEntity.stop();
                return {frames, restored, released: !PilotEntity.target && !PilotEntity.socket};
            }''', entity.FRAME_SIZE)
            listening, talking = result["frames"]
            assert 0 < listening < talking < entity.FRAME_SIZE ** 2
            assert result["restored"] and result["released"]
        finally:
            browser.close()
