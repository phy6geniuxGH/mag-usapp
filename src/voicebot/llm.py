"""Thin Ollama client used in two places: grounded KB answers and intent fallback.

Works on both hosts: Ollama runs on CUDA (RTX 4060 box) and Metal (Mac mini, MacBook).

Gateway: `VOICEBOT_LLM_HOSTS` lists one or more Ollama servers, each optionally with its own model:
"http://192.0.2.20:11434|gemma3:12b,http://localhost:11434". With `VOICEBOT_LLM_POLICY=failover` (default)
every call tries the hosts in order; with `round_robin` the starting host rotates, so all healthy hosts share
the load. A host that fails is skipped for `VOICEBOT_LLM_RETRY_SECS`, then one call probes it again. A
remote host that does not accept a connection within `VOICEBOT_LLM_CONNECT_SECS` is skipped at once, so a
sleeping laptop does not eat the turn's time. All attempts in one call share `VOICEBOT_LLM_BUDGET` seconds.
If no host answers, callers use the deterministic fallback. Unset, the gateway is one host, `OLLAMA_URL`.

Only redacted text is sent (placeholders, never raw identifiers). Keep remote hosts on the local network.
"""

from __future__ import annotations

import http.client
import ipaddress
import json
import logging
import math
import os
import socket
import sys
import time
import urllib.parse
from concurrent.futures import Future
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from threading import Lock, Thread, Timer

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
MODEL = os.environ.get("VOICEBOT_LLM", "aisingapore/Gemma-SEA-LION-v4.5-E2B-IT")
# Thinking models reason privately before answering: about 10x the tokens and 4 s more per voice turn.
THINK = os.environ.get("VOICEBOT_LLM_THINK", "0") == "1"
# Keep the model loaded between calls; a cold load takes tens of seconds, longer than TIMEOUT_S.
KEEP_ALIVE = os.environ.get("VOICEBOT_LLM_KEEP_ALIVE", "30m")
POLICIES = ("failover", "round_robin")

def _seconds(name: str, default: str) -> float:
    """A positive, finite number of seconds from the environment. The error names the variable, never the value."""
    value = os.environ.get(name, "").strip() or default
    try:
        secs = float(value)
    except ValueError:
        raise ValueError(f"{name} must be a number of seconds") from None
    if not math.isfinite(secs) or secs <= 0:
        raise ValueError(f"{name} must be positive and finite")
    return secs


TIMEOUT_S = _seconds("VOICEBOT_LLM_TIMEOUT", "8")
RETRY_SECS = _seconds("VOICEBOT_LLM_RETRY_SECS", "30")
CONNECT_SECS = _seconds("VOICEBOT_LLM_CONNECT_SECS", "0.5")
BUDGET_S = _seconds("VOICEBOT_LLM_BUDGET", str(TIMEOUT_S))
POLICY = os.environ.get("VOICEBOT_LLM_POLICY", "failover").strip() or "failover"
if POLICY not in POLICIES:
    raise ValueError(f"VOICEBOT_LLM_POLICY must be one of {', '.join(POLICIES)}")


@dataclass
class Host:
    """One Ollama server and its health. Health fields change only under the module lock."""

    scheme: str
    hostname: str
    port: int
    model: str
    retry_after: float = 0.0  # monotonic time after which a failed host may be probed again; 0 means healthy
    probing: bool = False  # one call is checking whether a failed host is back
    generation: int = 0  # bumped on every health change, so a slow stale attempt cannot overwrite it
    calls: int = field(default=0, compare=False)
    failures: int = field(default=0, compare=False)

    @property
    def name(self) -> str:
        """host:port only, for the health check. Never holds a login: one is rejected at startup."""
        return f"[{self.hostname}]:{self.port}" if ":" in self.hostname else f"{self.hostname}:{self.port}"

    @property
    def url(self) -> str:
        return f"{self.scheme}://{self.name}"


