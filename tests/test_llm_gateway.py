"""LLM gateway: several Ollama hosts, failover or round robin, per-host rest, a hard time budget. Offline:
fakes for routing, and loopback sockets (127.0.0.1 only) for the real transport."""

import json
import os
import socket
import subprocess
import sys
import threading
import time as real_time
from pathlib import Path
from types import SimpleNamespace

import pytest

from voicebot import llm

REAL_REQUEST = llm._request  # captured before conftest swaps in the offline double
A, B = "http://192.168.50.10:11434", "http://192.168.50.11:11434"
SRC = str(Path(llm.__file__).parents[1])


def _hosts(monkeypatch, policy="failover", spec=f"{A}|big-model,{B}"):
    monkeypatch.setattr(llm, "HOSTS", llm.parse_hosts(spec, default_model="small-model"))
    monkeypatch.setattr(llm, "POLICY", policy)
    monkeypatch.setattr(llm, "_next", 0)


def _fake(monkeypatch, down=()):
    seen = []

    def send(host, _method, _path, body, deadline):
        seen.append((host.url, json.loads(body)["model"]))
        if host.url in down:
            return None
        return json.dumps({"message": {"content": f"answer from {host.url[-5:]}"}}).encode()

    monkeypatch.setattr(llm, "_request", send)
    return seen


def _import_error(**env) -> subprocess.CompletedProcess:
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("VOICEBOT_LLM", "OLLAMA"))}
    return subprocess.run([sys.executable, "-c", "import voicebot.llm as m; print(m.HOSTS[0].url, len(m.HOSTS))"],
                          env={**clean, **env, "PYTHONPATH": SRC}, capture_output=True, text=True, check=False)


# --- parsing and settings ---------------------------------------------------------------------------------

def test_parse_hosts_reads_urls_ports_and_per_host_models() -> None:
    hosts = llm.parse_hosts(f" {A}|big-model , {B}/ ,http://mac.local", default_model="small-model")
    assert [(h.url, h.model) for h in hosts] == [(A, "big-model"), (B, "small-model"),
                                                 ("http://mac.local:80", "small-model")]
    assert llm.parse_hosts("http://[::1]:11434")[0].url == "http://[::1]:11434"


@pytest.mark.parametrize("spec", ["", " , ", "ftp://x:1", "http://user:pw@x:1", "http://@x:1", "http://x:1/api",
                                  "localhost:11434", "http://x:1?a=b", "http://x:abc", "http://x:99999", "http://x:0",
                                  "http://x:", "http://[::1", "http://a b:1", "http://x:1#f",
                                  "https://x:1"])
def test_bad_host_lists_are_rejected_without_echoing_the_entry(spec: str) -> None:
    with pytest.raises(ValueError, match="VOICEBOT_LLM_HOSTS") as err:
        llm.parse_hosts(spec)
    assert err.value.__cause__ is None
    if spec.strip(" ,"):
        assert spec.strip() not in str(err.value)


def test_a_login_in_the_setting_never_reaches_stderr() -> None:
    out = _import_error(VOICEBOT_LLM_HOSTS="http://fixture:SYNTHPW77@192.168.50.10:11434")
    assert out.returncode != 0 and "VOICEBOT_LLM_HOSTS" in out.stderr and "SYNTHPW77" not in out.stderr
    out = _import_error(OLLAMA_URL="http://fixture:SYNTHPW77@localhost:11434")
    assert out.returncode != 0 and "OLLAMA_URL" in out.stderr and "SYNTHPW77" not in out.stderr


@pytest.mark.parametrize("name,value", [("VOICEBOT_LLM_POLICY", "random"), ("VOICEBOT_LLM_BUDGET", "nan"),
                                        ("VOICEBOT_LLM_CONNECT_SECS", "-1"), ("VOICEBOT_LLM_TIMEOUT", "SYNTHPW77"),
                                        ("VOICEBOT_LLM_HOSTS", "http://x:abc"), ("OLLAMA_URL", "ftp://x:1")])
def test_bad_settings_stop_the_import_naming_only_the_variable(name: str, value: str) -> None:
    out = _import_error(**{name: value})
    assert out.returncode != 0 and name in out.stderr and value not in out.stderr.replace(name, "")


