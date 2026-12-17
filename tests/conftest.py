"""Shared test guards: tests run offline and never reach a real speech or model service.

Every test gets:
- ``TTS_BACKEND=none`` by default. A test that exercises a backend sets it with
  ``monkeypatch.setenv`` and stubs the backend itself.
- an offline model boundary: ``urllib.request.urlopen`` raises, so ``voicebot.llm``
  takes its deterministic fallback. A test that needs a model double patches
  ``llm.chat``, ``llm.grounded_answer`` or ``urlopen`` itself, which overrides this.
- a network guard. A connection is allowed only to a loopback port that this process
  bound itself (asyncio's self-pipe on Windows, a test's own server). Anything else
  (Edge TTS, an Ollama that happens to run locally, the package index) raises, and the
  attempt is recorded: the test fails at teardown even if application code caught the
  error. Mark a test ``@pytest.mark.network_attempt_ok`` only when it checks the guard.
"""

from __future__ import annotations

import socket
import urllib.error
import urllib.request

import pytest

_LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def pytest_configure(config: pytest.Config) -> None:
    """Register the opt-out marker."""
    config.addinivalue_line("markers", "network_attempt_ok: the test deliberately triggers the network guard")


def _address(address: object) -> tuple[str, int] | None:
    """Return (host, port) for an IP socket address, or None for anything else."""
    if isinstance(address, tuple) and len(address) >= 2:
        return str(address[0]), int(address[1])
    return None


@pytest.fixture(autouse=True)
def _offline_speech(monkeypatch: pytest.MonkeyPatch) -> None:
    """Default to the silent TTS backend so no test calls the online voice service."""
    monkeypatch.setenv("TTS_BACKEND", "none")


@pytest.fixture(autouse=True)
def _offline_model(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every model call take the offline fallback without touching a socket."""
    from voicebot import llm

    monkeypatch.setattr(llm, "HOSTS", llm.parse_hosts("http://localhost:11434"))
    monkeypatch.setattr(llm, "POLICY", "failover")
    monkeypatch.setattr(llm, "_request", lambda *_args, **_kwargs: None)  # the gateway's only network path

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise urllib.error.URLError("model disabled in tests")

    monkeypatch.setattr(urllib.request, "urlopen", refuse)


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest):
    """Refuse and record any connection that does not go to a port bound by this process."""
    real_bind, real_connect, real_connect_ex = socket.socket.bind, socket.socket.connect, socket.socket.connect_ex
    bound: set[int] = set()
    attempts: list[str] = []

    def guarded_bind(self: socket.socket, address: object) -> None:
        real_bind(self, address)
        addr = _address(self.getsockname())
        if addr and addr[0] in _LOOPBACK:
            bound.add(addr[1])

    def _check(address: object) -> None:
        addr = _address(address)
        if addr is None or (addr[0] in _LOOPBACK and addr[1] in bound):
            return
        attempts.append(f"{addr[0]}:{addr[1]}")
        raise OSError(f"network disabled in tests: {addr[0]}:{addr[1]}")

    def guarded_connect(self: socket.socket, address: object) -> None:
        _check(address)
        return real_connect(self, address)

    def guarded_connect_ex(self: socket.socket, address: object) -> int:
        _check(address)
        return real_connect_ex(self, address)

    monkeypatch.setattr(socket.socket, "bind", guarded_bind)
    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)
    yield attempts
    if attempts and request.node.get_closest_marker("network_attempt_ok") is None:
        pytest.fail(f"unexpected network attempt(s), even if the code under test caught them: {attempts}")
