"""Gaps found by running the refine_v2 synthetic set (refine material, not held out) through the rules.

Each test sets up the row's context (an open case, a pending block or an English lock) the way a live call would.
"""
import pytest

from voicebot.nlu import detect_intents, fraud_signal
from voicebot.orchestrator import Session, turn
from voicebot.respond import speak_digits

FRAUD_OPEN = "May tumawag at nanghihingi ng OTP ko, pwede mo ba akong tulungan?"
HANDOFF_OPEN = "Gusto kong makausap ang agent"


def _routes(out: dict) -> list:
    q = next((x[1] for x in out["trace"] if x[0] == "queries"), None) or []
    return [x[0] for x in q]


def _cases(out: dict) -> list:
    return [x for x in out["trace"] if x[0] in ("fraud_case", "handoff")]


# A status question about a case already open must never open a second one.
@pytest.mark.parametrize("setup, text", [
    (FRAUD_OPEN, "How many hours for fraud case 1001?"),
    (FRAUD_OPEN, "Kailan po tatawag ang fraud team para sa case 1001?"),
    (FRAUD_OPEN, "When will the fraud team call me back?"),
    (HANDOFF_OPEN, "How soon will an agent call about ticket 1001?"),
    (HANDOFF_OPEN, "Kailan po tatawag yung agent?"),
])
def test_a_status_question_about_an_open_case_opens_no_new_case(setup: str, text: str) -> None:
    s = Session(use_llm=False)
    turn(s, setup)
    out = turn(s, text)
    assert not _cases(out), text
    assert _routes(out) == ["case_info"], text


@pytest.mark.parametrize("text", [
    "Na-scam ako, report ko sa fraud team",
    "I want to report fraud, someone took money from my account",
    "May fraud case ako, may kumuha ng pera ko",
    "Someone from the fraud team called and asked for my OTP",
])
def test_a_new_fraud_report_still_opens_a_fraud_case(text: str) -> None:
    assert fraud_signal(text), text


@pytest.mark.parametrize("text", [
    "Can I talk to an agent about ticket 1001?",
    "Gusto ko po makausap ang agent tungkol sa case 1001",
    "Connect me to an agent please",
])
def test_an_explicit_request_for_an_agent_still_asks_for_one(text: str) -> None:
    assert detect_intents(text)[0] == "talk_to_agent", text


# A lost card starts the block, even with a product word ("debit card") or a greeting in front.
@pytest.mark.parametrize("text", [
    "Good morning po, nawala ko yung debit card ko.",
    "Nawala ko po yung card ko",
    "I lost my debit card",
    "Naiwan ko sa taxi yung debit card ko",
    "Pa-lock po muna ng physical card ko",
])
def test_a_lost_card_starts_the_block(text: str) -> None:
    s = Session(use_llm=False)
    out = turn(s, text)
    assert "block_card" in _routes(out), (text, _routes(out))
    assert s.pending and s.pending["action"] in ("block_card", "need_card"), text


@pytest.mark.parametrize("text", [
    "May debit card ba kayo?",
    "What is the fee for a physical card?",
    "How long is the lock on my account?",
])
def test_card_product_and_lock_questions_stay_questions(text: str) -> None:
    assert detect_intents(text)[0] == "kb_question", text


# With a case open, a bare follow-up is about that case.
@pytest.mark.parametrize("setup", [FRAUD_OPEN, HANDOFF_OPEN])
@pytest.mark.parametrize("text", [
    "Kailan kaya sila tatawag pabalik sa akin?",
    "When will I know the outcome?",
    "How long before someone gets back to me?",
    "Ilang oras po ba ang hihintayin ko para sa feedback?",
    "Gano katagal po bago ako balikan ng team niyo?",
    "What happens next after this?",
    "Ano na po ang mangyayari ngayon?",
    "Tatawag ba sila ngayong araw o bukas pa?",
    "Mga ilang araw po bago ma-resolve ito?",
    "How soon can I expect a callback?",
    "Matagal pa po ba bago sila mag-reply?",
    "Do I need to wait 24 hours or longer?",
    "Gaano po katagal ang imbestigasyon niyo?",
    "How long does the review take?",
    "Aabutin po ba ito ng isang linggo?",
    "Any idea when I will hear back?",
    "So kelan po sila kokontak sa akin?",
    "May ETA po ba para sa callback nila?",
    "Wait, how long do I have to wait for an update?",
    "May update na po ba?",
])
def test_a_bare_follow_up_with_a_case_open_is_about_the_case(setup: str, text: str) -> None:
    s = Session(use_llm=False)
    turn(s, setup)
    out = turn(s, text)
    assert _routes(out) == ["case_info"], (text, _routes(out))
    assert not _cases(out)


