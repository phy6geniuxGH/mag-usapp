"""Ollama cooldown behavior with a fake clock and offline transport doubles."""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace

import pytest

from voicebot import llm

ANSWER = b'{"message":{"content":"Synthetic answer."}}'


def test_failure_skips_both_call_paths_then_uses_original_timeout_on_recovery(monkeypatch: pytest.MonkeyPatch):
    now = 100.0
    timeouts = []

    def send(_host, _method, _path, _body, deadline):
        timeouts.append(deadline - now)
        return None if len(timeouts) == 1 else ANSWER

    monkeypatch.setattr(llm, "time", SimpleNamespace(monotonic=lambda: now))
    monkeypatch.setattr(llm, "RETRY_SECS", 30)
    monkeypatch.setattr(llm, "TIMEOUT_S", 4)
    monkeypatch.setattr(llm, "_request", send)

    assert llm.grounded_answer("Fixture?", ["Synthetic passage."], "en") is None
    now += 29
    assert llm.classify("Synthetic text") is None
    assert timeouts == [4]
    now += 1
    assert llm.grounded_answer("Fixture?", ["Synthetic passage."], "en") == "Synthetic answer."
    assert llm.chat([]) == "Synthetic answer."
    assert timeouts == [4, 4, 4]


def test_only_one_recovery_probe_runs_and_a_failed_probe_renews_the_cooldown(monkeypatch: pytest.MonkeyPatch):
    now = 100.0
    entered, release = Event(), Event()
    attempts = 0

    def send(*_args):
        nonlocal attempts
        attempts += 1
        if attempts == 2:
            entered.set()
            assert release.wait(timeout=3)

    monkeypatch.setattr(llm, "time", SimpleNamespace(monotonic=lambda: now))
    monkeypatch.setattr(llm, "RETRY_SECS", 30)
    monkeypatch.setattr(llm, "_request", send)

    assert llm.chat([]) is None
    now += 30
    with ThreadPoolExecutor(max_workers=1) as pool:
        probe = pool.submit(llm.chat, [])
        try:
            assert entered.wait(timeout=2)
            assert llm.chat([]) is None
            assert attempts == 2
        finally:
            release.set()
        assert probe.result(timeout=2) is None
    now += 29
    assert llm.chat([]) is None
    assert attempts == 2


def test_request_turns_thinking_off_and_keeps_the_model_loaded(monkeypatch: pytest.MonkeyPatch):
    sent = []

    def send(_host, _method, _path, body, _deadline):
        sent.append(json.loads(body))
        return ANSWER

    monkeypatch.setattr(llm, "_request", send)
    assert llm.chat([{"role": "user", "content": "Fixture?"}]) == "Synthetic answer."
    assert sent[0]["think"] is False
    assert sent[0]["keep_alive"] == "30m"
