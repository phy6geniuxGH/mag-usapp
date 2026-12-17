"""Web admission, body limits, session lifetime and live idle handling."""

from __future__ import annotations

import asyncio
import struct
import sys
import time
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocket, WebSocketDisconnect

from voicebot.web import server
from voicebot.web.limits import SlidingWindow


@pytest.fixture(autouse=True)
def isolated_limits(monkeypatch: pytest.MonkeyPatch):
    for name, value in {
        "_http_rate": SlidingWindow(60, 60, 10),
        "_close_rate": SlidingWindow(60, 60, 10),
        "_call_rate": SlidingWindow(8, 600, 10),
        "_calls": {"active": 0},
        "_calls_by_ip": {},
        "SESSIONS": {},
        "TRUST_CLOUDFLARE": False,
        "MAX_CALLS": 4,
        "MAX_CALLS_PER_IP": 1,
    }.items():
        monkeypatch.setattr(server, name, value)


def test_api_rate_shares_a_budget_with_ptt_uploads(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(server, "_http_rate", SlidingWindow(1, 60, 10))
    c = TestClient(server.app)
    assert c.post("/api/text", data={"text": "Check my balance"}).status_code == 200
    blocked = c.post("/ptt", files={"audio": ("turn.webm", b"voice")})
    assert blocked.status_code == 429 and blocked.headers["Retry-After"] == "60"
    assert c.post("/api/session/close", data={"session": "unused"}).status_code == 204


@pytest.mark.parametrize(
    "peer, trust, split",
    [("127.0.0.1", True, True), ("127.0.0.1", False, False), ("192.0.2.1", True, False)],
)
def test_only_the_trusted_ipv4_loopback_can_supply_the_client_ip(monkeypatch, peer, trust, split):
    monkeypatch.setattr(server, "_http_rate", SlidingWindow(1, 60, 10))
    monkeypatch.setattr(server, "TRUST_CLOUDFLARE", trust)
    c = TestClient(server.app, client=(peer, 123))
    for address, expected in [("192.0.2.2", 200), ("192.0.2.3", 200 if split else 429)]:
        response = c.post("/api/text", data={"text": "Balance"}, headers={"CF-Connecting-IP": address})
        assert response.status_code == expected


def test_invalid_and_duplicate_proxy_headers_use_the_peer(monkeypatch):
    monkeypatch.setattr(server, "TRUST_CLOUDFLARE", True)
    monkeypatch.setattr(server, "_http_rate", SlidingWindow(1, 60, 10))
    c = TestClient(server.app, client=("127.0.0.1", 123))
    assert c.post("/api/text", data={"text": "Balance"}, headers={"CF-Connecting-IP": "not-an-ip"}).status_code == 200
    header = [("CF-Connecting-IP", "192.0.2.2"), ("CF-Connecting-IP", "192.0.2.3")]
    assert c.post("/api/text", data={"text": "Balance"}, headers=header).status_code == 429


def test_rate_window_expires_and_releases_keys():
    rate = SlidingWindow(2, 600, 1)
    assert rate.allow("a", 0) and rate.allow("a", 4)
    assert not rate.allow("a", 599) and not rate.allow("b", 599)
    assert rate.allow("a", 600)
    assert rate.allow("b", 1200)
    assert list(rate.hits) == ["b"]


def _install_mock_call(monkeypatch):
    async def call(socket):
        await socket.send_text("ready")
        await socket.receive()

    monkeypatch.setitem(sys.modules, "voicebot.live.bot", SimpleNamespace(run_call=call))
    monkeypatch.setattr(server, "TRUST_CLOUDFLARE", True)


def _client_headers(last_octet: int) -> dict[str, str]:
    return {"CF-Connecting-IP": f"192.0.2.{last_octet}"}


def test_ws_connection_cap_by_ip_and_release(monkeypatch):
    _install_mock_call(monkeypatch)
    with TestClient(server.app, client=("127.0.0.1", 123)) as client:
        with client.websocket_connect("/ws", headers=_client_headers(1)) as a:
            assert a.receive_text() == "ready"
            with client.websocket_connect("/ws", headers=_client_headers(1)) as rejected:
                with pytest.raises(WebSocketDisconnect) as exc:
                    rejected.receive_text()
                assert exc.value.code == 1013 and exc.value.reason == "busy"
            with client.websocket_connect("/ws", headers=_client_headers(2)) as b:
                assert b.receive_text() == "ready"
        with client.websocket_connect("/ws", headers=_client_headers(1)) as again:
            assert again.receive_text() == "ready"
    assert server._calls["active"] == 0 and server._calls_by_ip == {}
    assert server.SESSIONS == {}


def test_ws_start_limit_is_per_ip(monkeypatch):
    _install_mock_call(monkeypatch)
    monkeypatch.setattr(server, "_call_rate", SlidingWindow(1, 600, 10))
    with TestClient(server.app, client=("127.0.0.1", 123)) as client:
        with client.websocket_connect("/ws", headers=_client_headers(1)) as first:
            assert first.receive_text() == "ready"
        with client.websocket_connect("/ws", headers=_client_headers(1)) as rejected:
            with pytest.raises(WebSocketDisconnect) as exc:
                rejected.receive_text()
            assert exc.value.code == 1013 and exc.value.reason == "rate limit"
        with client.websocket_connect("/ws", headers=_client_headers(2)) as independent:
            assert independent.receive_text() == "ready"


def test_busy_retries_do_not_consume_admission_quota(monkeypatch):
    _install_mock_call(monkeypatch)
    monkeypatch.setattr(server, "MAX_CALLS", 1)
    monkeypatch.setattr(server, "_call_rate", SlidingWindow(8, 600, 10))
    with TestClient(server.app, client=("127.0.0.1", 123)) as client:
        with client.websocket_connect("/ws", headers=_client_headers(1)) as first:
            assert first.receive_text() == "ready"
            for _ in range(9):
                with client.websocket_connect("/ws", headers=_client_headers(2)) as busy:
                    with pytest.raises(WebSocketDisconnect) as exc:
                        busy.receive_text()
                    assert exc.value.reason == "busy"
        with client.websocket_connect("/ws", headers=_client_headers(2)) as admitted:
            assert admitted.receive_text() == "ready"


def test_upload_limit_checks_file_and_stream_before_decoding(monkeypatch):
    def unexpected_decode(_data):
        pytest.fail("audio reached decoder before size validation")

    monkeypatch.setattr(server, "MAX_UPLOAD_BYTES", 8)
    monkeypatch.setattr(server, "decode", unexpected_decode)
    c = TestClient(server.app)
    assert c.post("/api/turn", files={"audio": ("turn.webm", b"9" * 9)}).status_code == 413
    assert c.post("/api/turn", content=b"0" * 18_000).status_code == 413
    response = c.post(
        "/ptt",
        headers={"content-type": "multipart/form-data; boundary=synthetic"},
        content=iter([b"0" * 8000, b"1" * 10_000]),
    )
    assert response.status_code == 413


def test_valid_upload_never_rolls_to_disk(monkeypatch):
    from tempfile import SpooledTemporaryFile

    def decode(data):
        assert len(data) == 1024 * 1024 + 1
        return np.zeros(4)

    monkeypatch.setattr(SpooledTemporaryFile, "rollover", lambda *_: pytest.fail("audio rolled to disk"))
    monkeypatch.setattr(server, "decode", decode)
    monkeypatch.setattr(server, "transcribe", lambda _pcm: ("Check my balance", {"ms": 0}))
    c = TestClient(server.app)
    r = c.post("/ptt", files={"audio": ("turn.webm", b"1" * (1024 * 1024 + 1))})
    assert r.status_code == 200
    assert "balance" in r.json()["reply"].lower()


def test_closing_a_session_forgets_its_data():
    c = TestClient(server.app)
    previous = c.post("/api/text", data={"text": "Check my balance"}).json()["session"]
    assert previous in server.SESSIONS
    assert c.post("/api/session/close", data={"session": previous}).status_code == 204
    assert previous not in server.SESSIONS
    new = c.post("/api/text", data={"text": "Check my balance", "session": previous}).json()["session"]
    assert new != previous


def test_session_expiry_prunes_unused_entries(monkeypatch):
    now = 100.0
    monkeypatch.setattr(server, "time", SimpleNamespace(monotonic=lambda: now))
    monkeypatch.setattr(server, "SESSION_SECS", 10)
    previous, _ = server._session(None)
    now += 10
    current, _ = server._session(None)
    assert previous not in server.SESSIONS and current in server.SESSIONS


def test_session_storage_cap_can_be_reclaimed_by_closing(monkeypatch):
    monkeypatch.setattr(server, "MAX_SESSIONS", 1)
    c = TestClient(server.app)
    sid = c.post("/api/text", data={"text": "Balance"}).json()["session"]
    assert c.post("/api/text", data={"text": "Balance"}).status_code == 503
    assert c.post("/api/text", data={"text": "Balance", "session": sid}).status_code == 200
    assert c.post("/api/session/close", data={"session": sid}).status_code == 204
    assert c.post("/api/text", data={"text": "Balance"}).status_code == 200


def test_idle_clock_ignores_silence_and_invalid_inputs(monkeypatch):
    pytest.importorskip("pipecat")
    from voicebot.live import bot

    async def exercise():
        pcm = bot.PcmSerializer()
        initial = pcm.activity.last_at
        monkeypatch.setattr(bot, "time", SimpleNamespace(monotonic=lambda: initial + 1))
        assert await pcm.deserialize(bytes(640))
        assert await pcm.deserialize("text") is None
        assert await pcm.deserialize(bytes(1)) is None
        assert await pcm.deserialize(bytes(bot.MAX_FRAME_BYTES + 2)) is None
        assert pcm.activity.last_at == initial
        assert await pcm.deserialize(struct.pack("<h", 1500) * 320)
        assert pcm.activity.last_at == initial + 1

    asyncio.run(exercise())


@pytest.mark.parametrize("reply_seconds", [0, 2], ids=["quiet-call", "reply-longer-than-idle-window"])
def test_silent_websocket_closes_and_releases_slot_after_playback(monkeypatch, reply_seconds):
    pytest.importorskip("pipecat")
    from voicebot.live import bot
    run = bot.run_call

    async def short_call(ws):
        await run(ws, idle_secs=1)

    async def silent_edge(*_):
        return b"synthetic"

    async def exercise():
        incoming = asyncio.Queue()
        sent = []

        async def send(message):
            sent.append((time.monotonic(), message))

        await incoming.put({"type": "websocket.connect"})
        await incoming.put({"type": "websocket.receive", "bytes": bytes(640)})
        websocket = WebSocket(
            {"type": "websocket", "headers": [], "path": "/ws", "asgi": {"spec_version": "2.4"}},
            incoming.get,
            send,
        )
        await asyncio.wait_for(server.call(websocket), timeout=8)
        close_at, = [when for when, msg in sent if msg == {
            "type": "websocket.close", "code": 1000, "reason": "idle timeout",
        }]
        if reply_seconds:
            voiced = [when for when, msg in sent if any(msg.get("bytes") or b"")]
            assert voiced[-1] - voiced[0] > 1.5
            assert close_at - voiced[-1] >= 0.9

    monkeypatch.setenv("STT_BACKEND", "text")
    monkeypatch.setattr(bot, "run_call", short_call)
    monkeypatch.setattr(bot, "_edge", silent_edge)
    audio = np.full(reply_seconds * bot.OUT_RATE, 0.1, dtype=np.float32) if reply_seconds else np.zeros(2400)
    monkeypatch.setattr(bot, "decode", lambda *_: audio)

    asyncio.run(exercise())
    assert server._calls["active"] == 0 and server.SESSIONS == {}