@pytest.mark.parametrize("text", [
    "Ilang araw po bago ma-approve ang wallet upgrade?",
    "Kailan po darating yung InstaPay transfer ko?",
    "How long is the hold on disputed funds?",
    "When does the cash-in post?",
    "Gaano katagal ang lock ng account?",
])
def test_a_timing_question_with_its_own_subject_is_not_about_the_case(text: str) -> None:
    s = Session(use_llm=False)
    turn(s, FRAUD_OPEN)
    assert "case_info" not in _routes(turn(s, text)), text


def test_without_a_case_a_bare_follow_up_is_not_a_case_question() -> None:
    s = Session(use_llm=False)
    assert "case_info" not in _routes(turn(s, "May update na po ba?"))


# Giving up on a request without ending the call.
@pytest.mark.parametrize("text", [
    "Never mind, forget about it.",
    "Actually, never mind.",
    "Scratch that, I'm good.",
    "Forget it, never mind.",
    "Never mind po, nakita ko na pala.",
    "Disregard that, thanks.",
    "Skip it, never mind.",
    "Wag na lang pala, okay na.",
    "Huwag na po muna, ibang araw na lang.",
    "Ay sige wag na lang.",
    "Hindi na pala kailangan, wag na lang.",
    "Teka, wag na lang po pala.",
    "Balewala na lang po yun.",
    "Cancel na lang po yun, wag na.",
])
def test_never_mind_phrasings(text: str) -> None:
    assert detect_intents(text)[:1] == ["never_mind"], (text, detect_intents(text))


@pytest.mark.parametrize("text", [
    "Wag na lang yung block, magkano na lang balance ko?",
    "Never mind the card, check my balance",
])
def test_never_mind_beside_a_new_request_still_answers_the_request(text: str) -> None:
    s = Session(use_llm=False)
    assert "check_balance" in _routes(turn(s, text)), text


def test_a_never_mind_after_a_block_offer_cancels_it() -> None:
    s = Session(use_llm=False)
    turn(s, "Paki-block yung card ko")
    out = turn(s, "Scratch that, I'm good.")
    assert s.pending is None
    assert not any(x[0] == "tool" for x in out["trace"])


# Review round 1.
@pytest.mark.parametrize("report", [
    "Someone from the fraud team tricked me into sending money for an update",
    "Someone used fraud case 1001 to trick me into sending money for a status update",
    "Tumawag yung fraud team daw, pinadala ko yung pera para sa update",
    "The fraud team asked for my OTP, when will you call back",
])
def test_a_new_report_naming_the_fraud_team_or_a_case_is_still_an_incident(report: str) -> None:
    assert fraud_signal(report), report
    s = Session(use_llm=False)
    turn(s, "I got scammed")
    turn(s, "Block my card ending 1111")
    out = turn(s, report)
    assert any(x[0] == "fraud_case" for x in out["trace"]), report
    assert s.pending is None
    later = turn(s, "opo")
    assert not any(x[0] == "tool" and x[1] == "block_card" for x in later["trace"]), report


@pytest.mark.parametrize("text", [
    "I lost my phone not my card",
    "What if I lost my debit card?",
    "Nawala ang resibo ng card ko",
    "Hindi ko nawala yung debit card ko",
    "Paano kung mawala ang card ko?",
    "Just in case I lost my card, what do I do?",
])
def test_a_hypothetical_denied_or_other_object_loss_does_not_arm_a_block(text: str) -> None:
    s = Session(use_llm=False)
    turn(s, text)
    assert not (s.pending and s.pending["action"] in ("block_card", "need_card")), text


