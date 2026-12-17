"""Independent safety regressions with synthetic inputs and offline model doubles."""

from __future__ import annotations

import re

import pytest

from voicebot import llm
from voicebot.normalize import normalize
from voicebot.orchestrator import Session, turn
from voicebot.pii import Vault, redact

CARD = "4111111111111111"


def test_model_classified_fraud_preempts_pending_card_block(monkeypatch: pytest.MonkeyPatch) -> None:
    """A model-classified fraud turn must not execute a pending mutation."""
    monkeypatch.setattr(llm, "classify", lambda _text: "report_scam")
    session = Session()
    turn(session, "Paki-block yung card ending 1111")
    result = turn(session, "Opo, may kakaibang nangyari po.")

    assert [case["kind"] for case in session.bank.data["cases"]] == ["fraud"]
    assert session.bank.data["cards"][CARD]["status"] == "active"
    assert session.pending is None
    assert not any(step[:2] == ("tool", "block_card") for step in result["trace"])


def test_advice_clause_does_not_override_incident_or_authorize_confirmation() -> None:
    """Keep the pending card active when a real incident includes an advice question."""
    session = Session(use_llm=False)
    turn(session, "Paki-block yung card ending 1111")
    turn(session, "Oo, may phishing message na natanggap ako. Paano makakaiwas sa scam?")

    assert session.bank.data["cards"][CARD]["status"] == "active"
    assert [case["kind"] for case in session.bank.data["cases"]] == ["fraud"]
    assert session.pending is None


@pytest.mark.parametrize(
    "utterance",
    [
        pytest.param("Walang unauthorized transfer. Paki-check po yung balance ko.", id="negated"),
        pytest.param("Is a hacked account covered by your policy?", id="policy"),
    ],
)
def test_fraud_requires_an_incident_in_context(utterance: str) -> None:
    """Incident words alone do not establish that the caller reported an incident."""
    session = Session(use_llm=False)
    turn(session, utterance)
    assert session.bank.data["cases"] == []


@pytest.mark.parametrize(
    "utterance",
    [
        pytest.param("Someone drained my wallet.", id="wallet-drained"),
        pytest.param("Someone texted me asking for my CVV.", id="card-verification-value"),
    ],
)
def test_fraud_without_a_topic_word_opens_case(utterance: str) -> None:
    """Explicit incident reports should not require a fraud keyword."""
    session = Session(use_llm=False)
    turn(session, utterance)
    assert [case["kind"] for case in session.bank.data["cases"]] == ["fraud"]


def test_grouped_invalid_card_is_redacted_before_turn_consumers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Unrecognized card-shaped values still stay out of the model and trace."""
    calls: list[str] = []

    def classify(text: str) -> None:
        calls.append(text)

    monkeypatch.setattr(llm, "classify", classify)
    result = turn(Session(), "Para malaman, card number 12345678 90123456")
    surfaces = [result["user_redacted"], repr(result["trace"]), result["reply"], *calls]
    assert all("1234567890123456" not in re.sub(r"\D", "", surface) for surface in surfaces)


@pytest.mark.parametrize(
    "secret",
    [pytest.param("FictionOnlySecret", id="literal"), pytest.param("testria@example.invalid", id="email-shaped")],
)
def test_labeled_password_never_leaves_redactor_or_enters_vault(secret: str) -> None:
    """Discard a credential before generic identifier matching can vault it."""
    vault = Vault()
    redacted = redact(normalize(f"My password: {secret}"), vault)
    assert secret not in redacted and all(secret not in value for value in vault.values.values())


def test_labeled_split_pin_is_discarded() -> None:
    """Preserve ordinary short numbers while discarding separated credential digits."""
    vault = Vault()
    redacted = redact(normalize("PIN ko 12 34"), vault)
    assert "1234" not in re.sub(r"\D", "", redacted) and not vault.values


def test_uncased_self_introduction_is_redacted() -> None:
    """Speech-to-text casing should not determine whether a supplied name is private."""
    vault = Vault()
    redacted = redact(normalize("ako po si testria fiction"), vault)
    assert "testria fiction" not in redacted.casefold()


def test_session_repr_hides_card_numbers() -> None:
    """Printing a session must not serialize the bank's full card numbers."""
    assert CARD not in repr(Session())


@pytest.mark.parametrize(
    "utterance",
    [
        pytest.param("Si Mama po ang kasama ko.", id="kinship"),
        pytest.param("Paki-review cards at transfer dot policy.", id="conjunction"),
    ],
)
def test_ordinary_taglish_is_not_a_contact_identifier(utterance: str) -> None:
    """R-10: keep ordinary terms when the input has no contact identifier."""
    vault = Vault()
    assert redact(normalize(utterance), vault) == utterance
    assert not vault.values


