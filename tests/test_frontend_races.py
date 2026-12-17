"""Frontend races (a0032 review round 1), replayed in Node with mocked browser APIs.

Each scenario runs a page's own script in a vm context with a fake DOM, microphone, recorder, fetch, audio graph
and WebSocket, and controls exactly when each promise resolves. A server error test checks the headers too.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from voicebot.web import server

WEB = Path(server.__file__).parent
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is required for the script probes")

HARNESS = r"""
const fs = require("fs"), vm = require("vm");
const html = fs.readFileSync(process.argv[1], "utf8");
const els = {}, winEvents = {}, fetches = [], perms = [], recorders = [], tracks = [], sockets = [], nodes = [];
function El(id) {
  return {id, listeners: {}, disabled: false, value: "", textContent: "", className: "", hidden: false, title: "",
    children: [], checked: false, classList: {add() {}, remove() {}, toggle() {}},
    addEventListener(t, f) { (this.listeners[t] ??= []).push(f); },
    fire(t, e = {}) { for (const f of this.listeners[t] || []) f({type: t, preventDefault() {}, repeat: false, ...e}); },
    append(...c) { this.children.push(...c); }, replaceChildren() { this.children = []; },
    remove() { this.removed = true; }, scrollIntoView() {}, requestSubmit() { this.fire("submit"); }};
}
const document = {
  getElementById(id) { return els[id] ??= El(id); },
  createElement() { return El(); }, createTextNode(t) { return {t}; },
  addEventListener() {}, hidden: false,
};
function Track() { const t = {stopped: false, stop() { t.stopped = true; }}; tracks.push(t); return t; }
const navigator = {mediaDevices: {getUserMedia() {
  return new Promise((resolve, reject) => perms.push({grant() { const tr = Track(); resolve({getTracks: () => [tr]}); },
                                                       deny(name) { reject(Object.assign(new Error(name), {name})); }}));
}}};
class MediaRecorder { constructor(st) { this.state = "inactive"; this.mimeType = "audio/webm"; this.stream = st; recorders.push(this); }
  start() { if (globalThis.__failStart) throw Object.assign(new Error("no"), {name: "NotSupportedError"}); this.state = "recording"; }
  stop() { this.state = "inactive"; this.ondataavailable?.({data: "x"}); this.onstop?.(); } }
function fetch(url, opts = {}) {
  return new Promise((resolve, reject) => {
    const f = {url, opts, aborted: false, reply(body, ok = true) { resolve({ok, json: async () => body}); }};
    opts.signal?.addEventListener("abort", () => { f.aborted = true; reject(Object.assign(new Error("abort"), {name: "AbortError"})); });
    fetches.push(f);
  });
}
class AudioContext { constructor() { this.currentTime = 0; this.destination = {}; this.closed = false;
    this.audioWorklet = {addModule: async () => {}}; }
  resume() {} close() { this.closed = true; }
  createMediaStreamSource() { return {connect() {}}; }
  createAnalyser() { return {fftSize: 512, getFloatTimeDomainData() {}}; }
  createBuffer(c, n) { return {duration: n / 24000, copyToChannel() {}}; }
  createBufferSource() { return {connect() {}, start() {}, stop() {}}; } }
class AudioWorkletNode { constructor() { this.port = {onmessage: null}; this.connected = true; nodes.push(this); }
  disconnect() { this.connected = false; } }
class WebSocket { constructor(url) { this.url = url; this.readyState = 1; this.sent = []; sockets.push(this); }
  send(b) { this.sent.push(b); } close() { this.readyState = 3; } }
