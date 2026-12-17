"""Unit tests for c0048: bilingual STT digit prompt, unclear/cancel wording, and privacy regression controls."""

from __future__ import annotations

import pytest

from voicebot.normalize import normalize
from voicebot.orchestrator import Session, T, turn
from voicebot.pii import Vault, redact
from voicebot.respond import is_safe
from voicebot.speech import stt


def test_stt_prompt_includes_balanced_english_and_tagalog_digits() -> None:
    """Shared CUDA/MLX STT prompt includes both English and Tagalog digit words without a Tagalog-only header."""
    lower = stt.PROMPT.lower()
    for word in (
        "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
        "isa", "dalawa", "tatlo", "apat", "lima", "anim", "pito", "walo", "siyam",
    ):
        assert word in lower
    assert "mga numero" not in lower


def test_unclear_and_block_cancel_phrases_are_short_polite_and_safe() -> None:
    """T['unclear'] and T['block_cancel'] are natural, polite single sentences that pass is_safe()."""
    tl_u, en_u = T["unclear"]
    assert "po" in tl_u and "niyo" in tl_u and "ninyo" not in tl_u
    assert tl_u.count(".") == 1 and en_u.count(".") == 1
    assert is_safe(tl_u) and is_safe(en_u)

    tl_c, en_c = T["block_cancel"]
    assert "hindi ko na iba-block" in tl_c.lower()
    assert is_safe(tl_c) and is_safe(en_c)


@pytest.mark.parametrize("label", ["OTP", "PIN", "MPIN"])
@pytest.mark.parametrize("alias", ["sham", "waloc", "sero"])
def test_credentials_are_discarded_with_empty_vault_through_turn(label: str, alias: str) -> None:
    """8-digit credentials beside ordinary/alias words are discarded as [OTP] with an empty vault."""
    for raw in (
        f"My {label} is 12345678 {alias}.",
        f"Ang {label} ko ay one two three four five six seven eight {alias}.",
    ):
        s = Session(use_llm=False)
        res = turn(s, raw)
        assert "[OTP]" in res["user_redacted"]
        assert "12345678" not in res["user_redacted"]
        assert s.vault.values == {}, f"credential leaked into vault for {raw!r}: {s.vault.values}"


@pytest.mark.parametrize(
    "raw",
    [
        "Check transfer ref 88123456.",
        "Check transfer ref 8812 3456.",
        "Check transfer ref 8812-3456.",
        "Check transfer ref eight eight one two three four five six.",
        "Check transfer ref walo walo isa dalawa tatlo apat lima anim.",
    ],
)
def test_eight_digit_references_preserve_exact_vault_value_through_turn(raw: str) -> None:
    """Grouped, hyphenated, and spoken 8-digit references store the exact 8-digit value and pass it to tools."""
    s = Session(use_llm=False)
    res = turn(s, raw)
    assert "[REF_1]" in res["user_redacted"]
    assert s.vault.values == {"[REF_1]": "88123456"}
    assert any(step[0] == "tool" and step[1] == "transfer_status" for step in res["trace"])
    assert "3 4 5 6" in res["reply"]


@pytest.mark.parametrize(
    "utterance",
    [
        "isa pa po 500",
        "dalawa pa po PHP 500",
        "PHP 500 isa lang po",
        "a sham charge of 500",
        "I wallow 3 days waiting for my refund.",
        "Ako si Sero, 0917 000 1234",
    ],
)
def test_amounts_and_prose_near_numbers_are_not_corrupted(utterance: str) -> None:
    """Amounts with isa/dalawa and ordinary prose near numbers keep their text intact on unchanged normalize."""
    norm = normalize(utterance)
    assert "500" in norm or "3" in norm or "0917" in norm
    for word in ("isa", "dalawa", "sham", "wallow", "Sero"):
        if word in utterance:
            assert word in norm
    v = Vault()
    red = redact(norm, v)
    if "500" in utterance:
        assert "500" in red
        assert v.values == {}
