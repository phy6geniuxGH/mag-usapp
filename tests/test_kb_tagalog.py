"""Tests for Tagalog/English KB parity, fictional qualifiers, and offline turn() replies."""

from __future__ import annotations

from pathlib import Path

from voicebot.kb import build_index, load_chunks, search
from voicebot.orchestrator import Session, turn
from voicebot.respond import for_speech, is_safe

KB_DIR = Path(__file__).resolve().parents[1] / "data" / "kb"


def test_kb_docs_have_version_headers_brand_consistency_and_safety() -> None:
    """All EN/TL KB docs load with version 2026-12-16, CurieMeowPay branding, and pass is_safe()."""
    chunks = load_chunks(KB_DIR)
    by_id: dict[str, list] = {}
    for c in chunks:
        by_id.setdefault(c.doc_id, []).append(c)

    expected = {
        "cards": ("en", "2026-12-16"), "cards-tl": ("tl", "2026-12-16"),
        "limits": ("en", "2026-12-16"), "limits-tl": ("tl", "2026-12-16"),
        "security": ("en", "2026-12-18"), "security-tl": ("tl", "2026-12-18"),
        "fees-transfers": ("en", "2026-12-16"), "fees-transfers-tl": ("tl", "2026-12-16"),
    }
    for doc_id, (lang, ver) in expected.items():
        assert doc_id in by_id, f"missing KB doc_id {doc_id}"
        for chunk in by_id[doc_id]:
            assert chunk.version == ver
            assert chunk.lang == lang
            assert "PisoPay" not in chunk.text
            assert is_safe(for_speech(chunk.text))
        joined = " ".join(c.text for c in by_id[doc_id])
        assert "CurieMeowPay" in joined


def test_tagalog_kb_retrieval_and_pesonet_cutoff() -> None:
    """Tagalog and English queries retrieve the intended KB chunks including PESONet cut-off."""
    idx = build_index(load_chunks(KB_DIR))

    card_hits = search(idx, "magkano ang replacement fee ng physical card", k=3)
    assert any(h.doc_id == "cards-tl" and "PHP 150" in h.text for h in card_hits)

    limit_hits = search(idx, "ano ang monthly limit ng verified wallet", k=3)
    assert any(h.doc_id == "limits-tl" for h in limit_hits)

    sec_hits = search(idx, "paano i-lock ang account kapag na-compromise", k=3)
    assert any(h.doc_id == "security-tl" for h in sec_hits)

    cutoff_hits_tl = search(idx, "anong oras ang cut-off ng PESONet", k=3)
    assert any(h.doc_id == "fees-transfers-tl" and "3:00 PM" in h.text for h in cutoff_hits_tl)

    cutoff_hits_en = search(idx, "what is the PESONet cut-off time", k=3)
    assert any(h.doc_id == "fees-transfers" and "3:00 PM" in h.text for h in cutoff_hits_en)


def test_offline_turn_replacement_fee_returns_php_150_in_both_languages() -> None:
    """Offline replacement-fee turns answer with PHP 150 and fictional qualifier, not card-block steps."""
    tl_reply = turn(Session(use_llm=False), "Magkano po ang replacement fee ng physical card?")["reply"].lower()
    assert "one hundred fifty pesos" in tl_reply
    assert "fictional demo" in tl_reply
    assert "i-block" not in tl_reply

    en_reply = turn(Session(use_llm=False), "How much is the replacement fee for a physical card?")["reply"].lower()
    assert "one hundred fifty pesos" in en_reply
    assert "fictional demo" in en_reply
    assert "lost or stolen" not in en_reply


def test_offline_turn_basic_limit_includes_fictional_qualifier() -> None:
    """Offline basic-wallet limit turns speak fifty thousand pesos with the fictional demo qualifier."""
    tl_reply = turn(Session(use_llm=False), "Ano po ang limit ng basic wallet?")["reply"].lower()
    assert "fifty thousand pesos" in tl_reply
    assert "fictional demo" in tl_reply

    en_reply = turn(Session(use_llm=False), "What is the limit for a basic unverified wallet?")["reply"].lower()
    assert "fifty thousand pesos" in en_reply
    assert "fictional demo" in en_reply