@pytest.mark.parametrize("text", [
    "Have an agent call me when available",
    "Please have an agent call me when you can",
    "Pa-tawag po sa agent kapag available na",
    "Tawagan niyo ako ng agent kapag pwede na",
])
def test_asking_for_an_agent_to_call_is_still_a_request(text: str) -> None:
    assert detect_intents(text)[0] == "talk_to_agent", (text, detect_intents(text))


@pytest.mark.parametrize("text", ["When will an agent call me please?", "When will the agent call me back?"])
def test_a_polite_status_question_after_a_handoff_opens_no_duplicate(text: str) -> None:
    s = Session(use_llm=False)
    turn(s, HANDOFF_OPEN)
    out = turn(s, text)
    assert not _cases(out), text
    assert _routes(out) == ["case_info"], text


@pytest.mark.parametrize("pause", ["Wait lang", "Wait", "Wait lang po"])
def test_a_pause_with_a_case_and_a_pending_block_keeps_the_block_unconfirmed(pause: str) -> None:
    s = Session(use_llm=False)
    turn(s, FRAUD_OPEN)
    turn(s, "Paki-block yung card ko")
    held = s.pending
    out = turn(s, pause)
    assert "case_info" not in _routes(out), pause
    assert not any(x[0] == "tool" for x in out["trace"]), pause
    assert s.pending == held, pause


@pytest.mark.parametrize("cancel", ["Sige wag na lang", "Ay sige wag na lang", "Wag na lang pala, okay na.",
                                    "Scratch that, I'm good.", "Never mind po", "Balewala na lang po yun."])
def test_a_cancel_clears_the_block_and_a_later_yes_blocks_nothing(cancel: str) -> None:
    s = Session(use_llm=False)
    turn(s, "Paki-block yung card ko")
    turn(s, cancel)
    assert s.pending is None, cancel
    later = turn(s, "opo")
    assert not any(x[0] == "tool" and x[1] == "block_card" for x in later["trace"]), cancel


# Review round 2: a demand for money is always an incident, and every recognised status question routes to the case.
@pytest.mark.parametrize("report", [
    "Is it normal that the fraud team demanded money for a status update?",
    "Is it normal that the fraud team demanded money for a status update",
    "May tumawag na fraud team para sa update at humihingi ng pera",
    "May tumawag na fraud team para sa update at humihingi ng pera.",
    "When will the fraud team call back, they asked me to pay a fee",
    "Kailan tatawag ulit yung fraud team, pinababayad nila ako",
])
def test_a_demand_for_money_beside_a_status_word_is_an_incident(report: str) -> None:
    assert fraud_signal(report), report
    s = Session(use_llm=False)
    turn(s, "I got scammed")
    turn(s, "Block my card ending 1111")
    out = turn(s, report)
    assert any(x[0] == "fraud_case" for x in out["trace"]), report
    assert s.pending is None
    assert not any(x[0] == "tool" and x[1] == "block_card" for x in turn(s, "opo")["trace"]), report


@pytest.mark.parametrize("pending", [False, True])
@pytest.mark.parametrize("text", [
    "When will the fraud team send me an update?",
    "When will the fraud team update me about my transfer?",
    "When will the fraud team update me?",
    "When will the fraud team update me",
    "Please tell me when the fraud team will call",
    "Kailan po tatawag ang fraud team",
])
def test_a_fraud_team_status_question_goes_to_the_open_case(text: str, pending: bool) -> None:
    assert not fraud_signal(text), text
    s = Session(use_llm=False)
    turn(s, FRAUD_OPEN)
    if pending:
        turn(s, "Paki-block yung card ko")
    out = turn(s, text)
    assert not _cases(out), text
    assert _routes(out)[:1] == ["case_info"], (text, _routes(out))
    assert not any(x[0] == "tool" and x[1] == "block_card" for x in turn(s, "opo")["trace"]), text


@pytest.mark.parametrize("pending", [False, True])
@pytest.mark.parametrize("text", [
    "Please tell me when the agent will call",
    "Can you tell me when the agent will call?",
    "Do you know when the agent will call?",
    "Do you know when the agent will call",
])
def test_an_indirect_agent_status_question_opens_no_duplicate(text: str, pending: bool) -> None:
    s = Session(use_llm=False)
    turn(s, HANDOFF_OPEN)
    if pending:
        turn(s, "Paki-block yung card ko")
    out = turn(s, text)
    assert not _cases(out), text
    assert _routes(out)[:1] == ["case_info"], (text, _routes(out))


