"""
M.O.N.D.A.Y. — FastAPI Multi-Agent Execution Server
=====================================================
Exposes all 5 ML components + Real Worker Agents as REST endpoints
for live demonstration, web site integration, and external execution.

Usage
-----
    pip install -r requirements.txt
    uvicorn api.main:app --reload --host 127.0.0.1 --port 8000
    # Open: http://localhost:8000/docs
"""

from __future__ import annotations

import os
import sys
import asyncio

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

import warnings
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional, Literal

# Allow imports from parent directory
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pathlib import Path

import json
import queue
import threading
import time

import secrets
from hashlib import sha256
from urllib.parse import urlsplit
from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from core.planner import MasterPlanner
from core.config import STAGING_DIR
from core.security import get_action_history
from ml.intent_classifier import predict_intent
from api.audio_stream import PcmVad, pcm_duration_seconds
from api.duplex import DuplexSession

warnings.filterwarnings("ignore")

# Global Master Planner Instance
_PLANNER: Optional[MasterPlanner] = None

def get_planner() -> MasterPlanner:
    """Returns global MasterPlanner instance, initializing if needed."""
    global _PLANNER
    if _PLANNER is None:
        _PLANNER = MasterPlanner()
    return _PLANNER


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Pre-load ML models and Master Planner at server startup."""
    print("🚀 M.O.N.D.A.Y. Multi-Agent API starting up — loading engine...")

    try:
        get_planner()
        print("  ✓ Master Planner & Worker Agents online.")
    except Exception as e:
        print(f"  ⚠ Master Planner initialization warning: {e}")

    print("✓ M.O.N.D.A.Y. Engine API ready.\n")
    try:
        yield
    finally:
        if _PLANNER is not None:
            _PLANNER.audio_summarizer_agent.shutdown()
        print("M.O.N.D.A.Y. API shutting down.")


# ── FastAPI App ────────────────────────────────────────────────────────────────
app = FastAPI(
    title="M.O.N.D.A.Y. Multi-Agent API Engine",
    description=(
        "**Project M.O.N.D.A.Y.** — Modular Operational Neural Desktop Assistant for You\n\n"
        "Full Multi-Agent Execution Engine + 5 Classical ML Components.\n\n"
        "Course: Artificial Intelligence and Machine Learning (24CSE0316)\n"
        "Team: Siddhant Bhatia, Sambhav Sehgal, Samarth Sharma, Shivansh Chandel"
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:8000", "http://localhost:8000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Classical ML component endpoints (2.2–2.5) — makes all 5 ML models demoable at /docs
from api.ml_router import router as ml_component_router
app.include_router(ml_component_router)


# ── Request Schemas ────────────────────────────────────────────────────────────
def _require_local(request):
    local = {"127.0.0.1", "::1", "localhost"}
    peer = request.client.host if request.client else None
    try:
        host = request.url.hostname
    except ValueError:
        raise HTTPException(403, "Invalid host.") from None
    # The in-process Starlette transport identifies itself with a non-IP peer.
    if not ((peer in local and host in local) or (peer == "testclient" and host in local | {"testserver"})):
        raise HTTPException(403, "Desktop commands require a loopback connection.")
    if request.headers.get("sec-fetch-site") in {"cross-site", "same-site"}:
        raise HTTPException(403, "Use the local MONDAY console.")
    origin = request.headers.get("origin")
    if not origin:
        return
    denied = HTTPException(403, "Use the local MONDAY console for desktop commands.")
    try:
        if urlsplit(origin).hostname not in local:
            raise denied
    except ValueError:
        raise denied from None
    base = request.base_url
    if base.scheme in {"ws", "wss"}:
        base = base.replace(scheme="https" if base.scheme == "wss" else "http")
    if origin != str(base).rstrip("/"):
        raise denied


def _session(request: Request, response: Response):
    _require_local(request)
    session = request.cookies.get("monday_session")
    if not session or len(session) != 64 or any(c not in "0123456789abcdef" for c in session):
        session = secrets.token_hex(32)
        response.set_cookie("monday_session", session, httponly=True, samesite="strict")
    return session


@app.middleware("http")
async def loopback_only_api(request: Request, call_next):
    """Apply the same loopback and browser-Origin check to every HTTP route.

    Older worker routes relied on the launcher's usual 127.0.0.1 bind. That
    assumption stops being true when API_HOST is changed, so enforce the local
    desktop boundary at the app instead of only on the conversational routes.
    """
    try:
        _require_local(request)
    except HTTPException as exc:
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    return await call_next(request)


_write_lock = threading.Lock()
_pending_writes: dict[str, tuple[float, str, bytes]] = {}


def _confirm_write(request: Request, response: Response, action: str, payload: BaseModel | None = None):
    """Challenge and consume a single session-, endpoint- and payload-specific confirmation."""
    session = _session(request, response)
    body = payload.model_dump(mode="json") if payload is not None else {}
    digest = sha256(json.dumps([request.method, request.url.path, body], sort_keys=True).encode()).digest()
    ticket = request.headers.get("X-Monday-Approval")
    now = time.monotonic()
    with _write_lock:
        for key, (expires, _, _) in list(_pending_writes.items()):
            if expires <= now:
                del _pending_writes[key]
        if ticket is not None:
            pending = _pending_writes.get(ticket)
            if pending is None or pending[1:] != (session, digest):
                raise HTTPException(409, "Confirmation expired, already used or for a different request.")
            del _pending_writes[ticket]
            return None
        if len(_pending_writes) >= 512:
            raise HTTPException(429, "Too many pending confirmations.")
        ticket = secrets.token_hex(24)
        _pending_writes[ticket] = (now + 120, session, digest)
    response.status_code = 202
    response.headers["Cache-Control"] = "no-store"
    return {"success": False, "awaiting_write_approval": True, "action": action, "approval_id": ticket,
            "message": "Review this action. To approve, repeat the same request with X-Monday-Approval within 120 seconds."}


class ExecuteRequest(BaseModel):
    request_id: str = Field(default="", max_length=100)
    approval_id: str = Field(default="", max_length=100)
    conversation_id: str = Field(default="", max_length=100)
    command: str = Field(..., example="organize my Downloads folder", description="Natural language command")
    user_approved: bool = Field(
        default=False,
        description=(
            "Deprecated for Tier-2 actions and ignored by them. Per PRD §9 an "
            "irreversible action is approved only by replying to its "
            "confirmation prompt in a following request (e.g. send the command, "
            "then send 'yes'). This flag cannot grant that approval."
        ),
    )
    context: Dict[str, Any] = Field(default_factory=dict, description="Optional active-window and screen context")


class OrganizeRequest(BaseModel):
    directory: str = Field(..., min_length=1, description="Target folder path to organize by file extension")


class SummarizeRequest(BaseModel):
    filepath_or_text: str = Field(..., example="sample.pdf", description="File path or text snippet")


class SearchRequest(BaseModel):
    query: str = Field(..., example="Next.js 16 features", description="Web search query")


class RememberRequest(BaseModel):
    key: str = Field(..., example="professor email")
    value: str = Field(..., example="priyanka@vitbhopal.ac.in")
    topic: str = Field(default="academics", example="academics")


class RecallRequest(BaseModel):
    query: str = Field(..., example="professor")


class SpeakRequest(BaseModel):
    text: str = Field(..., example="Hello, M.O.N.D.A.Y. online and operational.", description="Text phrase to speak")


class ClassifyRequest(BaseModel):
    command: str = Field(..., example="summarize the quarterly report", description="Natural language command to classify")
    confidence_threshold: float = Field(default=0.65, ge=0.0, le=1.0, description="Below this confidence the command is routed to the LLM planner")



# ── Endpoints ──────────────────────────────────────────────────────────────────

@app.get("/", tags=["Health"])
@app.get("/health", tags=["Health"])
async def root() -> Dict[str, Any]:
    return {
        "engine": "M.O.N.D.A.Y. Multi-Agent System",
        "status": "ONLINE",
        "healthy": True,
        "version": "1.0.0",
        "interactive_app": "http://localhost:8000/app",
        "docs": "http://localhost:8000/docs",
        "agents": ["VoiceAgent", "ComputerAgent", "DocumentAgent", "BrowserAgent", "CommunicationAgent", "MemoryAgent", "HabitAgent"],
    }


#: The front-end libraries `ui/index.html` used to pull from CDNs.
#:
#: This mount is not optional. `/app` returns the HTML with a `FileResponse`,
#: which serves one file and nothing beside it — and **both** entry points go
#: through it: `app.py` points the pywebview window at `http://127.0.0.1:8000/app`
#: rather than opening the file from disk, and the browser-only path is the same
#: URL. Without this, every `vendor/*.js` request 404s, `THREE` is undefined, and
#: the inline script dies before defining `sendCommand` — which is the exact
#: failure vendoring was meant to remove, reintroduced by the fix for it.
_UI_DIR = Path(__file__).resolve().parent.parent / "ui"
if (_UI_DIR / "vendor").is_dir():
    from fastapi.staticfiles import StaticFiles

    app.mount("/vendor", StaticFiles(directory=str(_UI_DIR / "vendor")), name="vendor")


@app.get("/app", tags=["Interactive Desktop GUI"])
async def serve_desktop_app():
    """Serves the living 3D AI Entity Desktop GUI App."""
    from fastapi.responses import FileResponse
    ui_path = _UI_DIR / "index.html"
    if ui_path.exists():
        return FileResponse(str(ui_path))
    raise HTTPException(404, "Desktop UI file not found.")



@app.post("/agent/execute", tags=["Master Planner"])
def execute_command(req: ExecuteRequest, request: Request, response: Response) -> Dict[str, Any]:
    """
    **Master Multi-Agent Planner Execution Endpoint**

    Processes any natural language goal through Intent Classifier (2.1), RL Router (2.5),
    Security Tier Check, and dispatches to the correct worker agent.
    """
    planner = get_planner()
    return planner.process_command(req.command, user_approved=req.user_approved, context=req.context,
                                   session_id=_session(request, response) + req.conversation_id,
                                   request_id=req.request_id, approval_id=req.approval_id)


#: Sent when the pipeline has produced nothing for this long, so a proxy or a
#: browser does not decide a slow answer is a dead connection. A cold model load
#: is minutes, and silence for minutes is indistinguishable from a hang.
_HEARTBEAT_SECONDS = 10.0

#: How long to wait for the pipeline thread after the queue goes quiet. Bounded
#: so a wedged handler cannot pin a request open indefinitely.
_STREAM_TIMEOUT_SECONDS = 600.0
_MAX_AUDIO_FRAME_BYTES = 256 * 1024
_MAX_SCREEN_FRAME_BYTES = 4 * 1024 * 1024


def _sse(event: str, data: Dict[str, Any]) -> str:
    """One Server-Sent Event frame."""
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


@app.post("/agent/stream", tags=["Master Planner"])
def stream_command(req: ExecuteRequest, request: Request) -> StreamingResponse:
    """
    **The same pipeline as `/agent/execute`, reported as it happens.**

    `/agent/execute` answers once, at the end. That is fine for a `psutil`
    reading and wrong for anything slow: loading a 2 GB model takes a minute or
    more on this machine, during which a client that is waiting on a single
    response has nothing to show and no way to tell a slow answer from a hung
    one. The UI's own 15-second abort made that concrete — it cancelled every
    cold-start command before it could finish.

    Emits, as they occur:

    | event | when |
    |---|---|
    | `classified` | component 2.1 has named an intent |
    | `consulting_model` | stage 3 is being asked — the only slow step |
    | `token` | a fragment of a model-written answer and optional cumulative speech text |
    | `heartbeat` | nothing has happened for a while; the connection is alive |
    | `result` | the final payload, identical to `/agent/execute`'s |
    | `error` | the pipeline raised; the message says what |

    **The pipeline is not reimplemented here.** `process_command` takes an
    optional sink and is otherwise untouched, so streaming observes the same
    code that answers `/agent/execute` — including the Tier-2 gate, the
    clarification state machine and the RL credit. A parallel streaming
    implementation would have to agree with that one about all three, and two
    implementations that must agree is the defect this repository has found in
    its own code repeatedly.
    """
    planner = get_planner()
    cookie = Response()
    session = _session(request, cookie) + req.conversation_id
    events: "queue.Queue[Any]" = queue.Queue()
    _DONE = object()

    def run() -> None:
        try:
            result = planner.process_command(
                req.command,
                user_approved=req.user_approved,
                context=req.context,
                session_id=session, request_id=req.request_id, approval_id=req.approval_id,
                on_event=lambda kind, payload: events.put((kind, payload)),
            )
            events.put(("result", result))
        except Exception as exc:  # noqa: BLE001
            events.put(("error", {"error": type(exc).__name__, "message": str(exc)}))
        finally:
            events.put(_DONE)

    worker = threading.Thread(target=run, daemon=True, name="monday-stream")
    worker.start()

    def frames():
        from core import dialogue
        from core.speech import MAX_SPEECH_CHARS, first_spoken_sentence

        prefix = None
        spoken = ""
        deadline = time.time() + _STREAM_TIMEOUT_SECONDS
        while True:
            if time.time() > deadline:
                yield _sse("error", {"error": "STREAM_TIMEOUT",
                                     "message": "The command did not finish in time."})
                return
            try:
                item = events.get(timeout=_HEARTBEAT_SECONDS)
            except queue.Empty:
                # Still working. Saying so is the difference between "slow" and
                # "dead" for anything between the client and this process.
                yield _sse("heartbeat", {})
                continue
            if item is _DONE:
                return
            kind, payload = item
            if kind == "consulting_model" and dialogue.text_request(req.command):
                prefix = spoken = ""
            elif kind == "consulting_remote":
                prefix = None
            elif kind == "token" and prefix is not None:
                prefix += payload.get("text", "")
                sentence = first_spoken_sentence(prefix, cumulative=True)
                if sentence and sentence != spoken:
                    payload = {**payload, "speech": sentence}
                    spoken = sentence
                if len(prefix) >= MAX_SPEECH_CHARS:
                    prefix = None
            yield _sse(kind, payload if isinstance(payload, dict) else {"value": payload})

    response = StreamingResponse(
        frames(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-store",
            # Proxies that buffer would defeat the entire point.
            "X-Accel-Buffering": "no",
        },
    )
    if "set-cookie" in cookie.headers:
        response.headers["set-cookie"] = cookie.headers["set-cookie"]
    return response



class PilotConsole(BaseModel):
    conversation_id: str = Field(min_length=1, max_length=100)
    pilot_session: str = Field(min_length=32, max_length=32)


class PilotStatusRequest(PilotConsole):
    microphone: Literal["starting", "listening", "hearing", "speaking", "off", "error", "closed"]


@app.post("/agent/pilot/status")
def pilot_status(body: PilotStatusRequest, request: Request, response: Response):
    session = _session(request, response) + body.conversation_id
    return {"active": get_planner().pilot_status(session, body.pilot_session, body.microphone)}


@app.websocket("/agent/pilot/entity")
async def pilot_entity(websocket: WebSocket):
    """Pull only the small RGBA view of the Three.js scene from the owning console."""
    from core.pilot.pilot_entity import FRAME_SIZE, FPS

    try:
        _require_local(websocket)
        cookie = websocket.cookies.get("monday_session", "")
        if len(cookie) != 64:
            raise HTTPException(403)
    except HTTPException:
        await websocket.close(code=1008)
        return

    await websocket.accept()
    try:
        message = await asyncio.wait_for(websocket.receive(), timeout=5)
        hello = PilotConsole(**json.loads(message.get("text", "")))
        session = get_planner().pilot_console(cookie + hello.conversation_id, hello.pilot_session)
        if session is None:
            await websocket.close(code=1008)
            return
        state = session.pilot
        # One outstanding frame at most. The microphone heartbeat owns expiry.
        while state.active and state.token == hello.pilot_session:
            start = time.monotonic()
            await websocket.send_text(str(FRAME_SIZE))
            message = await asyncio.wait_for(websocket.receive(), timeout=5)
            if message["type"] == "websocket.disconnect":
                return
            pixels = message.get("bytes")
            if not pixels or len(pixels) != FRAME_SIZE * FRAME_SIZE * 4:
                await websocket.close(code=1003)
                return
            if state.active and state.token == hello.pilot_session:
                state.entity_frame = (time.monotonic(), pixels)
            await asyncio.sleep(max(0, 1 / FPS - (time.monotonic() - start)))
        await websocket.close()
    except (TypeError, ValueError, TimeoutError):
        await websocket.close(code=1008)
    except (WebSocketDisconnect, OSError):
        pass


@app.websocket("/agent/voice/live")
async def live_voice(websocket: WebSocket):
    """One opt-in microphone owner. A lost client stops capture, even in silence."""
    from voice import live

    try:
        _require_local(websocket)
    except HTTPException:
        await websocket.close(code=1008)
        return
    await websocket.accept()
    stop = threading.Event()
    from voice.context import PilotContext

    context = PilotContext()

    async def receive_context():
        # The owner can enable or leave Pilot without dropping an active microphone.
        while True:
            message = await websocket.receive()
            raw = message.get("text", "")
            if not raw or len(raw) > 256:
                return
            try:
                hello = PilotConsole(**json.loads(raw))
            except (TypeError, ValueError):
                return
            cookie = websocket.cookies.get("monday_session", "")
            if len(cookie) != 64:
                return
            session = get_planner().pilot_console(cookie + hello.conversation_id, hello.pilot_session)
            context.binding = (session.pilot, hello.pilot_session) if session else None

    worker = None
    receiver = delivery = None
    loop = asyncio.get_running_loop()
    events = asyncio.Queue(maxsize=24)

    def publish(event):
        def deliver():
            if not stop.is_set():
                if events.full():
                    stop.set()
                    return
                events.put_nowait(event)
        if not stop.is_set():
            loop.call_soon_threadsafe(deliver)

    try:
        start = await asyncio.wait_for(websocket.receive_text(), timeout=5)
        try:
            options = live.stream_options(start)
            if options and not options["meter_only"]:
                options["context"] = context
        except ValueError:
            await websocket.close(code=1008)
            return
        worker = threading.Thread(target=live.listen, args=(stop, publish), kwargs=options,
                                  daemon=True, name="monday-local-stt")
        worker.start()
        receiver = asyncio.create_task(receive_context())
        while not stop.is_set():
            delivery = asyncio.create_task(events.get())
            done, _ = await asyncio.wait([receiver, delivery], timeout=15, return_when=asyncio.FIRST_COMPLETED)
            if receiver in done or not done:
                break
            event = delivery.result()
            await asyncio.wait_for(websocket.send_json(event), timeout=3)
            if event["type"] in {"error", "complete"}:
                break
    except (WebSocketDisconnect, TimeoutError, OSError):
        pass
    finally:
        stop.set()
        for task in (delivery, receiver):
            if task and not task.done():
                task.cancel()
        if worker:
            await asyncio.to_thread(worker.join, .6)
        try:
            await websocket.close()
        except (RuntimeError, WebSocketDisconnect, OSError):
            pass


@app.websocket("/agent/audio")
async def realtime_audio(websocket: WebSocket) -> None:
    """Receive binary 16 kHz PCM frames and report speech activity.

    Text frames are treated as control messages and echoed as JSON. Binary
    frames never leave the process; this endpoint is transport plumbing for a
    future offline STT stream and provides immediate barge-in detection today.
    """
    try:
        _require_local(websocket)
    except HTTPException:
        await websocket.close(code=1008)
        return
    await websocket.accept()
    vad = PcmVad()
    total_audio = 0.0
    try:
        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                break
            if message.get("bytes") is not None:
                pcm = message["bytes"]
                total_audio += pcm_duration_seconds(pcm)
                await websocket.send_json({
                    "event": "speech_activity",
                    "speech": vad.is_speech(pcm),
                    "duration_seconds": round(total_audio, 3),
                })
            elif message.get("text") == "stop":
                await websocket.send_json({"event": "stopped", "duration_seconds": round(total_audio, 3)})
                break
    except WebSocketDisconnect:
        pass


@app.websocket("/agent/duplex")
async def realtime_duplex(websocket: WebSocket) -> None:
    """Unified PCM, screen-keyframe, context, and interruption channel.

    JSON messages are shaped as ``{"type": "frame", "data": "data:image/jpeg;base64,..."}``,
    ``{"type": "context", "data": {...}}``, or ``{"type": "cancel"}``.
    Binary messages are 16-bit mono PCM frames at 16 kHz.
    """
    try:
        _require_local(websocket)
    except HTTPException:
        await websocket.close(code=1008)
        return
    await websocket.accept()
    session_id = secrets.token_hex(32)
    session = DuplexSession()
    try:
        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                break
            if message.get("bytes") is not None:
                if len(message["bytes"]) > _MAX_AUDIO_FRAME_BYTES:
                    await websocket.send_json({"event": "error", "error": "AUDIO_FRAME_TOO_LARGE"})
                    continue
                await websocket.send_json(session.audio(message["bytes"]))
                continue
            text = message.get("text", "")
            if not text:
                continue
            try:
                payload = json.loads(text)
            except json.JSONDecodeError:
                await websocket.send_json({"event": "error", "error": "INVALID_MESSAGE"})
                continue
            kind = payload.get("type")
            if kind == "frame":
                frame_result = session.frame(str(payload.get("data", "")))
                if frame_result.get("bytes", 0) > _MAX_SCREEN_FRAME_BYTES:
                    await websocket.send_json({"event": "error", "error": "SCREEN_FRAME_TOO_LARGE"})
                else:
                    await websocket.send_json(frame_result)
            elif kind == "context":
                await websocket.send_json(session.update_context(payload.get("data", {})))
            elif kind == "cancel":
                session.cancelled = True
                await websocket.send_json({"event": "cancelled"})
                break
            elif kind == "stop":
                await websocket.send_json({"event": "stopped", "cancelled": session.cancelled})
                break
            elif kind == "speak":
                from voice import tts
                from pathlib import Path
                output = STAGING_DIR / "duplex_speech.wav"
                spoken = tts.synthesize(str(payload.get("text", "")), output)
                if not spoken.ok:
                    await websocket.send_json({"event": "tts_error", "error": spoken.error, "detail": spoken.detail})
                    continue
                await websocket.send_json({"event": "tts_started", "engine": spoken.engine, "format": "wav"})
                for chunk in tts.iter_pcm_chunks(spoken.path):
                    await websocket.send_bytes(chunk)
                await websocket.send_json({"event": "tts_finished"})
            elif kind == "command":
                command = str(payload.get("command", "")).strip()
                if not command:
                    await websocket.send_json({"event": "error", "error": "EMPTY_COMMAND"})
                    continue
                planner = get_planner()
                await websocket.send_json({"event": "command_started", "command": command})
                result = await asyncio.to_thread(
                    planner.process_command,
                    command,
                    session_id=session_id,
                    context=session.context_for_command(),
                    on_event=lambda event, data: None,
                )
                await websocket.send_json({"event": "result", "data": result})
            else:
                await websocket.send_json({"event": "error", "error": "UNKNOWN_MESSAGE_TYPE"})
    except WebSocketDisconnect:
        pass


@app.post("/intent/classify", tags=["2.1 Intent Classifier (CLO04)"])
def classify_intent(req: ClassifyRequest) -> Dict[str, Any]:
    """
    **Component 2.1 — Intent Classification (CLO04)**

    Classifies a command into one of 7 intents using the TF-IDF → Logistic
    Regression pipeline trained on the `datagen/` corpus. Commands below the
    confidence threshold (or classified `unclear`) are flagged for the LLM
    planner rather than dispatched directly.
    """
    if _PLANNER is None:
        raise HTTPException(503, "Planner offline.")

    intent, confidence, fallback = predict_intent(
        _PLANNER.classifier, req.command, confidence_threshold=req.confidence_threshold
    )
    return {
        "command": req.command,
        "predicted_intent": intent,
        "confidence": round(float(confidence), 4),
        "llm_fallback": fallback,
        "confidence_threshold": req.confidence_threshold,
        "clo": "CLO04",
        "component": "2.1 Intent Classifier",
    }


_WRITE_RESPONSES = {
    202: {"description": "Review action and repeat identical request with X-Monday-Approval and session cookie within 120s."},
    409: {"description": "Approval already used, expired, or does not match this session and request."},
}


@app.post("/agent/computer/organize", responses=_WRITE_RESPONSES, tags=["Computer Agent"])
def organize_folder(req: OrganizeRequest, request: Request, response: Response) -> Dict[str, Any]:
    """Organizes files in target folder by file extension into subfolders."""
    if not req.directory.strip() or req.directory.strip() in {".", ".."}:
        raise HTTPException(422, "Choose an explicit folder.")
    if challenge := _confirm_write(request, response, "organize files", req):
        return challenge
    if _PLANNER is None:
        raise HTTPException(503, "Planner offline.")
    return _PLANNER.computer_agent.organize_directory(req.directory)


@app.post("/agent/computer/screenshot", responses=_WRITE_RESPONSES, tags=["Computer Agent"])
def capture_screenshot(request: Request, response: Response) -> Dict[str, Any]:
    """Captures desktop screen to staging directory."""
    if challenge := _confirm_write(request, response, "save a screenshot"):
        return challenge
    if _PLANNER is None:
        raise HTTPException(503, "Planner offline.")
    return _PLANNER.computer_agent.take_screenshot()


@app.get("/agent/computer/health", tags=["Computer Agent"])
def system_health() -> Dict[str, Any]:
    """Returns real CPU, RAM, and Disk hardware status."""
    if _PLANNER is None:
        raise HTTPException(503, "Planner offline.")
    return _PLANNER.computer_agent.get_system_health()


@app.post("/agent/document/summarize", tags=["Document Agent"])
def summarize_doc(req: SummarizeRequest) -> Dict[str, Any]:
    """Summarizes document or text using TF-IDF sentence scoring."""
    if _PLANNER is None:
        raise HTTPException(503, "Planner offline.")
    return _PLANNER.document_agent.summarize_document(req.filepath_or_text)


@app.post("/agent/browser/search", tags=["Browser Agent"])
def web_search(req: SearchRequest) -> Dict[str, Any]:
    """Performs live web search and extracts snippets."""
    if _PLANNER is None:
        raise HTTPException(503, "Planner offline.")
    return _PLANNER.browser_agent.web_search(req.query)


@app.post("/agent/memory/remember", responses=_WRITE_RESPONSES, tags=["Memory Agent"])
def store_memory(req: RememberRequest, request: Request, response: Response) -> Dict[str, Any]:
    """Stores fact into persistent SQLite memory matrix."""
    if challenge := _confirm_write(request, response, "save a memory", req):
        return challenge
    if _PLANNER is None:
        raise HTTPException(503, "Planner offline.")
    return _PLANNER.memory_agent.remember(req.key, req.value, req.topic)


@app.post("/agent/memory/recall", tags=["Memory Agent"])
def recall_memory(req: RecallRequest) -> Dict[str, Any]:
    """Recalls facts from persistent memory using TF-IDF similarity."""
    if _PLANNER is None:
        raise HTTPException(503, "Planner offline.")
    return _PLANNER.memory_agent.recall(req.query)


class TrainVoiceRequest(BaseModel):
    reference_audio_path: Optional[str] = Field(default=None, example="ui/mondayvoice.mp3", description="Path to reference audio file")


@app.post("/agent/voice/train", responses=_WRITE_RESPONSES, tags=["Voice Agent"])
async def voice_train(req: TrainVoiceRequest, request: Request, response: Response) -> Dict[str, Any]:
    """Update speech profile settings after review. This does not clone a voice."""
    if challenge := _confirm_write(request, response, "update speech profile settings", req):
        return challenge
    if _PLANNER is None:
        raise HTTPException(503, "Planner offline.")
    return _PLANNER.voice_agent.train_voice(req.reference_audio_path)


class ToggleVoiceRequest(BaseModel):
    enabled: bool = Field(default=True, description="Set True to enable voice output, False to disable")


@app.post("/agent/voice/toggle", responses=_WRITE_RESPONSES, tags=["Voice Agent"])
async def voice_toggle(req: ToggleVoiceRequest, request: Request, response: Response) -> Dict[str, Any]:
    """Toggles voice synthesis output on or off at runtime."""
    if challenge := _confirm_write(request, response, "change speech output", req):
        return challenge
    if _PLANNER is None:
        raise HTTPException(503, "Planner offline.")
    _PLANNER.enable_voice = req.enabled
    res = _PLANNER.voice_agent.set_voice_enabled(req.enabled)
    return {"success": True, "enable_voice": res, "message": f"Voice synthesis output {'enabled' if res else 'disabled'}."}


@app.post("/agent/voice/speak", responses=_WRITE_RESPONSES, tags=["Voice Agent"])
async def voice_speak(req: SpeakRequest, request: Request, response: Response) -> Dict[str, Any]:
    """Play local speech after review."""
    if challenge := _confirm_write(request, response, "speak text aloud", req):
        return challenge
    if _PLANNER is None:
        raise HTTPException(503, "Planner offline.")
    return _PLANNER.voice_agent.speak(req.text)


@app.get("/agent/voice/engine", tags=["Voice Agent"])
def voice_engine(request: Request) -> Dict[str, str]:
    """Report the local speech engine available to the desktop UI."""
    _require_local(request)
    from voice import tts

    return {"engine": tts.available_engine()}


@app.post("/agent/voice/audio", tags=["Voice Agent"])
def voice_audio(req: SpeakRequest, request: Request) -> StreamingResponse:
    """Synthesize local neural speech and stream it to the desktop UI."""
    _require_local(request)
    from voice import tts

    if tts.available_engine() != "piper":
        raise HTTPException(503, "Local neural speech is unavailable.")

    output = STAGING_DIR / f"ui-speech-{secrets.token_urlsafe(16)}.wav"
    spoken = tts.synthesize(req.text, output)
    if not spoken.ok:
        output.unlink(missing_ok=True)
        raise HTTPException(503, spoken.detail or spoken.error)

    def chunks():
        try:
            yield from tts.iter_pcm_chunks(output)
        finally:
            output.unlink(missing_ok=True)

    return StreamingResponse(chunks(), media_type="audio/wav")


@app.get("/agent/voice/devices", tags=["Voice Agent"])
def voice_devices(request: Request):
    """Return local inputs on demand. No input stream is started."""
    _require_local(request)
    from voice import live, stt, whisper_stt

    try:
        devices = live.input_devices()
    except Exception as exc:
        raise HTTPException(503, "Cannot list audio inputs. Check sounddevice and your audio driver.") from exc
    whisper = whisper_stt.available()
    return {"inputs": devices, "pause": live.silence_ms(), "whisper": whisper,
            "adaptive": not os.getenv("MONDAY_VOICE_SILENCE_MS"),
            "multilingual": whisper_stt.available("hi-IN"),
            "model_installed": whisper or stt.vosk_available()}


@app.get("/agent/voice/listen", tags=["Voice Agent"])
def voice_listen(request: Request, timeout: int = 5, engine: str = "auto",
                 device: str = "", pause: int | None = None,
                 language: Literal["en", "en-IN", "hi-IN"] = "en") -> Dict[str, Any]:
    """One-shot recording runs in FastAPI's thread pool, outside the event loop."""
    _require_local(request)
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403, "Use the local console to activate voice.")
    if _PLANNER is None:
        raise HTTPException(503, "Planner offline.")
    if len(device) > 24 or (pause is not None and not 280 <= pause <= 1100):
        raise HTTPException(422, "Invalid microphone settings.")
    return _PLANNER.voice_agent.listen(timeout_seconds=timeout, engine=engine, device=device, pause=pause,
                                       language=language)



