"""Independent Day 1 regression cases. All fixture values are synthetic."""

import asyncio
import json
import random
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from evals import run_text_eval
from evals.wer import entity_accuracy
from synth import text_gen, voice_gen
from voicebot import llm, tools
from voicebot.kb import Chunk, build_index, search
from voicebot.nlu import split_queries
from voicebot.normalize import normalize
from voicebot.orchestrator import Session, turn
from voicebot.pii import Vault, leaked, redact
from voicebot.respond import for_speech, is_safe
from voicebot.speech import audio, tts

CARD = "4111111111111111"


@pytest.mark.parametrize(
    ("utterance", "value"),
    [
        ("callback ko ay (02) 8000-0000", "8000-0000"),
        ("contact ko ay +63 (0) 917-000-0000", "917-000-0000"),
        ("email ko ay testria at example dot invalid", "testria at example dot invalid"),
        ("si Testria Fiction po ito", "Testria Fiction"),
        ("my password is FictionOnlySecret", "FictionOnlySecret"),
        ("yung card na 1234567890123456", "1234567890123456"),
    ],
)
def test_redaction_handles_identifier_variants(utterance: str, value: str) -> None:
    """Remove complete sensitive spans before any downstream use."""
    assert value not in redact(normalize(utterance), Vault())


def test_normalization_joins_spoken_digits_across_pauses() -> None:
    """Recognize one spoken identifier even when the transcriber inserts a pause."""
    utterance = "mobile ko zero nine one seven, zero zero zero, zero zero zero zero"
    assert "[PHONE_1]" in redact(normalize(utterance), Vault())


def test_transfer_reference_stays_out_of_trace_and_speech() -> None:
    """Protect a seeded transfer reference in the caller response."""
    result = turn(Session(use_llm=False), "Paki-check po transfer ref 88123456")
    assert "88123456" not in result["user_redacted"]
    assert "88123456" not in repr(result["trace"])
    assert "8 8 1 2, 3 4 5 6" not in result["reply"]


def test_vault_discards_secrets() -> None:
    """Remove credential values without retaining them for any tool."""
    vault = Vault()
    assert "876543" not in redact("my PIN is 876543", vault)
    assert not vault.values


def test_vault_repr_omits_values() -> None:
    """Keep raw vault data out of ordinary diagnostics."""
    vault = Vault()
    vault.put("EMAIL", "testria@example.invalid")
    assert "testria@example.invalid" not in repr(vault)


def test_reply_guard_hides_private_text_from_model(monkeypatch: pytest.MonkeyPatch) -> None:
    """Apply privacy rules even to text returned by a model."""
    monkeypatch.setattr(llm, "grounded_answer", lambda *_: "My contact is testria@example.invalid.")
    result = turn(Session(), "Ano po yung transfer fee?")
    assert "testria@example.invalid" not in result["reply"]


def test_credential_policy_rejects_direct_question() -> None:
    """Reject credential questions that contain no imperative verb."""
    assert not is_safe("Ano ang MPIN mo?")


def test_speech_omits_placeholder_names() -> None:
    """Do not read a placeholder identifier aloud."""
    assert for_speech("Recorded [CARD_1].") == "Recorded the details you gave."


def test_fraud_preempts_pending_card_block() -> None:
    """Fraud routing wins even on a turn that begins with an affirmation."""
    session = Session(use_llm=False)
    turn(session, "Pakiblock po yung card ko")
    result = turn(session, "Opo, may unauthorized transfer sa account ko")
    assert any(step[0] == "fraud_case" for step in result["trace"])
    assert session.bank.data["cards"][CARD]["status"] == "active"


def test_qualified_yes_never_confirms() -> None:
    """A caller asking the bot to wait has withheld confirmation."""
    session = Session(use_llm=False)
    turn(session, "Pakiblock po yung card ko")
    turn(session, "Sige, pero wag muna po")
    assert session.bank.data["cards"][CARD]["status"] == "active"


def test_cancel_clears_pending_reference() -> None:
    """A caller can cancel while the bot is waiting for a reference."""
    session = Session(use_llm=False)
    turn(session, "Pa-track po ng transfer ko")
    turn(session, "Wag na po")
    assert session.pending is None


def test_switching_topics_invalidates_unheard_confirmation() -> None:
    """An unrelated request clears an earlier card confirmation."""
    session = Session(use_llm=False)
    turn(session, "Pakiblock po yung card ko")
    turn(session, "Paki-check po ng balance ko")
    assert session.pending is None


