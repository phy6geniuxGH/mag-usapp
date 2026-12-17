"""Unit tests for split ID-digit and peso-amount exact accuracy in evals/wer.py (c0045)."""

from __future__ import annotations

from evals.wer import amount_exact, id_digit_exact, id_digit_strings, peso_amounts


def test_id_digit_strings_handles_space_comma_period_hyphen_and_spoken_oh_double() -> None:
    """ID digits collapse spaces, commas, periods, hyphens, and spoken 'oh'/'double' forms."""
    assert id_digit_strings("Block card 4111 2222 3333 4444") == ["4111222233334444"]
    assert id_digit_strings("Block card 4111, 2222, 3333, 4444") == ["4111222233334444"]
    assert id_digit_strings("Block card 4111.2222.3333.4444") == ["4111222233334444"]
    assert id_digit_strings("Call 0917-000-1234 ref 8800 1122") == ["09170001234", "88001122"]
    assert id_digit_strings("My mobile is oh nine one seven double zero zero one two three four") == ["09170001234"]
    assert id_digit_strings("Ref is triple eight zero one one double two") == ["88801122"]


def test_id_digit_exact_excludes_peso_amounts_and_uses_manifest_pii() -> None:
    """Peso amounts never bleed into id_digit_exact; manifest PII spans are respected."""
    assert id_digit_exact("I sent PHP 12,450.50 yesterday", "I sent 12450.5 pesos yesterday") is None
    assert id_digit_exact("Card 4111 2222 3333 4444", "Card 4111, 2222, 3333, 4444") == 1.0
    assert id_digit_exact("Card 4111 2222 3333 4444", "Card 4111.2222.3333.4445") == 0.0
    assert id_digit_exact("Ref 8800 1122 and 8800 1122", "Ref 88001122") == 0.5
    assert id_digit_exact("Check balance please", "Check balance please", manifest_pii=["09170001234"]) == 0.0
    assert id_digit_exact("My number 0917 000 1234", "0917-000-1234", manifest_pii=["09170001234"]) == 1.0


def test_amount_exact_normalizes_thousands_commas_and_trailing_zeros() -> None:
    """Peso amounts compare exact numeric value (5,000 == 5000; 12,450.50 == 12450.5)."""
    assert peso_amounts("Balance is PHP 12,450.50") == peso_amounts("Balance is 12450.5 pesos")
    assert amount_exact("Transfer PHP 5,000 please", "Transfer 5000 pesos please") == 1.0
    assert amount_exact("Sent ₱12,450.50", "Sent PHP 12450.5") == 1.0
    assert amount_exact("Sent PHP 5,000", "Sent PHP 5,500") == 0.0
    assert amount_exact("Block my card 4111 2222 3333 4444", "Block my card 4111222233334444") is None
