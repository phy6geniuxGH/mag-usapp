"""Live-demo findings (2026-12-18, refine material): what the caller said, and the route the bot must take.

Every case below was answered wrongly on the live page: greetings and language requests ended the call,
"Hindi kita maintindihan" opened a fraud case, case-number questions became transfer lookups, a deposit
question got the cash-out passage, and the page showed an empty heard line after "Oo" confirmed a block.
All runs are rules only (no model), with synthetic numbers.
"""

import pytest

from voicebot import llm
from voicebot.nlu import detect_intents, first_intent, fraud_signal, reply_language
from voicebot.orchestrator import Session, turn
from voicebot.pii import Vault, redact


def _say(s: Session, text: str) -> dict:
    return turn(s, text)


@pytest.mark.parametrize("text,intent", [
    ("Hello", "greeting"), ("Hello?", "greeting"), ("Magandang umaga po", "greeting"),
    ("Can we speak in English?", "language"), ("Okay Can you speak in Filipino or Tagalog?", "language"),
    ("Hindi kita maintindihan", "repeat"), ("Pakiulit po", "repeat"), ("Sorry, can you say that again?", "repeat"),
    ("Ah, bakit ganito? Ah, hindi mo ba ako maintindihan?", "complaint"),
    ("Oh, just, uh, uh, you're so slow and stupid", "complaint"),
    ("Ah, galit na ako, ano ba yan, hindi mo binibigay yung gusto ko, ano ba yun", "complaint"),
    ("Okay, I'm done", "goodbye"), ("Wala na po", "goodbye"),
    ("ay huwag na nga lang", "never_mind"),
    ("Pwede ba akong magdeposit ng pera?", "kb_question"), ("How can I deposit my money?", "kb_question"),
    ("I want to cancel my subscription", "kb_question"), ("Anong contact details ng fraud team?", "kb_question"),
    ("Bakit ka nagbukas ng case?", "case_info"),
    ("Gusto kong malaman kung ano na ang estado ng aking ticket", "case_info"),
    ("Gano naman katagal bago kayo makabalik sa akin", "case_info"),
])
def test_rules_label_the_live_demo_lines(text: str, intent: str) -> None:
    assert first_intent(text) == intent


def test_banking_requests_keep_their_priority_over_the_new_labels() -> None:
    assert first_intent("Hello, magkano ang balance ko?") == "check_balance"
    assert first_intent("Pakiulit po, ano yung fee sa cash out?") == "kb_question"
    assert first_intent("Gusto ko ng agent, hindi mo ako maintindihan") == "talk_to_agent"
    assert "case_info" not in detect_intents("Nasaan na yung transfer ko, ref 88123456?")


def test_fraud_team_named_in_a_question_is_not_an_incident() -> None:
    assert not fraud_signal("Anong contact details ng fraud team?")
    assert fraud_signal("May fraud sa account ko")


def test_a_cut_off_otp_report_and_a_misheard_hack_are_still_incidents() -> None:
    assert fraud_signal("May tumawag at hinihi yung OTP ko")
    assert fraud_signal("Nahak ata yung account ko, paano ko ba ito i-report?")


def test_taglish_with_english_verbs_gets_a_taglish_reply() -> None:
    assert reply_language("Okay, pwede ba akong mag-withdraw ngayon?") == "tl"
    assert reply_language("uh Pwede ko bang malaman anong reference number?") == "tl"
    assert reply_language("May I know what is the current balance of my account?") == "en"


def test_greeting_does_not_end_the_call() -> None:
    r = _say(Session(use_llm=False), "Hello")
    assert "maitutulong" in r["reply"] and "Ingat" not in r["reply"]


def test_greeting_with_a_request_answers_only_the_request() -> None:
    r = _say(Session(use_llm=False), "Hello, magkano ang balance ko?")
    assert r["reply"].startswith("Ang balance") and "Hello" not in r["reply"]


def test_language_request_switches_and_says_so() -> None:
    s = Session(use_llm=False)
    assert "in English" in _say(s, "Can we speak in English?")["reply"] and s.lang == "en"
    assert "mag-Tagalog" in _say(s, "Okay Can you speak in Filipino or Tagalog?")["reply"] and s.lang == "tl"


def test_repeat_says_the_last_reply_again_and_never_nests() -> None:
    s = Session(use_llm=False)
    first = _say(s, "Magkano ang balance ko?")["reply"]
    again = _say(s, "Hindi kita maintindihan")["reply"]
    assert again.endswith(first) and not s.bank.data["cases"]
    assert _say(s, "Pakiulit po")["reply"] == again


