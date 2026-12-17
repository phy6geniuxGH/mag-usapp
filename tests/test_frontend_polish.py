"""Frontend polish (a0032): security headers, the reply language and greeting on the wire, and the page contract.

The pages are plain HTML with inline script and style. Each response carries a fresh nonce for them, so the
Content Security Policy (CSP) needs no 'unsafe-inline' and no third-party source.
"""

import json
import re
from importlib.util import find_spec

import pytest
from fastapi.testclient import TestClient

from voicebot.orchestrator import Session
from voicebot.web import server

needs_pipecat = pytest.mark.skipif(find_spec("pipecat") is None, reason="Pipecat not installed (voice extras)")


def _csp(r) -> dict[str, str]:
    return {d.split(" ", 1)[0]: d.split(" ", 1)[1] if " " in d else "" for d in
            (x.strip() for x in r.headers["content-security-policy"].split(";")) if d}


@pytest.mark.parametrize("path", ["/", "/ptt"])
def test_each_page_has_a_strict_csp_with_a_fresh_nonce_on_every_inline_block(path: str) -> None:
    c = TestClient(server.app)
    first, second = c.get(path), c.get(path)
    policy = _csp(first)
    nonce = re.search(r"'nonce-([^']+)'", policy["script-src"]).group(1)
    assert nonce != re.search(r"'nonce-([^']+)'", _csp(second)["script-src"]).group(1)
    assert len(nonce) >= 16
    html = first.text
    assert html.count("<script") == html.count(f'<script nonce="{nonce}"') >= 1
    assert html.count("<style") == html.count(f'<style nonce="{nonce}"') >= 1
    assert "unsafe-inline" not in first.headers["content-security-policy"]
    assert "unsafe-eval" not in first.headers["content-security-policy"]
    assert policy["default-src"] == "'none'"
    assert policy["frame-ancestors"] == "'none'" and policy["base-uri"] == "'none'"
    assert policy["object-src"] == "'none'"
    assert "http" not in policy["script-src"] and "http" not in policy["style-src"]  # no third-party source
    assert "'self'" in policy["connect-src"]
    assert ' style="' not in html and " on" + "click=" not in html  # inline attributes would need unsafe-inline


def test_the_live_page_may_load_its_audio_worklet_from_a_blob() -> None:
    assert "blob:" in _csp(TestClient(server.app).get("/"))["script-src"]


@pytest.mark.parametrize("method, path, data", [
    ("get", "/", None), ("get", "/ptt", None), ("post", "/api/text", {"text": "Magkano balance ko?"}),
    ("get", "/missing", None),
])
def test_every_response_carries_the_security_headers(method: str, path: str, data) -> None:
    c = TestClient(server.app)
    r = getattr(c, method)(path, data=data) if data else getattr(c, method)(path)
    h = r.headers
    assert h["x-content-type-options"] == "nosniff"
    assert h["referrer-policy"] == "no-referrer"
    assert h["x-frame-options"] == "DENY"
    assert "microphone=(self)" in h["permissions-policy"] and "camera=()" in h["permissions-policy"]
    assert h["cross-origin-opener-policy"] == "same-origin"
    assert "frame-ancestors 'none'" in h["content-security-policy"]


def test_a_rate_limited_api_reply_still_carries_the_headers(monkeypatch) -> None:
    monkeypatch.setattr(server._http_rate, "allow", lambda *a, **k: False)
    r = TestClient(server.app).post("/api/text", data={"text": "hi"})
    assert r.status_code == 429 and r.headers["x-content-type-options"] == "nosniff"


def test_the_connect_source_never_names_a_host_from_a_crafted_header() -> None:
    r = TestClient(server.app).get("/", headers={"host": "evil.example; script-src *"})
    assert "evil" not in r.headers["content-security-policy"]
    assert "script-src *" not in r.headers["content-security-policy"]


def test_typed_turn_reports_the_reply_language() -> None:
    c = TestClient(server.app)
    d = c.post("/api/text", data={"text": "Magkano po ang balance ko?"}).json()
    assert d["lang"] == "tl"
    d = c.post("/api/text", data={"text": "Can we speak in English?", "session": d["session"]}).json()
    assert d["lang"] == "en"


@needs_pipecat
def test_the_live_turn_message_carries_the_reply_language() -> None:
    from pipecat.frames.frames import OutputTransportMessageUrgentFrame, TranscriptionFrame

    from tests.test_live_call import _run
    from voicebot.live.bot import Core

    down = _run(Core(Session()), [TranscriptionFrame("Can we speak in English?", "", "t", finalized=True)])
    msg = next(f.message for f in down if isinstance(f, OutputTransportMessageUrgentFrame))
    assert msg["type"] == "turn" and msg["lang"] == "en"


@needs_pipecat
def test_the_greeting_is_sent_as_text_before_it_is_spoken() -> None:
    from pipecat.frames.frames import OutputTransportMessageUrgentFrame, TTSSpeakFrame

    from voicebot.live.bot import GREETING, greeting_frames

    s = Session()
    frames = greeting_frames(s)
    assert isinstance(frames[0], OutputTransportMessageUrgentFrame) and isinstance(frames[1], TTSSpeakFrame)
    assert frames[0].message == {"type": "greeting", "reply": GREETING[s.lang], "lang": s.lang}
    assert frames[1].text == GREETING[s.lang]
    json.dumps(frames[0].message)


# The page contract: what the demo shows, and how it fails.
def _live() -> str:
    return TestClient(server.app).get("/").text


def _ptt() -> str:
    return TestClient(server.app).get("/ptt").text


def test_the_live_page_shows_call_state_a_level_meter_and_barge_in() -> None:
    html = _live()
    assert 'id="state"' in html and 'role="status"' in html
    for phase in ("Listening", "Thinking", "Speaking", "Interrupted"):
        assert phase in html, phase
    assert 'id="meter"' in html and "createAnalyser" in html
    assert "m.type==='state'" in html and "interrupted" in html
    assert "prefers-reduced-motion" in html


def test_both_pages_render_turns_as_text_only_with_privacy_badges_and_language_pills() -> None:
    for html in (_live(), _ptt()):
        assert "innerHTML" not in html  # every turn is built from text nodes
        assert "createTextNode" in html or "textContent" in html
        assert "badge" in html and "pill" in html
    assert "m.type==='greeting'" in _live()  # the spoken greeting is also written to the transcript


def test_both_pages_explain_microphone_and_connection_errors() -> None:
    live = _live()
    assert "NotAllowedError" in live and "NotFoundError" in live
    assert "Connection lost" in live and "Reconnect" in live
    assert 'href="ptt"' in live
    ptt = _ptt()
    assert "NotAllowedError" in ptt and 'href="./"' in ptt
    assert "Thinking" in ptt and "disabled" in ptt


def test_keyboard_users_can_hold_to_talk_and_space_skips_form_controls() -> None:
    live = _live()
    assert ":focus-visible" in live and ":focus-visible" in _ptt()
    assert "isTyping" in live  # Space does not hold to talk while focus is on a control
    ptt = _ptt()
    assert "keydown" in ptt and "keyup" in ptt and "pointercancel" in ptt