const context = vm.createContext({
  document, navigator, MediaRecorder, fetch, AudioContext, AudioWorkletNode, WebSocket,
  FormData, Blob, URL, URLSearchParams, AbortController, ArrayBuffer, Int16Array, Float32Array, JSON, Math, Object,
  String, Array, Promise, Error, setTimeout, clearTimeout, console,
  performance: {now: () => 0}, matchMedia: () => ({matches: false}), requestAnimationFrame: () => 1,
  cancelAnimationFrame() {}, Audio: class { play() { return Promise.resolve(); } },
  location: {protocol: "http:", host: "localhost", pathname: "/"},
  addEventListener(t, f) { (winEvents[t] ??= []).push(f); },
});
vm.runInContext(html.split("<script>")[1].split("</script>")[0], context);
const $ = id => document.getElementById(id), tick = () => new Promise(r => setTimeout(r, 0));
const run = code => vm.runInContext(code, context);
(async () => { const out = {};
SCENARIO
console.log(JSON.stringify(out)); process.exit(0); })().catch(e => { console.error(e); process.exit(1); });
"""


def _probe(page: str, scenario: str) -> dict:
    script = HARNESS.replace("SCENARIO", scenario)
    r = subprocess.run([NODE, "-e", script, str(WEB / page)], capture_output=True, text=True, timeout=20, check=False)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout.strip().splitlines()[-1])


@needs_node
def test_releasing_talk_before_the_microphone_opens_records_nothing() -> None:
    out = _probe("index.html", """
      $("talk").fire("pointerdown"); await tick(); $("talk").fire("pointerup"); perms[0].grant(); await tick(); await tick();
      out.recording = recorders.some(r => r.state === "recording"); out.trackStopped = tracks.every(t => t.stopped);
      out.fetches = fetches.length; out.inputDisabled = $("ti").disabled; out.talkDisabled = $("talk").disabled;
    """)
    assert out == {"recording": False, "trackStopped": True, "fetches": 0, "inputDisabled": False,
                   "talkDisabled": False}


@needs_node
def test_end_session_during_a_recording_discards_it_and_sends_nothing_after_close() -> None:
    out = _probe("index.html", """
      $("ti").value = "Magkano balance ko?"; $("tf").fire("submit"); await tick();
      fetches[0].reply({session: "s1", reply: "ok", lang: "tl", timings: {}, user_redacted: "x"}); await tick(); await tick();
      $("talk").fire("pointerdown"); await tick(); perms[0].grant(); await tick(); await tick();
      out.recordingBefore = recorders[0].state === "recording";
      $("endSession").fire("click"); await tick();
      $("talk").fire("pointerup"); await tick(); await tick();
      out.recordingAfter = recorders[0].state === "recording"; out.trackStopped = tracks.every(t => t.stopped);
      out.urls = fetches.map(f => f.url); out.log = $("log").children.length; out.inputDisabled = $("ti").disabled;
    """)
    assert out["recordingBefore"] and not out["recordingAfter"] and out["trackStopped"]
    assert out["urls"] == ["api/text", "api/session/close"], out["urls"]  # no api/turn after the close
    assert out["log"] == 0 and out["inputDisabled"] is False


@needs_node
def test_text_cannot_be_sent_while_a_recording_is_in_progress() -> None:
    out = _probe("index.html", """
      $("talk").fire("pointerdown"); await tick(); perms[0].grant(); await tick(); await tick();
      $("ti").value = "draft"; $("tf").fire("submit"); await tick();
      out.textWhileRecording = fetches.filter(f => f.url === "api/text").length;
      $("talk").fire("pointerup"); await tick(); await tick();
      out.urls = fetches.map(f => f.url); out.talkDisabled = $("talk").disabled; out.inputDisabled = $("ti").disabled;
      fetches[0].reply({session: "s1", reply: "ok", lang: "en", timings: {}, user_redacted: "x"}); await tick(); await tick();
      out.inputAfter = $("ti").disabled;
    """)
    assert out == {"textWhileRecording": 0, "urls": ["api/turn"], "talkDisabled": True, "inputDisabled": True,
                   "inputAfter": False}


@needs_node
def test_a_hung_first_turn_can_be_cancelled_and_a_stale_reply_unlocks_nothing() -> None:
    out = _probe("index.html", """
      $("ti").value = "hello"; $("tf").fire("submit"); await tick();
      out.endEnabled = !$("endSession").disabled; out.inputLocked = $("ti").disabled;
      $("endSession").fire("click"); await tick(); await tick();
      out.aborted = fetches[0].aborted; out.inputAfter = $("ti").disabled;
      $("ti").value = "again"; $("tf").fire("submit"); await tick();
      out.secondLocked = $("ti").disabled; out.count = fetches.filter(f => f.url === "api/text").length;
    """)
    assert out == {"endEnabled": True, "inputLocked": True, "aborted": True, "inputAfter": False,
                   "secondLocked": True, "count": 2}


@needs_node
def test_a_denied_microphone_unlocks_the_page_with_a_plain_message() -> None:
    out = _probe("index.html", """
      $("talk").fire("pointerdown"); await tick(); perms[0].deny("NotAllowedError"); await tick(); await tick();
      out.inputDisabled = $("ti").disabled; out.msg = $("status").textContent;
    """)
    assert out["inputDisabled"] is False and "blocked" in out["msg"]


@needs_node
def test_callbacks_from_an_ended_call_never_reach_the_next_call() -> None:
    out = _probe("live.html", """
      $("call").fire("click"); await tick(); perms[0].grant(); await tick(); await tick(); await tick();
      const s1 = sockets[0]; s1.onopen();
      const oldPort = nodes[0].port.onmessage, oldMsg = s1.onmessage, oldClose = s1.onclose;
      $("call").fire("click");  // End call
      $("call").fire("click"); await tick(); perms[1].grant(); await tick(); await tick(); await tick();
      const s2 = sockets[1]; s2.onopen();
      oldPort({data: new ArrayBuffer(640)});
      oldMsg({data: JSON.stringify({type: "greeting", reply: "old", lang: "tl"})});
      oldClose({reason: "", wasClean: false, code: 1006});
      out.sentToNew = s2.sent.length; out.cards = $("log").children.length; out.alertShown = !$("alert").hidden;
      out.firstNodeDetached = nodes[0].connected === false && nodes[0].port.onmessage === null;
      nodes[1].port.onmessage({data: new ArrayBuffer(640)}); out.newCallSends = s2.sent.length;
    """)
    assert out == {"sentToNew": 0, "cards": 0, "alertShown": False, "firstNodeDetached": True, "newCallSends": 1}


@needs_node
def test_reconnect_while_a_call_is_starting_opens_one_call() -> None:
    out = _probe("live.html", """
      $("call").fire("click"); await tick(); $("retry").fire("click"); await tick();
      out.permissionPrompts = perms.length;
    """)
    assert out["permissionPrompts"] == 1


def test_an_unhandled_server_error_still_carries_every_security_header(monkeypatch) -> None:
    async def boom(*_a, **_k):
        raise RuntimeError("secret caller text 4111 1111 1111 1111")

    monkeypatch.setattr(server, "api_text", boom)
    r = TestClient(server.app, raise_server_exceptions=False).post("/api/text", data={"text": "hi"})
    assert r.status_code == 500
    assert "secret" not in r.text and "4111" not in r.text
    for name in ("x-content-type-options", "referrer-policy", "x-frame-options", "permissions-policy",
                 "cross-origin-opener-policy", "content-security-policy"):
        assert name in r.headers, name


@needs_node
def test_end_session_while_holding_a_key_uploads_nothing() -> None:
    # Browser order for a mouse press on End: pointerdown on End, then the Talk button loses focus, then click.
    out = _probe("index.html", """
      $("talk").fire("keydown", {code: "Space"}); await tick(); perms[0].grant(); await tick(); await tick();
      out.recording = recorders[0].state === "recording";
      $("endSession").fire("pointerdown"); $("talk").fire("blur"); $("endSession").fire("click"); await tick(); await tick();
      $("talk").fire("keyup", {code: "Space"}); await tick();
      out.uploads = fetches.filter(f => f.url === "api/turn").length; out.trackStopped = tracks.every(t => t.stopped);
      out.log = $("log").children.length; out.inputDisabled = $("ti").disabled;
    """)
    assert out == {"recording": True, "uploads": 0, "trackStopped": True, "log": 0, "inputDisabled": False}


@needs_node
def test_losing_focus_during_a_keyboard_recording_discards_it() -> None:
    out = _probe("index.html", """
      $("talk").fire("keydown", {code: "Enter"}); await tick(); perms[0].grant(); await tick(); await tick();
      $("talk").fire("blur"); await tick(); await tick();
      out.uploads = fetches.length; out.trackStopped = tracks.every(t => t.stopped); out.talkDisabled = $("talk").disabled;
      $("talk").fire("keydown", {code: "Enter"}); await tick(); out.newPrompt = perms.length;
    """)
    assert out == {"uploads": 0, "trackStopped": True, "talkDisabled": False, "newPrompt": 2}


@needs_node
def test_a_recorder_that_fails_to_start_frees_the_microphone_and_the_page() -> None:
    out = _probe("index.html", """
      globalThis.__failStart = true;
      $("talk").fire("pointerdown"); await tick(); perms[0].grant(); await tick(); await tick();
      $("talk").fire("pointerup"); await tick();
      out.trackStopped = tracks.every(t => t.stopped); out.inputDisabled = $("ti").disabled; out.uploads = fetches.length;
      globalThis.__failStart = false;
      $("talk").fire("pointerdown"); await tick(); out.newPrompt = perms.length;
    """)
    assert out == {"trackStopped": True, "inputDisabled": False, "uploads": 0, "newPrompt": 2}

@needs_node
def test_a_keyboard_recording_ignores_the_pointer_leaving_talk() -> None:
    # Review round 3 order: hold Space on Talk, the mouse leaves Talk, hovers End, then presses End.
    out = _probe("index.html", """
      $("talk").fire("keydown", {code: "Space"}); await tick(); perms[0].grant(); await tick(); await tick();
      $("talk").fire("pointerleave", {pointerId: 1}); await tick(); await tick();
      out.beforeEnd = fetches.length; out.stillRecording = recorders[0].state === "recording";
      $("endSession").fire("pointerdown", {pointerId: 1}); $("talk").fire("blur"); $("endSession").fire("click"); await tick();
      $("talk").fire("keyup", {code: "Space"}); await tick();
      out.uploads = fetches.filter(f => f.url === "api/turn").length; out.trackStopped = tracks.every(t => t.stopped);
    """)
    assert out == {"beforeEnd": 0, "stillRecording": True, "uploads": 0, "trackStopped": True}


@needs_node
def test_only_the_key_that_started_a_recording_ends_it() -> None:
    out = _probe("index.html", """
      $("talk").fire("keydown", {code: "Space"}); await tick(); perms[0].grant(); await tick(); await tick();
      $("talk").fire("keyup", {code: "Enter"}); await tick(); out.afterOtherKey = recorders[0].state;
      $("talk").fire("keyup", {code: "Space"}); await tick(); await tick();
      out.uploads = fetches.filter(f => f.url === "api/turn").length;
    """)
    assert out == {"afterOtherKey": "recording", "uploads": 1}


@needs_node
def test_a_pointer_recording_still_sends_on_release_and_on_leave() -> None:
    out = _probe("index.html", """
      $("talk").fire("pointerdown", {pointerId: 7}); await tick(); perms[0].grant(); await tick(); await tick();
      $("talk").fire("pointerleave", {pointerId: 8}); await tick(); out.otherPointer = recorders[0].state;
      $("talk").fire("pointerleave", {pointerId: 7}); await tick(); await tick();
      out.uploads = fetches.filter(f => f.url === "api/turn").length;
    """)
    assert out == {"otherPointer": "recording", "uploads": 1}
