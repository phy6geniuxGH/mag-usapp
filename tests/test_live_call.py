"""Real-time call (T1): wire format, core turn, barge-in, privacy, and the /ws endpoint.

The Pipecat parts skip per test where Pipecat is not installed (CI installs only the text extras), so the
page and call-limit tests still run there.
"""

import asyncio
import json
from importlib.util import find_spec

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from voicebot.orchestrator import Session
from voicebot.web import server

RAW_CARD = "4111 1111 1111 1111"
needs_pipecat = pytest.mark.skipif(find_spec("pipecat") is None, reason="Pipecat not installed (voice extras)")


def test_root_serves_live_call_page_with_push_to_talk_and_ptt_is_kept():
    c = TestClient(server.app)
    live = c.get("/").text
    assert "Start call" in live and "CurieMeowPay" in live and "PisoPay" not in live
    assert 'id="talk"' in live and "Push-to-talk" in live  # D13: forced end of turn inside the call
    assert c.get("/ptt").status_code == 200


def test_ws_refuses_calls_over_the_limit(monkeypatch):
    monkeypatch.setitem(server._calls, "active", server.MAX_CALLS)
    with TestClient(server.app).websocket_connect("/ws") as ws, pytest.raises(WebSocketDisconnect) as e:
        ws.receive_bytes()
    assert e.value.code == 1013


@pytest.fixture(autouse=True)
def _no_digit_hold(monkeypatch):
    """Answer at once in these tests; the digit hold has its own tests below."""
    if find_spec("pipecat") is not None:
        from voicebot.live import bot

        monkeypatch.setattr(bot, "DIGIT_HOLD_SECS", 0.0)


def _run(processor, frames):
    from pipecat.tests.utils import run_test

    down, _ = asyncio.run(run_test(processor, frames_to_send=frames, expected_down_frames=None))
    return list(down)


def _final(text):
    from pipecat.frames.frames import TranscriptionFrame

    return TranscriptionFrame(text, "", "t", finalized=True)


@needs_pipecat
def test_serializer_sends_pcm_and_flush_and_reads_pcm():
    from pipecat.frames.frames import InputAudioRawFrame, InterruptionFrame, OutputAudioRawFrame, TranscriptionFrame

    from voicebot.live.bot import PcmSerializer

    s = PcmSerializer()
    pcm = b"\x01\x00" * 160
    assert asyncio.run(s.serialize(OutputAudioRawFrame(audio=pcm, sample_rate=24000, num_channels=1))) == pcm
    assert json.loads(asyncio.run(s.serialize(InterruptionFrame()))) == {"type": "clear"}
    f = asyncio.run(s.deserialize(pcm))
    assert isinstance(f, InputAudioRawFrame) and f.sample_rate == 16000 and f.audio == pcm
    assert asyncio.run(s.deserialize('{"type":"text","text":"hi"}')) is None  # voice only
    assert asyncio.run(s.serialize(TranscriptionFrame("raw words", "", "t"))) is None  # never on the wire


@needs_pipecat
def test_raw_transcript_frame_never_prints_its_text():
    from voicebot.live.bot import RawTranscriptFrame

    f = RawTranscriptFrame(f"card {RAW_CARD}", "", "t")
    assert "4111" not in str(f) and "4111" not in repr(f) and "4111" not in f"{f}"


@needs_pipecat
def test_call_worker_has_no_rtvi_transcript_messages():
    from pipecat.pipeline.pipeline import Pipeline

    from voicebot.live.bot import Core, make_worker

    # RTVI (on by default) would emit "user-transcription" messages holding the raw text.
    assert make_worker(Pipeline([Core(Session())]))._rtvi is None


@needs_pipecat
def test_core_answers_a_transcript_and_keeps_raw_text_off_the_pipeline():
    from pipecat.frames.frames import OutputTransportMessageUrgentFrame, TranscriptionFrame, TTSSpeakFrame

    from voicebot.live.bot import Core

    down = _run(Core(Session()), [_final(f"Magkano po balance ko? Card ko {RAW_CARD}")])
    assert not any(isinstance(f, TranscriptionFrame) for f in down)  # raw transcript stops at the core
    msg = next(f.message for f in down if isinstance(f, OutputTransportMessageUrgentFrame))
    speak = next(f for f in down if isinstance(f, TTSSpeakFrame))
    assert msg["type"] == "turn" and msg["reply"] == speak.text and "balance" in speak.text.lower()
    flat = json.dumps(msg) + speak.text
    assert "4111" not in flat and "1111 1111" not in flat


