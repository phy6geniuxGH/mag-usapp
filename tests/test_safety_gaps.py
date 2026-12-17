"""Synthetic safety checks for offered credentials and fraud prevention advice."""

import pytest

from voicebot import llm
from voicebot.orchestrator import Session, kb_index, turn
from voicebot.respond import is_safe


@pytest.fixture
def offline(monkeypatch):
    """Fail if a deterministic warning unexpectedly goes through a model."""
    def unexpected(*args, **kwargs):
        pytest.fail("The security guide should answer directly")

    monkeypatch.setattr(llm, "chat", unexpected)


@pytest.mark.parametrize("label,code", [("OTP", "482913"), ("PIN", "4829"), ("MPIN", "4829")])
@pytest.mark.parametrize("lang,phrase", [("tl", "Ito po yung {} ko {}"), ("en", "Here is my {} {}")])
def test_offered_code_is_discarded_and_warned_about(offline, label, code, lang, phrase):
    s = Session(use_llm=True)
    out = turn(s, phrase.format(label, code))
    assert "[OTP]" in out["user_redacted"]
    assert not s.vault.values and code not in repr(s.turns)
    assert s.lang == lang and label in out["reply"]
    assert ("Huwag kailanman ibahagi" if lang == "tl" else "Never share") in out["reply"]
    assert is_safe(out["reply"]) and "?" not in out["reply"]
    assert not s.bank.data["cases"] and not s.pending


@pytest.mark.parametrize("text,lang", [
    ("Paano makaiwas sa phishing?", "tl"),
    ("Paano maiiwasan ang scam?", "tl"),
    ("How do I avoid scams?", "en"),
    ("How can I spot phishing messages?", "en"),
    ("phishing tips", "en"),
    ("Tips to avoid phishing please", "en"),
])
def test_prevention_uses_complete_security_passage(offline, text, lang):
    s = Session(use_llm=True, lang=lang)
    out = turn(s, text)
    guide = next(c for c in kb_index()["chunks"] if c.lang == lang and c.doc_id.startswith("security")
                 and "MPIN" in c.text)
    assert out["reply"] == guide.text and is_safe(out["reply"])
    assert ("kb", [f"{guide.doc_id}@{guide.version}"]) in out["trace"]
    assert "PESONet" not in out["reply"] and not s.bank.data["cases"]


@pytest.mark.parametrize("text", ["Opo, ito po yung PIN ko 4829", "Paano maiiwasan ang scam?"])
def test_warning_never_confirms_or_leaves_a_pending_block(offline, text):
    s = Session(use_llm=True)
    turn(s, "Block my card ending 1111")
    assert s.pending and s.pending["action"] == "block_card"
    out = turn(s, text)
    assert "Huwag" in out["reply"] and not s.pending and not s.queue
    s.use_llm = False  # The unrelated follow-up is a rules-only state check.
    turn(s, "Opo")
    assert s.bank.data["cards"]["4111111111111111"]["status"] == "active"
    assert not s.bank.data["cases"]


@pytest.mark.parametrize("text", [
    "Someone asked for my OTP 482913",
    "I got scammed. How do I avoid scams?",
    "May tumawag at hiningi ang PIN ko 4829. Paano maiiwasan ang scam?",
])
def test_incident_still_precedes_security_advice(offline, text):
    s = Session(use_llm=True)
    turn(s, text)
    assert [case["kind"] for case in s.bank.data["cases"]] == ["fraud"]
    assert "4829" not in repr(s.turns) and not s.vault.values