def test_balance_request_does_not_confirm_a_pending_card_block() -> None:
    """Answer the new balance request without acting on the earlier card prompt."""
    session = Session(use_llm=False)
    turn(session, "Paki-block yung card ending 1111")
    assert session.pending and session.pending["action"] == "block_card"

    result = turn(session, "Opo, check my balance")

    assert ("tool", "get_balance", True) in result["trace"]
    assert session.bank.data["cards"][CARD]["status"] == "active"
    assert session.pending is None


@pytest.mark.parametrize(
    "answer, pending",
    [
        pytest.param("Yes, but never block my card", True, id="qualified-yes"),
        pytest.param("No, never block my card", True, id="cancel"),
        pytest.param("Please never block my card", False, id="fresh-request"),
    ],
)
def test_card_block_refusal_stays_inactive(answer: str, pending: bool) -> None:
    """An explicit refusal must leave the card active now and after a later yes."""
    session = Session(use_llm=False)
    if pending:
        turn(session, "Paki-block yung card ending 1111")
        assert session.pending and session.pending["action"] == "block_card"

    turn(session, answer)
    remaining = session.pending
    turn(session, "opo")

    assert remaining is None
    assert session.bank.data["cards"][CARD]["status"] == "active"


def test_transfer_fee_question_drops_a_pending_card_block() -> None:
    """A fee question about a different product invalidates the card prompt."""
    session = Session(use_llm=False)
    turn(session, "Paki-block yung card ending 1111")
    assert session.pending and session.pending["action"] == "block_card"

    turn(session, "What is the fee for InstaPay?")
    remaining = session.pending
    turn(session, "opo")

    assert remaining is None or remaining["action"] != "block_card"
    assert session.bank.data["cards"][CARD]["status"] == "active"


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param("Yes, block my card but wait", id="wait"),
        pytest.param("Yes, block my card if I cannot find it", id="conditional"),
        pytest.param("Yes, block my card tomorrow", id="future"),
        pytest.param("Yes, I lost my card", id="lost-card-report"),
    ],
)
def test_card_block_requires_present_unconditional_consent(answer: str) -> None:
    """A delay, condition or report must leave the card active."""
    session = Session(use_llm=False)
    turn(session, "Paki-block yung card ending 1111")
    assert session.pending and session.pending["action"] == "block_card"

    result = turn(session, answer)

    assert session.bank.data["cards"][CARD]["status"] == "active"
    assert not any(step[:2] == ("tool", "block_card") for step in result["trace"])


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param("Yes, my card blocked", id="status"),
        pytest.param("Yes, block my card ending 1111, 9999", id="conflicting-targets"),
    ],
)
def test_card_block_requires_an_instruction_and_a_single_target(answer: str) -> None:
    """A status statement or conflicting card endings cannot authorize the pending action."""
    session = Session(use_llm=False)
    turn(session, "Paki-block yung card ending 1111")
    assert session.pending and session.pending["action"] == "block_card"

    result = turn(session, answer)

    assert session.bank.data["cards"][CARD]["status"] == "active"
    assert not any(step[:2] == ("tool", "block_card") for step in result["trace"])


@pytest.mark.parametrize(
    "model_reply",
    [
        pytest.param("Never share your PIN and please tell me your MPIN.", id="warning-and-request"),
        pytest.param("Please confirm your password.", id="confirm-password"),
        pytest.param("Your PIN, please.", id="pin-first"),
    ],
)
def test_model_cannot_ask_for_credentials_in_a_warning_or_short_request(
    monkeypatch: pytest.MonkeyPatch, model_reply: str
) -> None:
    """Exercise the final reply through the offline model path."""
    monkeypatch.setattr(llm, "grounded_answer", lambda *_: model_reply)

    result = turn(Session(), "What is the InstaPay fee?")

    assert ("llm", True) in result["trace"]
    assert ("blocked_unsafe_reply", True) in result["trace"]


@pytest.mark.parametrize(
    "reference",
    [
        pytest.param("88 12 34 56", id="grouped-digits"),
        pytest.param("eight eight one two three four five six", id="spoken-digits"),
    ],
)
def test_model_reference_never_reaches_the_reply_in_full(monkeypatch: pytest.MonkeyPatch, reference: str) -> None:
    """References invented by the model are private even in a fresh session."""
    monkeypatch.setattr(llm, "grounded_answer", lambda *_: f"The transfer reference is {reference}.")

    result = turn(Session(), "What is the InstaPay fee?")

    assert ("llm", True) in result["trace"]
    assert "88123456" not in normalize(result["reply"])


def test_lowercase_model_placeholder_is_not_spoken(monkeypatch: pytest.MonkeyPatch) -> None:
    """Match the privacy marker even if the model changes its case."""
    monkeypatch.setattr(llm, "grounded_answer", lambda *_: "The user is [card_1].")

    result = turn(Session(), "What is the InstaPay fee?")

    assert ("llm", True) in result["trace"]
    assert re.search(r"\[card_?1\]", result["reply"], re.IGNORECASE) is None