@needs_pipecat
def test_nonfinal_piece_is_held_and_joined_to_the_rest_of_the_utterance():
    from pipecat.frames.frames import OutputTransportMessageUrgentFrame, TranscriptionFrame, TTSSpeakFrame

    from voicebot.live.bot import Core

    down = _run(Core(Session()), [TranscriptionFrame("Magkano po", "", "t", finalized=False)])
    assert not any(isinstance(f, TTSSpeakFrame) for f in down)  # half a sentence gets no reply
    down = _run(Core(Session()), [TranscriptionFrame("Magkano po", "", "t", finalized=False),
                                  _final("ang balance ko?")])
    assert sum(isinstance(f, TTSSpeakFrame) for f in down) == 1
    msg = next(f.message for f in down if isinstance(f, OutputTransportMessageUrgentFrame))
    assert "Magkano" in msg["user_redacted"] and "balance" in msg["user_redacted"]


@needs_pipecat
def test_transcript_arriving_while_caller_talks_again_waits_for_the_rest():
    from pipecat.frames.frames import TTSSpeakFrame, VADUserStartedSpeakingFrame

    from voicebot.live.bot import Core

    down = _run(Core(Session()), [VADUserStartedSpeakingFrame(), _final("Magkano po")])
    assert not any(isinstance(f, TTSSpeakFrame) for f in down)


@needs_pipecat
def test_caller_speaking_over_the_bot_interrupts_it():
    from pipecat.frames.frames import BotStartedSpeakingFrame, InterruptionFrame, VADUserStartedSpeakingFrame

    from voicebot.live.bot import Core

    down = _run(Core(Session()), [BotStartedSpeakingFrame(), VADUserStartedSpeakingFrame()])
    assert any(isinstance(f, InterruptionFrame) for f in down)


@needs_pipecat
def test_caller_speaking_while_bot_is_quiet_does_not_interrupt():
    from pipecat.frames.frames import InterruptionFrame, VADUserStartedSpeakingFrame

    from voicebot.live.bot import Core

    down = _run(Core(Session()), [VADUserStartedSpeakingFrame()])
    assert not any(isinstance(f, InterruptionFrame) for f in down)


@needs_pipecat
def test_speech_after_the_reply_is_queued_but_before_audio_interrupts_it():
    from pipecat.frames.frames import InterruptionFrame, TTSSpeakFrame, VADUserStartedSpeakingFrame
    from pipecat.tests.utils import SleepFrame

    from voicebot.live.bot import Core

    # SleepFrame keeps the order: the VAD start is a system frame and would otherwise overtake the transcript.
    down = _run(Core(Session(use_llm=False)), [_final("Magkano po balance ko?"), SleepFrame(0.3),
                                               VADUserStartedSpeakingFrame()])
    assert any(isinstance(f, TTSSpeakFrame) for f in down)
    assert any(isinstance(f, InterruptionFrame) for f in down)  # no BotStartedSpeaking needed


@needs_pipecat
def test_barge_in_before_the_reply_is_heard_withdraws_its_confirmation_question():
    from pipecat.frames.frames import InterruptionFrame, VADUserStartedSpeakingFrame

    from voicebot.live.bot import Core

    s = Session(use_llm=False)
    core = Core(s)
    down = _run(core, [_final("Paki-block po yung card ko ending 1111")])
    assert s.pending is not None  # the reply asks to confirm the block
    asyncio.run(core._barge_in())  # caller talks before any of that reply played
    assert s.pending is None  # a later "oo" cannot confirm a question nobody heard
    down = _run(Core(s), [VADUserStartedSpeakingFrame()])
    assert not any(isinstance(f, InterruptionFrame) for f in down)  # nothing left to interrupt


@needs_pipecat
def test_interrupting_after_the_reply_started_still_withdraws_its_question_and_opo_blocks_nothing():
    from pipecat.frames.frames import BotStartedSpeakingFrame, TTSSpeakFrame, VADUserStartedSpeakingFrame
    from pipecat.tests.utils import SleepFrame

    from voicebot.live.bot import Core

    s = Session(use_llm=False)
    card_blocked = lambda: any(c["status"] == "blocked" for c in s.bank.data["cards"].values())
    # The reply's first audio (the warning) plays, then the caller cuts in before the confirmation question.
    _run(Core(s), [_final("Paki-block po yung card ko ending 1111"), SleepFrame(0.3), BotStartedSpeakingFrame(),
                   VADUserStartedSpeakingFrame()])
    assert s.pending is None
    down = _run(Core(s), [_final("Opo")])
    assert any(isinstance(f, TTSSpeakFrame) for f in down) and not card_blocked()


