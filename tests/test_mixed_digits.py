"""Synthetic mixed digit and account regressions."""

import pytest

from voicebot.normalize import normalize
from voicebot.pii import Vault, redact


@pytest.mark.parametrize("spoken", [
    "881234 lima anim.",
    "881234, Lima, Anim.",
    "881234-lima-anim.",
    "88-12-34 lima anim.",
    "881234. Lima anim.",
    "eight 81234 FIVE anim.",
    "double eight 1234,lima-six.",
    "8812345 six.",
    "walo walo isa dalawa tatlo apat lima anim.",
])
def test_reference_is_one_vault_value(spoken: str) -> None:
    vault = Vault()
    text = normalize("Reference " + spoken)
    assert text == "Reference 88123456."
    assert redact(text, vault) == "Reference [REF_1]."
    assert vault.values == {"[REF_1]": "88123456"}


@pytest.mark.parametrize("text", [
    "Si Lima 500 ang pinadala.",
    "Lima lang ang kailangan.",
    "500, lima beses.",
    "PHP 1500. One more thing.",
    "500 1000",
    "1111, 2222",
    "2500.00 pesos",
    "Lima-branch",
    "five.1234@example.invalid",
    "500. One moment.",
    "My name is Lima, 500 pesos.",
])
def test_ordinary_words_and_amounts_stay_separate(text: str) -> None:
    assert normalize(text) == text


def test_grouped_account_is_private() -> None:
    vault = Vault()
    assert redact(normalize("Account 90001 23456."), vault) == "Account [ACCOUNT_1]."
    assert vault.values == {"[ACCOUNT_1]": "9000123456"}


def test_mixed_secret_is_discarded() -> None:
    vault = Vault()
    assert redact(normalize("OTP 12345 anim."), vault) == "OTP [OTP]."
    assert not vault.values


def test_reference_ending_in_one_spoken_digit_before_lang() -> None:
    assert normalize("Reference 8812345 six lang.") == "Reference 88123456 lang."


def test_overlong_joined_run_cannot_escape_redaction() -> None:
    text = normalize("Account 9000123456789012345 six.")
    assert redact(text, Vault()) == "Account [ACCOUNT_1]."


@pytest.mark.parametrize("text", [
    "Mag-transfer ako ng 500. Isa pa, magkano ang fee?",
    "Bayad ko 300. Isa pa po.",
    "Bayad ko 300! Isa pa po.",
    "Bayad ko 300? Isa pa po.",
    "500. Lima arrived.",
])
def test_sentence_boundary_protects_amounts(text: str) -> None:
    assert normalize(text) == text


@pytest.mark.parametrize(("spoken", "expected"), [
    ("Reference 881234. Lima anim.", "Reference 88123456."),
    ("Account 12345. Anim pito.", "Account 1234567."),
    ("Mobile ko 0917000000. Isa.", "Mobile ko 09170000001."),
    ("881234. Lima anim.", "88123456."),
    ("881234 lima anim. Isa pa.", "88123456. Isa pa."),
])
def test_sentence_pause_with_digit_evidence(spoken: str, expected: str) -> None:
    assert normalize(spoken) == expected
