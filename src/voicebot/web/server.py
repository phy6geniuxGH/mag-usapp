"""Web demo: a real-time voice call ("/", WebSocket "/ws") and the push-to-talk fallback ("/ptt").

The live call is a Pipecat pipeline (VAD, STT, text core, TTS, barge-in) over a WebSocket, so it
works through an HTTPS tunnel without a TURN server. Push-to-talk posts one recorded turn and
gets the reply audio back. Both share the same text core.

Run:
    uvicorn voicebot.web.server:app --host 127.0.0.1 --port 8000 --no-proxy-headers
"""

from __future__ import annotations

import asyncio
import base64
import logging
import os
import secrets
import subprocess
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from threading import BoundedSemaphore, Lock

from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import HTMLResponse, JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import FormData, UploadFile

from voicebot.live.vad_config import vad_settings
from voicebot.orchestrator import Session, turn
from voicebot.speech.audio import decode
from voicebot.speech.stt import transcribe
from voicebot.speech.tts import synthesize_async
from voicebot.web.limits import SlidingWindow, bounded_form, client_ip, positive_setting

_log = logging.getLogger(__name__)
PAGE = (Path(__file__).parent / "index.html").read_text(encoding="utf-8")
LIVE_PAGE = (Path(__file__).parent / "live.html").read_text(encoding="utf-8")
vad_settings()  # fail at startup, before any call is admitted, if a LIVE_VAD_* setting is unusable
MAX_CALLS = positive_setting("WEB_MAX_CALLS", 4)
MAX_CALLS_PER_IP = positive_setting("WEB_MAX_CALLS_PER_IP", 1)
MAX_UPLOAD_BYTES = positive_setting("WEB_MAX_UPLOAD_BYTES", 2 * 1024 * 1024)
PTT_AUDIO_TIMEOUT_SECS = positive_setting("PTT_AUDIO_TIMEOUT_SECS", 20)
PTT_TTS_TIMEOUT_SECS = positive_setting("PTT_TTS_TIMEOUT_SECS", 10)
MAX_FORM_BYTES = 16 * 1024
SESSION_SECS = positive_setting("WEB_SESSION_SECS", 600)
MAX_SESSIONS = positive_setting("WEB_MAX_SESSIONS", 128)
TRUST_CLOUDFLARE = os.environ.get("WEB_TRUST_CLOUDFLARE", "0") == "1"
_max_ips = positive_setting("WEB_MAX_TRACKED_IPS", 2048)
_http_rate = SlidingWindow(positive_setting("WEB_API_REQUESTS_PER_MIN", 60), 60, _max_ips)
_close_rate = SlidingWindow(positive_setting("WEB_API_REQUESTS_PER_MIN", 60), 60, _max_ips)
_call_rate = SlidingWindow(positive_setting("WEB_CALLS_PER_10_MIN", 8), 600, _max_ips)
_calls = {"active": 0}
_calls_by_ip: dict[str, int] = {}
_ptt_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ptt-audio")
_ptt_slot = BoundedSemaphore(1)


@dataclass
class _StoredSession:
    session: Session
    expires: float


SESSIONS: dict[str, _StoredSession] = {}
_session_lock = Lock()


def _prune_sessions(now: float) -> None:
    for sid, record in list(SESSIONS.items()):
        if record.expires <= now:
            del SESSIONS[sid]


async def _expire_state() -> None:
    while True:
        now = time.monotonic()
        with _session_lock:
            _prune_sessions(now)
        for rate in (_http_rate, _close_rate, _call_rate):
            rate.expire(now)
        await asyncio.sleep(min(15, SESSION_SECS))


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    janitor = asyncio.create_task(_expire_state())
    try:
        yield
    finally:
        janitor.cancel()
        with suppress(asyncio.CancelledError):
            await janitor
        with _session_lock:
            SESSIONS.clear()


app = FastAPI(title="Mag-usapp demo", lifespan=_lifespan)


def _session(sid: str | None) -> tuple[str, Session]:
    now = time.monotonic()
    with _session_lock:
        _prune_sessions(now)
        if sid is not None and sid in SESSIONS:
            record = SESSIONS[sid]
            record.expires = now + SESSION_SECS
            return sid, record.session
        if len(SESSIONS) >= MAX_SESSIONS:
            raise HTTPException(503, "Too many sessions")
        sid = secrets.token_urlsafe(32)
        record = _StoredSession(Session(), now + SESSION_SECS)
        SESSIONS[sid] = record
        return sid, record.session