def test_repeat_while_a_block_is_pending_asks_again_and_keeps_it() -> None:
    s = Session(use_llm=False)
    _say(s, "Paki-block yung card ko")
    r = _say(s, "Hindi ko po naintindihan")
    assert "Sigurado po ba" in r["reply"] and s.pending and s.pending["action"] == "block_card"
    assert "Na-block na po" in _say(s, "Opo")["reply"]


def test_heard_line_shows_the_whole_turn_after_a_yes_is_used() -> None:
    s = Session(use_llm=False)
    _say(s, "Paki-block yung card ko")
    r = _say(s, "Oo")
    assert r["user_redacted"] == "Oo" and "Na-block na po" in r["reply"]


def test_complaint_offers_a_case_and_more_frustration_offers_again() -> None:
    s = Session(use_llm=False)
    r = _say(s, "Oh, just, uh, uh, you're so slow and stupid")
    assert "live agent" in r["reply"] and s.pending["action"] == "offer_handoff"
    r = _say(s, "why you're so slow and stupid and you don't know how to handle customer service.")
    assert "live agent" in r["reply"] and s.pending["action"] == "offer_handoff" and not s.bank.data["cases"]
    r = _say(s, "Opo")
    assert len(s.bank.data["cases"]) == 1 and s.bank.data["cases"][0]["kind"] == "handoff"


def test_case_questions_answer_from_this_calls_cases() -> None:
    s = Session(use_llm=False)
    assert "Wala pa po akong nabuksang case" in _say(s, "Bakit ka nagbukas ng case?")["reply"]
    s.pending = None
    _say(s, "May tumawag at hinihi yung OTP ko")
    why = _say(s, "Bakit ka nagbukas ng case?")["reply"]
    assert "1 0 0 1" in why and "fraud team" in why
    assert "1 0 0 1" in _say(s, "uh Pwede ko bang malaman anong reference number?")["reply"]
    assert "1 0 0 1" in _say(s, "Gusto kong malaman kung ano na ang estado ng aking ticket")["reply"]
    assert "hindi ko po mahanap" in _say(s, "Ang tiket ko ay 1009")["reply"]


def test_case_number_named_in_english_is_found() -> None:
    s = Session(use_llm=False)
    _say(s, "I want to talk to an agent")
    r = _say(s, "Okay, well, this is my reference ticket, 1001, what is the current status of my ticket?")
    assert "Case 1 0 0 1 is still open" in r["reply"]


def test_reference_question_without_a_case_still_asks_for_the_transfer_reference() -> None:
    r = _say(Session(use_llm=False), "Ano po ang reference number?")
    assert "reference number ng transfer" in r["reply"]


def test_deposit_question_never_gets_the_cash_out_answer() -> None:
    for text in ("Pwede ba akong magdeposit ng pera?", "How can I deposit my money?",
                 "Gano katagal kapag nag-deposit ako gamit ang PESONet?"):
        r = _say(Session(use_llm=False), text)
        assert "withdraw" not in r["reply"].lower() and "live agent" in r["reply"], text


def test_never_mind_keeps_the_call_open() -> None:
    r = _say(Session(use_llm=False), "ay huwag na nga lang")
    assert "May iba pa po" in r["reply"]


@pytest.mark.parametrize("text", ["Ang email ko ay juan.cruz at gmail.com", "email ko juan at gmail",
                                  "my email is test.user at yahoo dot com"])
def test_spoken_email_forms_are_redacted(text: str) -> None:
    red = redact(text, Vault())
    assert "[EMAIL_1]" in red and "gmail" not in red and "yahoo" not in red


def test_taglish_at_is_still_not_an_email() -> None:
    assert "[EMAIL" not in redact("cards at transfer dot policy", Vault())


@pytest.mark.parametrize("incomplete", [False, True])
@pytest.mark.parametrize("text", ["Huwag na, pakiulit na lang", "No, don't block it. Say that again?",
                                  "Hindi na po, hindi ko naintindihan"])
def test_cancel_with_a_repeat_request_still_cancels_the_block(text: str, incomplete: bool) -> None:
    s = Session(use_llm=False)
    turn(s, "Paki-block yung card ko")
    turn(s, text, incomplete)
    assert s.pending is None and not s.queue
    turn(s, "Opo")
    assert s.bank.data["cards"]["4111111111111111"]["status"] == "active"


@pytest.mark.parametrize("text", ["Ayoko, hindi mo ako maintindihan", "No, you're so slow", "Hindi na, pakiulit",
                                  "Wag na, ang bobo mo", "Not now, you don't understand"])
def test_refusal_with_a_complaint_or_repeat_declines_the_handoff(text: str) -> None:
    s = Session(use_llm=False)
    turn(s, "you're so slow and stupid")
    assert s.pending["action"] == "offer_handoff"
    turn(s, text)
    assert s.pending is None
    turn(s, "Opo")
    assert not s.bank.data["cases"]