@app.get("/agent/proactive", tags=["Proactive Intelligence"])
async def proactive_suggestions() -> Dict[str, Any]:
    """Generates proactive suggestions using Memory Clustering (2.3) and Habit Mining (2.4)."""
    if _PLANNER is None:
        raise HTTPException(503, "Planner offline.")
    mem_sug = _PLANNER.memory_agent.get_proactive_suggestions()
    hab_sug = _PLANNER.habit_agent.detect_habits_and_suggest()
    return {
        "memory_clustering_suggestions": mem_sug.get("suggestions", []),
        "habit_mining_suggestions": hab_sug.get("suggestions", []),
    }


@app.get("/agent/history", tags=["Audit Log"])
async def action_history(limit: int = 30) -> List[Dict[str, Any]]:
    """Returns the persistent action audit log."""
    return get_action_history(limit=limit)


@app.get("/agent/self-model", tags=["Operational Introspection"])
async def self_model() -> Dict[str, Any]:
    """Describe observable runtime state; this does not claim consciousness."""
    return get_planner().self_model.snapshot()


@app.get("/agent/capabilities", tags=["Operational Introspection"])
def capabilities(probe: bool = False) -> Dict[str, Any]:
    """Report runtime features. Opt into read-only Home Assistant and local Ollama checks with probe=true."""
    from core.capabilities import runtime_capabilities
    return runtime_capabilities(get_planner().router.registry, probe=probe)