@pytest.mark.parametrize("text", ["Call me when an agent is available",
                                  "Have the fraud team call me when available"])
def test_an_imperative_callback_is_not_a_status_question(text: str) -> None:
    assert detect_intents(text)[:1] != ["case_info"], (text, detect_intents(text))


# Review round 3: with both kinds open, the team named picks the case; scheduling a callback is a request.
@pytest.mark.parametrize("order, question, kind, team_en, sla_en", [
    (["I got scammed", "I want to talk to an agent"], "When will the fraud team call me back?", "FRD",
     "Our fraud team", "twenty-four hours"),
    (["I want to talk to an agent", "I got scammed"], "When will the agent call me back?", "HND",
     "A live agent", "two business days"),
])
def test_the_team_named_picks_its_own_case(order: list, question: str, kind: str, team_en: str, sla_en: str) -> None:
    from voicebot import tools
    s = Session(use_llm=False)
    for line in order:
        turn(s, line)
    before = tools.list_cases(s.bank, s.customer)
    s.lang, s.lang_locked = "en", True
    out = turn(s, question)
    reply = out["reply"]
    case = next(c for c in before if c["id"].startswith(kind))
    assert speak_digits(case["id"].split("-")[1]) in reply, reply
    assert team_en in reply and sla_en in reply, reply
    assert len(tools.list_cases(s.bank, s.customer)) == len(before)


def test_a_team_with_no_case_of_its_own_is_not_answered_with_another_case() -> None:
    s = Session(use_llm=False)
    turn(s, "I want to talk to an agent")
    s.lang, s.lang_locked = "en", True
    reply = turn(s, "When will the fraud team call me back?")["reply"]
    assert "two business days" not in reply, reply


@pytest.mark.parametrize("pending", [False, True])
@pytest.mark.parametrize("text", ["Arrange an agent callback when you can",
                                  "Please schedule an agent callback when available",
                                  "Please schedule me an agent callback when available", "Book us a live agent call",
                                  "Have an agent call me when available"])
def test_scheduling_an_agent_callback_opens_a_handoff(text: str, pending: bool) -> None:
    s = Session(use_llm=False)
    turn(s, "I got scammed")
    if pending:
        turn(s, "Block my card ending 1111")
    out = turn(s, text)
    assert _routes(out)[:1] == ["talk_to_agent"], (text, _routes(out))
    assert any(x[0] == "handoff" or (x[0] == "tool" and "handoff" in str(x)) for x in out["trace"]), out["trace"]


# Review round 4: "schedule" as a noun is part of a status question, never a request.
@pytest.mark.parametrize("pending", [False, True])
@pytest.mark.parametrize("order, question, kind, team_en, sla_en", [
    (["I got scammed", "I want to talk to an agent"], "When is my fraud team callback on the schedule?", "FRD",
     "Our fraud team", "twenty-four hours"),
    (["I got scammed", "I want to talk to an agent"], "When will the agent call me back according to the schedule?",
     "HND", "A live agent", "two business days"),
    (["I want to talk to an agent", "I got scammed"], "When will the fraud team call me back according to the schedule?",
     "FRD", "Our fraud team", "twenty-four hours"),
    (["I want to talk to an agent", "I got scammed"], "When is the agent callback on the schedule?", "HND",
     "A live agent", "two business days"),
])
def test_schedule_as_a_noun_stays_a_status_question(order: list, question: str, kind: str, team_en: str,
                                                    sla_en: str, pending: bool) -> None:
    from voicebot import tools
    s = Session(use_llm=False)
    for line in order:
        turn(s, line)
    if pending:
        turn(s, "Block my card ending 1111")
    before = tools.list_cases(s.bank, s.customer)
    s.lang, s.lang_locked = "en", True
    out = turn(s, question)
    assert _routes(out)[:1] == ["case_info"], (question, _routes(out))
    case = next(c for c in before if c["id"].startswith(kind))
    assert speak_digits(case["id"].split("-")[1]) in out["reply"], out["reply"]
    assert team_en in out["reply"] and sla_en in out["reply"], out["reply"]
    assert len(tools.list_cases(s.bank, s.customer)) == len(before)