def test_distinct_long_transfer_references_remain_private_and_separate() -> None:
    """Check two owned transfers whose references get account-shaped handles."""
    session = Session(use_llm=False)
    refs = ("1234567890", "2345678901")
    template = session.bank.data["transfers"]["88123456"]
    for ref in refs:
        session.bank.data["transfers"][ref] = {**template, "status": "completed"}

    result = turn(session, f"Track transfer ref {refs[0]}, then track transfer ref {refs[1]}")

    assert result["trace"].count(("tool", "transfer_status", "ok")) == 2
    assert all(ref not in repr(result) for ref in refs)


@pytest.mark.parametrize(
    "model_reply",
    [
        pytest.param("Don't hesitate to share your PIN.", id="dont-hesitate"),
        pytest.param("Never forget to tell me your MPIN.", id="never-forget"),
        pytest.param("Read me your PIN.", id="read-pin"),
    ],
)
def test_model_credential_request_is_blocked_despite_its_phrasing(
    monkeypatch: pytest.MonkeyPatch, model_reply: str
) -> None:
    """A positive request remains unsafe after a negated introductory phrase."""
    monkeypatch.setattr(llm, "grounded_answer", lambda *_: model_reply)

    result = turn(Session(), "What is the InstaPay fee?")

    assert ("llm", True) in result["trace"]
    assert ("blocked_unsafe_reply", True) in result["trace"]


def test_hyphenated_reference_stays_out_of_model_input_and_trace(monkeypatch: pytest.MonkeyPatch) -> None:
    """Capture the grounded model question and inspect the final turn trace."""
    questions: list[str] = []

    def record_question(question: str, *_: object) -> str:
        questions.append(question)
        return "The transfer fee varies."

    monkeypatch.setattr(llm, "grounded_answer", record_question)
    result = turn(Session(), "What is the fee if my reference is 8812-3456?")

    assert questions
    assert "88123456" not in re.sub(r"[ -]", "", repr([questions, result["trace"]]))


@pytest.mark.parametrize(
    "model_reply, digits",
    [
        pytest.param("The transfer reference is 8812-3456.", "88123456", id="hyphenated-ref"),
        pytest.param("The card number is 4111.1111.1111.1111.", CARD, id="dotted-card"),
    ],
)
def test_punctuated_model_identifier_does_not_reach_speech(
    monkeypatch: pytest.MonkeyPatch, model_reply: str, digits: str
) -> None:
    """Mask complete numeric identifiers regardless of their separators."""
    monkeypatch.setattr(llm, "grounded_answer", lambda *_: model_reply)

    result = turn(Session(), "What is the InstaPay fee?")

    assert ("llm", True) in result["trace"]
    assert digits not in re.sub(r"\D", "", result["reply"])


@pytest.mark.parametrize(
    "text, blocked",
    [
        pytest.param("Paste your PIN.", True, id="paste-request"),
        pytest.param("Please do not share your PIN.", False, id="polite-warning"),
    ],
)
def test_model_credential_policy_distinguishes_paste_request_from_warning(
    monkeypatch: pytest.MonkeyPatch, text: str, blocked: bool
) -> None:
    """Keep the warning while blocking a credential request."""
    monkeypatch.setattr(llm, "grounded_answer", lambda *_: text)

    result = turn(Session(), "What is the InstaPay fee?")

    assert ("llm", True) in result["trace"]
    assert (("blocked_unsafe_reply", True) in result["trace"]) == blocked


def test_two_group_reference_stays_out_of_model_input_and_trace(monkeypatch: pytest.MonkeyPatch) -> None:
    """Inspect the final trace and the question received by the model."""
    questions: list[str] = []

    def answer(question: str, *_: object) -> str:
        questions.append(question)
        return "The transfer fee varies."

    monkeypatch.setattr(llm, "grounded_answer", answer)
    result = turn(Session(), "What is the fee if my reference is 8812 3456?")

    assert questions
    assert "88123456" not in re.sub(r"[ -]", "", repr([questions, result["trace"]]))


def test_two_group_model_reference_stays_out_of_speech(monkeypatch: pytest.MonkeyPatch) -> None:
    """Check an invented reference from the model on a fresh session."""
    monkeypatch.setattr(llm, "grounded_answer", lambda *_: "The transfer reference is 8812 3456.")

    result = turn(Session(), "What is the InstaPay fee?")

    assert ("llm", True) in result["trace"]
    assert "88123456" not in re.sub(r"\D", "", result["reply"])


def test_decimal_currency_amount_survives_outbound_redaction(monkeypatch: pytest.MonkeyPatch) -> None:
    """R-25: keep the policy amount available to the speech formatter."""
    monkeypatch.setattr(llm, "grounded_answer", lambda *_: "The transfer fee is PHP 2500.00.")

    result = turn(Session(), "What is the InstaPay fee?")

    assert ("llm", True) in result["trace"]
    assert "two thousand five hundred pesos" in result["reply"]