def _parse_url(url: str) -> tuple[str, str, int] | None:
    """(scheme, hostname, port) for "http(s)://host[:port]", or None if anything else is in it."""
    try:
        parts = urllib.parse.urlsplit(url)
        port = parts.port  # raises ValueError on a non-numeric or out-of-range port
    except ValueError:
        return None
    host = parts.hostname or ""
    if (parts.scheme != "http" or not host or "@" in parts.netloc or parts.query or parts.fragment
            or parts.path not in ("", "/") or any(c.isspace() for c in url) or port == 0
            or parts.netloc.endswith(":")):
        return None
    return parts.scheme, host, port or 80


def parse_hosts(spec: str, default_model: str = MODEL, var: str = "VOICEBOT_LLM_HOSTS") -> list[Host]:
    """Parse "url[|model],url[|model]" into hosts.

    A bad entry raises ValueError naming `var` and the entry's position, never its text, so a login or a
    typo with a secret in it is not printed.
    """
    hosts = []
    for i, entry in enumerate((e.strip() for e in spec.split(",")), start=1):
        if not entry:
            continue
        url, _, model = (p.strip() for p in entry.partition("|"))
        parsed = _parse_url(url)
        if parsed is None:
            raise ValueError(f"{var}: entry {i} must be http(s)://host[:port] with no login, path or query")
        hosts.append(Host(*parsed, model=model or default_model))
    if not hosts:
        raise ValueError(f"{var} lists no hosts")
    return hosts


_HOSTS_ENV = os.environ.get("VOICEBOT_LLM_HOSTS", "").strip()
HOSTS: list[Host] = (parse_hosts(_HOSTS_ENV) if _HOSTS_ENV else parse_hosts(OLLAMA_URL, var="OLLAMA_URL"))
_lock = Lock()
_next = 0  # round-robin start
_lookups: dict[tuple[str, int], Future] = {}  # name lookups in flight, at most one per host name

# Per-call line on stderr (the demo server log): the machine that answered and the time, never prompt or answer.
# Its own handler, because the live server keeps its other logging at WARNING. VOICEBOT_LLM_LOG=0 turns it off.
CALL_LOG = os.environ.get("VOICEBOT_LLM_LOG", "1").strip() != "0"
_call_log = logging.getLogger("voicebot.llm.calls")
_call_log.setLevel(logging.INFO)
_call_log.propagate = False
if not _call_log.handlers:
    _handler = logging.StreamHandler(sys.stderr)
    _handler.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S"))
    _call_log.addHandler(_handler)


def reset() -> None:
    """Mark every host healthy again (tests, or after fixing a host). An attempt in flight is then ignored."""
    global _next
    with _lock:
        for h in HOSTS:
            h.retry_after, h.probing, h.generation = 0.0, False, h.generation + 1
        _next = 0


def _order() -> list[Host]:
    """Hosts in the order to try. Round robin rotates the start over all hosts, resting ones included, so
    with one host resting its share goes to the host after it (with three hosts, one resting: 0, 2/3, 1/3)."""
    global _next
    with _lock:
        start = _next % len(HOSTS) if POLICY == "round_robin" else 0
        if POLICY == "round_robin":
            _next += 1
    return HOSTS[start:] + HOSTS[:start]


def _claim(host: Host) -> tuple[bool, int] | None:
    """Reserve a host for one attempt: (is a recovery probe, generation), or None if it is resting."""
    with _lock:
        if host.probing or time.monotonic() < host.retry_after:
            return None
        probe = host.probing = host.retry_after != 0
        return probe, host.generation


def _settle(host: Host, ok: bool, probe: bool, generation: int) -> None:
    """Record an attempt. Only the attempt that owns the current generation changes health or ends a probe."""
    with _lock:
        host.calls += 1
        if not ok:
            host.failures += 1
        if generation != host.generation:
            return  # a reset or a newer failure happened meanwhile; a newer probe stays reserved
        if probe:
            host.probing = False
        if not ok:
            host.retry_after = time.monotonic() + RETRY_SECS
            host.generation += 1
        elif probe:
            host.retry_after = 0.0
            host.generation += 1


def _left(deadline: float) -> float:
    return deadline - time.monotonic()


