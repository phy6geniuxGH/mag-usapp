"""PII coverage, secret discard and vault handles (PRI0 #4). All values are synthetic."""

import pytest

from voicebot.normalize import normalize
from voicebot.orchestrator import Session, turn
from voicebot.pii import Vault, redact


@pytest.mark.parametrize(("utterance", "kind"), [
    ("tawagan niyo ako sa +63 917 000 0000", "PHONE"),
    ("landline ko 02-8000-0000", "PHONE"),
    ("ako po si Testria Fiction", "NAME"),
    ("my name is Testria Fiction and I need help", "NAME"),
    ("email ko testria.fiction at example dot invalid po", "EMAIL"),
    ("account ko 001234567890", "ACCOUNT"),
])
def test_identifiers_become_typed_placeholders(utterance: str, kind: str) -> None:
    """Each identifier form is replaced by a numbered placeholder kept in the vault."""
    vault = Vault()
    out = redact(normalize(utterance), vault)
    assert f"[{kind}_1]" in out
    assert any(ph.startswith(f"[{kind}_") for ph in vault.values)


@pytest.mark.parametrize(("utterance", "kept"), [
    ("tatawagan ko si mama mamaya", "si mama"),  # "si" + lowercase word is not a name
    ("nakalimutan ko ang password ko, paano i-reset?", "password ko"),  # no value given
    ("cards 1111, 2222 po", "1111, 2222"),  # numerals across a comma are two numbers
    ("isa lang po", "isa lang po"),  # one digit word is a word
    ("magkano ang fee sa InstaPay", "InstaPay"),
    ("password ng account ko nakalimutan ko", "password ng account"),  # a stop word is not a value
    ("palitan ko password ko", "password ko"),
    ("this is a scam", "this is a scam"),  # "this is" needs a capitalized name
    ("ako po si mama ni Ana", "si mama"),  # kinship word is not a self-introduction
])
def test_ordinary_text_is_not_redacted(utterance: str, kept: str) -> None:
    """Negative controls: everyday Taglish stays readable for intent detection."""
    assert kept in redact(normalize(utterance), Vault())


@pytest.mark.parametrize(("utterance", "secret"), [
    ("ang OTP ko ay 519204", "519204"),
    ("MPIN ko po 4321", "4321"),
    ("my password is NotARealSecret9", "NotARealSecret9"),
    ("yung CVV ay 123", "123"),
])
def test_secrets_are_discarded(utterance: str, secret: str) -> None:
    """Secrets leave the text and are never stored, so no tool or log can recover them."""
    vault = Vault()
    out = redact(normalize(utterance), vault)
    assert secret not in out
    assert secret not in vault.values.values()
    assert not vault.values


def test_spoken_number_with_pauses_and_multiplier_joins() -> None:
    """'0917, double zero zero, 1234' is one mobile number, not three fragments."""
    assert normalize("number ko 0917, double zero zero, 1234 po") == "number ko 09170001234 po"


def test_confirmed_block_uses_handle_and_blocks_the_right_card() -> None:
    """The pending action holds a handle; confirming resolves it and blocks the owned card."""
    s = Session(use_llm=False)
    turn(s, "pakiblock po ang card 4111 1111 1111 1111")
    assert s.pending == {"action": "block_card", "card": "[CARD_1]"}
    turn(s, "opo")
    assert s.bank.data["cards"]["4111111111111111"]["status"] == "blocked"


def test_tools_own_card_resolution_and_ownership() -> None:
    """The tools layer resolves handles and refuses a card another customer owns."""
    from voicebot import tools
    s = Session(use_llm=False)
    mine, theirs = s.vault.put("CARD", "4111111111111111"), s.vault.put("CARD", "5500005555555559")
    assert tools.owns_card(s.bank, s.customer, mine, s.vault)
    assert not tools.owns_card(s.bank, s.customer, theirs, s.vault)
    assert tools.block_card(s.bank, s.customer, theirs, vault=s.vault) == {"ok": False, "reason": "not_found"}
    assert tools.block_card(s.bank, s.customer, mine, vault=s.vault)["ok"]


