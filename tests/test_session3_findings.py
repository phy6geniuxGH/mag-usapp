"""Live-demo Session 3 findings (2026-12-18, refine material): case follow-ups and the closing language.

F1: right after a fraud case opened, "Gano ka kaya katagal bago ko malaman ang resulta?" got the InstaPay
    timing. A timing or result question with an open case and no other topic is about the case.
F2: the case-status reply had no timeframe. It now carries the fictional demo callback time for its kind.
F3: "Ah, okay, salamat!" got the English goodbye. Fillers do not decide the language, Tagalog marker words
    do, and an ambiguous turn keeps the call's language. An explicit language request holds until the
    caller asks for another one.
All runs are rules only (no model), with synthetic numbers.
"""

import pytest

from voicebot import llm
from voicebot.nlu import reply_language
from voicebot.orchestrator import Session, turn

FRAUD_SLA_TL = "fictional demo timeframe na dalawampu't apat na oras"
FRAUD_SLA_EN = "a fictional demo timeframe of twenty-four hours"
AGENT_SLA_TL = "fictional demo timeframe na dalawang araw ng trabaho"
AGENT_SLA_EN = "a fictional demo timeframe of two business days"
OTP_REPORT = "May tumawag at nanghihingi ng OTP ko, pwede mo ba akong tulungan?"


def _route(r: dict) -> list:
    q = next((x[1] for x in r["trace"] if x[0] == "queries"), None) or []
    return [x[0] for x in q]


def _session3() -> tuple[Session, list[dict]]:
    s = Session(use_llm=False)
    lines = ["Hello, kamusta ka?", OTP_REPORT, "Uh Gano ka kaya katagal bago ko malaman ang resulta?",
             "Tanong ko lang is, yung case ticket ko, gano'ng kaya katagal bago ko malaman, o bago niyo ako balikan?",
             "Ah, okay, salamat!"]
    return s, [turn(s, t) for t in lines]


# --- F1 and F2: the open case answers timing and result questions, with its callback time ---------------------

def test_session3_follow_ups_are_about_the_open_case_with_its_timeframe() -> None:
    _, r = _session3()
    assert r[0]["reply"] == "Hello po! Ano pong maitutulong ko sa inyo?"
    assert "case 1 0 0 1" in r[1]["reply"] and "fraud team" in r[1]["reply"]
    for follow_up in (r[2], r[3]):
        assert _route(follow_up) == ["case_info"]
        assert follow_up["reply"] == (f"Bukas pa po ang case 1 0 0 1. Kokontakin po kayo ng aming fraud team "
                                      f"sa loob ng {FRAUD_SLA_TL}.")
        assert "InstaPay" not in follow_up["reply"]
    assert r[4]["reply"] == "Salamat po sa pagtawag sa CurieMeowPay! Ingat po kayo."


