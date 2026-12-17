"""Checks that the test guards in conftest.py and pyproject.toml are active."""

from __future__ import annotations

import asyncio
import os
import socket

import pytest

from voicebot import llm
from voicebot.orchestrator import Session, turn


def test_tts_defaults_to_silent_backend() -> None:
    """No test reaches the online voice service unless it opts in and stubs it."""
    assert os.environ["TTS_BACKEND"] == "none"


@pytest.mark.network_attempt_ok
def test_non_loopback_connection_is_refused() -> None:
    """203.0.113.1 is a documentation-only address (RFC 5737); the guard refuses it before any packet."""
    with socket.socket() as sock, pytest.raises(OSError, match="network disabled"):
        sock.connect(("203.0.113.1", 80))


@pytest.mark.network_attempt_ok
def test_unbound_loopback_port_is_refused() -> None:
    """A local service the test did not start (for example Ollama on 11434) is refused."""
    with socket.socket() as sock, pytest.raises(OSError, match="network disabled"):
        sock.connect(("127.0.0.1", 11434))


@pytest.mark.network_attempt_ok
def test_caught_network_error_is_still_recorded(_no_network: list[str]) -> None:
    """Code that swallows the guard's error cannot hide the attempt."""
    try:
        socket.create_connection(("127.0.0.1", 11434), timeout=1)
    except OSError:
        pass  # what application code with a broad except would do
    assert _no_network == ["127.0.0.1:11434"]


def test_own_loopback_server_is_allowed() -> None:
    """A port this process bound itself (a test server, asyncio's self-pipe) is reachable."""
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        with socket.socket() as client:
            client.connect(server.getsockname())


def test_model_calls_take_the_offline_fallback() -> None:
    """With the model boundary patched, the bot answers from rules without any socket."""
    assert llm.chat([{"role": "user", "content": "hi"}]) is None
    assert turn(Session(), "Magkano po ang fee sa InstaPay?")["reply"]


def test_event_loop_still_works() -> None:
    """The loopback self-pipe asyncio needs on Windows is allowed."""
    assert asyncio.run(asyncio.sleep(0, result="ok")) == "ok"


def test_hang_timeout_is_configured(pytestconfig: pytest.Config) -> None:
    """pytest-timeout turns a hung test into a failure with a traceback."""
    assert pytestconfig.pluginmanager.hasplugin("timeout")
    assert str(pytestconfig.getini("timeout")) == "60"