def test_push_to_talk_releases_on_focus_loss_and_hidden_tab():
    live = TestClient(server.app).get("/").text
    assert "addEventListener('blur',()=>hold(false))" in live and "visibilitychange" in live


def _piece(text):
    from pipecat.frames.frames import TranscriptionFrame

    return TranscriptionFrame(text, "", "t", finalized=False)


def _replies(down):
    from pipecat.frames.frames import OutputTransportMessageUrgentFrame

    return [f.message for f in down if isinstance(f, OutputTransportMessageUrgentFrame) and f.message["type"] == "turn"]


def _spy_turn(monkeypatch):
    """Record the text each core turn receives (the raw text never leaves the core, so check it there)."""
    from voicebot.live import bot

    seen, real = [], bot.turn
    monkeypatch.setattr(bot, "turn", lambda s, text, *a: seen.append(text) or real(s, text, *a))
    return seen


@needs_pipecat
def test_empty_final_segment_releases_held_digit_groups(monkeypatch):
    from pipecat.tests.utils import SleepFrame

    from voicebot.live.bot import Core

    seen = _spy_turn(monkeypatch)
    # Digits read in groups: the last segment came back empty. Its finalized frame must release the rest.
    down = _run(Core(Session(use_llm=False)), [_piece("Pa-check po ng transfer, reference 8812"), SleepFrame(0.1),
                                               _piece("3456"), SleepFrame(0.1), _final("")])
    assert len(_replies(down)) == 1 and seen == ["Pa-check po ng transfer, reference 8812 3456"]


@needs_pipecat
def test_empty_final_segment_with_nothing_held_gets_no_reply():
    from pipecat.frames.frames import TTSSpeakFrame

    from voicebot.live.bot import Core

    down = _run(Core(Session(use_llm=False)), [_final(""), _final("   ")])
    assert not any(isinstance(f, TTSSpeakFrame) for f in down) and not _replies(down)


@needs_pipecat
def test_stt_yields_a_frame_for_an_empty_segment(monkeypatch):
    from voicebot.live import bot

    monkeypatch.setattr(bot, "transcribe", lambda pcm: ("  ", {"ms": 5.0}))

    async def collect():
        return [f async for f in bot.TaglishSTT().run_stt(b"\x00\x00" * 1600)]

    frames = asyncio.run(collect())
    assert len(frames) == 1 and frames[0].text == "" and frames[0].result == {"stt_ms": 5.0, "stt_failed": False}

@needs_pipecat
def test_open_number_detection():
    from voicebot.live.bot import ends_in_open_number

    assert ends_in_open_number("Pa-check po ng transfer, reference walo walo isa dalawa")
    assert ends_in_open_number("reference 8812 3456.")
    assert ends_in_open_number("card ko ending 1111")
    assert not ends_in_open_number("4111 1111 1111 1111")  # a full card is complete
    assert not ends_in_open_number("number ko 0917 123 4567")  # a full PH mobile is complete
    assert not ends_in_open_number("Magkano po ang balance ko?")
    assert not ends_in_open_number("1,000 pesos po")


@needs_pipecat
def test_digit_groups_read_with_long_pauses_become_one_turn(monkeypatch):
    from pipecat.frames.frames import VADUserStartedSpeakingFrame, VADUserStoppedSpeakingFrame
    from pipecat.tests.utils import SleepFrame

    from voicebot.live import bot

    monkeypatch.setattr(bot, "DIGIT_HOLD_SECS", 0.4)
    seen = _spy_turn(monkeypatch)
    # Each group is its own final transcript (the pause beat the VAD), but the caller resumes within the hold.
    down = _run(bot.Core(Session(use_llm=False)), [
        _final("Pa-check po ng transfer, reference 8812"), SleepFrame(0.2), VADUserStartedSpeakingFrame(),
        SleepFrame(0.3), VADUserStoppedSpeakingFrame(), SleepFrame(0.05), _final("3456"), SleepFrame(0.2),
        VADUserStartedSpeakingFrame(), SleepFrame(0.3), VADUserStoppedSpeakingFrame(), SleepFrame(0.05),
        _final("7890"), SleepFrame(0.8)])
    assert len(_replies(down)) == 1 and seen == ["Pa-check po ng transfer, reference 8812 3456 7890"]