@pytest.mark.xfail(strict=True, reason="S03: a second pending slot replaces the first one")
def test_two_actionable_requests_are_preserved() -> None:
    """Ask for the first missing decision and preserve the later request."""
    result = turn(Session(use_llm=False), "Pakiblock yung card ko, tapos pa-track po ng transfer")
    assert "iba-block" in result["reply"]


def test_sentence_cap_preserves_confirmation() -> None:
    """A short reply still asks the question needed for the next turn."""
    assert "Proceed?" in for_speech("One. Two. Three. Four. Proceed?", max_sentences=4)


def test_two_distinct_transfer_references_are_separate_queries() -> None:
    """Distinct references represent distinct requests."""
    utterance = "Pa-track transfer ref 88123456, tapos transfer ref 77001122"
    assert [query.intent for query in split_queries(utterance)] == ["transfer_status", "transfer_status"]


@pytest.mark.xfail(strict=True, reason="S04: short unambiguous utterances never change the response language")
def test_short_english_request_switches_language() -> None:
    """Mirror a two-word English request after a Taglish turn."""
    session = Session(use_llm=False)
    turn(session, "Ano po ang balance ko?")
    assert turn(session, "Wallet balance")["reply"].startswith("Your balance")


def test_credential_solicitation_reports_route_to_fraud() -> None:
    """Flag a caller describing a request for a secret without a scam keyword."""
    result = turn(Session(use_llm=False), "May nag-message na ibigay ko raw ang MPIN, saka check po ng balance")
    assert any(step[0] == "fraud_case" for step in result["trace"])


def test_card_ownership_checked_before_confirmation() -> None:
    """Reject an unowned synthetic card before scheduling a destructive action."""
    result = turn(Session(use_llm=False), "Pakiblock po card 5500005555555559")
    assert not any(step[0] == "confirm" for step in result["trace"])


@pytest.mark.xfail(strict=True, reason="B01: missing customer crashes balance response formatting")
def test_unknown_customer_balance_fails_cleanly() -> None:
    """Handle an unavailable customer with a controlled reply."""
    result = turn(Session(customer="unknown-fixture", use_llm=False), "Paki-check po ng balance")
    assert result["reply"]


@pytest.mark.xfail(strict=True, reason="B02: replay of the same fraud event appends another case")
def test_replayed_fraud_event_reuses_case() -> None:
    """Require request identity and case deduplication at the mutation boundary."""
    bank = tools.Bank()
    session = Session(bank=bank, use_llm=False)
    first = turn(session, "May unauthorized purchase po")
    second = turn(session, "May unauthorized purchase po")
    assert len(bank.data["cases"]) == 1
    assert first["reply"] == second["reply"]


@pytest.mark.xfail(strict=True, reason="K01: the dense ranker always returns passages even with zero evidence")
def test_unrelated_search_abstains() -> None:
    """Return no passages when the query has no overlap by either score."""
    index = build_index([Chunk("test", "1", "en", "wallet limits")], embed_fn=lambda _text: np.zeros(4))
    assert search(index, "singing lessons") == []


@pytest.mark.xfail(strict=True, reason="K01: empty knowledge corpus raises instead of abstaining")
def test_empty_knowledge_index_abstains() -> None:
    """Keep other bot capabilities available when policy files are absent."""
    assert search(build_index([]), "wallet limit") == []


@pytest.mark.xfail(strict=True, reason="K02: classifier parser accepts values outside the intent schema")
def test_invalid_model_label_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    """Validate structured model output at the application boundary."""
    monkeypatch.setattr(llm, "chat", lambda *_args, **_kwargs: '{"intent": "invalid-fixture"}')
    assert llm.classify("Need help po") is None


def test_malformed_ollama_payload_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    """Handle valid JSON with an unexpected shape."""
    monkeypatch.setattr(llm, "_request", lambda *_args, **_kwargs: b"[]")
    assert llm.chat([]) is None


