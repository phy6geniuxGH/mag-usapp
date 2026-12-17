"""Independent live-call safety regressions using synthetic frames and offline doubles."""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from importlib import import_module
from importlib.util import find_spec
from pathlib import Path
from threading import Barrier, BrokenBarrierError
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("pipecat")
if find_spec("voicebot.live") is None:
    pytest.skip("live call implementation is not installed", allow_module_level=True)

from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    InterruptionFrame,
    TranscriptionFrame,
    TTSSpeakFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.tests.utils import SleepFrame, run_test
from starlette.websockets import WebSocket

from voicebot.orchestrator import Session
from voicebot.speech import stt
from voicebot.web import server

bot = import_module("voicebot.live.bot")



def test_trace_logging_does_not_include_the_stt_transcript():
    """Use a child process because live logging is configured at first import."""
    script = """
import asyncio
from unittest.mock import patch

from pipecat.frames.frames import InputAudioRawFrame, TTSSpeakFrame, VADUserStartedSpeakingFrame, VADUserStoppedSpeakingFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.tests.utils import run_test
from voicebot.live.bot import Core, TaglishSTT
from voicebot.orchestrator import Session

with patch("voicebot.live.bot.transcribe", return_value=("Synthetic trace check: 4111 1111 1111 1111.", {"ms": 1.0})):
    downstream, _ = asyncio.run(run_test(
        Pipeline([TaglishSTT(), Core(Session(use_llm=False))]),
        frames_to_send=[
            VADUserStartedSpeakingFrame(),
            InputAudioRawFrame(bytes(640), 16000, 1),
            VADUserStoppedSpeakingFrame(),
        ],
        expected_down_frames=None,
    ))
    if not any(isinstance(frame, TTSSpeakFrame) for frame in downstream):
        raise RuntimeError("synthetic transcript did not reach Core")
"""
    source = Path(bot.__file__).resolve().parents[2]
    result = subprocess.run(
        [sys.executable, "-c", script],
        env={**os.environ, "LIVE_LOG_LEVEL": "TRACE", "PYTHONIOENCODING": "utf-8", "PYTHONPATH": str(source)},
        cwd=source.parent,
        capture_output=True,
        encoding="utf-8",
        timeout=20,
        check=True,
    )
    assert "4111 1111 1111 1111" not in result.stderr + result.stdout


def test_expired_live_call_releases_its_slot(monkeypatch: pytest.MonkeyPatch):
    """Shorten the real in-process call deadline and avoid model or network calls."""
    params = bot.FastAPIWebsocketParams

    def short_timeout_params(**kwargs):
        kwargs["session_timeout"] = 1
        return params(**kwargs)

    async def fake_edge(*_):
        return b"synthetic"

    async def exercise():
        inbound = asyncio.Queue()
        opened = asyncio.Event()
        closed = asyncio.Event()

        async def send(frame):
            if frame["type"] == "websocket.accept":
                opened.set()
            elif frame["type"] == "websocket.close":
                closed.set()

        await inbound.put({"type": "websocket.connect"})
        websocket = WebSocket(
            {"type": "websocket", "headers": [], "path": "/ws", "asgi": {"spec_version": "2.4"}},
            inbound.get,
            send,
        )
        initial = server._calls["active"]
        call = asyncio.create_task(server.call(websocket))
        try:
            await asyncio.wait_for(opened.wait(), timeout=3)
            await asyncio.wait({call}, timeout=2.5)
            assert call.done()
            assert not call.exception()
            assert closed.is_set()
            assert server._calls["active"] == initial
        finally:
            if not call.done():
                await inbound.put({"type": "websocket.disconnect", "code": 1000})
                await asyncio.wait_for(call, timeout=3)

    monkeypatch.setenv("STT_BACKEND", "text")
    monkeypatch.setattr(bot, "FastAPIWebsocketParams", short_timeout_params)
    monkeypatch.setattr(bot, "_edge", fake_edge)
    monkeypatch.setattr(bot, "decode", lambda *_: np.zeros(2400, dtype=np.float32))
    asyncio.run(exercise())