@pytest.mark.parametrize("handle", ["[CARD_9]", "[ACCOUNT_1]", "[PHONE_1]"])
def test_unresolvable_handle_fails_closed(handle: str) -> None:
    """A supplied handle that cannot resolve never falls back to the customer's only card."""
    from voicebot import tools
    s = Session(use_llm=False)
    s.vault.put("ACCOUNT", "001234567890")
    assert tools.block_card(s.bank, s.customer, handle, vault=s.vault) == {"ok": False, "reason": "not_found"}
    assert s.bank.data["cards"]["4111111111111111"]["status"] == "active"


def test_handle_cleared_before_confirmation_blocks_nothing() -> None:
    """If the pending handle no longer resolves at "opo", no card is blocked."""
    s = Session(use_llm=False)
    turn(s, "pakiblock po ang card 4111 1111 1111 1111")
    s.vault.values.clear()
    turn(s, "opo")
    assert s.bank.data["cards"]["4111111111111111"]["status"] == "active"


def test_card_selection_keeps_raw_numbers_behind_tools() -> None:
    """Suffix and automatic selection hand the orchestrator handles, not card numbers."""
    from voicebot import tools
    s = Session(use_llm=False)
    assert tools.card_handles(s.bank, s.customer, s.vault, last4="1111") == ["[CARD_1]"]
    turn(s, "pakiblock po yung card ko")
    assert s.pending == {"action": "block_card", "card": "[CARD_1]"}


@pytest.mark.parametrize(("utterance", "secret"), [
    ("password: change", "change"),  # explicit assignment takes any value, even a stop word
    ("password = sunflower", "sunflower"),
    ("my password is sunflower.", "sunflower"),
    ("password ko po ay sunflower", "sunflower"),
    ("yung password ko Sunfl0wer!", "Sunfl0wer"),
    ("My password is change.", "change"),  # copula: a stop word is still the value
    ("password ko ay Fict!on9 po", "Fict!on9"),  # an internal "!" stays inside the value
    ("password: Fict!on9", "on9"),
    ('password: "blue fiction"', "fiction"),  # a quoted passphrase is taken whole
    ("my password is 'blue fiction' po", "fiction"),
    ("password ko ay “blue fiction”", "fiction"),
])
def test_password_forms_are_discarded(utterance: str, secret: str) -> None:
    """Explicit and first-person password statements are discarded whatever the value."""
    vault = Vault()
    out = redact(normalize(utterance), vault)
    assert secret not in out and "[PASSWORD]" in out and not vault.values


@pytest.mark.parametrize("utterance", [
    "The password is required.",
    "Ano ang password policy?",
    "Paano palitan ang password ko?",
    "Nakalimutan ko ang password ko, paano i-reset?",
    "Password ko nakalimutan ko.",
])
def test_password_policy_text_is_kept(utterance: str) -> None:
    """Questions about passwords are not secrets; the sentence, period included, is unchanged."""
    assert redact(normalize(utterance), Vault()) == utterance


def test_lowercase_si_po_ito_is_redacted() -> None:
    """'si juan po ito' identifies the caller in any casing; 'si mama po ito' does not."""
    assert redact(normalize("si testria po ito"), Vault()) == "si [NAME_1] po ito"
    assert redact(normalize("si mama po ito"), Vault()) == "si mama po ito"


def test_grouped_invalid_card_becomes_account() -> None:
    """A card-shaped number that fails the checksum is still redacted, as ACCOUNT."""
    vault = Vault()
    assert redact(normalize("account 1234 5678 9012 3456"), vault) == "account [ACCOUNT_1]"


def test_invalid_card_number_is_not_matched_to_an_owned_card() -> None:
    """A 16-digit number failing the checksum must not fall back to the caller's only card."""
    s = Session(use_llm=False)
    result = turn(s, "pakiblock po yung card na 1234567890123456")
    assert not any(step[0] == "confirm" for step in result["trace"])
    assert s.pending == {"action": "need_card"}


def test_a_transfer_reference_is_kept_behind_a_handle_not_discarded() -> None:
    """A reference is not an OTP: it goes to the vault (a tool needs it), never to the trace or speech (PRI1 #9)."""
    vault = Vault()
    out = redact(normalize("transfer reference code 88123456"), vault)
    assert "88123456" not in out and vault.get("[REF_1]") == "88123456"