def _request(host: Host, method: str, path: str, body: bytes | None, deadline: float) -> bytes | None:
    """One HTTP exchange that never outlives `deadline`: name lookup, connect, send and every read are bounded.

    A direct connection (no proxy, no redirects). Returns the body of a 200 response, or None on anything else:
    a refused or silent host, a lookup or connect slower than CONNECT_SECS, a cut-off or late reply.
    """
    try:
        wait = min(CONNECT_SECS, _left(deadline))
        if wait <= 0:
            return None
        connect_by = time.monotonic() + wait  # lookup and connect share one CONNECT_SECS window
        sock = _connect(_resolve(host, wait), connect_by)
        if sock is None:
            return None
        # Hard stop: a reply that trickles in (headers or body) is cut at the deadline whatever the read size.
        watchdog = Timer(max(0.0, _left(deadline)), _cut, args=(sock,))
        watchdog.daemon = True
        watchdog.start()
        try:
            conn = http.client.HTTPConnection(host.hostname, host.port)
            conn.sock = sock
            sock.settimeout(max(0.001, _left(deadline)))
            headers = {"Content-Type": "application/json"} if body is not None else {}
            conn.request(method, path, body=body, headers=headers)
            resp = conn.getresponse()
            chunks = []
            # Stop once the reply is complete: with "Connection: close" or HTTP/1.0 the socket is already closed
            # by then, and touching it would turn a good reply into a failure.
            while not resp.isclosed() and resp.length != 0:
                left = _left(deadline)
                if left <= 0:
                    return None  # a slow trickle never outlives the deadline
                sock.settimeout(left)
                chunk = resp.read1(65536)
                if not chunk:
                    break
                chunks.append(chunk)
            if resp.status != 200 or (resp.length not in (None, 0)):
                return None  # an error status, a redirect, or a body shorter than its Content-Length
            resp.close()
            return b"".join(chunks) if _left(deadline) > 0 else None
        finally:
            watchdog.cancel()
            sock.close()
    except (OSError, http.client.HTTPException, ValueError, IndexError, FutureTimeout):
        return None


def _resolve(host: Host, wait: float) -> list:
    """Addresses for a host within `wait` seconds.

    An IP address needs no lookup. A name is looked up on a daemon thread, at most one per name at a time:
    callers that arrive while it is in flight share it, so a stuck lookup never piles up work, never holds a
    worker another host needs, and never delays shutdown. A lookup the operating system never finishes keeps
    its one thread until it does.
    """
    try:
        ipaddress.ip_address(host.hostname)
    except ValueError:
        pass
    else:
        return socket.getaddrinfo(host.hostname, host.port, type=socket.SOCK_STREAM, flags=socket.AI_NUMERICHOST)
    key = (host.hostname, host.port)
    with _lock:
        pending = _lookups.get(key)
        if pending is None:
            pending = _lookups[key] = Future()
            Thread(target=_lookup, args=(key, pending), daemon=True, name="llm-dns").start()
    return pending.result(wait)


def _lookup(key: tuple[str, int], pending: Future) -> None:
    try:
        pending.set_result(socket.getaddrinfo(*key, type=socket.SOCK_STREAM))
    except Exception as exc:  # noqa: BLE001 - handed to every waiting caller
        pending.set_exception(exc if isinstance(exc, OSError) else OSError("lookup failed"))
    finally:
        with _lock:
            if _lookups.get(key) is pending:
                del _lookups[key]


def _connect(addrs: list, connect_by: float) -> socket.socket | None:
    """Connect to the first address that answers before `connect_by`, IPv4 first.

    "localhost" often resolves to IPv6 first while Ollama listens on IPv4 only (its default 127.0.0.1, or
    0.0.0.0 on a Mac set up for the LAN).
    """
    for family, kind, proto, _, addr in sorted(addrs, key=lambda a: a[0] != socket.AF_INET):
        left = connect_by - time.monotonic()
        if left <= 0:
            return None
        sock = socket.socket(family, kind, proto)
        try:
            sock.settimeout(left)
            sock.connect(addr)
            return sock
        except OSError:
            sock.close()
    return None


