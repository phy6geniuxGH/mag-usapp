"""Real-time voice call: browser microphone -> VAD -> STT -> text core -> TTS -> browser speaker.

One Pipecat pipeline per call, over a WebSocket (works through an HTTPS tunnel, no TURN server):

    websocket in -> Silero VAD -> Taglish STT (faster-whisper / mlx) -> Core (orchestrator.turn)
                 -> Edge TTS -> websocket out

- Barge-in: when the caller starts speaking while the bot is talking, the core broadcasts an
  interruption. TTS stops, queued audio is dropped and the browser is told to flush its buffer.
- Privacy: the raw transcript stops at the core. Only the redacted text and the reply go to the
  browser; the raw text is never logged (loguru runs at WARNING on the live server) and never
  reaches TTS.
- Wire format (see `PcmSerializer`): binary = 16-bit mono PCM (16 kHz up, 24 kHz down);
  text = JSON events ({"type": "turn" | "clear" | "state", ...}).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import sys
import time
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field

import numpy as np
from loguru import logger
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    ErrorFrame,
    Frame,
    InputAudioRawFrame,
    InterruptionFrame,
    OutputAudioRawFrame,
    OutputTransportMessageFrame,
    OutputTransportMessageUrgentFrame,
    TranscriptionFrame,
    TTSAudioRawFrame,
    TTSSpeakFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.audio.vad_processor import VADProcessor
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.serializers.base_serializer import FrameSerializer
from pipecat.services.settings import STTSettings, TTSSettings
from pipecat.services.stt_service import SegmentedSTTService
from pipecat.services.tts_service import TTSService
from pipecat.transports.websocket.fastapi import FastAPIWebsocketParams, FastAPIWebsocketTransport
from pipecat.utils.time import time_now_iso8601
from pipecat.workers.runner import WorkerRunner

from voicebot.live.vad_config import vad_settings
from voicebot.normalize import normalize
from voicebot.orchestrator import Session, turn
from voicebot.speech.audio import decode
from voicebot.speech.stt import _fw_model, default_backend, transcribe
from voicebot.speech.tts import VOICES, _edge
from voicebot.web.limits import positive_setting

# Pipecat logs frames and transcripts at DEBUG; a raw transcript may hold PII, so the live server keeps
# only warnings and errors (rule: raw transcripts never reach logs).
logger.remove()
logger.add(sys.stderr, level=os.environ.get("LIVE_LOG_LEVEL", "WARNING"))

IN_RATE, OUT_RATE = 16_000, 24_000
MAX_FRAME_BYTES = positive_setting("LIVE_MAX_FRAME_BYTES", 32_000)
IDLE_PCM_RMS = positive_setting("LIVE_IDLE_PCM_RMS", 128)
# Callers read card and reference numbers in groups with pauses longer than the VAD's 0.6 s stop. An utterance
# that ends in a digit group that does not look complete waits this long for the next group before it is answered.
DIGIT_HOLD_SECS = float(os.environ.get("LIVE_DIGIT_HOLD_SECS", "0.8"))
# Speech start (Silero VAD). It decides how fast a caller's voice stops the bot (barge-in). Validated in
# vad_config, which the web server also checks at startup so a bad value never reaches a call.
VAD = vad_settings()
_TRAILING_DIGITS = re.compile(r"(\d[\d \-]*)\W*$")
_COMPLETE_NUMBER = re.compile(r"\d{16}|0?9\d{9}|639\d{9}")  # full card, PH mobile (09..., 9..., 639...)


def ends_in_open_number(text: str) -> bool:
    """True when the utterance ends in a digit group that may continue (spoken digit words count as digits)."""
    m = _TRAILING_DIGITS.search(normalize(text))
    return bool(m) and not _COMPLETE_NUMBER.fullmatch(re.sub(r"\D", "", m.group(1)))


GREETING = {"tl": "Magandang araw po! Ito ang CurieMeowPay voice assistant. Ano po ang maitutulong ko?",
            "en": "Hello! This is the CurieMeowPay voice assistant. How can I help you today?"}


@dataclass
class CallActivity:
    """Track caller audio and bot playback for the idle deadline."""

    last_at: float = field(default_factory=time.monotonic)
    bot_speaking: bool = False
    _playback_ended: asyncio.Event = field(default_factory=asyncio.Event)

    def bot_playback(self, speaking: bool) -> None:
        self.bot_speaking = speaking
        self.last_at = time.monotonic()
        if speaking:
            self._playback_ended.clear()
        else:
            self._playback_ended.set()

    async def wait_until_idle(self, seconds: float) -> None:
        while True:
            if self.bot_speaking:
                await self._playback_ended.wait()
                continue
            remaining = self.last_at + seconds - time.monotonic()
            if remaining <= 0:
                return
            await asyncio.sleep(remaining)


class PcmSerializer(FrameSerializer):
    """Raw PCM over binary messages, events as JSON text. Nothing else crosses the wire."""

    def __init__(self, activity: CallActivity | None = None) -> None:
        super().__init__()
        self.activity = activity if activity is not None else CallActivity()

    async def serialize(self, frame: Frame) -> str | bytes | None:
        if isinstance(frame, OutputAudioRawFrame):
            return frame.audio
        if isinstance(frame, InterruptionFrame):
            return json.dumps({"type": "clear"})  # the browser drops audio it has not played yet
        if isinstance(frame, (OutputTransportMessageFrame, OutputTransportMessageUrgentFrame)):
            return None if self.should_ignore_frame(frame) else json.dumps(frame.message)
        return None

    async def deserialize(self, data: str | bytes) -> Frame | None:
        if isinstance(data, bytes) and data:
            if len(data) > MAX_FRAME_BYTES or len(data) % 2:
                return None
            samples = np.frombuffer(data, dtype="<i2").astype(np.float32)
            if np.mean(samples * samples) >= IDLE_PCM_RMS ** 2:
                self.activity.last_at = time.monotonic()
            return InputAudioRawFrame(audio=data, sample_rate=IN_RATE, num_channels=1)
        return None  # text from the browser is ignored: the call is voice only


class RawTranscriptFrame(TranscriptionFrame):
    """A transcript that may hold PII. Its text never appears in a log line at any log level.

    Pipecat's frame relay logs every frame at TRACE using `str(frame)`; the stock TranscriptionFrame puts
    the text in that string.
    """

    def __str__(self) -> str:
        return f"{self.name}(text: <{len(self.text)} chars withheld>, finalized: {self.finalized})"

    __repr__ = __str__


class TaglishSTT(SegmentedSTTService):
    """Transcribes each VAD segment with the project's STT (Taglish prompt, language tl). Logs nothing."""

    def __init__(self, **kwargs):
        super().__init__(settings=STTSettings(model=None, language=None), **kwargs)

    @property
    def wants_wav_segments(self) -> bool:
        return False

    @property
    def segment_sample_rate(self) -> int:
        return IN_RATE

    async def run_stt(self, audio: bytes) -> AsyncGenerator[Frame | None, None]:
        pcm = np.frombuffer(audio, dtype=np.int16).astype(np.float32) / 32768.0
        try:
            text, info = await asyncio.to_thread(transcribe, pcm)
        except Exception as e:  # noqa: BLE001 - a failed segment must not end the call
            yield ErrorFrame(error=f"stt failed: {type(e).__name__}")
            text, info = "", {"ms": None, "failed": True}  # still end the segment, so held pieces are released
        # An empty segment (a cough, a click, a digit Whisper dropped) still yields a frame: when it is the
        # latest segment Pipecat marks it finalized, and that is what releases the pieces the core is holding.
        frame = RawTranscriptFrame(text.strip(), "", time_now_iso8601())
        frame.result = {"stt_ms": info["ms"], "stt_failed": bool(info.get("failed"))}
        yield frame


