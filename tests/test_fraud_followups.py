"""Fraud detection follow-ups (R-01 to R-04): clause scope, negation, questions, new cues.

All utterances are synthetic and written from the review findings, not from held-out data.
"""

import pytest

from voicebot import llm
from voicebot.nlu import fraud_signal
from voicebot.orchestrator import Session, turn


@pytest.mark.parametrize("utterance", [
    "Oo, na-scam ako. Paano maiwasan ulit?",  # incident clause plus an advice clause
    "Hindi po, na-hack ako",  # a negation before a comma does not reach the incident
    "Naubos ang laman ng wallet ko kagabi",
    "Biglang nabawasan ang pera ko",
    "Someone emptied my account last night.",
    "May humihingi ng OTP ko, legit ba?",  # a credential request stays an incident as a question
    "They asked for my security code.",
    "Hindi ako yan, may unauthorized transfer",
    "Na-hack ba account ko?",  # a first-person question is a report
    "May unauthorized transfer ba sa account?",  # no pronoun, no policy word: about this account
    "Nawala yung pera sa wallet ko",
    "Someone drained my wallet, pambayad ko sana sa rent",  # a purpose does not make it the caller's spending
    "Nawala ang pera ko para sa tuition",
])
def test_incidents_are_detected(utterance: str) -> None:
    assert fraud_signal(utterance)


@pytest.mark.parametrize("utterance", [
    "Wala pong unauthorized transfer, balance lang po",
    "No unauthorized login naman, salamat",
    "Was a hacked account ever refunded?",  # general question, no first person
    "Paano makaiwas sa scam?",
    "Tips to avoid phishing please",
    "I emptied my wallet to pay rent",  # the caller's own spending
    "Nobody drained my account, balance check lang",
    "Naubos ko na ang pera pambayad sa kuryente",
    "Is an unauthorized transfer ever refunded?",
])
def test_non_incidents_open_no_case(utterance: str) -> None:
    assert not fraud_signal(utterance)


def test_suspected_fraud_question_does_not_confirm_a_pending_block() -> None:
    """'Opo, may unauthorized transfer ba sa account?' opens a case and blocks nothing."""
    s = Session(use_llm=False)
    turn(s, "Paki-block yung card ending 1111")
    turn(s, "Opo, may unauthorized transfer ba sa account?")
    assert s.bank.data["cards"]["4111111111111111"]["status"] == "active"
    assert [c["kind"] for c in s.bank.data["cases"]] == ["fraud"]
    assert s.pending is None


def test_theft_with_a_purpose_does_not_confirm_a_pending_block() -> None:
    """'Opo, may nag-drain ng wallet ko pambayad sana sa rent' opens a case and blocks nothing."""
    s = Session(use_llm=False)
    turn(s, "Paki-block yung card ending 1111")
    turn(s, "Opo, someone drained my wallet to pay their rent")
    assert s.bank.data["cards"]["4111111111111111"]["status"] == "active"
    assert [c["kind"] for c in s.bank.data["cases"]] == ["fraud"]


def test_model_sees_the_whole_turn_before_a_pending_block(monkeypatch: pytest.MonkeyPatch) -> None:
    """A model that needs the affirmation for context still preempts the pending block."""
    monkeypatch.setattr(llm, "classify", lambda text: "report_scam" if text.lower().startswith("opo") else None)
    s = Session()
    turn(s, "Paki-block yung card ending 1111")
    turn(s, "Opo, kakaiba po yung nangyari kahapon")
    assert s.bank.data["cards"]["4111111111111111"]["status"] == "active"
    assert [c["kind"] for c in s.bank.data["cases"]] == ["fraud"]


def test_model_is_asked_once_per_segment(monkeypatch: pytest.MonkeyPatch) -> None:
    """With a pending action the model labels a segment before the pending step, then reuses it."""
    calls: list[str] = []

    def classify(text: str) -> None:
        calls.append(text)

    monkeypatch.setattr(llm, "classify", classify)
    s = Session()
    turn(s, "Paki-block yung card ending 1111")
    calls.clear()
    turn(s, "Opo, kakaiba yung kahapon")
    assert len(calls) == len(set(calls))


def test_bare_affirmation_skips_the_model(monkeypatch: pytest.MonkeyPatch) -> None:
    """A plain "opo" makes no model call and still confirms the pending block."""
    calls: list[str] = []
    monkeypatch.setattr(llm, "classify", lambda text: calls.append(text))
    s = Session()
    turn(s, "Paki-block yung card ending 1111")
    calls.clear()
    turn(s, "opo")
    assert calls == []
    assert s.bank.data["cards"]["4111111111111111"]["status"] == "blocked"