@app.get("/status", tags=["Operational Introspection"])
def status_page():
    """Human-readable inventory backed by the active skill registry."""
    from fastapi.responses import FileResponse
    return FileResponse(str(_UI_DIR / "status.html"), headers={"Cache-Control": "no-store"})


@app.post("/agent/self-model/verify", tags=["Operational Introspection"])
async def verify_self_model() -> Dict[str, Any]:
    """Run the bounded workspace syntax check used by evolution proposals."""
    return get_planner().self_model.verify_workspace()


@app.get("/agent/proactive/notifications", tags=["Proactive Intelligence"])
async def proactive_notifications(limit: int = 20) -> Dict[str, Any]:
    """Return notifications emitted by the background autonomy daemon."""
    planner = get_planner()
    return {"notifications": planner.autonomy_daemon.recent_notifications(limit)}


# ── Classic ML Endpoints ───────────────────────────────────────────────────────

@app.get("/xai/explain", tags=["Component 2.6 — XAI Explainer"])
async def xai_explain_endpoint(command: str = "organize my downloads folder") -> Dict[str, Any]:
    """Returns SHAP feature importance breakdown explaining intent & routing decisions."""
    from ml.xai_explainer import explain_command_intent
    explanation = explain_command_intent(command)
    return {
        "command": command,
        "key_influencing_features": explanation.get("top_words", []),
        "explanation": explanation,
    }


# ── Entry Point ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "api.main:app",
        host=os.getenv("API_HOST", "127.0.0.1"),
        port=int(os.getenv("API_PORT", "8000")),
        reload=os.getenv("API_RELOAD", "true").lower() == "true",
        log_level=os.getenv("API_LOG_LEVEL", "info"),
    )