class EdgeTTS(TTSService):
    """Edge neural voices (demo only), in the caller's language, decoded to 24 kHz PCM."""

    def __init__(self, session: Session, **kwargs):
        super().__init__(push_start_frame=True, push_stop_frames=True, sample_rate=OUT_RATE,
                         settings=TTSSettings(model=None, voice=None, language=None), **kwargs)
        self._session = session

    def can_generate_metrics(self) -> bool:
        return True

    async def run_tts(self, text: str, context_id: str) -> AsyncGenerator[Frame | None, None]:
        try:
            mp3 = await _edge(text, VOICES[self._session.lang])
            pcm = await asyncio.to_thread(decode, mp3, OUT_RATE)
        except Exception as e:  # noqa: BLE001 - network TTS can fail; the call continues
            yield ErrorFrame(error=f"tts failed: {type(e).__name__}")
            return
        await self.stop_ttfb_metrics()
        data = (np.clip(pcm, -1, 1) * 32767).astype("<i2").tobytes()
        step = OUT_RATE * 2 // 10  # 100 ms per frame
        for i in range(0, len(data), step):
            yield TTSAudioRawFrame(audio=data[i:i + step], sample_rate=OUT_RATE, num_channels=1,
                                   context_id=context_id)


class Core(FrameProcessor):
    """Runs one orchestrator turn per finished caller utterance, and handles barge-in.

    - The transcript frame is consumed here: it never goes further down the pipeline.
    - A transcript that is not final (the caller paused, then went on talking) is held and joined to the
      next one, so a half sentence never gets its own reply. Every STT segment ends in a transcript frame,
      even an empty or failed one, so the latest segment always finalizes and releases what is held.
    - An utterance that ends in a digit group that may continue waits `DIGIT_HOLD_SECS` before it is answered;
      if the caller starts the next group in that window, the groups are joined into one turn.
    - One turn at a time: the digit timer and the frame loop both go through `_turn_lock`, so a turn reads the
      session only after the previous turn has finished and withdrawn any question nobody heard.
    - The bot is "busy" from the moment a turn starts until its reply has finished playing. Caller speech
      at any point in that window interrupts: a reply still being computed is dropped, synthesis and
      playback stop. If the interrupted reply asked for a confirmation, that question is withdrawn (it comes
      last in the reply, so the caller cannot be assumed to have heard it): a later "opo" confirms nothing.
    - Consent is never built from part of an answer: if any segment of the caller's utterance failed in STT or
      came back blank, the turn is marked incomplete: the orchestrator still applies expiry, scam precedence and
      cancellation, but takes no yes as consent to a block or hand-off and asks the question again.
      A turn that fails clears any question it may have armed, since nothing was spoken.
    - When the call ends, the generation is bumped, so a turn still computing is dropped and its question
      withdrawn; nothing is pushed after close.
    """

    def __init__(self, session: Session, activity: CallActivity | None = None, **kwargs):
        super().__init__(**kwargs)
        self._s = session
        self._activity = activity
        self._bot_speaking = False  # reply audio is playing
        self._busy = False  # a turn is being computed, synthesized or played
        self._gen = 0  # bumped on every barge-in and at close; a turn from an older generation is dropped
        self._asked = False  # the current reply set a new pending confirmation
        self._held: list[str] = []  # transcript pieces waiting for the rest of the utterance
        self._user_speaking = False  # VAD says the caller is talking right now
        self._closed = False
        self._turn_lock = asyncio.Lock()
        self._hold: asyncio.Task | None = None  # digit-hold timer, cancellable only while it is still waiting
        self._hold_waiting = False
        self._unclear = False  # a segment of the utterance being collected failed or came back blank

    def _cancel_hold(self) -> None:
        if self._hold is not None and self._hold_waiting:
            self._hold.cancel()
        self._hold, self._hold_waiting = None, False

    async def _hold_then_reply(self, secs: float) -> None:
        try:
            await asyncio.sleep(secs)
        except asyncio.CancelledError:
            return  # the caller went on reading: the pieces stay held for the rest of the number
        self._hold_waiting = False  # from here the turn always runs to the end (and its cleanup with it)
        if self._held and not self._user_speaking and not self._closed:
            await self._reply()

    async def cleanup(self) -> None:
        self._closed = True
        self._gen += 1  # a turn still computing is dropped and withdraws its question
        self._cancel_hold()
        await super().cleanup()

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, BotStartedSpeakingFrame):
            self._bot_speaking = True
            if self._activity is not None:
                self._activity.bot_playback(True)
        elif isinstance(frame, BotStoppedSpeakingFrame):
            if self._activity is not None and self._bot_speaking:
                self._activity.bot_playback(False)
            self._bot_speaking = self._busy = self._asked = False
        if isinstance(frame, VADUserStartedSpeakingFrame):
            self._user_speaking = True
            self._cancel_hold()
            if self._busy or self._bot_speaking:  # incl. the greeting
                await self.push_frame(frame, direction)
                await self._barge_in()
                return
        elif isinstance(frame, VADUserStoppedSpeakingFrame):
            self._user_speaking = False
        if isinstance(frame, TranscriptionFrame):
            await self._on_transcript(frame)
            return
        await self.push_frame(frame, direction)

    async def _barge_in(self) -> None:
        self._gen += 1
        if self._asked:  # the question comes last in a reply, so an interrupted reply's question was not heard
            self._s.pending = None
        if self._activity is not None and self._bot_speaking:
            self._activity.bot_playback(False)
        self._busy = self._bot_speaking = self._asked = False
        await self.broadcast_interruption()  # TTS stops, queued audio dropped, browser told to flush
        await self.push_frame(OutputTransportMessageUrgentFrame(message={"type": "state", "state": "interrupted"}))

    async def _on_transcript(self, frame: TranscriptionFrame) -> None:
        if (getattr(frame, "result", None) or {}).get("stt_failed"):
            self._unclear = True  # part of this utterance was lost: it may have been "huwag" or "hindi"
        if frame.text.strip():
            self._held.append(frame.text.strip())
        elif not self._held:
            if not frame.finalized:  # a blank segment with more speech after it: the start may have been lost
                self._unclear = True
            return  # an empty segment with nothing waiting: noise, no reply
        else:
            self._unclear = True  # a blank continuation: something was said that was not understood
        # Not final, or the caller is already talking again (the VAD start is a system frame and can overtake a
        # transcript still queued here): wait for the rest of the utterance.
        if not frame.finalized or self._user_speaking:
            return
        self._cancel_hold()
        if DIGIT_HOLD_SECS > 0 and ends_in_open_number(" ".join(self._held)):  # may pause between digit groups
            self._hold_waiting = True
            self._hold = asyncio.create_task(self._hold_then_reply(DIGIT_HOLD_SECS))
            return
        await self._reply((getattr(frame, "result", None) or {}).get("stt_ms"))

    async def _reply(self, stt_ms: float | None = None) -> None:
        async with self._turn_lock:  # a turn still computing finishes (and withdraws its unheard question) first
            if not self._held or self._closed:
                return
            text, self._held = " ".join(self._held), []
            # Part of this utterance was lost: the orchestrator still applies expiry, scam precedence and
            # cancellation to what was heard, but never takes a yes as consent to a block or hand-off.
            incomplete, self._unclear = self._unclear, False
            gen = self._gen
            self._busy = True
            asked_at = self._s.pending_at
            t0 = time.perf_counter()
            try:
                r = await asyncio.to_thread(turn, self._s, text, incomplete)
            except Exception as e:  # noqa: BLE001 - a failed turn must not end the call; never log the text
                logger.warning(f"turn failed: {type(e).__name__}")
                if gen == self._gen:
                    self._busy = False
                # Nothing was spoken, so no question from this turn was heard. The orchestrator may have armed one
                # before failing (without stamping pending_at), so clear it, and the queue behind it, regardless.
                self._s.pending = None
                self._s.queue.clear()
                return
            timings = {"stt_ms": stt_ms, "core_ms": round((time.perf_counter() - t0) * 1000, 1)}
            asked = self._s.pending is not None and self._s.pending_at != asked_at  # this reply (re-)asks a question
            if gen != self._gen or self._closed:  # caller spoke, or the call ended: drop the reply unheard
                if asked:
                    self._s.pending = None
                return
            self._asked = asked
            await self.push_frame(OutputTransportMessageUrgentFrame(
                message={"type": "turn", "user_redacted": r["user_redacted"], "reply": r["reply"], "lang": self._s.lang,
                         "timings": timings}))
            await self.push_frame(TTSSpeakFrame(r["reply"]))