@needs_pipecat
def test_digit_hold_answers_when_the_caller_does_not_continue(monkeypatch):
    from pipecat.tests.utils import SleepFrame

    from voicebot.live import bot

    monkeypatch.setattr(bot, "DIGIT_HOLD_SECS", 0.2)
    down = _run(bot.Core(Session(use_llm=False)), [_final("Paki-block po card ko ending 1111"), SleepFrame(0.6)])
    assert len(_replies(down)) == 1


@needs_pipecat
def test_turn_without_trailing_digits_is_not_delayed(monkeypatch):
    from voicebot.live import bot

    monkeypatch.setattr(bot, "DIGIT_HOLD_SECS", 5.0)
    down = _run(bot.Core(Session(use_llm=False)), [_final("Magkano po ang balance ko?")])
    assert len(_replies(down)) == 1  # answered without waiting for the 5 s hold


@needs_pipecat
def test_opo_during_a_timer_turn_cannot_confirm_an_unheard_block(monkeypatch):
    import time as _time

    from pipecat.frames.frames import VADUserStartedSpeakingFrame, VADUserStoppedSpeakingFrame
    from pipecat.tests.utils import SleepFrame

    from voicebot.live import bot

    # The first turn is released by the digit timer, sets a pending block confirmation and is slow to return.
    # The caller talks over it and says "opo": that must not confirm a question nobody heard.
    monkeypatch.setattr(bot, "DIGIT_HOLD_SECS", 0.05)
    real, calls = bot.turn, []

    def slow_first(s, text, *a):
        calls.append(text)
        r = real(s, text, *a)
        if len(calls) == 1:
            _time.sleep(1.0)
        return r

    monkeypatch.setattr(bot, "turn", slow_first)
    s = Session(use_llm=False)
    _run(bot.Core(s), [_final("Paki-block po yung card ko ending 1111, magkano po ang InstaPay fee for 500"),
                       SleepFrame(0.22), VADUserStartedSpeakingFrame(), SleepFrame(0.12), VADUserStoppedSpeakingFrame(),
                       SleepFrame(0.04), _final("opo"), SleepFrame(1.5)])
    assert len(calls) == 2  # both turns ran, one after the other
    assert s.bank.data["cards"]["4111111111111111"]["status"] == "active"  # the unheard question was withdrawn
    assert s.pending is None



@needs_pipecat
def test_a_failing_turn_is_reported_by_class_only_and_the_call_goes_on(monkeypatch):
    from pipecat.frames.frames import TTSSpeakFrame
    from pipecat.tests.utils import SleepFrame

    from voicebot.live import bot

    real, calls = bot.turn, []

    def fail_first(s, text, *a):
        calls.append(text)
        if len(calls) == 1:
            raise ValueError(f"secret {RAW_CARD}")
        return real(s, text, *a)

    monkeypatch.setattr(bot, "turn", fail_first)
    down = _run(bot.Core(Session(use_llm=False)), [_final("Magkano po balance ko?"), SleepFrame(0.1),
                                                   _final("Magkano po balance ko?")])
    assert len(calls) == 2 and sum(isinstance(f, TTSSpeakFrame) for f in down) == 1


@needs_pipecat
def test_turn_still_computing_at_call_end_is_dropped_and_withdraws_its_question(monkeypatch):
    import time as _time

    from pipecat.frames.frames import TTSSpeakFrame

    from voicebot.live import bot

    monkeypatch.setattr(bot, "DIGIT_HOLD_SECS", 0.01)
    real = bot.turn

    def slow(s, text, *a):
        r = real(s, text, *a)
        _time.sleep(0.4)
        return r

    monkeypatch.setattr(bot, "turn", slow)
    s = Session(use_llm=False)
    down = _run(bot.Core(s), [_final("Paki-block po yung card ko ending 1111")])  # the call ends while it computes
    _time.sleep(0.6)
    assert not any(isinstance(f, TTSSpeakFrame) for f in down)
    assert s.pending is None and s.bank.data["cards"]["4111111111111111"]["status"] == "active"