def test_comprehension_complaint_without_refusal_offers_again() -> None:
    s = Session(use_llm=False)
    turn(s, "you're so slow and stupid")
    r = turn(s, "why you're so slow and you don't know how to handle customer service.")
    assert "live agent" in r["reply"] and s.pending["action"] == "offer_handoff"


@pytest.mark.parametrize("text", [
    "May tumawag na taga fraud team daw, kinuha nila ang pera ko",
    "Someone pretending to be from the fraud department took my money",
    "Nagpanggap na fraud team at nakuha nila ang OTP ko",
])
def test_impersonating_the_fraud_team_is_still_an_incident(text: str) -> None:
    s = Session(use_llm=False)
    turn(s, "Paki-block yung card ko")
    r = turn(s, text)
    assert s.pending is None and s.bank.data["cases"] and s.bank.data["cases"][0]["kind"] == "fraud", r["reply"]


@pytest.mark.parametrize("text", ["Na-hack at gmail ko ginamit nila", "Na-scam ako at gmail yung ginamit",
                                  "Hacked at gmail.com yung account ko"])
def test_incident_verb_before_a_provider_is_not_swallowed_as_an_email(text: str) -> None:
    assert fraud_signal(redact(text, Vault())), text


def test_banking_words_before_at_stay_readable() -> None:
    assert "balance" in redact("Pakicheck ng balance at gmail ko", Vault())


@pytest.mark.parametrize("text,local", [
    ("my email is juan dot cruz at gmail dot com", "juan"),
    ("email ko po ay mia dot reyes plus demo at gmail.com", "mia"),
    ("Ang email ko ay ana dot dela dot cruz at example dot com", "ana"),
])
def test_spoken_local_parts_are_fully_redacted_everywhere(monkeypatch, text: str, local: str) -> None:
    sent = []
    monkeypatch.setattr(llm, "classify", lambda t: sent.append(t) or None)
    monkeypatch.setattr(llm, "grounded_answer", lambda *a: sent.append(repr(a)) or None)
    s = Session()
    r = turn(s, text)
    for surface in (r["user_redacted"], repr(r["trace"]), r["reply"], *sent):
        assert local not in surface.lower(), surface
    assert any(v.lower().startswith(local) for v in s.vault.values.values())


@pytest.mark.parametrize("text,local", [
    ("Magkano ang fee sa InstaPay? Ito email ko rin, carla at example.com", "carla"),
    ("What is the InstaPay fee, my contact is dino at example.org", "dino"),
    ("Magkano ang cash out fee, pakisend sa elena dot ramos@example.com", "elena"),
    ("InstaPay fee po, sa felix plus test dot demo@example.com", "felix"),
])
def test_uncued_and_mixed_addresses_never_reach_the_model(monkeypatch, text: str, local: str) -> None:
    sent = []
    monkeypatch.setattr(llm, "classify", lambda t: sent.append(t) or None)
    monkeypatch.setattr(llm, "grounded_answer", lambda *a: sent.append(repr(a)) or None)
    r = turn(Session(), text)
    assert sent, "the model spy was never called"
    for surface in (r["user_redacted"], repr(r["trace"]), r["reply"], *sent):
        assert local not in surface.lower(), surface


@pytest.mark.parametrize("text", ["Nakuha na ni Ana yung pera na pinadala ko", "Nakuha na ba ng kapatid ko ang pera?",
                                  "Took my sister two days before she got the money",
                                  "Paano malalaman kung nagpapanggap ang tumatawag na taga bangko?",
                                  "How do I spot someone pretending to be from the bank?",
                                  "Ano ang dapat gawin kung may pekeng agent na tumawag?",
                                  "How do I protect my account from people pretending to be the bank?",
                                  "Paano ko poprotektahan ang wallet ko sa mga nagpapanggap na taga bangko?",
                                  "What should I do if a fake agent calls?"])
def test_receipts_and_impersonation_advice_write_no_case_of_any_kind(text: str) -> None:
    s = Session(use_llm=False)
    turn(s, "Paki-block yung card ko")
    turn(s, text)
    assert not s.bank.data["cases"], text


@pytest.mark.parametrize("text", ["May nagpapanggap na agent na tumawag sa akin at binigay ko ang OTP ko",
                                  "Someone pretending to be the bank called me and I gave my PIN"])
def test_impersonation_that_happened_is_still_a_fraud_case(text: str) -> None:
    s = Session(use_llm=False)
    turn(s, text)
    assert [c["kind"] for c in s.bank.data["cases"]] == ["fraud"]


def test_asking_for_a_real_agent_still_works() -> None:
    assert first_intent("Gusto ko makausap ang totoong agent, hindi yung pekeng agent") == "talk_to_agent"