def test_the_case_route_is_rules_only_so_no_model_call(monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(llm, "chat", lambda *a, **k: calls.append(1))
    s = Session(use_llm=True)
    turn(s, OTP_REPORT)
    r = turn(s, "Uh Gano ka kaya katagal bago ko malaman ang resulta?")
    assert _route(r) == ["case_info"] and calls == []


@pytest.mark.parametrize("text", ["Kailan ko malalaman ang resulta?", "How long until I know the result?",
                                  "When will I know?", "Gaano katagal bago niyo ako balikan?",
                                  "Gaano po katagal?"])
def test_timing_and_result_questions_go_to_the_open_case(text: str) -> None:
    s = Session(use_llm=False)
    turn(s, OTP_REPORT)
    r = turn(s, text)
    assert _route(r) == ["case_info"], r["reply"]
    assert "1 0 0 1" in r["reply"]


@pytest.mark.parametrize("text,route", [
    ("Gaano katagal ang InstaPay transfer?", "kb_question"),
    ("Gaano katagal bago dumating ang PESONet?", "kb_question"),
    ("Gaano katagal mag-cash in?", "kb_question"),
    ("How long does a withdraw take?", "kb_question"),
])
def test_a_named_topic_keeps_its_own_route_with_a_case_open(text: str, route: str) -> None:
    s = Session(use_llm=False)
    turn(s, OTP_REPORT)
    r = turn(s, text)
    assert _route(r) == [route] and "1 0 0 1" not in r["reply"] and "timeframe" not in r["reply"]


def test_without_a_case_a_timing_question_is_a_policy_question() -> None:
    s = Session(use_llm=False)
    assert _route(turn(s, "Gaano katagal ang InstaPay transfer?")) == ["kb_question"]
    assert "case" not in turn(Session(use_llm=False), "Uh Gano ka kaya katagal bago dumating ang InstaPay?")["reply"]


def test_case_status_carries_the_timeframe_for_each_kind_and_language() -> None:
    s = Session(use_llm=False)
    turn(s, "Can we speak in English?")
    turn(s, "I want to talk to an agent")
    r = turn(s, "What is the status of my ticket?")
    assert r["reply"].endswith(f"will contact you within {AGENT_SLA_EN}.")
    s = Session(use_llm=False)
    turn(s, "Gusto kong makausap ang agent")
    r = turn(s, "Ano na ang status ng case ko?")
    assert r["reply"].endswith(f"sa loob ng {AGENT_SLA_TL}.")
    s = Session(use_llm=False)
    turn(s, "Can we speak in English?")
    turn(s, "Someone called me and asked for my OTP, I gave it")
    assert turn(s, "What is the status of my case?")["reply"].endswith(f"within {FRAUD_SLA_EN}.")


# --- F3: the closing language ------------------------------------------------------------------------------

@pytest.mark.parametrize("text", ["Ah, okay, salamat!", "Okay, salamat", "Uh, okay po", "Sige, salamat po",
                                  "Paano po?", "Gaano katagal?"])
def test_tagalog_markers_decide_and_fillers_do_not(text: str) -> None:
    assert reply_language(text) == "tl"


@pytest.mark.parametrize("text", ["Ah, okay, thank you!", "Can I know what is my balance?",
                                  "May I know what is the current balance of my account?", "How can I deposit my money?"])
def test_english_turns_stay_english(text: str) -> None:
    assert reply_language(text) == "en"


def test_fillers_alone_keep_the_language_of_the_call() -> None:
    s = Session(use_llm=False)
    turn(s, "Ano ang aking account balance?")
    turn(s, "Ah, okay, yes")
    assert s.lang == "tl"
    s = Session(use_llm=False)
    turn(s, "May I know what is the current balance of my account?")
    turn(s, "Uh, okay, sige")
    assert s.lang == "en"


def test_ah_okay_salamat_gets_the_tagalog_goodbye_on_a_tagalog_call() -> None:
    s = Session(use_llm=False)
    turn(s, OTP_REPORT)
    assert turn(s, "Ah, okay, salamat!")["reply"] == "Salamat po sa pagtawag sa CurieMeowPay! Ingat po kayo."


def test_an_explicit_language_request_holds_until_the_caller_asks_again() -> None:
    s = Session(use_llm=False)
    turn(s, "Can we speak in English?")
    assert turn(s, "Okay, salamat")["reply"] == "Thank you for calling CurieMeowPay! Take care."
    r = turn(s, "Pwede ba akong mag-withdraw ngayon?")["reply"]
    assert "withdraw money" in r and "puwede" not in r.lower()
    assert s.lang == "en"
    turn(s, "Okay Can you speak in Filipino or Tagalog?")
    assert turn(s, "Thank you")["reply"] == "Salamat po sa pagtawag sa CurieMeowPay! Ingat po kayo."


# --- guards: turns that are correct today --------------------------------------------------------------------

def test_guard_greeting_and_otp_case() -> None:
    s = Session(use_llm=False)
    assert turn(s, "Hello, kamusta ka?")["reply"] == "Hello po! Ano pong maitutulong ko sa inyo?"
    r = turn(s, OTP_REPORT)
    assert r["reply"].startswith("Pasensya na po sa nangyari. Binuksan ko na po ang case 1 0 0 1;")


def test_guard_balance_in_both_languages() -> None:
    assert "balance" in turn(Session(use_llm=False), "Can I know what is my balance?")["reply"].lower()
    r = turn(Session(use_llm=False), "Ano ang aking account balance?")
    assert _route(r) == ["check_balance"] and r["reply"].startswith("Ang balance niyo po")
    r = turn(Session(use_llm=False), "May I know what is the current balance of my account?")
    assert _route(r) == ["check_balance"] and r["reply"].startswith("Your CurieMeowPay balance")


def test_guard_card_block_confirmation_and_tagalog_goodbye() -> None:
    s = Session(use_llm=False)
    r = turn(s, "Paki-block yung card ko")
    assert s.pending and s.pending["action"] == "block_card", r["reply"]
    r = turn(s, "Oo")
    assert "na-block" in r["reply"].lower() or "blocked" in r["reply"].lower()
    assert turn(s, "Okay, salamat")["reply"] == "Salamat po sa pagtawag sa CurieMeowPay! Ingat po kayo."


# --- review round 1: what an open case must not capture -----------------------------------------------------

UNRELATED = ["Gaano katagal ang hold sa disputed funds?", "How long is the lock?", "Gaano katagal ang verification?",
             "How long will my account be frozen?", "Gaano katagal bago ma-refund?", "Kailan ibabalik ang charge?"]


@pytest.mark.parametrize("text", UNRELATED)
def test_policy_questions_with_their_own_subject_are_not_case_questions(text: str) -> None:
    for later in (False, True):
        s = Session(use_llm=False)
        turn(s, OTP_REPORT)
        if later:
            turn(s, "Ano ang aking account balance?")
        r = turn(s, text)
        assert _route(r) != ["case_info"], (later, r["reply"])
        assert "1 0 0 1" not in r["reply"] and "timeframe" not in r["reply"]


@pytest.mark.parametrize("text,doc", [("Gaano katagal ang hold sa InstaPay na pinagdududahan?", "security"),
                                      ("How long is the hold on a disputed PESONet transfer?", "security"),
                                      ("Ano ang monthly wallet limit ko sa InstaPay?", "limits")])
def test_naming_a_rail_does_not_hide_the_hold_or_limit_policy(text: str, doc: str) -> None:
    r = turn(Session(use_llm=False), text)
    kb = next((x[1] for x in r["trace"] if x[0] == "kb"), [])
    assert any(d.split("@")[0].startswith(doc) for d in kb), kb


def test_rail_timing_questions_get_the_rail_passage_not_the_callback_time() -> None:
    r = turn(Session(use_llm=False), "Uh Gano ka kaya katagal bago dumating ang InstaPay?")
    assert "InstaPay" in r["reply"] and "callback" not in r["reply"].lower()


# --- review round 1: pending questions, the queue and fraud --------------------------------------------------

def test_a_case_follow_up_replaces_a_pending_block_question() -> None:
    s = Session(use_llm=False)
    turn(s, OTP_REPORT)
    turn(s, "Paki-block yung card ko")
    assert s.pending and s.pending["action"] == "block_card"
    r = turn(s, "Gaano po katagal?")
    assert "1 0 0 1" in r["reply"] and s.pending is None
    r = turn(s, "Oo")
    assert "na-block" not in r["reply"].lower() and "blocked" not in r["reply"].lower()


def test_a_case_follow_up_replaces_a_pending_reference_question() -> None:
    s = Session(use_llm=False)
    turn(s, OTP_REPORT)
    turn(s, "Nasaan na yung transfer ko?")
    assert s.pending and s.pending["action"] == "need_ref"
    r = turn(s, "When will I know?")
    assert "1 0 0 1" in r["reply"] and s.pending is None


def test_a_fraud_report_drops_queued_requests() -> None:
    s = Session(use_llm=False)
    turn(s, "Paki-block yung card ko tapos nasaan na yung transfer ko?")
    assert s.queue
    turn(s, OTP_REPORT)
    assert not s.queue and s.pending is None
    r = turn(s, "Gaano po katagal?")
    assert "1 0 0" in r["reply"] and "reference" not in r["reply"].lower() and s.pending is None


# --- review round 1: separate case questions keep separate answers ------------------------------------------

def test_two_named_cases_get_two_answers() -> None:
    s = Session(use_llm=False)
    turn(s, OTP_REPORT)
    turn(s, "Gusto kong makausap ang agent")
    r = turn(s, "Ano ang status ng case 1001, at ng case 1002?")
    assert "1 0 0 1" in r["reply"] and "1 0 0 2" in r["reply"]


def test_why_and_timing_for_one_case_get_both_answers() -> None:
    s = Session(use_llm=False)
    turn(s, OTP_REPORT)
    r = turn(s, "Bakit niyo binuksan ang case, at gaano katagal?")
    assert "ma-review" in r["reply"] and "dalawampu't apat na oras" in r["reply"]


# --- review round 1: the language lock ----------------------------------------------------------------------

def test_a_language_label_with_no_language_keeps_the_lock(monkeypatch) -> None:
    monkeypatch.setattr(llm, "classify", lambda _text: "language")
    s = Session(use_llm=True)
    turn(s, "Can we speak in English?")
    turn(s, "Hmm, hmm")
    assert s.lang_locked and s.lang == "en"
    monkeypatch.setattr(llm, "classify", lambda _text: None)
    assert turn(s, "Okay, salamat")["reply"] == "Thank you for calling CurieMeowPay! Take care."


def test_a_language_named_inside_another_request_sets_the_lock() -> None:
    s = Session(use_llm=False)
    r = turn(s, "Check my balance in English please")
    assert r["reply"].startswith("Your CurieMeowPay balance") and s.lang_locked
    assert turn(s, "Okay, salamat")["reply"] == "Thank you for calling CurieMeowPay! Take care."


# --- review round 2: named case timing, rejected languages, rail fees --------------------------------------

def _two_cases(monkeypatch) -> tuple[Session, list]:
    calls = []
    monkeypatch.setattr(llm, "chat", lambda *a, **k: calls.append(1))
    s = Session(use_llm=True)
    turn(s, OTP_REPORT)  # case 1001, fraud
    turn(s, "Gusto kong makausap ang agent")  # case 1002, live agent
    calls.clear()
    return s, calls


def test_named_case_timing_uses_that_case_and_its_own_timeframe(monkeypatch) -> None:
    s, calls = _two_cases(monkeypatch)
    r = turn(s, "Gaano katagal ang case 1002?")
    assert _route(r) == ["case_info"] and "1 0 0 2" in r["reply"] and AGENT_SLA_TL in r["reply"]
    assert FRAUD_SLA_TL not in r["reply"] and calls == []


def test_unknown_case_timing_is_not_found_not_a_timeframe(monkeypatch) -> None:
    s, calls = _two_cases(monkeypatch)
    r = turn(s, "How long for ticket 1009?")
    assert "can't find that case" in r["reply"] or "hindi ko po mahanap" in r["reply"]
    assert "timeframe" not in r["reply"] and calls == []


def test_mixed_status_and_timing_for_two_cases_answers_both(monkeypatch) -> None:
    s, calls = _two_cases(monkeypatch)
    r = turn(s, "Ano ang status ng case 1001, at gaano katagal ang case 1002?")
    assert "1 0 0 1" in r["reply"] and FRAUD_SLA_TL in r["reply"]
    assert "1 0 0 2" in r["reply"] and AGENT_SLA_TL in r["reply"] and calls == []


@pytest.mark.parametrize("text", ["Not in English, sa Tagalog na lang po", "I don't want English, Tagalog please",
                                  "Huwag sa English, mag-Tagalog tayo"])
def test_a_rejected_language_is_skipped_for_the_requested_one(text: str) -> None:
    s = Session(use_llm=False)
    turn(s, "Can we speak in English?")
    turn(s, text)
    assert s.lang == "tl" and s.lang_locked
    assert turn(s, "Thank you")["reply"] == "Salamat po sa pagtawag sa CurieMeowPay! Ingat po kayo."


@pytest.mark.parametrize("text,rail", [("How much is the PESONet fee?", "PESONet"),
                                       ("Magkano ang fee sa PESONet?", "PESONet"),
                                       ("How much is the InstaPay fee?", "InstaPay")])
def test_a_rail_fee_question_answers_from_that_rail(text: str, rail: str) -> None:
    assert rail in turn(Session(use_llm=False), text)["reply"]


def test_callback_times_are_separate_knowledge_lines() -> None:
    from voicebot.kb import search
    from voicebot.orchestrator import kb_index
    texts = [h.text for h in search(kb_index(), "callback time live agent case", k=5)]
    assert any("two business days" in t and "twenty-four" not in t for t in texts)


@pytest.mark.parametrize("text,lang", [
    ("I cannot speak English, Tagalog please", "tl"), ("I can't speak English, Tagalog please", "tl"),
    ("Hindi ako marunong mag-Tagalog, English please", "en"), ("I can't speak Tagalog, in English please", "en"),
    ("Not English Tagalog please", "tl"), ("Hindi Tagalog English na lang", "en"),
])
def test_inability_and_unpunctuated_corrections_pick_the_requested_language(text: str, lang: str) -> None:
    goodbye = {"tl": "Salamat po sa pagtawag sa CurieMeowPay! Ingat po kayo.",
               "en": "Thank you for calling CurieMeowPay! Take care."}
    for first in (None, "Can we speak in English?", "Okay Can you speak in Filipino or Tagalog?"):
        s = Session(use_llm=False)
        if first:
            turn(s, first)
        turn(s, text)
        assert (s.lang, s.lang_locked) == (lang, True), (first, text)
        other = "Thank you" if lang == "tl" else "Salamat po"
        assert turn(s, other)["reply"] == goodbye[lang]


@pytest.mark.parametrize("complaint", ["I can't hear you", "Hindi ko maintindihan", "I don't understand you"])
@pytest.mark.parametrize("comma", [",", ""])
def test_an_unrelated_complaint_before_a_language_request_is_not_a_rejection(complaint: str, comma: str) -> None:
    from voicebot.nlu import requested_language
    text = f"{complaint}{comma} English please"
    assert requested_language(text) == "en"
    for first in (None, "Can we speak in English?", "Okay Can you speak in Filipino or Tagalog?"):
        s = Session(use_llm=False)
        if first:
            turn(s, first)
        turn(s, text)
        assert (s.lang, s.lang_locked) == ("en", True), (first, text)
        assert turn(s, "Salamat po")["reply"] == "Thank you for calling CurieMeowPay! Take care."
