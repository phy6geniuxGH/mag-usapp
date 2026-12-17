"""Tests for cash-out/withdraw and PESONet cut-off KB routing (c0043)."""

from __future__ import annotations

from pathlib import Path

import pytest

from voicebot.nlu import first_intent
from voicebot.orchestrator import Session, turn


@pytest.mark.parametrize(
    "utterance",
    [
        "Gusto ko pong mag-withdraw ng pera",
        "Paano mag-cash out?",
        "Gusto kong kunin ang pera ko sa wallet",
        "Paano po ang labas ng pera sa CurieMeowPay?",
        "cashout",
        "I want to withdraw money from my wallet",
        "How do I cash out from CurieMeowPay?",
    ],
)
def test_cashout_and_withdraw_route_to_kb_and_return_cashout_steps(utterance: str) -> None:
    """Every cash-out/withdraw alias routes to kb_question and offline turn() returns cash-out steps + fictional fee."""
    assert first_intent(utterance) == "kb_question"
    reply = turn(Session(use_llm=False), utterance)["reply"].lower()
    assert "cash out" in reply or "withdraw" in reply
    assert "partner outlet" in reply or "atm" in reply
    assert "eighteen pesos" in reply
    assert "fictional demo" in reply
    assert "reference" not in reply


def test_withdraw_retraction_queries_do_not_return_cashout_instructions() -> None:
    """'Withdraw' meaning cancel/retract a request or dispute must not expand into ATM cash-out advice."""
    card_req = turn(Session(use_llm=False), "How do I withdraw my card replacement request?")["reply"].lower()
    assert "partner outlet" not in card_req and "bancnet atm" not in card_req
    assert "card" in card_req

    dispute_req = turn(Session(use_llm=False), "How do I withdraw my dispute over disputed funds?")["reply"].lower()
    assert "partner outlet" not in dispute_req and "bancnet atm" not in dispute_req


def test_pesonet_after_cutoff_policy_questions_route_to_kb() -> None:
    """Hypothetical PESONet after-cut-off policy questions route to kb_question and state next banking day."""
    en_q = "What if I send a PESONet transfer after the cut-off time?"
    tl_q = "Kailan papasok ang PESONet transfer kung naipadala pagkatapos ng cut-off?"
    assert first_intent(en_q) == "kb_question"
    assert first_intent(tl_q) == "kb_question"

    en_reply = turn(Session(use_llm=False), en_q)["reply"].lower()
    assert "next banking day" in en_reply
    assert "fictional demo" in en_reply

    tl_reply = turn(Session(use_llm=False), tl_q)["reply"].lower()
    assert "susunod na banking day" in tl_reply
    assert "fictional demo" in tl_reply


@pytest.mark.parametrize(
    "utterance",
    [
        "Yung pinadala ko kahapon hindi pa dumating",
        "Hindi pa pumasok yung transfer ko ref 88001122",
        "What is the status of my transfer ref 77003344?",
        "My transfer hasn't arrived yet",
        "Check my PESONet transfer status ref 88001122 sent after cut-off",
        "Check my PESONet transfer status [REF_1] sent after cut-off",
        "My transfer after the cutoff did not arrive",
        "My transfer after the cutoff didn't arrive",
        "My transfer after the cutoff hasn't arrived",
        "My transfer after the cutoff has not yet arrived",
        "My transfer after the cutoff was not received",
        "My transfer after the cutoff wasn't received",
        "Hindi pa dumating yung PESONet transfer ko after cut-off",
        "Hindi ko pa natanggap yung PESONet transfer ko pagkatapos ng cut-off",
        "hindi pa dumating yung PESONet transfer ko, ref 88123456",
    ],
)
def test_transfer_status_with_ref_or_nonreceipt_stays_transfer_status(utterance: str) -> None:
    """Explicit transfer-status and non-receipt requests (even mentioning cut-off) stay transfer_status."""
    assert first_intent(utterance) == "transfer_status"


def test_turn_with_cutoff_and_redacted_ref_or_nonreceipt_runs_transfer_flow() -> None:
    """End-to-end offline turns with cut-off + ref/non-receipt run transfer status, not KB policy."""
    with_ref = turn(Session(use_llm=False), "Check my PESONet transfer status ref 88001122 sent after cut-off")
    assert "[REF_1]" in with_ref["user_redacted"]
    assert any(step[0] == "tool" and step[1] == "transfer_status" for step in with_ref["trace"])
    assert "3:00 pm" not in with_ref["reply"].lower()

    for phrase in (
        "My transfer after the cutoff did not arrive",
        "My transfer after the cutoff wasn't received",
        "Hindi ko pa natanggap yung PESONet transfer ko pagkatapos ng cut-off",
    ):
        res = turn(Session(use_llm=False), phrase)
        assert "reference" in res["reply"].lower()
        assert "3:00 pm" not in res["reply"].lower()


@pytest.mark.parametrize("text", [
    "My PESONet transfer after cut-off didnt arrive",
    "My PESONet transfer after cut-off hasnt arrived",
    "My PESONet transfer after cut-off wasnt received",
    "My PESONet transfer after cut-off didn\u2019t arrive",
    "My PESONet transfer after cut-off hasn\u2019t arrived",
])
def test_cutoff_non_receipt_without_or_with_curly_apostrophe_stays_transfer_status(text):
    assert first_intent(text) == "transfer_status"


@pytest.mark.parametrize("text", [
    "How do I withdraw my dispute?",
    "How do I withdraw my complaint?",
    "Can I withdraw my application?",
    "How do I withdraw my card replacement request?",
])
def test_retraction_never_returns_cash_out_passages(text):
    from voicebot.kb import build_index, load_chunks, search

    hits = search(build_index(load_chunks(Path(__file__).resolve().parents[1] / "data" / "kb")), text, k=3)
    assert hits and all("cash out" not in c.text.lower() for c in hits)


@pytest.mark.parametrize("text", [
    "How do I request to withdraw money?",
    "Can I request to withdraw cash at an ATM?",
])
def test_request_to_withdraw_money_still_gets_cash_out(text):
    from voicebot.kb import build_index, load_chunks, search

    hits = search(build_index(load_chunks(Path(__file__).resolve().parents[1] / "data" / "kb")), text, k=3)
    assert "cash out" in hits[0].text.lower()


@pytest.mark.parametrize("text", [
    "How do I withdraw my complaint about an ATM?",
    "How do I withdraw my wallet application?",
    "How do I withdraw my dispute about a cash transfer?",
])
def test_retraction_object_wins_over_money_topic_words(text):
    from voicebot.kb import build_index, load_chunks, search

    hits = search(build_index(load_chunks(Path(__file__).resolve().parents[1] / "data" / "kb")), text, k=3)
    assert hits and all("cash out" not in c.text.lower() for c in hits)