@pytest.mark.parametrize("text,alias", [
    ("Magkano ang InstaPay fee, my contact is cashflow at example.com", "cashflow"),
    ("Magkano ang InstaPay fee, sa blockhead at example.org", "blockhead"),
    ("InstaPay fee po, sa cash dot flow at example.com", "cash dot flow"),
    ("InstaPay fee po, sa block dot chain at example.net", "block dot chain"),
    ("InstaPay fee, email ko transferwise at example.com", "transferwise"),
])
def test_aliases_starting_with_banking_words_are_redacted_whole(monkeypatch, text: str, alias: str) -> None:
    sent = []
    monkeypatch.setattr(llm, "classify", lambda t: sent.append(t) or None)
    monkeypatch.setattr(llm, "grounded_answer", lambda *a: sent.append(repr(a)) or None)
    r = turn(Session(), text)
    assert sent
    first = alias.split()[0]
    for surface in (r["user_redacted"], repr(r["trace"]), r["reply"], *sent):
        assert alias not in surface.lower() and f"{first} at" not in surface.lower(), surface


@pytest.mark.parametrize("text", ["Case 123, ano status?", "Status ng ticket 12345"])
def test_unsupported_case_number_lengths_are_not_found(text: str) -> None:
    s = Session(use_llm=False)
    turn(s, "Gusto ko ng agent")
    assert "hindi ko po mahanap" in turn(s, text)["reply"]
    assert "1 0 0 1" in turn(s, "Ano na status ng ticket ko?")["reply"]


def test_subscription_question_without_a_passage_offers_a_case() -> None:
    for text in ("How can I cancel my subscription?", "Paano i-cancel ang subscription ko?"):
        s = Session(use_llm=False)
        r = turn(s, text)
        assert "live agent" in r["reply"] and s.pending == {"action": "offer_handoff"}, r["reply"]


@pytest.mark.parametrize("marker", ["no answer", "No-Answer.", "NO ANSWER", "Sorry. NO_ANSWER"])
def test_no_answer_marker_in_any_form_is_never_spoken(monkeypatch, marker: str) -> None:
    monkeypatch.setattr(llm, "grounded_answer", lambda *_a: marker)
    r = turn(Session(), "Magkano ang fee sa InstaPay?")
    assert "answer" not in r["reply"].lower() and "live agent" in r["reply"]


def test_absent_model_still_uses_the_extractive_answer(monkeypatch) -> None:
    monkeypatch.setattr(llm, "grounded_answer", lambda *_a: None)
    r = turn(Session(), "Magkano ang fee sa InstaPay?")
    assert "InstaPay" in r["reply"] and "live agent" not in r["reply"]


def test_callback_words_never_replace_an_action_or_a_named_transfer() -> None:
    assert first_intent("Please block my card and contact me after") == "block_card"
    assert first_intent("In case my transfer did not arrive, ano gagawin ko?") == "transfer_status"
    assert first_intent("Yung ticket ng transfer ko, ref 88123456, nasaan na?") == "transfer_status"
    assert first_intent("Pwede mo ba akong bigyan ng reference ticket para sa aking concern?") == "case_info"


@pytest.mark.parametrize("text", ["Status ng case ko, card 4111 1111 1111 1111", "Status ng case HND 1001",
                                  "Case 1001 or 1002, ano status?"])
def test_ambiguous_or_foreign_case_identifiers_are_not_answered_with_the_latest_case(text: str) -> None:
    s = Session(use_llm=False)
    turn(s, "May tumawag at hinihingi yung OTP ko")
    turn(s, "Gusto ko ng agent")
    s.pending = None
    r = turn(s, text)
    assert "hindi ko po mahanap" in r["reply"], r["reply"]


def test_model_no_answer_offers_a_case_instead_of_claiming_a_connection(monkeypatch) -> None:
    monkeypatch.setattr(llm, "grounded_answer", lambda *_a: "NO_ANSWER")
    s = Session()
    r = turn(s, "How can I cancel my subscription?")
    assert "log a case for a live agent" in r["reply"] and "connect" not in r["reply"]
    assert s.pending == {"action": "offer_handoff"} and not s.bank.data["cases"]
    assert "NO_ANSWER" in llm.VOICE_RULES


def test_model_fallback_has_labels_for_non_banking_turns(monkeypatch) -> None:
    seen = []

    def chat(messages, fmt=None, temperature=0.2):
        seen.append(messages[0]["content"])
        return '{"intent": "repeat"}'

    monkeypatch.setattr(llm, "chat", chat)
    assert llm.classify("synthetic unclear line") == "repeat"
    assert "never report_scam" in seen[0]
    assert {"greeting", "language", "repeat", "complaint", "case_info"} <= set(
        llm.INTENT_SCHEMA["properties"]["intent"]["enum"])
