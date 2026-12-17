"""Push-to-talk audio deadlines and asynchronous reply delivery."""

from __future__ import annotations

import asyncio
from base64 import b64decode
from subprocess import TimeoutExpired
from threading import BoundedSemaphore, Event

import numpy as np
import pytest
from fastapi.testclient import TestClient

from voicebot.speech import tts
from voicebot.web import server
from voicebot.web.limits import SlidingWindow


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(server, "SESSIONS", {})
    monkeypatch.setattr(server, "_http_rate", SlidingWindow(60, 60, 16))
    monkeypatch.setattr(server, "_ptt_slot", BoundedSemaphore(1))
    return TestClient(server.app)


def test_ptt_returns_mp3_from_awaited_synthesis(client, monkeypatch):
    spoken = []

    async def fake_edge(text, *_):
        await asyncio.sleep(0)
        spoken.append(text)
        return b"synthetic mp3"

    monkeypatch.setenv("TTS_BACKEND", "edge")
    monkeypatch.setattr(tts, "_edge", fake_edge)
    monkeypatch.setattr(server, "decode", lambda _: np.zeros(10))
    monkeypatch.setattr(server, "transcribe", lambda _: ("Check my balance. My card is 4111 1111 1111 1111.", {"ms": 1}))

    response = client.post("/ptt", files={"audio": ("synthetic.webm", b"fixture")})

    assert response.status_code == 200
    result = response.json()
    assert result["audio_format"] == "mp3"
    assert b64decode(result["audio_b64"]) == b"synthetic mp3"
    assert spoken == [result["reply"]]
    assert "4111" not in spoken[0]


@pytest.mark.parametrize("error_type", ["OSError", "TimeoutError"])
def test_ptt_returns_text_if_synthesis_fails_or_misses_deadline(client, monkeypatch, error_type):
    async def edge(_text, *_):
        if error_type == "OSError":
            raise OSError("synthetic backend error details")
        await asyncio.sleep(5)
        pytest.fail("synthesis was allowed to exceed its deadline")

    monkeypatch.setenv("TTS_BACKEND", "edge")
    monkeypatch.setattr(tts, "_edge", edge)
    monkeypatch.setattr(server, "PTT_TTS_TIMEOUT_SECS", 0.05)
    monkeypatch.setattr(server, "decode", lambda _: np.zeros(10))
    monkeypatch.setattr(server, "transcribe", lambda _: ("Check my balance", {"ms": 1}))

    response = client.post("/ptt", files={"audio": ("synthetic.webm", b"fixture")})

    assert response.status_code == 200
    result = response.json()
    assert "balance" in result["reply"].lower()
    assert result["audio_format"] == "none" and result["audio_b64"] == ""
    assert result["timings"]["tts_error"] == error_type
    assert "synthetic backend error details" not in response.text


def test_decode_timeout_returns_504_without_starting_recognition(client, monkeypatch):
    def timeout(_):
        raise TimeoutExpired("ffmpeg", 10)

    monkeypatch.setattr(server, "decode", timeout)
    monkeypatch.setattr(server, "transcribe", lambda _: pytest.fail("recognition ran after decode timed out"))
    response = client.post("/api/turn", files={"audio": ("synthetic.webm", b"fixture")})

    assert response.status_code == 504
    assert "shorter recording" in response.json()["detail"]
    assert server.SESSIONS == {}


def test_recognition_timeout_rejects_retries_until_native_work_ends(client, monkeypatch):
    started, release = Event(), Event()

    def slow_transcription(_):
        started.set()
        assert release.wait(timeout=5)
        return "Check my balance", {"ms": 1}

    monkeypatch.setattr(server, "PTT_AUDIO_TIMEOUT_SECS", 0.15)
    monkeypatch.setattr(server, "decode", lambda _: np.zeros(10))
    monkeypatch.setattr(server, "transcribe", slow_transcription)
    files = {"audio": ("synthetic.webm", b"fixture")}
    try:
        expired = client.post("/api/turn", files=files)
        assert started.is_set()
        assert expired.status_code == 504
        assert server.SESSIONS == {}
        busy = client.post("/api/turn", files=files)
        assert busy.status_code == 503
        assert busy.headers["Retry-After"] == "1"
    finally:
        release.set()

    assert server._ptt_slot.acquire(timeout=2)
    server._ptt_slot.release()
    monkeypatch.setattr(server, "PTT_AUDIO_TIMEOUT_SECS", 2)
    assert client.post("/api/turn", files=files).status_code == 200
