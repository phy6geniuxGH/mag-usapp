"""Tests for a0036 KB and language gaps (UAT-KB-05, UAT-KB-06, UAT-LNG-04)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from voicebot.nlu import detect_intents, unsupported_language
from voicebot.orchestrator import Session, turn

REFINE_V2 = Path(__file__).resolve().parents[1] / "data" / "synth" / "refine_v2.jsonl"


@pytest.mark.parametrize("query", [
    "What is the wallet limit for a verified account?",
    "How much is the limit for a fully verified wallet?",
    "Magkano ang limit ng verified account ko?",
    "Ano po ang wallet limit pag fully verified?",
    "What is the monthly limit for a verified wallet?",
])
def test_verified_wallet_limit_variants_return_100k_verified(query: str) -> None:
    s = Session(use_llm=False)
    out = turn(s, query)
    low = out["reply"].lower()
    assert "verified" in low
    assert "one hundred thousand pesos" in low
    assert "fifty thousand" not in low


@pytest.mark.parametrize("query", [
    "Magkano ang limit ng basic wallet?",
    "What is the limit for an unverified account?",
    "Ano ang limit ng hindi pa verified na wallet?",
])
def test_basic_or_unverified_wallet_limit_still_returns_50k(query: str) -> None:
    s = Session(use_llm=False)
    out = turn(s, query)
    low = out["reply"].lower()
    assert "fifty thousand pesos" in low


@pytest.mark.parametrize("query", [
    "Ano po ang daily limit ng wallet ko?",
    "What is my daily wallet limit?",
    "What is my weekly wallet limit?",
    "Ano ang annual limit ng account ko?",
    "What is the yearly sending limit?",
    "What is the per-transaction limit?",
    "Magkano ang limit bawat transaksyon?",
    "What is the InstaPay transfer limit?",
    "Magkano ang PESONet limit?",
])
def test_uncovered_limit_period_or_kind_abstains_honestly(query: str) -> None:
    s = Session(use_llm=False)
    out = turn(s, query)
    low = out["reply"].lower()
    assert any(t[0] == "kb_off_topic" for t in out["trace"]), out["trace"]
    assert "live agent" in low
    assert "fifty thousand" not in low
    assert "twenty thousand" not in low
    assert "one hundred thousand" not in low


@pytest.mark.parametrize("query", [
    "What is the daily cash-out limit?",
    "Magkano ang daily withdrawal limit?",
])
def test_daily_cashout_limit_still_answers_20k(query: str) -> None:
    s = Session(use_llm=False)
    out = turn(s, query)
    assert "twenty thousand pesos" in out["reply"].lower()


@pytest.mark.parametrize("query", [
    "Can you speak Cebuano?",
    "Marunong ka bang mag-Bisaya?",
    "Pwede bang mag-Ilocano ka?",
    "Pwede bang Hiligaynon?",
    "Kapampangan po?",
    "Do you speak Japanese or Korean?",
    "Chinese please",
    "Can we talk in Spanish instead?",
])
def test_unsupported_language_routes_and_keeps_current_language(query: str) -> None:
    assert "language" in detect_intents(query)
    assert unsupported_language(query)
    for locked_lang in ("tl", "en"):
        s = Session(use_llm=False)
        s.lang, s.lang_locked = locked_lang, True
        out = turn(s, query)
        low = out["reply"].lower()
        assert "tagalog" in low and "english" in low
        assert s.lang == locked_lang and s.lang_locked is True
        assert ("language", "unsupported") in out["trace"]


def test_refine_v2_language_rows_all_route_to_language() -> None:
    rows = [json.loads(line) for line in REFINE_V2.read_text(encoding="utf-8").splitlines() if line.strip()]
    lang_rows = [r for r in rows if "[language" in r.get("why", "")]
    assert len(lang_rows) == 30
    missed = [r["id"] for r in lang_rows if "language" not in detect_intents(r["text"])]
    assert not missed, missed


@pytest.mark.parametrize("text", [
    "Pwede bang hindi na lang?",
    "I bought Japanese food using my card",
])
def test_non_language_sentences_do_not_trigger_unsupported_language(text: str) -> None:
    assert "language" not in detect_intents(text)