def test_nonfinal_transcript_does_not_emit_a_reply():
    """Only a completed user turn should invoke speech synthesis."""
    downstream, _ = asyncio.run(
        run_test(
            bot.Core(Session(use_llm=False)),
            frames_to_send=[TranscriptionFrame("What is my balance?", "", "t", finalized=False)],
            expected_down_frames=None,
        )
    )
    assert not any(isinstance(frame, TTSSpeakFrame) for frame in downstream)


def test_new_speech_interrupts_a_reply_queued_for_synthesis():
    """No playback-start frame has reached Core when the caller resumes speaking."""
    downstream, _ = asyncio.run(
        run_test(
            bot.Core(Session(use_llm=False)),
            frames_to_send=[
                TranscriptionFrame("What is my balance?", "", "t", finalized=True),
                SleepFrame(0.15),
                VADUserStartedSpeakingFrame(),
            ],
            expected_down_frames=None,
        )
    )
    assert any(isinstance(frame, TTSSpeakFrame) for frame in downstream)
    assert any(isinstance(frame, InterruptionFrame) for frame in downstream)


def test_interruption_before_the_question_withdraws_the_card_confirmation():
    """Interrupt after audio begins with the warning, before the last question."""
    session = Session(use_llm=False)
    downstream, _ = asyncio.run(
        run_test(
            bot.Core(session),
            frames_to_send=[
                TranscriptionFrame("Paki-block po yung card ko ending 1111", "", "t", finalized=True),
                SleepFrame(0.15),
                BotStartedSpeakingFrame(),
                VADUserStartedSpeakingFrame(),
                VADUserStoppedSpeakingFrame(),
                TranscriptionFrame("opo", "", "t", finalized=True),
            ],
            expected_down_frames=None,
        )
    )
    assert any(isinstance(frame, InterruptionFrame) for frame in downstream)
    assert session.bank.data["cards"]["4111111111111111"]["status"] == "active"


def test_keyboard_push_to_talk_releases_on_focus_loss():
    """A tab losing focus might miss the Space key-up event."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required for the script probe")
    script = """
const fs = require("fs");
const vm = require("vm");
const html = fs.readFileSync(process.argv[1], "utf8");
const elements = {};
const events = {};
const context = vm.createContext({
    document: {
        getElementById(id) {
            return elements[id] ??= {
                checked: false,
                classList: {add() {}, remove() {}, toggle() {}},
                addEventListener() {},
            };
        },
        addEventListener() {},
    },
    addEventListener(type, handler) { events[type] = handler; },
});
vm.runInContext(html.split("<script>")[1].split("</script>")[0], context);
if (!events.keydown) {
    console.log("no keyboard push-to-talk");
} else {
    vm.runInContext("ws = {readyState: 1, send() {}}; pttOn.checked = true;", context);
    events.keydown({code: "Space", repeat: false, preventDefault() {}});
    if (!vm.runInContext("held", context)) throw Error("push-to-talk did not enter held state");
    events.blur?.({});
    console.log(vm.runInContext("held", context) ? "held" : "released");
}
"""
    page = Path(server.__file__).with_name("live.html")
    result = subprocess.run([node, "-e", script, str(page)], capture_output=True, text=True, timeout=10, check=True)
    assert result.stdout.strip() == "released"


def test_concurrent_cold_calls_share_one_cuda_model(monkeypatch: pytest.MonkeyPatch):
    """Exercise overlapping model loads with an offline constructor."""
    callers_ready = Barrier(2)
    allow_constructor_to_finish = Barrier(2, timeout=0.2)
    constructed: list[object] = []

    def constructor(*_, **__):
        model = object()
        constructed.append(model)
        try:
            allow_constructor_to_finish.wait()
        except BrokenBarrierError:
            pass
        return model

    def get_model():
        callers_ready.wait(timeout=3)
        return stt._fw_model()

    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=constructor))
    monkeypatch.setattr(stt, "_cuda_dll_dirs", lambda: None)
    stt._fw_model.cache_clear()
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            calls = [pool.submit(get_model) for _ in range(2)]
            models = [call.result(timeout=4) for call in calls]
        assert len(constructed) == 1 and models[0] is models[1]
    finally:
        stt._fw_model.cache_clear()