def test_voice_route_can_use_default_tts(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run the route in its normal asynchronous entry point with offline speech doubles."""
    pytest.importorskip("fastapi")
    pytest.importorskip("python_multipart")
    from voicebot.web import server

    async def edge_stub(*_args: object) -> bytes:
        return b"fake-audio"

    monkeypatch.setenv("TTS_BACKEND", "edge")
    monkeypatch.setattr(tts, "_edge", edge_stub)
    monkeypatch.setattr(server, "decode", lambda _data: np.zeros(4))
    monkeypatch.setattr(server, "transcribe", lambda _pcm: ("Paki-check po yung balance", {"ms": 0}))
    upload = SimpleNamespace(read=lambda: asyncio.sleep(0, result=b"fixture"))
    assert asyncio.run(server.api_turn(upload, None))["audio_format"] == "mp3"


def test_audio_decode_sets_a_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    """Require a bounded decoder call even when the input is synthetic."""
    def run_stub(*_args: object, **kwargs: object) -> SimpleNamespace:
        assert kwargs.get("timeout") is not None
        return SimpleNamespace(stdout=b"")

    monkeypatch.setattr(audio.subprocess, "run", run_stub)
    audio.decode(b"fixture")


@pytest.mark.xfail(strict=True, reason="E01: the printed intent score ignores model-backed turn predictions")
def test_text_eval_scores_selected_classifier(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A classifier improvement must appear in the selected mode's reported score."""
    data = tmp_path / "fixture.jsonl"
    row = {"text": "Paki-asikaso po", "intents": ["check_balance"], "pii": [], "lang": "tl"}
    data.write_text(json.dumps(row) + "\n", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["run_text_eval", "--data", str(data), "--llm"])
    monkeypatch.setattr(llm, "classify", lambda _text: "check_balance")
    run_text_eval.main()
    report = json.loads(data.with_suffix(".report.json").read_text(encoding="utf-8"))
    assert report["multi_intent_exact_match"] == 1.0


@pytest.mark.xfail(strict=True, reason="E02: simple substring leak scoring misses spoken digits and case changes")
def test_leak_eval_recognizes_spoken_digits_and_case_changes() -> None:
    """Detect surviving fixture values across output representations."""
    found = leaked("Testria Fiction, eight eight one two three four five six", ["testria fiction", "88123456"])
    assert len(found) == 2


@pytest.mark.xfail(strict=True, reason="E03: entity scoring reuses one match for duplicate reference entities")
def test_entity_score_accounts_for_occurrence_count() -> None:
    """A single correct mention cannot match two reference occurrences."""
    assert entity_accuracy("ref 88123456, again 88123456", "ref 88123456") == 0.5


@pytest.mark.xfail(strict=True, raises=RuntimeError, reason="V01: Edge synthesis cannot run on an active event loop")
def test_edge_synthesis_is_usable_from_voice_event_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    """Exercise the speech boundary even when the web stack is unavailable."""

    async def edge_stub() -> bytes:
        return b"fake-audio"

    audio_result = edge_stub()
    monkeypatch.setattr(tts, "_edge", lambda *_args: audio_result)
    monkeypatch.setattr(asyncio.events, "_get_running_loop", lambda: SimpleNamespace())
    try:
        assert tts.synthesize("Synthetic reply.", backend="edge")[0] == b"fake-audio"
    finally:
        audio_result.close()


@pytest.mark.xfail(strict=True, reason="G01: samples contain a numeric slot but omit it from the digits bucket")
def test_digit_bucket_includes_zero_and_tagalog_spoken_digits(monkeypatch: pytest.MonkeyPatch) -> None:
    """Count spoken digits by span instead of English substrings."""
    monkeypatch.setattr(text_gen, "TEMPLATES", {
        ("transfer_status", "tl"): ["Pa-track ng padala {ref}"],
        ("kb_question", "tl"): ["Magkano ang fee"],
    })
    monkeypatch.setitem(text_gen.PII_PREFIX, "tl", [""])
    monkeypatch.setattr(text_gen, "say_digits", lambda *_args: "walo walo isa dalawa tatlo apat lima anim")
    rng = random.Random(7)
    monkeypatch.setattr(rng, "choice", lambda seq: seq[0])
    monkeypatch.setattr(rng, "sample", lambda _population, _k: ["transfer_status"])
    row = text_gen.sample(rng, 0, max_intents=2)
    assert row["has_digits"]


@pytest.mark.xfail(strict=True, reason="G02: voice generator sends input before checking synthetic provenance")
def test_voice_generator_requires_verified_synthetic_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Use an offline voice double to check the synthetic input boundary."""
    data = tmp_path / "fixture.jsonl"
    data.write_text(json.dumps({"id": "fixture", "lang": "tl", "text": "Synthetic fixture"}) + "\n", encoding="utf-8")
    sent = []

    def edge_stub(text: str, *_args: object) -> bytes:
        sent.append(text)
        return b""

    monkeypatch.setattr(voice_gen.asyncio, "run", lambda result: result)
    monkeypatch.setattr(sys, "argv", ["voice_gen", "--text", str(data), "--out", str(tmp_path / "audio")])
    monkeypatch.setattr(voice_gen, "_edge", edge_stub)
    monkeypatch.setattr(voice_gen, "decode", lambda _data: np.zeros(4))
    monkeypatch.setattr(voice_gen, "CHANNELS", ())
    try:
        voice_gen.main()
    except ValueError:
        pass
    assert not sent