def test_offline_turn_pesonet_cutoff_and_security_brand_consistency() -> None:
    """Offline PESONet cut-off and security turns include fictional qualifier and CurieMeowPay branding."""
    tl_cutoff = turn(Session(use_llm=False), "Paano po ang PESONet cut-off time?")["reply"]
    assert "3:00 PM" in tl_cutoff
    assert "fictional demo" in tl_cutoff.lower()

    en_cutoff = turn(Session(use_llm=False), "How do I check the PESONet cut-off policy?")["reply"]
    assert "3:00 PM" in en_cutoff
    assert "fictional demo" in en_cutoff.lower()

    en_sec = turn(Session(use_llm=False), "What is your security policy if my account is compromised?")["reply"]
    assert "PisoPay" not in en_sec
    assert is_safe(en_sec)


def test_pesonet_after_cutoff_kb_chunks_state_next_banking_day() -> None:
    """KB retrieval and offline policy turns for PESONet after cut-off state next banking day in EN and TL."""
    idx = build_index(load_chunks(KB_DIR))

    en_hits = search(idx, "PESONet transfer sent after cut-off next banking day", k=2)
    assert en_hits[0].doc_id == "fees-transfers"
    assert "3:00 PM" in en_hits[0].text
    assert "next banking day" in en_hits[0].text.lower()
    assert "fictional demo" in en_hits[0].text.lower()

    tl_hits = search(idx, "PESONet transfer pagkatapos ng cut-off susunod na banking day", k=2)
    assert tl_hits[0].doc_id == "fees-transfers-tl"
    assert "3:00 PM" in tl_hits[0].text
    assert "susunod na banking day" in tl_hits[0].text.lower()
    assert "fictional demo" in tl_hits[0].text.lower()

    en_reply = turn(Session(use_llm=False), "How long does a PESONet transfer sent after the 3:00 PM cut-off take?")["reply"]
    assert "next banking day" in en_reply.lower()
    assert "fictional demo" in en_reply.lower()

    tl_reply = turn(Session(use_llm=False), "Gaano katagal ang PESONet transfer pagkatapos ng cut-off?")["reply"]
    assert "susunod na banking day" in tl_reply.lower()
    assert "fictional demo" in tl_reply.lower()


def test_cancel_or_withdraw_complaint_dispute_application_kb_retrieval() -> None:
    """English and Tagalog cancel/withdraw complaint queries retrieve the new security KB passage."""
    idx = build_index(load_chunks(KB_DIR))

    en_hits = search(idx, "How do I withdraw my complaint?", k=2)
    assert en_hits[0].doc_id == "security"
    assert "case reference" in en_hits[0].text.lower()
    assert "cannot be undone" in en_hits[0].text.lower()
    assert "fictional demo" in en_hits[0].text.lower()

    tl_hits = search(idx, "Paano ko po iba-bawi o i-cancel ang reklamo o dispute ko?", k=2)
    assert tl_hits[0].doc_id == "security-tl"
    assert "case reference" in tl_hits[0].text.lower()
    assert "hindi na maibabalik" in tl_hits[0].text.lower()
    assert "fictional demo" in tl_hits[0].text.lower()

    en_reply = turn(Session(use_llm=False), "How do I withdraw my complaint?")["reply"].lower()
    assert "case reference" in en_reply
    assert "cannot be undone" in en_reply

    tl_reply = turn(Session(use_llm=False), "Paano ko po i-cancel ang reklamo ko sa CurieMeowPay?")["reply"].lower()
    assert "case reference" in tl_reply
    assert "hindi na maibabalik" in tl_reply