def _cut(sock: socket.socket) -> None:
    """Unblock a read in progress at the deadline (shutdown wakes a blocked recv; close alone may not)."""
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def _ask(host: Host, messages: list[dict], fmt: dict | None, temperature: float, deadline: float) -> str | None:
    body = {"model": host.model, "messages": messages, "stream": False, "think": THINK, "keep_alive": KEEP_ALIVE,
            "options": {"temperature": temperature}}
    if fmt:
        body["format"] = fmt
    raw = _request(host, "POST", "/api/chat", json.dumps(body).encode(), deadline)
    try:
        content = json.loads(raw)["message"]["content"] if raw is not None else None
    except (KeyError, TypeError, ValueError):
        return None
    return content if isinstance(content, str) and content.strip() else None


def chat(messages: list[dict], fmt: dict | None = None, temperature: float = 0.2) -> str | None:
    """Call Ollama /api/chat without streaming on the first host that answers. Returns None if none does.

    One call never takes longer than BUDGET_S (one host's attempt is also capped at TIMEOUT_S, so a budget
    larger than the timeout leaves time for a backup). A turn can make more than one call (a whole-turn check
    and a segment label, or two KB questions), each with its own budget.

    Args:
        messages: Chat messages (redacted text only).
        fmt: Optional JSON schema for structured output.
        temperature: Sampling temperature.

    Returns:
        The assistant text, or None if every host is resting, unreachable or failed within the budget.
    """
    started = time.monotonic()
    deadline = time.monotonic() + BUDGET_S
    skipped, failed = [], []
    for host in _order():
        if _left(deadline) <= 0.05:
            break
        claim = _claim(host)
        if claim is None:
            skipped.append(host.name)
            continue
        probe, generation = claim
        answer = None
        t0 = time.monotonic()
        try:
            answer = _ask(host, messages, fmt, temperature, min(deadline, time.monotonic() + TIMEOUT_S))
        finally:
            _settle(host, answer is not None, probe, generation)
        if answer is not None:
            _log_call(host, (time.monotonic() - t0) * 1000, (time.monotonic() - started) * 1000, failed,
                      skipped)
            return answer
        failed.append(f"{host.name} {(time.monotonic() - t0) * 1000:.0f} ms")
    _log_call(None, 0.0, (time.monotonic() - started) * 1000, failed, skipped)
    return None


def _log_call(host: Host | None, host_ms: float, total_ms: float, failed: list[str], skipped: list[str]) -> None:
    """One line per call: which machine answered and how fast. Machine names and times only, never text."""
    if not CALL_LOG:
        return
    if host is not None:
        line = f"llm: answered by {host.name} ({host.model}) in {host_ms:.0f} ms, call {total_ms:.0f} ms"
    else:
        line = f"llm: no machine answered in {total_ms:.0f} ms, using the built-in reply"
    if failed:
        line += f"; failed: {', '.join(failed)}"
    if skipped:
        line += f"; resting: {', '.join(skipped)}"
    _call_log.info(line)


def health() -> list[dict]:
    """Per-host status for the health check: no prompts, no answers, no logins."""
    now = time.monotonic()
    with _lock:
        return [{"host": h.name, "model": h.model, "resting_secs": round(max(0.0, h.retry_after - now), 1),
                 "calls": h.calls, "failures": h.failures} for h in HOSTS]


