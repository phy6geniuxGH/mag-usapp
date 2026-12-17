"""D10 reply templates: honest hand-off wording, safety, and the kb_none hand-off offer (PRI1 #12)."""

import re

import pytest

from voicebot.orchestrator import Session, T, turn
from voicebot.respond import is_safe

LIVE_CLAIM = re.compile(r"(?i)ikokonekta|connecting you|connect you to|ita-?transfer ko")


@pytest.mark.parametrize("key", [k for k in T if k != "ordinals"])
def test_templates_are_safe_and_make_no_live_transfer_claim(key: str) -> None:
    for text in T[key]:
        filled = text.format(amt="PHP 1.00", card="card ending in 1 1 1 1", rail="InstaPay", ref="1 2 3 4",
                             status="kumpleto na", eta="", case="1 0 0 1", last="Synthetic reply.",
                             team="A live agent", purpose="a live agent can contact you", sla="a fictional demo timeframe of two business days")
        assert is_safe(filled), filled
        assert not LIVE_CLAIM.search(filled), filled
        assert filled.count("?") <= 1, filled


@pytest.fixture(autouse=True)
def _empty_kb(monkeypatch: pytest.MonkeyPatch) -> None:
    """The KB has no answer for any question in this file."""
    from voicebot import orchestrator
    monkeypatch.setattr(orchestrator, "search", lambda *_a, **_k: [])


def _offer(s: Session) -> dict:
    r = turn(s, "Magkano ang fee sa InstaPay?")
    assert s.pending == {"action": "offer_handoff"}, r["trace"]
    assert r["reply"].endswith("?")
    return r


def test_yes_to_the_offer_opens_a_handoff_case() -> None:
    s = Session(use_llm=False)
    _offer(s)
    r = turn(s, "opo")
    assert [c["kind"] for c in s.bank.data["cases"]] == ["handoff"]
    assert "kokontakin" in r["reply"] and s.pending is None


def test_no_to_the_offer_opens_nothing() -> None:
    s = Session(use_llm=False)
    _offer(s)
    turn(s, "hindi na po")
    assert s.bank.data["cases"] == [] and s.pending is None


@pytest.mark.parametrize("answer", ["Opo, pero wag muna", "Yes, but please don't log a case", "sige, mamaya na lang"])
def test_a_qualified_refusal_opens_nothing(answer: str) -> None:
    s = Session(use_llm=False)
    _offer(s)
    turn(s, answer)
    assert s.bank.data["cases"] == [] and s.pending is None


@pytest.mark.parametrize("answer", ["No, do not block my card", "No, do not block my card. Check my balance",
                                    "Huwag niyo i-block yung card ko", "Huwag niyo i-block yung card ko. Check my balance",
                                    "Wag po, huwag niyo i-block yung card ko", "Ayokong i-block yung card ko",
                                    "No, never block my card", "Ayaw kong ipa-block yung card ko",
                                    "Hinding-hindi niyo i-block ang card ko"])
def test_a_refused_action_is_not_armed(answer: str) -> None:
    """A negated request in a refusal never arms a card block, and a later yes blocks nothing."""
    s = Session(use_llm=False)
    _offer(s)
    turn(s, answer)
    assert s.pending is None or s.pending["action"] != "block_card"
    turn(s, "opo")
    assert s.bank.data["cards"]["4111111111111111"]["status"] == "active"
    assert s.bank.data["cases"] == []


def test_a_refusal_keeps_a_separate_positive_request() -> None:
    s = Session(use_llm=False)
    _offer(s)
    r = turn(s, "Hindi na po, pero check my balance")
    assert "balance" in r["reply"].lower() and s.bank.data["cases"] == []


def test_a_yes_with_a_new_request_handles_the_request_only() -> None:
    s = Session(use_llm=False)
    _offer(s)
    r = turn(s, "Okay, check my balance")
    assert s.bank.data["cases"] == []
    assert "balance" in r["reply"].lower() and s.pending is None


@pytest.mark.parametrize("answer", ["opo", "Opo, sige po", "yes please, log it"])
def test_a_clean_yes_opens_one_case(answer: str) -> None:
    s = Session(use_llm=False)
    _offer(s)
    turn(s, answer)
    assert [c["kind"] for c in s.bank.data["cases"]] == ["handoff"]


def test_a_card_prompt_outranks_the_offer() -> None:
    """With a card question and a missing KB answer in one turn, the card question is asked."""
    s = Session(use_llm=False)
    r = turn(s, "magkano ang fee sa InstaPay at paki-block ng card ko")
    assert s.pending is not None and s.pending["action"] in {"block_card", "need_card"}
    assert r["reply"].count("?") == 1
    assert "log ng case para sa live agent?" not in r["reply"]


def test_a_cut_question_leaves_nothing_pending(monkeypatch: pytest.MonkeyPatch) -> None:
    """If the sentence cap drops the offer question, the next yes opens nothing."""
    from voicebot import orchestrator
    monkeypatch.setattr(orchestrator, "for_speech", lambda text, max_sentences=4: "Sige po.")
    s = Session(use_llm=False)
    turn(s, "Magkano ang fee sa InstaPay?")
    assert s.pending is None
    monkeypatch.undo()
    turn(s, "opo")
    assert s.bank.data["cases"] == []


def test_a_new_request_drops_the_offer() -> None:
    s = Session(use_llm=False)
    _offer(s)
    r = turn(s, "magkano ang balance ko")
    assert s.bank.data["cases"] == [] and "balance" in r["reply"].lower()