@app.middleware("http")
async def _limit_api(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    path = request.url.path
    if path.startswith("/api/") or (path == "/ptt" and request.method == "POST"):
        rate = _close_rate if path.rstrip("/") == "/api/session/close" else _http_rate
        if not rate.allow(client_ip(request, TRUST_CLOUDFLARE), time.monotonic()):
            return JSONResponse({"detail": "Too many requests"}, status_code=429, headers={"Retry-After": "60"})
    return await call_next(request)


# Security headers on every response. The pages keep their inline script and style, so each HTML response gets
# a fresh nonce that the CSP names; nothing else may run, and no third-party source is allowed.
_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "microphone=(self), camera=(), geolocation=(), payment=(), usb=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}
_API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"


def _page_csp(nonce: str) -> str:
    # 'self' covers the same-origin WebSocket (ws: and wss:) in current browsers; no host is read from the request.
    return "; ".join((
        "default-src 'none'",
        f"script-src 'nonce-{nonce}' blob:",  # blob: is the live page's audio capture worklet
        f"style-src 'nonce-{nonce}'",
        "connect-src 'self'",
        "media-src data: blob:",  # push-to-talk plays the reply from a data: URL
        "img-src 'self' data:",
        "form-action 'self'",
        "base-uri 'none'",
        "object-src 'none'",
        "frame-ancestors 'none'",
    ))


def _page(html: str) -> HTMLResponse:
    nonce = secrets.token_urlsafe(18)
    body = html.replace("<script>", f'<script nonce="{nonce}">').replace("<style>", f'<style nonce="{nonce}">')
    return HTMLResponse(body, headers={"Content-Security-Policy": _page_csp(nonce), "Cache-Control": "no-store"})


@app.middleware("http")
async def _security_headers(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    try:
        response = await call_next(request)
    except Exception as exc:  # noqa: BLE001 - an unhandled error still gets a generic reply with every header
        # Only the error type is logged: the message could quote what the caller said.
        _log.error("unhandled %s on %s", type(exc).__name__, request.url.path)
        response = JSONResponse({"detail": "Internal error"}, status_code=500)
    for name, value in _SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    response.headers.setdefault("Content-Security-Policy", _API_CSP)
    return response


def _prepare_reply(s: Session, transcript: str) -> tuple[dict, str]:
    return turn(s, transcript), s.lang


async def _respond(sid: str, s: Session, transcript: str, timings: dict) -> dict:
    t0 = time.perf_counter()
    r, lang = await run_in_threadpool(_prepare_reply, s, transcript)
    timings["core_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    started = time.perf_counter()
    try:
        audio, info = await asyncio.wait_for(synthesize_async(r["reply"], lang), timeout=PTT_TTS_TIMEOUT_SECS)
        audio_format = info["format"]
        timings["tts_ms"] = info["ms"]
    except Exception as exc:  # noqa: BLE001 - keep the text reply on any synthesis failure
        audio, audio_format = b"", "none"
        timings["tts_ms"] = round((time.perf_counter() - started) * 1000, 1)
        timings["tts_error"] = type(exc).__name__
    return {"session": sid, "user_redacted": r["user_redacted"], "reply": r["reply"], "lang": lang,
            "audio_b64": base64.b64encode(audio).decode(), "audio_format": audio_format,
            "timings": timings, "trace": [list(map(str, step)) for step in r["trace"]]}


@app.get("/", response_class=HTMLResponse)
def live() -> HTMLResponse:
    """Serve the real-time call page."""
    return _page(LIVE_PAGE)


@app.get("/ptt", response_class=HTMLResponse)
def index() -> HTMLResponse:
    """Serve the push-to-talk fallback page."""
    return _page(PAGE)


@app.websocket("/ws")
async def call(websocket: WebSocket) -> None:
    """One real-time voice call per connection, with a fresh session (no state shared between callers)."""
    await websocket.accept()
    ip = client_ip(websocket, TRUST_CLOUDFLARE)
    if _calls["active"] >= MAX_CALLS or _calls_by_ip.get(ip, 0) >= MAX_CALLS_PER_IP:
        await websocket.close(code=1013, reason="busy")
        return
    if not _call_rate.allow(ip, time.monotonic()):
        await websocket.close(code=1013, reason="rate limit")
        return
    from voicebot.live.bot import run_call  # Pipecat is only needed on the voice host

    _calls["active"] += 1
    _calls_by_ip[ip] = _calls_by_ip.get(ip, 0) + 1
    try:
        await run_call(websocket)
    finally:
        _calls["active"] -= 1
        if _calls_by_ip[ip] == 1:
            del _calls_by_ip[ip]
        else:
            _calls_by_ip[ip] -= 1


def _string(form: FormData, field: str) -> str | None:
    value = form.get(field)
    if value is not None and not isinstance(value, str):
        raise HTTPException(422, f"Expected {field} as text")
    return value


@app.post("/ptt")
@app.post("/api/turn")
async def upload_turn(request: Request) -> dict:
    """Accept one bounded in-memory audio upload from either push-to-talk path."""
    form = await bounded_form(request, MAX_UPLOAD_BYTES + MAX_FORM_BYTES, max_files=1)
    try:
        audio = form.get("audio")
        if not isinstance(audio, UploadFile) or audio.size is None:
            raise HTTPException(422, "Expected an audio upload")
        if audio.size > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "Upload too large")
        return await api_turn(audio, _string(form, "session"))
    finally:
        await form.close()


async def api_turn(audio: UploadFile, session: str | None = None) -> dict:
    """One voice turn. The raw transcript is never returned or logged (it may hold PII)."""
    t0 = time.perf_counter()
    text, timings = await _bounded_transcription(await audio.read())
    sid, s = _session(session)
    out = await _respond(sid, s, text, timings)
    out["timings"]["server_total_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    return out


def _transcribe_upload(data: bytes) -> tuple[str, dict[str, float]]:
    started = time.perf_counter()
    pcm = decode(data)
    decode_ms = round((time.perf_counter() - started) * 1000, 1)
    text, info = transcribe(pcm)
    return text, {"decode_ms": decode_ms, "audio_s": round(len(pcm) / 16000, 2), "stt_ms": info["ms"]}


async def _bounded_transcription(data: bytes) -> tuple[str, dict[str, float]]:
    """Bound the request wait and keep one native worker slot until the audio work actually exits."""
    slot = _ptt_slot
    if not slot.acquire(blocking=False):
        raise HTTPException(503, "Speech processing is busy. Try again shortly.", headers={"Retry-After": "1"})
    try:
        work = _ptt_worker.submit(_transcribe_upload, data)
    except RuntimeError:
        slot.release()
        raise HTTPException(503, "Speech processing is unavailable.") from None
    work.add_done_callback(lambda _: slot.release())
    try:
        return await asyncio.wait_for(asyncio.wrap_future(work), timeout=PTT_AUDIO_TIMEOUT_SECS)
    except subprocess.CalledProcessError:
        raise HTTPException(422, "Could not decode this recording.") from None
    except (TimeoutError, subprocess.TimeoutExpired):
        raise HTTPException(504, "Speech processing timed out. Try a shorter recording.") from None


@app.post("/api/text")
async def text_turn(request: Request) -> dict:
    """Accept typed turns from the push-to-talk page using a bounded form."""
    form = await bounded_form(request, MAX_FORM_BYTES)
    text = _string(form, "text")
    if text is None:
        raise HTTPException(422, "Expected text")
    return await api_text(text, _string(form, "session"))


async def api_text(text: str, session: str | None = None) -> dict:
    """Same turn from typed text (testing, accessibility)."""
    t0 = time.perf_counter()
    sid, s = _session(session)
    out = await _respond(sid, s, text, {})
    out["timings"]["server_total_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    return out


@app.post("/api/session/close", status_code=204)
async def close_session(request: Request) -> Response:
    """Forget push-to-talk state on explicit close or page exit."""
    sid = _string(await bounded_form(request, MAX_FORM_BYTES), "session")
    if sid:
        with _session_lock:
            SESSIONS.pop(sid, None)
    return Response(status_code=204)