def make_worker(pipeline: Pipeline) -> PipelineWorker:
    """The call's pipeline worker, with Pipecat's RTVI client protocol off.

    RTVI is on by default; its observer turns every transcript into a "user-transcription" message holding
    the raw text, which the frame relay logs at TRACE. This page does not speak RTVI, so it stays off.
    """
    return PipelineWorker(pipeline, enable_rtvi=False,
                          params=PipelineParams(audio_in_sample_rate=IN_RATE, audio_out_sample_rate=OUT_RATE))


def greeting_frames(s: Session) -> list:
    """The opening greeting: its text for the page's transcript first, then the spoken line."""
    return [OutputTransportMessageUrgentFrame(message={"type": "greeting", "reply": GREETING[s.lang], "lang": s.lang}),
            TTSSpeakFrame(GREETING[s.lang])]


SESSION_SECS = positive_setting("LIVE_SESSION_SECS", 600)
IDLE_SECS = positive_setting("LIVE_IDLE_SECS", 60)


def make_vad() -> VADProcessor:
    """Speech detector for one call: the validated start settings and a 0.6 s stop window."""
    return VADProcessor(vad_analyzer=SileroVADAnalyzer(params=VADParams(
        stop_secs=0.6, start_secs=VAD.start_secs, confidence=VAD.confidence, min_volume=VAD.min_volume)))


