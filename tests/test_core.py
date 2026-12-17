"""Unit tests for the text core. Run: pytest -q"""

from voicebot.nlu import split_queries
from voicebot.normalize import normalize
from voicebot.orchestrator import Session, turn
from voicebot.pii import Vault, leaked, luhn_ok, redact
from voicebot.respond import for_speech, is_safe, speak_amount


def test_spoken_digits_become_digits():
    assert normalize("zero nine one seven one two three four five six seven") == "09171234567"
    assert normalize("double five siyam") == "double five siyam"  # 3 digits: left as words
    assert normalize("magpadala ng 500 1000") == "magpadala ng 500 1000"


def test_redaction_and_vault():
    v = Vault()
    out = redact(normalize("card ko 4111 1111 1111 1111, phone 0917 123 4567, email a.b@example.com"), v)
    assert "4111" not in out and "0917" not in out and "a.b@example.com" not in out
    assert v.get("[CARD_1]") == "4111111111111111"
    assert not leaked(out, list(v.values.values()))


def test_non_card_long_number_is_not_card():
    assert not luhn_ok("1234567890123456")
    v = Vault()
    assert "[CARD" not in redact("ref 1234567890123456", v)


def test_multi_query_split():
    qs = split_queries("check ko lang balance ko, tapos pakiblock na rin yung card ko")
    assert [q.intent for q in qs] == ["check_balance", "block_card"]
    qs = split_queries("balance, block card, at transfer status ref 77001122")
    assert [q.intent for q in qs] == ["check_balance", "block_card", "transfer_status"]
    qs = split_queries("magkano ang fee sa InstaPay at gaano katagal ang PESONet")
    assert [q.intent for q in qs] == ["kb_question", "kb_question"]


def test_scam_precedence():
    s = Session(use_llm=False)
    r = turn(s, "na-scam po ako, tapos check ko rin balance ko")
    assert "fraud" in r["reply"] and "balance" not in r["reply"].lower()


def test_block_needs_confirmation_and_is_owned():
    s = Session(use_llm=False)
    r = turn(s, "pakiblock yung card ko")
    assert s.bank.data["cards"]["4111111111111111"]["status"] == "active"  # not yet
    assert r["reply"].endswith("?")  # the confirmation question comes last (D10)
    turn(s, "opo")
    assert s.bank.data["cards"]["4111111111111111"]["status"] == "blocked"
    assert s.bank.data["cards"]["5500005555555559"]["status"] == "active"  # other customer's card untouched


def test_no_pii_in_reply_or_log():
    s = Session(use_llm=False)
    r = turn(s, "ako si Juan Dela Cruz, card ko 4111 1111 1111 1111 pakiblock")
    raw = list(s.vault.values.values())
    assert not leaked(r["reply"], raw) and not leaked(r["user_redacted"], raw)


def test_speech_policy():
    assert speak_amount(1520.75) == "one thousand five hundred twenty pesos and seventy-five centavos"
    assert "[CARD_1]" not in for_speech("Blocked [CARD_1].")
    assert not is_safe("To verify, please send your OTP here.")
    assert is_safe("We will never ask for your OTP or PIN.")
    assert for_speech("Is it A? Or B? Or C?").count("?") == 1
