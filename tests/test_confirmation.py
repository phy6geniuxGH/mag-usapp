"""Confirmation lifecycle (PRI0 #3): cancel, expiry, re-ask, queue and the spoken question.

All utterances are synthetic.
"""

import pytest

from voicebot import orchestrator
from voicebot.orchestrator import Session, turn
from voicebot.respond import for_speech

CARD = "4111111111111111"


def _armed() -> Session:
    s = Session(use_llm=False)
    turn(s, "Paki-block yung card ending 1111")
    assert s.pending and s.pending["action"] == "block_card"
    return s


@pytest.mark.parametrize("answer", ["Ay huwag na muna pala", "Sige po, pero wag muna", "No, cancel that",
                                    "Opo, pero mamaya na lang", "Yes, actually don't"])
def test_a_cancel_anywhere_wins_over_a_yes(answer: str) -> None:
    s = _armed()
    turn(s, answer)
    assert s.pending is None and s.bank.data["cards"][CARD]["status"] == "active"


def test_a_cancel_keeps_a_separate_request() -> None:
    s = _armed()
    r = turn(s, "Wag na po, magkano na lang balance ko?")
    assert s.pending is None
    assert "pesos" in r["reply"].lower()


def test_a_refused_action_after_cancel_is_not_armed() -> None:
    s = _armed()
    turn(s, "hindi na po, wag niyo na i-block")
    turn(s, "opo")
    assert s.bank.data["cards"][CARD]["status"] == "active"


def test_a_stale_question_expires(monkeypatch: pytest.MonkeyPatch) -> None:
    s = _armed()
    s.pending_at -= orchestrator.PENDING_TTL_S + 1
    r = turn(s, "opo")
    assert ("pending_expired", "block_card") in r["trace"]
    assert s.bank.data["cards"][CARD]["status"] == "active"


def test_an_unclear_answer_asks_again() -> None:
    s = _armed()
    r = turn(s, "ha?")
    assert s.pending and s.pending["action"] == "block_card"
    assert r["reply"].rstrip().endswith("?") and s.bank.data["cards"][CARD]["status"] == "active"


@pytest.mark.parametrize("answer", ["Opo, i-block na po", "Okay po, i-block niyo na yung 1111.",
                                    "Opo, paki-block na po agad.", "Yes, block my card now", "Yes po, go ahead."])
def test_a_yes_that_restates_the_action_blocks_once_and_leaves_nothing_pending(answer: str) -> None:
    s = _armed()
    turn(s, answer)
    assert s.bank.data["cards"][CARD]["status"] == "blocked" and s.pending is None


def test_the_second_request_is_queued_and_asked_next() -> None:
    s = Session(use_llm=False)
    r = turn(s, "Paki-block ang card ko, tapos i-track po yung transfer ko")
    assert r["reply"].count("?") == 1 and s.pending["action"] == "block_card"
    assert [q.intent for q in s.queue] == ["transfer_status"]
    r = turn(s, "Opo")
    assert s.pending == {"action": "need_ref"} and not s.queue


def test_a_cancel_drops_queued_requests() -> None:
    s = Session(use_llm=False)
    turn(s, "Paki-block ang card ko, tapos i-track po yung transfer ko")
    turn(s, "Wag na po")
    assert s.pending is None and not s.queue


def test_a_wrong_reference_is_asked_again() -> None:
    s = Session(use_llm=False)
    turn(s, "pa-check po ng transfer status ko")
    r = turn(s, "yung ref po ay 99990000")
    assert s.pending == {"action": "need_ref"} and "reference" in r["reply"].lower()


@pytest.mark.parametrize("answer", ["Opo, check my balance", "Yes, but never block my card", "Opo, sandali lang",
                                    "Yes, is there a replacement fee before I block?", "Opo, i-block yung 2222",
                                    "Yes, block my card but wait", "Yes, block my card if I cannot find it",
                                    "Yes, block my card tomorrow", "Yes, I lost my card", "Opo, i-block niyo bukas",
                                    "Yes, my card blocked", "Yes, blocked my card",
                                    "Yes, block my card ending 1111, 9999"])
def test_only_a_clean_yes_blocks(answer: str) -> None:
    """A yes followed by another request, a hedge, a question or a different card is not consent."""
    s = _armed()
    turn(s, answer)
    assert s.bank.data["cards"][CARD]["status"] == "active"


@pytest.mark.parametrize("answer", ["No, never block my card", "Yes, but never block my card"])
def test_a_refused_block_never_re_arms(answer: str) -> None:
    s = _armed()
    turn(s, answer)
    assert s.pending is None or s.pending["action"] != "block_card"
    turn(s, "opo")
    assert s.bank.data["cards"][CARD]["status"] == "active"


@pytest.mark.parametrize("utterance", ["Please never block my card", "Huwag niyo i-block yung card ko",
                                       "Don't block my card ending 1111"])
def test_a_negated_block_request_is_not_armed(utterance: str) -> None:
    s = Session(use_llm=False)
    turn(s, utterance)
    assert s.pending is None
    turn(s, "opo")
    assert s.bank.data["cards"][CARD]["status"] == "active"


def test_a_reason_with_hindi_still_blocks() -> None:
    s = Session(use_llm=False)
    turn(s, "Hindi ko mahanap yung card ko, paki-block ending 1111")
    assert s.pending and s.pending["action"] == "block_card"


def test_an_unrelated_question_drops_the_block() -> None:
    s = _armed()
    turn(s, "What is the fee for InstaPay?")
    assert s.pending is None or s.pending["action"] != "block_card"


def test_a_question_about_the_block_keeps_it_and_asks_again() -> None:
    s = _armed()
    r = turn(s, "Magkano po ang fee ng replacement card bago ko i-block?")
    assert s.pending["action"] == "block_card" and r["reply"].rstrip().endswith("?")


def test_a_queued_reference_is_kept_behind_a_handle() -> None:
    s = Session(use_llm=False)
    turn(s, "Paki-block ang card ko, tapos i-track po yung transfer ref 99990000")  # unknown ref: asks again
    assert s.queue and "99990000" not in repr(s.queue)
    r = turn(s, "Opo")
    assert ("tool", "transfer_status", "not_found") in r["trace"] and s.pending == {"action": "need_ref"}


def test_the_question_is_spoken_last_and_survives_the_cap() -> None:
    assert for_speech("Aling card? Pakisabi ang last four. Isa. Dalawa. Tatlo.", max_sentences=4).endswith("Aling card?")