@needs_pipecat
def test_stt_failure_still_ends_the_segment_and_is_flagged(monkeypatch):
    from pipecat.frames.frames import ErrorFrame

    from voicebot.live import bot

    def boom(pcm):
        raise ValueError(f"secret {RAW_CARD}")

    monkeypatch.setattr(bot, "transcribe", boom)

    async def collect():
        return [f async for f in bot.TaglishSTT().run_stt(b"\x00\x00" * 1600)]

    frames = asyncio.run(collect())
    assert isinstance(frames[0], ErrorFrame) and "4111" not in frames[0].error
    assert frames[1].text == "" and frames[1].result["stt_failed"] is True


@needs_pipecat
def test_turn_failing_after_it_armed_a_block_leaves_nothing_to_confirm(monkeypatch):
    from loguru import logger
    from pipecat.tests.utils import SleepFrame

    from voicebot import orchestrator
    from voicebot.live import bot

    # The block handler arms the confirmation, then the policy lookup for the second request fails, before the
    # orchestrator stamps pending_at. Default digit hold: "for 500" ends in digits, so the timer runs the turn.
    monkeypatch.setattr(bot, "DIGIT_HOLD_SECS", 0.8)

    def broken_search(*a, **k):
        raise ValueError(f"secret {RAW_CARD}")

    monkeypatch.setattr(orchestrator, "search", broken_search)
    logs: list[str] = []
    sink = logger.add(logs.append, level="WARNING")
    try:
        s = Session(use_llm=False)
        _run(bot.Core(s), [_final("Paki-block po yung card ko ending 1111, magkano po ang InstaPay fee for 500"),
                           SleepFrame(1.3)])
        assert s.pending is None and not s.queue
        monkeypatch.undo()
        _run(bot.Core(s), [_final("opo")])
    finally:
        logger.remove(sink)
    assert s.bank.data["cards"]["4111111111111111"]["status"] == "active"
    assert any("turn failed: ValueError" in m for m in logs) and not any("4111" in m or "secret" in m for m in logs)


def _two_segments(monkeypatch, results):
    """Run real TaglishSTT + Core on two VAD segments; `results` are what each transcribe call returns or raises."""
    from pipecat.frames.frames import (
        InputAudioRawFrame,
        TTSSpeakFrame,
        VADUserStartedSpeakingFrame,
        VADUserStoppedSpeakingFrame,
    )
    from pipecat.pipeline.pipeline import Pipeline
    from pipecat.tests.utils import SleepFrame

    from voicebot.live import bot
    from voicebot.orchestrator import turn

    it = iter(results)

    calls = []

    def fake_transcribe(pcm):
        import time as _time

        calls.append(1)
        if len(calls) == 1:
            _time.sleep(0.3)  # the first segment is still in STT when the second one ends
        r = next(it)
        if isinstance(r, Exception):
            raise r
        return r, {"ms": 1.0}

    monkeypatch.setattr(bot, "transcribe", fake_transcribe)
    s = Session(use_llm=False)
    turn(s, "Paki-block po yung card ko ending 1111")  # the question was asked and heard
    assert s.pending and s.pending["action"] == "block_card"
    seg = [VADUserStartedSpeakingFrame(), SleepFrame(0.03), InputAudioRawFrame(bytes(6400), 16000, 1),
           SleepFrame(0.04), VADUserStoppedSpeakingFrame()]
    down = _run(Pipeline([bot.TaglishSTT(), bot.Core(s)]), [*seg, SleepFrame(0.05), *seg, SleepFrame(0.5)])
    spoken = [f.text for f in down if isinstance(f, TTSSpeakFrame)]
    return s, spoken


@needs_pipecat
def test_opo_with_a_lost_continuation_is_asked_again_not_taken_as_consent(monkeypatch):
    s, spoken = _two_segments(monkeypatch, ["opo", ValueError("lost")])
    assert s.bank.data["cards"]["4111111111111111"]["status"] == "active"
    assert s.pending and s.pending["action"] == "block_card" and s.pending_at > 0  # asked again, fresh
    assert len(spoken) == 1 and "hindi ko narinig nang buo" in spoken[0]


@needs_pipecat
def test_opo_after_a_lost_prefix_is_asked_again_not_taken_as_consent(monkeypatch):
    s, spoken = _two_segments(monkeypatch, [ValueError("lost"), "opo"])
    assert s.bank.data["cards"]["4111111111111111"]["status"] == "active"
    assert len(spoken) == 1 and "hindi ko narinig nang buo" in spoken[0]


