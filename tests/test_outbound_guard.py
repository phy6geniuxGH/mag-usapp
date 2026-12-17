"""Outbound guard (PRI0 #5) and spoken transfer references (PRI1 #9). Synthetic text only."""

import pytest

from voicebot import llm
from voicebot.orchestrator import Session, T, turn
from voicebot.respond import for_speech, is_safe


@pytest.mark.parametrize("reply", [
    "Tandaan po, hindi kailanman hihingin ng CurieMeowPay ang OTP, PIN, o MPIN niyo.",
    "Never share your OTP with anyone.",
    "Huwag ibigay ang inyong MPIN kahit kanino.",
    "Please do not share your PIN.",
    "Paki, huwag ibigay ang OTP niyo.",
    "Your card is now blocked. You can request a replacement in the app.",
    "Which card should I block? Just say the last four digits.",
])
def test_warnings_and_normal_replies_are_safe(reply: str) -> None:
    assert is_safe(reply)


@pytest.mark.parametrize("reply", [
    "Don't worry, just tell me your PIN.",
    "What is your OTP?",
    "Pakisabi po ang security code sa likod ng card.",
    "I need your card number to continue.",
    "Kailangan ko po ang password niyo.",
])
def test_credential_requests_are_blocked(reply: str) -> None:
    assert not is_safe(reply)


@pytest.mark.parametrize("key", [k for k in T if k != "ordinals"])
def test_every_template_passes_the_guard(key: str) -> None:
    for text in T[key]:
        assert is_safe(text.format(amt="PHP 1.00", card="card ending in 1 1 1 1", rail="InstaPay", ref="ending in 1 2 3 4",
                                   status="kumpleto na", eta="", case="1 0 0 1", last="Synthetic reply.",
                                   team="A live agent", purpose="a live agent can contact you", sla="a fictional demo timeframe of two business days")), text


def test_a_model_answer_with_an_identifier_is_not_spoken(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "grounded_answer", lambda *_: "Call us at 09171234567 for the fee.")
    r = turn(Session(), "Magkano po ang fee sa InstaPay?")
    assert "0917" not in r["reply"].replace(" ", "")


def test_a_raw_vault_value_in_the_reply_is_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    """Even if a template or model echoed a stored value, the final check stops it."""
    from voicebot import orchestrator
    s = Session(use_llm=False)
    s.vault.put("REF", "88123456")
    monkeypatch.setattr(orchestrator, "for_speech", lambda text, max_sentences=4: "Reference 88123456.")
    r = turn(s, "salamat")
    assert "88123456" not in r["reply"] and ("blocked_unsafe_reply", True) in r["trace"]


def test_a_transfer_reply_speaks_only_the_last_four_digits() -> None:
    r = turn(Session(use_llm=False), "Paki-check po transfer ref 88123456")
    assert "3 4 5 6" in r["reply"] and "8 8 1 2" not in r["reply"]
    assert "88123456" not in repr(r["trace"])


@pytest.mark.parametrize("reply", [
    "Never share your PIN and please tell me your MPIN.",
    "Please confirm your password.",
    "Your PIN, please.",
    "Don't hesitate to share your PIN.",
    "Never forget to tell me your MPIN.",
    "Read me your PIN.",
    "Paste your PIN here.",
])
def test_a_warning_does_not_cover_a_request_in_the_same_sentence(reply: str) -> None:
    assert not is_safe(reply)


def test_a_grouped_reference_from_the_caller_stays_out_of_the_trace() -> None:
    r = turn(Session(use_llm=False), "Paki-check po transfer ref 8812-3456")
    assert "8812" not in repr(r["trace"]).replace("8 8 1 2", "") and ("tool", "transfer_status", "ok") in r["trace"]


def test_a_space_split_reference_stays_out_of_the_trace() -> None:
    r = turn(Session(use_llm=False), "Paki-check po transfer ref 8812 3456")
    assert "8812 3456" not in repr(r["trace"]) and ("tool", "transfer_status", "ok") in r["trace"]


@pytest.mark.parametrize("text", ["Ang fee ay PHP 2500.00 po", "Ang fee ay ₱2500 po", "Ang fee ay 2500.00 po"])
def test_money_is_not_a_reference(text: str) -> None:
    from voicebot.pii import Vault, redact
    assert "2500" in redact(text, Vault())


@pytest.mark.parametrize("answer", ["The transfer reference is 8812-3456.", "The transfer reference is 8812 3456.", "Your card is 4111.1111.1111.1111.",
                                    "The transfer reference is 88 12 34 56.",
                                    "The transfer reference is eight eight one two three four five six."])
def test_a_model_reference_in_any_form_is_not_spoken(monkeypatch: pytest.MonkeyPatch, answer: str) -> None:
    monkeypatch.setattr(llm, "grounded_answer", lambda *_: answer)
    r = turn(Session(), "Magkano po ang fee sa InstaPay?")
    digits = "".join(ch for ch in r["reply"] if ch.isdigit())
    assert "88123456" not in digits and "41111111" not in digits and "eight eight one two" not in r["reply"]


def test_a_lowercase_placeholder_never_reaches_the_reply(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "grounded_answer", lambda *_: "The user is [card_1].")
    r = turn(Session(), "Magkano po ang fee sa InstaPay?")
    assert "card_1" not in r["reply"] and "card1" not in r["reply"]


def test_two_ten_digit_references_are_two_lookups() -> None:
    s = Session(use_llm=False)
    for ref in ("1234500001", "1234500002"):
        s.bank.data["transfers"][ref] = {"customer": "c1", "rail": "InstaPay", "amount": 100.0, "status": "completed",
                                         "eta": "done"}
    r = turn(s, "Pa-check transfer ref 1234500001, tapos transfer ref 1234500002")
    assert [step for step in r["trace"] if step[:2] == ("tool", "transfer_status")] == [
        ("tool", "transfer_status", "ok")] * 2


def test_placeholders_are_never_spoken() -> None:
    assert "[" not in for_speech("Na-record ang [OTP] at [EMAIL_1].")