async def run_call(
    websocket, session: Session | None = None, session_secs: int = SESSION_SECS, idle_secs: int = IDLE_SECS
) -> None:
    """Run one voice call on an accepted FastAPI WebSocket until the caller hangs up or the session expires."""
    s = session or Session()
    activity = CallActivity()
    serializer = PcmSerializer(activity)
    transport = FastAPIWebsocketTransport(websocket=websocket, params=FastAPIWebsocketParams(
        audio_in_enabled=True, audio_out_enabled=True, audio_in_sample_rate=IN_RATE, audio_out_sample_rate=OUT_RATE,
        add_wav_header=False, serializer=serializer, session_timeout=session_secs))
    vad = make_vad()
    pipeline = Pipeline([transport.input(), vad, TaglishSTT(), Core(s, activity), EdgeTTS(s), transport.output()])
    task = make_worker(pipeline)

    @transport.event_handler("on_client_connected")
    async def _greet(_transport, _client):
        await task.queue_frames(greeting_frames(s))
        if default_backend() == "faster-whisper":
            asyncio.get_running_loop().run_in_executor(None, _fw_model)  # load STT while the greeting plays

    @transport.event_handler("on_client_disconnected")
    async def _bye(_transport, _client):
        await task.cancel()

    async def _close(reason: str) -> None:
        with contextlib.suppress(Exception):  # the socket may already be gone
            await websocket.close(code=1000, reason=reason)
        await task.cancel()

    @transport.event_handler("on_session_timeout")
    async def _expired(_transport, _client):
        await _close("session timeout")

    async def _watch_idle() -> None:
        await activity.wait_until_idle(idle_secs)
        await _close("idle timeout")

    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(task)
    idle = asyncio.create_task(_watch_idle())
    try:
        await runner.run()
    finally:
        idle.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await idle