@needs_pipecat
def test_opo_with_a_blank_continuation_is_asked_again(monkeypatch):
    s, spoken = _two_segments(monkeypatch, ["opo", ""])
    assert s.bank.data["cards"]["4111111111111111"]["status"] == "active"
    assert len(spoken) == 1 and "hindi ko narinig nang buo" in spoken[0]


@needs_pipecat
def test_a_clear_opo_still_blocks_the_card(monkeypatch):
    s, spoken = _two_segments(monkeypatch, ["opo", "salamat po"])
    assert s.bank.data["cards"]["4111111111111111"]["status"] == "blocked"
    assert len(spoken) == 1


@needs_pipecat
def test_opo_after_a_blank_prefix_is_asked_again(monkeypatch):
    s, spoken = _two_segments(monkeypatch, ["", "opo"])
    assert s.bank.data["cards"]["4111111111111111"]["status"] == "active"
    assert len(spoken) == 1 and "hindi ko narinig nang buo" in spoken[0]


@needs_pipecat
def test_a_scam_report_with_a_lost_part_still_opens_a_fraud_case(monkeypatch):
    s, _ = _two_segments(monkeypatch, ["Na-scam po ako, may unauthorized transfer", ""])
    assert [c["kind"] for c in s.bank.data["cases"]] == ["fraud"]
    assert s.pending is None and s.bank.data["cards"]["4111111111111111"]["status"] == "active"


@needs_pipecat
def test_a_cancel_with_a_lost_part_still_cancels(monkeypatch):
    s, _ = _two_segments(monkeypatch, ["huwag muna po", ""])
    assert s.pending is None and s.bank.data["cards"]["4111111111111111"]["status"] == "active"


@needs_pipecat
def test_an_expired_question_is_not_revived_by_an_incomplete_answer():
    from voicebot.live import bot
    from voicebot.orchestrator import turn

    s = Session(use_llm=False)
    turn(s, "Paki-block po yung card ko ending 1111")
    s.pending_at -= 121  # unanswered past the 120 s limit
    nonfinal = _final("opo")
    nonfinal.finalized = False
    _run(bot.Core(s), [nonfinal, _final("")])
    assert s.pending is None
    _run(bot.Core(s), [_final("opo")])
    assert s.bank.data["cards"]["4111111111111111"]["status"] == "active"


def test_orchestrator_never_takes_an_incomplete_yes_as_consent():
    from voicebot.orchestrator import turn

    s = Session(use_llm=False)
    turn(s, "Paki-block po yung card ko ending 1111")
    r = turn(s, "opo", incomplete=True)
    assert s.bank.data["cards"]["4111111111111111"]["status"] == "active"
    assert s.pending and s.pending["action"] == "block_card" and "hindi ko narinig nang buo" in r["reply"]
    turn(s, "opo")  # the fresh, complete answer
    assert s.bank.data["cards"]["4111111111111111"]["status"] == "blocked"
    import time as _time

    s2 = Session(use_llm=False)
    s2.pending, s2.pending_at = {"action": "offer_handoff"}, _time.monotonic()  # kb_none asked "log a case?"
    turn(s2, "opo", incomplete=True)
    assert s2.bank.data["cases"] == [] and s2.pending == {"action": "offer_handoff"}

@needs_pipecat
@pytest.mark.parametrize("refusal", ["opo, pero wag muna", "yes cancel"])
def test_a_handoff_refusal_with_a_lost_part_still_declines(refusal):
    import time as _time

    from voicebot.live import bot

    s = Session(use_llm=False)
    s.pending, s.pending_at = {"action": "offer_handoff"}, _time.monotonic()
    nonfinal = _final(refusal)
    nonfinal.finalized = False
    _run(bot.Core(s), [nonfinal, _final("")])
    assert s.pending is None and s.bank.data["cases"] == []
    _run(bot.Core(s), [_final("opo")])  # a later bare yes answers nothing
    assert s.bank.data["cases"] == []


def test_an_incomplete_handoff_yes_is_asked_again_and_a_fresh_yes_opens_the_case():
    import time as _time

    from voicebot.orchestrator import turn

    s = Session(use_llm=False)
    s.pending, s.pending_at = {"action": "offer_handoff"}, _time.monotonic()
    turn(s, "opo", incomplete=True)
    assert s.pending == {"action": "offer_handoff"} and s.bank.data["cases"] == []
    turn(s, "opo")
    assert [c["kind"] for c in s.bank.data["cases"]] == ["handoff"]