def test_single_host_default_is_ollama_url() -> None:
    out = _import_error(OLLAMA_URL="http://localhost:11555")
    assert out.stdout.split() == ["http://localhost:11555", "1"], out.stderr


# --- routing ----------------------------------------------------------------------------------------------

def test_failover_uses_the_next_host_and_rests_the_failed_one(monkeypatch) -> None:
    now = 100.0
    monkeypatch.setattr(llm, "time", SimpleNamespace(monotonic=lambda: now))
    _hosts(monkeypatch)
    seen = _fake(monkeypatch, down={A})
    assert llm.chat([]) == f"answer from {B[-5:]}"
    assert seen == [(A, "big-model"), (B, "small-model")]
    assert llm.chat([]) == f"answer from {B[-5:]}"
    assert [s[0] for s in seen[2:]] == [B]  # the failed host rests: not tried again yet
    now += llm.RETRY_SECS
    _fake(monkeypatch)  # host A is back
    assert llm.chat([]) == f"answer from {A[-5:]}"


def test_round_robin_spreads_calls_over_healthy_hosts(monkeypatch) -> None:
    _hosts(monkeypatch, policy="round_robin")
    seen = _fake(monkeypatch)
    for _ in range(4):
        assert llm.chat([])
    assert [s[0] for s in seen] == [A, B, A, B]


def test_round_robin_still_fails_over(monkeypatch) -> None:
    _hosts(monkeypatch, policy="round_robin")
    seen = _fake(monkeypatch, down={B})
    assert llm.chat([]) and llm.chat([]) and llm.chat([])
    assert [s[0] for s in seen] == [A, B, A, A]


def test_every_host_down_returns_none_for_the_fallback(monkeypatch) -> None:
    _hosts(monkeypatch)
    _fake(monkeypatch, down={A, B})
    assert llm.chat([]) is None
    assert all(h["failures"] == 1 and h["resting_secs"] > 0 for h in llm.health())


def test_health_reports_hosts_without_prompt_text(monkeypatch) -> None:
    _hosts(monkeypatch)
    _fake(monkeypatch)
    llm.chat([{"role": "user", "content": "synthetic secret prompt"}])
    report = repr(llm.health())
    assert "192.168.50.10:11434" in report and "synthetic" not in report and "answer" not in report