def _check() -> int:
    """`python -m voicebot.llm`: is each host reachable, does it have its model, and how fast is a tiny call."""
    print(f"policy={POLICY} budget={BUDGET_S}s timeout={TIMEOUT_S}s hosts={len(HOSTS)}")
    ok_any = False
    for h in HOSTS:
        line = f"- {h.name} model={h.model}: "
        raw = _request(h, "GET", "/api/tags", None, time.monotonic() + 5)
        if raw is None:
            print(line + "unreachable or /api/tags failed")
            continue
        try:
            models = json.loads(raw).get("models", [])
            names = ({m["name"] for m in models if isinstance(m, dict) and isinstance(m.get("name"), str)}
                     if isinstance(models, list) else set())
        except (AttributeError, ValueError):
            names = set()
        if h.model not in names and f"{h.model}:latest" not in names:
            print(line + "reachable, model not pulled")
            continue
        t0 = time.perf_counter()
        out = _ask(h, [{"role": "user", "content": "Reply with the word ok."}], None, 0.0,
                   time.monotonic() + max(TIMEOUT_S, 60))
        ms = (time.perf_counter() - t0) * 1000
        print(line + (f"ok, {ms:.0f} ms" if out else "model call failed"))
        ok_any = ok_any or out is not None
    return 0 if ok_any else 1


VOICE_RULES = (
    "You are a voice assistant for CurieMeowPay, a Philippine e-wallet. Reply in the caller's language "
    "(Taglish if they use Tagalog). Use at most two short sentences. No lists, no markdown, no links. "
    "Answer ONLY from the provided passages; if they do not contain the answer, reply with exactly "
    "NO_ANSWER and nothing else. Never ask for an OTP, PIN or MPIN. Placeholders like [CARD_1] are hidden "
    "values: never repeat them."
)
# The model's "no answer in the passages" reply. The bot then offers to log a case, instead of the model
# saying it "will connect you to an agent" when no case is opened (live demo).
NO_ANSWER = "NO_ANSWER"


def grounded_answer(question: str, passages: list[str], lang: str) -> str | None:
    """Answer a policy question from passages only."""
    ctx = "\n".join(f"- {p}" for p in passages)
    user = f"Caller language: {'Taglish' if lang == 'tl' else 'English'}\nPassages:\n{ctx}\n\nQuestion: {question}"
    return chat([{"role": "system", "content": VOICE_RULES}, {"role": "user", "content": user}])


INTENT_SCHEMA = {"type": "object", "properties": {"intent": {"type": "string", "enum": [
    "check_balance", "block_card", "transfer_status", "report_scam", "kb_question", "talk_to_agent",
    "case_info", "complaint", "repeat", "language", "greeting", "goodbye", "other"]}}, "required": ["intent"]}

# One line per label. A bare "classify the banking request" pushed greetings, language requests and
# complaints into the nearest banking label (live demo: "Hello" became goodbye, "Hindi kita maintindihan"
# opened a fraud case).
CLASSIFY_RULES = """You label one thing a caller said on a phone call to CurieMeowPay, a Philippine e-wallet.
The caller may speak English, Tagalog or Taglish. Reply as JSON with one label:
- check_balance: asks for their own wallet balance.
- block_card: wants a card blocked, or says a card was lost or stolen.
- transfer_status: asks where a money transfer is, or why it has not arrived.
- report_scam: says something bad happened to them or their account: a scam, hacking, money taken without
  permission, or someone asking them for an OTP, PIN or MPIN. Confusion, complaints about this call, insults,
  greetings and language requests are never report_scam.
- kb_question: asks about fees, limits, cash in, deposits, withdrawals, cards, subscriptions, security or
  how to do something.
- talk_to_agent: wants a human or a live agent.
- case_info: asks about a case or ticket number, its status, why it was opened, or when someone calls back.
- complaint: is upset with this call or this assistant, or insults it.
- repeat: did not understand the last answer, or asks to hear it again.
- language: asks to switch to English, Tagalog or Filipino.
- greeting: says hello or checks that someone is listening.
- goodbye: thanks the assistant or ends the call.
- other: anything else."""


def classify(text: str) -> str | None:
    """LLM fallback for a segment the rules could not label."""
    out = chat([{"role": "system", "content": CLASSIFY_RULES},
                {"role": "user", "content": text}], fmt=INTENT_SCHEMA, temperature=0)
    try:
        intent = json.loads(out)["intent"] if out else None
    except (json.JSONDecodeError, KeyError, TypeError):
        return None
    return None if intent == "other" else intent


if __name__ == "__main__":
    sys.exit(_check())