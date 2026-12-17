"""Scam precedence on the whole turn (PRI0 #2). All utterances are synthetic."""

import pytest

from voicebot.nlu import fraud_signal
from voicebot.orchestrator import Session, turn


@pytest.mark.parametrize("text", [
    "na-scam po ako",
    "may tumawag, humihingi ng OTP tapos check ko rin balance ko",  # signal before a strong split
    "check ko lang balance ko, tapos may nag-text na ibigay ko daw ang PIN",  # signal after a strong split
    "nabigay ko na po yung OTP sa tumawag",
    "someone asked me for my MPIN over the phone",
    "hindi naman po ako ang nag-transfer niyan",
    "may nag-login sa account ko kagabi",
    "I think this is a scam, may bawas sa wallet ko",
])
def test_fraud_incidents_are_detected(text: str) -> None:
    """Incident reports, including credential requests without a scam keyword, are fraud turns."""
    assert fraud_signal(text)


@pytest.mark.parametrize("text", [
    "Paano po ako makakaiwas sa scam?",
    "How can I avoid phishing messages?",
    "Nakalimutan ko po ang PIN ko, paano i-reset?",
    "magkano ang fee sa InstaPay",
    "pakiblock po yung card ko",
])
def test_non_incidents_are_not_fraud(text: str) -> None:
    """Safety questions and ordinary requests do not open a fraud case."""
    assert not fraud_signal(text)


def test_fraud_clears_pending_slot_and_runs_no_other_tool() -> None:
    """A fraud turn during slot filling clears the slot and answers nothing else."""
    s = Session(use_llm=False)
    turn(s, "pakiblock po yung card ko")
    assert s.pending is not None
    result = turn(s, "Opo, kasi may nag-login sa account ko, tapos check din ng balance")
    steps = [step[0] for step in result["trace"]]
    assert s.pending is None
    assert "fraud_case" in steps and "pending_cleared" in steps
    assert "tool" not in steps  # no block_card, no get_balance on a fraud turn
    assert len(s.bank.data["cases"]) == 1