def test_each_attempt_gets_the_rest_of_the_budget_capped_by_the_timeout(monkeypatch) -> None:
    clock = [100.0]
    monkeypatch.setattr(llm, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(llm, "BUDGET_S", 10.0)
    monkeypatch.setattr(llm, "TIMEOUT_S", 6.0)
    _hosts(monkeypatch)
    windows = []

    def hang(_host, _method, _path, _body, deadline):
        windows.append(deadline - clock[0])
        clock[0] = deadline  # the host hangs until its deadline

    monkeypatch.setattr(llm, "_request", hang)
    assert llm.chat([]) is None
    assert windows == [6.0, 4.0]  # the backup gets what is left, never more than the budget


def test_a_stale_probe_cannot_release_a_newer_probe_after_reset(monkeypatch) -> None:
    now = 100.0
    monkeypatch.setattr(llm, "time", SimpleNamespace(monotonic=lambda: now))
    host = llm.Host("http", "192.168.50.10", 11434, "m", retry_after=50.0)
    monkeypatch.setattr(llm, "HOSTS", [host])
    old = llm._claim(host)
    assert old is not None and old[0]  # a recovery probe
    llm.reset()
    fresh = llm._claim(host)
    llm._settle(host, False, *fresh)  # a new failure rests the host
    now += llm.RETRY_SECS
    newer = llm._claim(host)
    assert newer is not None and newer[0]
    llm._settle(host, True, *old)  # the stale probe finishes late
    assert host.probing and llm._claim(host) is None  # the newer probe still owns the host
    llm._settle(host, True, *newer)
    assert not host.probing and host.retry_after == 0.0


# --- real transport on loopback ---------------------------------------------------------------------------

def _serve(script) -> int:
    """One-connection loopback server that runs `script(conn)`; returns its port."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(4)

    def run():
        with srv:
            while True:
                try:
                    conn, _ = srv.accept()
                except OSError:
                    return
                with conn:
                    try:
                        _read_request(conn)
                        script(conn)
                        conn.shutdown(socket.SHUT_WR)  # a clean end, not a reset, after the reply
                        conn.settimeout(1)
                        while conn.recv(65536):
                            pass
                    except OSError:
                        pass

    threading.Thread(target=run, daemon=True).start()
    return srv.getsockname()[1]


def _read_request(conn) -> None:
    """Read the whole request (headers and body) so closing never resets the connection."""
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = conn.recv(65536)
        if not chunk:
            return
        data += chunk
    head, _, body = data.partition(b"\r\n\r\n")
    length = next((int(line.split(b":")[1]) for line in head.split(b"\r\n")
                   if line.lower().startswith(b"content-length:")), 0)
    while len(body) < length:
        chunk = conn.recv(65536)
        if not chunk:
            return
        body += chunk


def _ok(conn):
    body = b'{"message":{"content":"loopback answer"}}'
    conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n%s" % (len(body), body))


def _truncated(conn):
    conn.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 200\r\n\r\n{"message":')


def _chunked_cut(conn):
    conn.sendall(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n40\r\n{\"message\"")


def _trickle(conn):
    conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 400\r\n\r\n")
    for _ in range(400):
        conn.sendall(b" ")
        real_time.sleep(0.02)


def _slow_headers(conn):
    for byte in b"HTTP/1.1 200 OK\r\nX-Pad: " + b"a" * 400:
        conn.sendall(bytes([byte]))
        real_time.sleep(0.02)


def _not_ok(conn):
    conn.sendall(b"HTTP/1.1 302 Found\r\nLocation: http://192.168.50.99/\r\nContent-Length: 0\r\n\r\n")


def _loopback(monkeypatch, *scripts, budget=2.0):
    monkeypatch.setattr(llm, "_request", REAL_REQUEST)
    monkeypatch.setattr(llm, "BUDGET_S", budget)
    monkeypatch.setattr(llm, "TIMEOUT_S", budget)
    monkeypatch.setattr(llm, "CONNECT_SECS", 0.5)
    _hosts(monkeypatch, spec=",".join(f"http://127.0.0.1:{_serve(s)}" for s in scripts))


@pytest.mark.parametrize("broken", [_truncated, _chunked_cut, _not_ok])
def test_a_broken_reply_fails_over_to_the_backup(monkeypatch, broken) -> None:
    _loopback(monkeypatch, broken, _ok)
    assert llm.chat([]) == "loopback answer"
    assert [h["failures"] for h in llm.health()] == [1, 0]


def test_broken_replies_on_every_host_give_the_fallback(monkeypatch) -> None:
    _loopback(monkeypatch, _truncated, _chunked_cut)
    assert llm.chat([]) is None


@pytest.mark.parametrize("slow", [_trickle, _slow_headers])
def test_a_trickling_reply_is_cut_at_the_budget(monkeypatch, slow) -> None:
    _loopback(monkeypatch, slow, budget=0.3)
    t0 = real_time.perf_counter()
    assert llm.chat([]) is None
    assert real_time.perf_counter() - t0 < 0.6


def test_a_refused_port_is_skipped_quickly(monkeypatch) -> None:
    free = socket.socket()
    free.bind(("127.0.0.1", 0))
    dead = free.getsockname()[1]
    free.close()
    monkeypatch.setattr(llm, "_request", REAL_REQUEST)
    _hosts(monkeypatch, spec=f"http://127.0.0.1:{dead},http://127.0.0.1:{_serve(_ok)}")
    t0 = real_time.perf_counter()
    assert llm.chat([]) == "loopback answer"
    assert real_time.perf_counter() - t0 < 1.5


def test_ipv4_is_tried_first_when_a_name_resolves_to_both(monkeypatch) -> None:
    port = _serve(_ok)
    v6 = (socket.AF_INET6, socket.SOCK_STREAM, 0, "", ("::1", port, 0, 0))
    v4 = (socket.AF_INET, socket.SOCK_STREAM, 0, "", ("127.0.0.1", port))
    sock = llm._connect([v6, v4], real_time.monotonic() + 0.5)
    try:
        assert sock is not None and sock.family == socket.AF_INET
    finally:
        sock and sock.close()


def _framed(head: bytes):
    def script(conn):
        body = b'{"message":{"content":"loopback answer"}}'
        conn.sendall(head % len(body) + body)
    return script


@pytest.mark.parametrize("head", [b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n",
                                  b"HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: %d\r\n\r\n",
                                  b"HTTP/1.0 200 OK\r\nContent-Length: %d\r\n\r\n"])
def test_complete_replies_succeed_whatever_the_connection_framing(monkeypatch, head) -> None:
    _loopback(monkeypatch, _framed(head))
    for _ in range(5):
        assert llm.chat([]) == "loopback answer"
    assert llm.health()[0]["failures"] == 0


def test_a_stuck_name_lookup_runs_once_and_never_blocks_an_ip_backup(monkeypatch) -> None:
    release, calls = threading.Event(), []
    real_lookup = socket.getaddrinfo

    def lookup(name, port, *args, **kwargs):
        if not kwargs.get("flags", 0) & socket.AI_NUMERICHOST:
            calls.append(name)
            release.wait(5)
            raise OSError("synthetic lookup failure")
        return real_lookup(name, port, *args, **kwargs)

    monkeypatch.setattr(llm.socket, "getaddrinfo", lookup)
    monkeypatch.setattr(llm, "_request", REAL_REQUEST)
    monkeypatch.setattr(llm, "CONNECT_SECS", 0.05)
    stuck = llm.parse_hosts("http://stuck.invalid:11434")[0]
    try:
        for _ in range(10):
            with pytest.raises(llm.FutureTimeout):
                llm._resolve(stuck, 0.01)
        assert calls == ["stuck.invalid"]  # one lookup shared, not ten queued
        _hosts(monkeypatch, spec=f"http://stuck.invalid:11434,http://127.0.0.1:{_serve(_ok)}")
        assert llm.chat([]) == "loopback answer"
    finally:
        release.set()
    deadline = real_time.monotonic() + 2
    while llm._lookups and real_time.monotonic() < deadline:
        real_time.sleep(0.01)
    assert not llm._lookups


def test_health_check_skips_malformed_model_names(monkeypatch, capsys) -> None:
    replies = {"/api/tags": [b'{"models":[{"name":["x"]},{"name":{"a":1}},7]}',
                             b'{"models":[{"name":"small-model"}]}'],
               "/api/chat": [b'{"message":{"content":"ok"}}']}

    def send(host, _method, path, _body, _deadline):
        return replies[path].pop(0)

    monkeypatch.setattr(llm, "_request", send)
    _hosts(monkeypatch, spec=f"{A}|other-model,{B}")
    assert llm._check() == 0
    out = capsys.readouterr().out
    assert "model not pulled" in out and "ok," in out


class _Lines(list):
    def handle(self, record):
        self.append(record.getMessage())


@pytest.fixture
def call_lines(monkeypatch):
    lines = _Lines()
    handler = SimpleNamespace(level=0, handle=lines.handle)
    monkeypatch.setattr(llm, "CALL_LOG", True)
    monkeypatch.setattr(llm._call_log, "handlers", [handler])
    return lines


def test_each_call_logs_the_machine_that_answered_without_any_text(monkeypatch, call_lines) -> None:
    _hosts(monkeypatch)
    _fake(monkeypatch, down={A})
    assert llm.chat([{"role": "user", "content": "synthetic secret prompt"}])
    llm.chat([])  # host A now rests
    assert call_lines[0].startswith("llm: answered by 192.168.50.11:11434 (small-model) in ")
    assert "failed: 192.168.50.10:11434 " in call_lines[0]
    assert "resting: 192.168.50.10:11434" in call_lines[1]
    assert not any("synthetic" in line or "answer from" in line for line in call_lines)


def test_a_call_no_machine_answers_is_logged_as_the_built_in_reply(monkeypatch, call_lines) -> None:
    _hosts(monkeypatch)
    _fake(monkeypatch, down={A, B})
    assert llm.chat([]) is None
    assert call_lines[0].startswith("llm: no machine answered in ") and "using the built-in reply" in call_lines[0]


def test_the_call_log_can_be_turned_off(monkeypatch, call_lines) -> None:
    monkeypatch.setattr(llm, "CALL_LOG", False)
    _hosts(monkeypatch)
    _fake(monkeypatch)
    assert llm.chat([])
    assert call_lines == []
