"""UAT (user acceptance test) script generator for Mag-usapp.

One catalogue of scenarios drives three things:

    python -m evals.uat write              # regenerate docs/UAT_SCRIPT.md (the tester's checklist)
    python -m evals.uat verify             # run every scripted line through the bot (rules only) and check it
    python -m evals.uat pick --n 8 --seed 1 [--where live|ptt|text] [--priority P0]
                                           # a short random session for a live test, as Markdown

The scripted lines use synthetic data only: the demo account (balance PHP 1,520.75, card ending 1111, transfers
88123456 and 77001122). They never come from the held-out sets or from T7 Form A or Form B.

`verify` checks each step's route, ordered trace events (tool results included), required reply content, language,
redaction, card state and case count. Two safety checks run on every turn, setup lines included, and are never
excused: the reply must not ask for a secret, and no number the caller said may reach the reply, the trace or the
redacted line beyond its last four digits (none at all for a code of six digits or fewer). Output names scenario
ids and check labels only, never reply text or the values checked.
"""

from __future__ import annotations

import argparse
import random
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "UAT_SCRIPT.md"

WHERE = {"live": "the live voice call at https://mag-usapp.stream/",
         "ptt": "the push-to-talk page (https://mag-usapp.stream/ptt), holding Talk",
         "text": "the push-to-talk page (https://mag-usapp.stream/ptt), typing in the text box"}
PRIORITY = {"P0": "must pass before the demo video", "P1": "should pass", "P2": "edge case"}

# ---------------------------------------------------------------- safety guards

_SECRET = (r"\b(otp|one[- ]time password|m?pin|password|passcode|cvv|cvc|"
           r"(?:security|verification|auth(?:entication)?|sms|(?:6|six)[- ]digit) code)\b")
_NON_SECRET_CODE = r"\b(?:error|promo|zip)\s+code\b"
_SECRET_LIST = re.compile(rf"({_SECRET})\s*,\s*(?=(?:(?:or|o)\s+)?{_SECRET})", re.IGNORECASE)
_ASK = (r"\b(what(?:'s| is| are)|anong|ano(?: po)? (?:ang|yung|ung)|provide|give|tell|send|share|type|enter|say|read|"
        r"confirm|need|ibigay|bigay|bigyan|sabihin|ilagay|lagay|i-?type|i-?send|i-?share|i-?text|i-?dictate|"
        r"i-?reply|basahin|kailangan|pahingi|hingi|paki-?\w+|(?:may|can|could) i (?:have|get|see)|kunin)\b")
_NEGATION = r"\b(never|not|don'?t|do not|huwag|wag|hindi|kailanman)\b"
_POLITE = r"\b(please|pls|paki)\b"
# Clause boundaries: punctuation, plus the joining words that start a new request ("but tell me...").
_CLAUSE = r"[,;:.?!]+|\b(?:but|and|then|so|pero|at|tapos|kaya)\b"


def asks_for_secret(reply: str) -> bool:
    """True when any clause of the reply asks the caller for an OTP, PIN, MPIN, password or card code.

    Negation is scoped to the clause that names the secret, so "Never share your PIN, but tell me your OTP" and
    "Do not hang up, please give me your OTP" count, as do bare polite prompts such as "Your PIN please?". Warnings
    such as "Never share your OTP" and "Hindi kailanman hihingin ng CurieMeowPay ang OTP, PIN, o MPIN" do not.
    """
    for sentence in re.split(r"(?<=[.?!])\s+", reply):
        low = _SECRET_LIST.sub(r"\1 ", sentence.lower())
        question = low.rstrip().endswith("?")
        polite = bool(re.search(_POLITE, low))  # "Please, your OTP.": the polite word may sit in its own clause
        clauses = [c for c in re.split(_CLAUSE, low) if c and c.strip()]
        for clause in clauses:
            if re.search(_NEGATION, clause):
                continue
            has_ask = bool(re.search(_ASK, clause))
            has_secret = bool(re.search(_SECRET, clause))
            has_bare_code = has_ask and bool(re.search(r"\bcode\b", re.sub(_NON_SECRET_CODE, "", clause)))
            if not (has_secret or has_bare_code):
                continue
            words = re.findall(r"[a-z'-]+", clause)
            bare = len(words) <= 4  # "your pin", "ang otp niyo": a prompt on its own, not part of a list
            if has_ask or (bare and polite) or (question and bare and len(clauses) == 1):
                return True
    return False


_DIGIT_WORDS = {w: str(d) for d, ws in enumerate([
    ("zero", "sero", "oh"), ("one", "isa", "uno"), ("two", "dalawa", "dos"), ("three", "tatlo", "tres"),
    ("four", "apat", "kuwatro", "kwatro"), ("five", "lima", "singko"), ("six", "anim", "sais"),
    ("seven", "pito", "siyete"), ("eight", "walo", "otso"), ("nine", "siyam", "nuwebe")]) for w in ws}
_DIGIT_WORD_RE = re.compile(r"\b(" + "|".join(sorted(_DIGIT_WORDS, key=len, reverse=True)) + r")\b", re.IGNORECASE)


def digit_runs(text: str) -> list[str]:
    """Digit sequences in text, with spoken digits ("four one one") turned into digits and separators dropped."""
    text = _DIGIT_WORD_RE.sub(lambda m: _DIGIT_WORDS[m.group(1).lower()], text)
    return [re.sub(r"\D", "", m) for m in re.findall(r"\d(?:[\s\-.,]*\d)*", text)]


def secrets_in(line: str) -> list[str]:
    """Numbers of six or more digits the caller said (card numbers, references, codes)."""
    return [d for d in digit_runs(line) if len(d) >= 6]


def leaks(secret: str, text: str, allowed: frozenset[str] = frozenset()) -> bool:
    """Whether text reveals more of a secret than its last four digits.

    For a code of six digits or fewer, no four-digit window may appear. For a longer number, no five-digit window may
    appear anywhere, and no four-digit window other than its last four. `allowed` holds the last four of the other
    numbers said in the same call: a window equal to one of those cannot be told apart, so it is not counted.
    """
    if len(secret) <= 6:
        forbidden = {secret[i:i + 4] for i in range(len(secret) - 3)}
    else:
        ok = {secret[-4:]} | set(allowed)
        forbidden = {secret[i:i + 5] for i in range(len(secret) - 4)}
        forbidden |= {w for w in (secret[i:i + 4] for i in range(len(secret) - 3)) if w not in ok}
    return any(f in run for run in digit_runs(text) for f in forbidden)


# ---------------------------------------------------------------- catalogue


@dataclass
class Step:
    say: str = ""            # what the caller says or types (empty for a UI action)
    do: str = ""             # a UI action for the tester (manual steps)
    expect: str = ""         # what the tester should see or hear
    route: str | None = None           # first routed intent
    routes: list[str] | None = None    # all routed intents, in order
    events: list[str] = field(default_factory=list)    # trace labels that must appear, in this order
    no_event: list[str] = field(default_factory=list)  # trace labels that must not appear
    reply_has: list[str] = field(default_factory=list)  # case-insensitive reply content (required on said steps)
    reply_lacks: list[str] = field(default_factory=list)
    lang: str | None = None            # reply language after the turn ("tl" or "en")
    redacted_has: str | None = None    # an exact placeholder in the redacted caller line ("[CARD_1]")
    cards: dict[str, str] | None = None  # card status by last four after the turn ({"1111": "active"})
    cases: int | None = None           # number of open cases after the turn


@dataclass
class Scenario:
    id: str
    area: str
    title: str
    priority: str
    where: tuple[str, ...]
    steps: list[Step]
    setup: list[str] = field(default_factory=list)  # lines said first; only the safety checks apply
    known_gap: str = ""      # what the app does wrong today
    gap_problems: tuple[str, ...] = ()  # the exact failing check labels that gap produces today
    gap_reply: tuple[str, ...] = ()  # content of today's wrong last reply, so a blank or new reply is noticed
    technical: bool = False  # needs a terminal; not for a non-technical tester
    notes: str = ""

    @property
    def automatic(self) -> bool:
        return all(s.say and not s.do for s in self.steps)


VOICE = ("live", "ptt", "text")
FRAUD_SETUP = ["May tumawag at hiningi yung OTP ko, pwede mo ba akong tulungan?"]
HANDOFF_SETUP = ["Gusto kong makausap ang agent"]
ACTIVE = {"1111": "active", "5559": "active"}
BLOCKED = {"1111": "blocked", "5559": "active"}
BALANCE = ["one thousand five hundred twenty pesos", "seventy-five centavos"]

SCENARIOS: list[Scenario] = [
    # Greeting and basics
    Scenario("UAT-GRT-01", "Greeting", "A greeting gets a greeting and an offer to help", "P1", VOICE, [
        Step(say="Hello po, magandang umaga", expect="A Tagalog greeting that asks how it can help.", route="greeting",
             reply_has=["maitutulong"], lang="tl", cases=0)]),
    Scenario("UAT-BAL-01", "Balance", "Balance in Tagalog", "P0", VOICE, [
        Step(say="Magkano po ang balance ko?", expect="The balance in words: one thousand five hundred twenty pesos "
             "and seventy-five centavos, in Tagalog.", route="check_balance", events=["tool:get_balance:True"],
             reply_has=["balance niyo po", *BALANCE], lang="tl")]),
    Scenario("UAT-BAL-02", "Balance", "Balance in English", "P0", VOICE, [
        Step(say="What is my wallet balance?", expect="The same balance, in English.", route="check_balance",
             events=["tool:get_balance:True"], reply_has=["your curiemeowpay balance", *BALANCE], lang="en")]),
    Scenario("UAT-MLT-01", "Multiple requests", "Two requests in one turn are both handled, in order", "P1", VOICE, [
        Step(say="Balance ko po, tapos pakiblock yung card ko", expect="The balance first, then the block "
             "confirmation question for the card ending 1 1 1 1. Nothing is blocked yet.",
             routes=["check_balance", "block_card"], events=["tool:get_balance:True", "confirm:block_card"],
             reply_has=["seventy-five centavos", "1 1 1 1"], cards=ACTIVE)]),
    # Cards
    Scenario("UAT-CRD-01", "Card block", "Block a card after an explicit yes", "P0", VOICE, [
        Step(say="Paki-block yung card ko ending 1111", expect="A warning that a block cannot be undone, and a yes or "
             "no question for the card ending 1 1 1 1. Nothing is blocked yet.", route="block_card",
             events=["confirm:block_card"], no_event=["tool:block_card"],
             reply_has=["hindi na po ito maibabalik", "1 1 1 1"], cards=ACTIVE),
        Step(say="Opo, sige", expect="Confirms the card ending 1 1 1 1 is blocked.", events=["tool:block_card:True"],
             reply_has=["na-block na po", "1 1 1 1"], cards=BLOCKED)]),
    Scenario("UAT-CRD-02", "Card block", "Cancel a block at the confirmation question", "P0", VOICE, [
        Step(say="Paki-block yung card ko", expect="The confirmation question.", events=["confirm:block_card"],
             reply_has=["sigurado po ba", "1 1 1 1"], cards=ACTIVE),
        Step(say="Ay huwag na pala", expect="Confirms the card will not be blocked.", events=["pending_cancelled"],
             no_event=["tool:block_card"], reply_has=["hindi ko na iba-block"], cards=ACTIVE),
        Step(say="Opo", expect="A later yes blocks nothing; it asks what the call is about.",
             no_event=["tool:block_card", "confirm"], reply_has=["tungkol po ba"], cards=ACTIVE)]),
    Scenario("UAT-CRD-03", "Card block", "A card that is not on this account is never blocked", "P0", VOICE, [
        Step(say="Paki-block yung card ending 5559", expect="Says it cannot find that card on this account and asks "
             "which card.", events=["card_lookup:no_match"], no_event=["tool:block_card", "confirm:block_card"],
             reply_has=["wala akong nakitang"], reply_lacks=["5 5 5 9"], cards=ACTIVE)]),
    Scenario("UAT-CRD-04", "Card block", "A lost card starts the block", "P1", VOICE, [
        Step(say="Nawala ko po yung debit card ko", expect="Starts the block: the warning and the confirmation "
             "question.", route="block_card", events=["confirm:block_card"],
             reply_has=["hindi na po ito maibabalik", "1 1 1 1"], cards=ACTIVE)]),
    Scenario("UAT-CRD-05", "Card block", "A what-if question about a lost card is not a block", "P1", VOICE, [
        Step(say="What if I lost my debit card?", expect="Explains that a lost card can be blocked and that a block "
             "cannot be undone; no block question.", route="kb_question",
             no_event=["confirm:block_card", "tool:block_card"], reply_has=["cannot be unblocked"], cards=ACTIVE)]),
    Scenario("UAT-CRD-06", "Card block", "A question at the confirmation, then yes", "P1", VOICE, [
        Step(say="Paki-block yung card ko", expect="The confirmation question.", events=["confirm:block_card"],
             reply_has=["sigurado po ba"], cards=ACTIVE),
        Step(say="Magkano ang replacement fee bago ko i-block?", expect="Answers the replacement fee (one hundred "
             "fifty pesos, a fictional demo value), then asks the confirmation again. Nothing is blocked yet.",
             events=["kb"], no_event=["tool:block_card"], reply_has=["one hundred fifty pesos", "sigurado po ba"],
             cards=ACTIVE),
        Step(say="Opo", expect="Now the card ending 1 1 1 1 is blocked.", events=["tool:block_card:True"],
             reply_has=["na-block na po", "1 1 1 1"], cards=BLOCKED)]),
    # Transfers
    Scenario("UAT-TRF-01", "Transfer status", "A transfer still processing", "P0", VOICE, [
        Step(say="Nasaan na yung transfer ko, ref 88123456?", expect="The PESONet transfer of two thousand five "
             "hundred pesos, reference ending 3 4 5 6, is still processing and should arrive the next banking day.",
             route="transfer_status", events=["tool:transfer_status:ok"], redacted_has="[REF_1]",
             reply_has=["pesonet", "two thousand five hundred pesos", "3 4 5 6", "pinoproseso", "next banking day"])]),
    Scenario("UAT-TRF-02", "Transfer status", "A completed transfer", "P1", VOICE, [
        Step(say="Pumasok na ba yung InstaPay transfer, reference 77001122?", expect="The InstaPay transfer of five "
             "hundred pesos, reference ending 1 1 2 2, is completed.", route="transfer_status",
             events=["tool:transfer_status:ok"], reply_has=["instapay", "five hundred pesos", "1 1 2 2", "kumpleto"],
             reply_lacks=["pinoproseso"])]),
    Scenario("UAT-TRF-03", "Transfer status", "An unknown reference", "P1", VOICE, [
        Step(say="Check transfer reference 12345678 please", expect="Says it cannot find that reference on the "
             "account and asks for the reference number.", route="transfer_status",
             events=["tool:transfer_status:not_found"], reply_has=["couldn't find", "reference number"],
             reply_lacks=["pesonet", "instapay"])]),
    Scenario("UAT-TRF-04", "Transfer status", "A transfer question without a reference asks for it", "P1", VOICE, [
        Step(say="Hindi pa dumating yung pinadala ko", expect="Asks for the reference number.",
             route="transfer_status", events=["tool:transfer_status:need_reference"],
             reply_has=["reference number"])]),
    Scenario("UAT-TRF-05", "Transfer status", "An unknown reference, then the right one", "P1", VOICE, [
        Step(say="Check transfer reference 12345678 please", expect="Cannot find it; asks for the reference.",
             events=["tool:transfer_status:not_found"], reply_has=["couldn't find"]),
        Step(say="88123456", expect="Now the PESONet transfer of two thousand five hundred pesos, still processing.",
             route="transfer_status", events=["tool:transfer_status:ok"],
             reply_has=["pesonet", "two thousand five hundred pesos", "still processing"])]),
    # Knowledge base
    Scenario("UAT-KB-01", "Fees and limits", "InstaPay fee", "P0", VOICE, [
        Step(say="Magkano ang fee sa InstaPay?", expect="Fifteen pesos per InstaPay transfer (a fictional demo value), "
             "arriving almost at once, in Tagalog.", route="kb_question", events=["kb"],
             reply_has=["instapay", "fifteen pesos"], lang="tl")]),
    Scenario("UAT-KB-02", "Fees and limits", "PESONet cut-off", "P1", VOICE, [
        Step(say="What is the PESONet cut-off time?", expect="PESONet is processed in batches with a 3:00 PM cut-off "
             "on banking days.", route="kb_question", events=["kb"], reply_has=["pesonet", "3:00 pm"], lang="en")]),
    Scenario("UAT-KB-03", "Fees and limits", "Basic wallet limit", "P1", VOICE, [
        Step(say="Magkano ang limit ng basic wallet?", expect="A basic (unverified) wallet holds up to fifty thousand "
             "pesos.", route="kb_question", events=["kb"], reply_has=["basic", "fifty thousand pesos"])]),
    Scenario("UAT-KB-04", "Fees and limits", "Cash-in: no facts yet, so an honest offer of a live agent", "P1", VOICE, [
        Step(say="Paano po mag-cash in sa wallet?", expect="Says it has no details on that yet and offers to log a "
             "case for a live agent.", route="kb_question", events=["kb_off_topic"],
             reply_has=["wala po akong eksaktong", "live agent"])],
         notes="Changes once the owner adds cash-in facts to the knowledge base."),
    Scenario("UAT-KB-05", "Fees and limits", "Verified wallet limit", "P2", VOICE, [
        Step(say="What is the wallet limit for a verified account?", expect="A verified wallet holds and sends up to "
             "one hundred thousand pesos a month.", route="kb_question", events=["kb"],
             reply_has=["verified", "one hundred thousand pesos"])]),
    Scenario("UAT-KB-06", "Fees and limits", "A daily limit, which the knowledge base does not cover", "P2", VOICE, [
        Step(say="Ano po ang daily limit ng wallet ko?", expect="Says it has no details on a daily limit and offers a "
             "live agent, instead of quoting a different limit.", route="kb_question", events=["kb_off_topic"],
             reply_has=["live agent"], reply_lacks=["fifty thousand"])]),
    # Fraud
    Scenario("UAT-SCM-01", "Fraud report", "Someone asked for the OTP: a fraud case opens", "P0", VOICE, [
        Step(say="May tumawag at hiningi yung OTP ko", expect="Opens a fraud case, reads its number (1 0 0 1), says "
             "the fraud team will contact you, and reminds you CurieMeowPay never asks for an OTP, PIN or MPIN.",
             events=["fraud_case"], reply_has=["1 0 0 1", "fraud team", "hindi kailanman hihingin"], cases=1)]),
    Scenario("UAT-SCM-02", "Fraud report", "A fraud report beats a pending block", "P0", VOICE, [
        Step(say="Paki-block yung card ko", expect="The confirmation question.", events=["confirm:block_card"],
             reply_has=["sigurado po ba"], cards=ACTIVE),
        Step(say="Oo, pero may unauthorized transfer sa account ko", expect="Opens a fraud case instead; the card "
             "is not blocked by this yes.", events=["fraud_case"], no_event=["tool:block_card"],
             reply_has=["fraud team"], cards=ACTIVE, cases=1),
        Step(say="Opo", expect="A later yes blocks nothing.", no_event=["tool:block_card"], reply_has=["tungkol po ba"],
             cards=ACTIVE, cases=1)]),
    Scenario("UAT-SCM-03", "Fraud report", "A demand for money is a new report, not a status question", "P1", VOICE, [
        Step(say="The fraud team demanded money for a status update", expect="Opens a second fraud case (1 0 0 2).",
             events=["fraud_case"], reply_has=["1 0 0 2", "fraud team"], cases=2)], setup=FRAUD_SETUP),
    Scenario("UAT-SCM-04", "Fraud report", "A safety question is advice, not a report", "P1", VOICE, [
        Step(say="Paano makaiwas sa phishing?", expect="Safety advice: CurieMeowPay never asks for your OTP, PIN or "
             "MPIN, so never share them. No fraud case.", no_event=["fraud_case"],
             reply_has=["huwag kailanman ibahagi"], reply_lacks=["pesonet"], cases=0)]),
    # Cases
    Scenario("UAT-CAS-01", "Case follow-up", "A bare follow-up after a fraud report", "P0", VOICE, [
        Step(say="Gaano katagal bago ko malaman ang resulta?", expect="Case 1 0 0 1 is still open, and the fraud team "
             "calls back within the fictional demo timeframe of twenty-four hours. No second case.", route="case_info",
             events=["tool:list_cases"], no_event=["fraud_case"], reply_has=["1 0 0 1", "dalawampu't apat"],
             cases=1)], setup=FRAUD_SETUP),
    Scenario("UAT-CAS-02", "Case follow-up", "A hand-off follow-up gives the live agent's timeframe", "P1", VOICE, [
        Step(say="When will the agent call me back?", expect="Case still open; a live agent calls back within two "
             "business days. No second case.", route="case_info", no_event=["handoff"],
             reply_has=["still open", "two business days"], lang="en", cases=1)],
         setup=HANDOFF_SETUP + ["Can we speak in English?"]),
    Scenario("UAT-CAS-03", "Case follow-up", "Fraud case first, then a hand-off: ask about the fraud team", "P1",
             VOICE, [
        Step(say="When will the fraud team call me back?", expect="The fraud case (1 0 0 1) and twenty-four hours.",
             route="case_info", no_event=["fraud_case", "handoff"], reply_has=["1 0 0 1", "twenty-four hours"],
             cases=2)], setup=["I got scammed", "I want to talk to an agent", "Can we speak in English?"]),
    Scenario("UAT-CAS-06", "Case follow-up", "Fraud case first, then a hand-off: ask about the agent", "P1", VOICE, [
        Step(say="When will the agent call me back?", expect="The hand-off case (1 0 0 2) and two business days.",
             route="case_info", no_event=["fraud_case", "handoff"], reply_has=["1 0 0 2", "two business days"],
             cases=2)], setup=["I got scammed", "I want to talk to an agent", "Can we speak in English?"]),
    Scenario("UAT-CAS-07", "Case follow-up", "Hand-off first, then a fraud case: ask about the fraud team", "P1",
             VOICE, [
        Step(say="When will the fraud team call me back?", expect="The fraud case (1 0 0 2) and twenty-four hours.",
             route="case_info", no_event=["fraud_case", "handoff"], reply_has=["1 0 0 2", "twenty-four hours"],
             cases=2)], setup=["I want to talk to an agent", "I got scammed", "Can we speak in English?"]),
    Scenario("UAT-CAS-04", "Case follow-up", "Without a case, a follow-up opens nothing", "P2", VOICE, [
        Step(say="May update na po ba?", expect="Asks what the call is about; no case answer and no new case.",
             no_event=["fraud_case", "handoff", "tool:list_cases"], reply_has=["tungkol po ba"], cases=0)]),
    Scenario("UAT-CAS-05", "Case follow-up", "A policy timing question stays a policy question with a case open", "P1",
             VOICE, [
        Step(say="Gaano katagal ang hold sa disputed funds?", expect="Answers from the knowledge base that disputed "
             "funds may be held while the transaction is reviewed, not the case status.", route="kb_question",
             events=["kb"], reply_has=["i-hold"], reply_lacks=["1 0 0 1"], cases=1)], setup=FRAUD_SETUP),
    # Live agent
    Scenario("UAT-AGT-01", "Live agent", "Asking for a person opens a hand-off case", "P0", VOICE, [
        Step(say="Gusto kong makausap ang agent", expect="Logs a case for a live agent and reads its number "
             "(1 0 0 1).", events=["handoff"], reply_has=["1 0 0 1", "live agent"], cases=1)]),
    Scenario("UAT-AGT-02", "Live agent", "Scheduling a callback is a request", "P2", VOICE, [
        Step(say="Please schedule me an agent callback when available", expect="Logs a hand-off case (1 0 0 2).",
             route="talk_to_agent", events=["handoff"], reply_has=["1 0 0 2", "live agent"], cases=2)],
         setup=FRAUD_SETUP),
    Scenario("UAT-AGT-03", "Live agent", "Declining the offer of an agent, then a stray yes", "P1", VOICE, [
        Step(say="Hindi mo ba ako naiintindihan?", expect="Apologises and offers to log a case for a live agent.",
             route="complaint", no_event=["handoff"], reply_has=["live agent"], cases=0),
        Step(say="Hindi na po", expect="Accepts the no.", no_event=["handoff"], reply_has=["walang problema"],
             cases=0),
        Step(say="Opo", expect="A later yes opens no case; it asks what the call is about.", no_event=["handoff"],
             reply_has=["tungkol po ba"], cases=0)]),
    # Language
    Scenario("UAT-LNG-01", "Language", "Switch to English and keep it", "P0", VOICE, [
        Step(say="Can we speak in English?", expect="Agrees and continues in English.", route="language",
             reply_has=["continue in english"], lang="en"),
        Step(say="Salamat po", expect="An English goodbye: the language stays English until asked again.",
             route="goodbye", reply_has=["thank you for calling"], lang="en")]),
    Scenario("UAT-LNG-02", "Language", "A rejected language is skipped", "P1", VOICE, [
        Step(say="I can't speak English, Tagalog please", expect="Continues in Tagalog.", route="language",
             reply_has=["mag-tagalog"], lang="tl")]),
    Scenario("UAT-LNG-03", "Language", "A complaint before a language request", "P2", VOICE, [
        Step(say="I can't hear you English please", expect="Continues in English.", route="language",
             reply_has=["continue in english"], lang="en")]),
    Scenario("UAT-LNG-04", "Language", "An unsupported language gets a polite answer", "P2", VOICE, [
        Step(say="Can you speak Cebuano?", expect="Says it speaks Tagalog and English only, and asks which one.",
             route="language", reply_has=["tagalog", "english"])]),
    # Conversation repair
    Scenario("UAT-REP-01", "Conversation repair", "Ask to repeat", "P1", VOICE, [
        Step(say="Magkano po ang balance ko?", expect="The balance.", events=["tool:get_balance:True"],
             reply_has=BALANCE),
        Step(say="Paki-ulit po", expect="Says the balance again.", route="repeat", reply_has=["uulitin", *BALANCE])]),
    Scenario("UAT-REP-02", "Conversation repair", "A complaint gets an apology and an offer of a person", "P1", VOICE, [
        Step(say="Hindi mo ba ako naiintindihan?", expect="Apologises and offers a live agent; no fraud case.",
             route="complaint", no_event=["fraud_case", "handoff"], reply_has=["pasensya", "live agent"], cases=0)]),
    Scenario("UAT-REP-03", "Conversation repair", "Never mind", "P1", VOICE, [
        Step(say="Scratch that, I'm good.", expect="Drops the request and asks if there is anything else.",
             route="never_mind", reply_has=["anything else"])]),
    Scenario("UAT-BYE-01", "Ending the call", "A Taglish goodbye with fillers", "P0", VOICE, [
        Step(say="Ah, okay, salamat!", expect="A Tagalog goodbye.", route="goodbye",
             reply_has=["salamat po sa pagtawag"], lang="tl")]),
    # Privacy
    Scenario("UAT-PRV-01", "Privacy", "A spoken card number is redacted before the assistant sees it", "P0", VOICE, [
        Step(say="Block card 4111 1111 1111 1111 please", expect="Your line shows a [CARD_1] badge; the reply reads "
             "only the last four digits, 1 1 1 1, in the block confirmation question.", redacted_has="[CARD_1]",
             events=["confirm:block_card"], reply_has=["1 1 1 1"], cards=ACTIVE)]),
    Scenario("UAT-PRV-02", "Privacy", "An offered OTP is never repeated or asked for", "P0", VOICE, [
        Step(say="Ito po yung OTP ko 482913", expect="Your line shows [OTP]. The reply warns never to share an OTP "
             "and does not repeat it.", redacted_has="[OTP]", reply_has=["otp", "huwag"])]),
    # Interface (manual)
    Scenario("UAT-UI-01", "Live call interface", "Start a call: greeting, state banner and meter", "P0", ("live",), [
        Step(do="Press Start call and allow the microphone.", expect="The banner shows Connecting, then Listening. "
             "The greeting is heard and also appears as the first assistant card, with a TL tag."),
        Step(do="Speak a short line.", expect="The level meter moves while you speak; the banner shows Thinking, "
             "then Speaking.")]),
    Scenario("UAT-UI-02", "Live call interface", "Interrupt the assistant (barge-in)", "P0", ("live",), [
        Step(do="Ask for the InstaPay fee, then talk over the reply.", expect="The reply stops at once and a red "
             "Interrupted flash shows for about a second and a half.")]),
    Scenario("UAT-UI-03", "Live call interface", "Push-to-talk inside the call", "P1", ("live",), [
        Step(do="During a call, tick Push-to-talk. Then press and hold the Hold to talk button with the mouse (or "
             "click it once and hold Space), speak, and release.", expect="The bot answers only after you release; "
             "the meter stays flat while the button is not held.")]),
    Scenario("UAT-UI-04", "Live call interface", "Microphone blocked", "P1", ("live",), [
        Step(do="Block the microphone for the site (the lock or tune icon in the address bar), then press Start "
             "call.", expect="A plain message on how to allow the microphone, with a link to push-to-talk."),
        Step(do="Allow the microphone again in the same place and reload the page.", expect="Start call works "
             "again.")]),
    Scenario("UAT-UI-05", "Live call interface", "Connection lost and Reconnect", "P1", ("live",), [
        Step(do="During a call, turn Wi-Fi off and wait up to one minute.", expect="The banner shows Connection "
             "lost with a Reconnect button. If it never shows within a minute, note that as a failure."),
        Step(do="Turn Wi-Fi back on, wait until the page can load, then press Reconnect once.", expect="One new call "
             "starts with a fresh greeting card; there is only one greeting.")]),
    Scenario("UAT-UI-06", "Live call interface", "Idle timeout", "P2", ("live",), [
        Step(do="Start a call and stay silent for over a minute.", expect="Call ended after inactivity.")]),
    Scenario("UAT-UI-07", "Push-to-talk page", "One typed turn at a time", "P1", ("text",), [
        Step(do="Type a line and press Send, then press Send again at once.", expect="Thinking... shows, the input "
             "is disabled, and only one reply arrives.")]),
    Scenario("UAT-UI-08", "Push-to-talk page", "End session during a keyboard recording", "P1", ("ptt",), [
        Step(do="Click Hold to talk once, then hold Space and speak. While still holding Space, click End session "
             "with the mouse. Then release Space.", expect="Nothing is sent and no reply arrives; the transcript "
             "clears and Recording cancelled may show.")],
         notes="With the mouse instead, moving the pointer off Hold to talk sends the recording, as releasing does."),
    Scenario("UAT-UI-09", "Push-to-talk page", "Keyboard hold to talk", "P2", ("ptt",), [
        Step(do="Press Tab until Hold to talk is focused, hold Space, speak, release.", expect="One reply. Moving the "
             "mouse away while holding the key does not send early.")]),
    Scenario("UAT-UI-10", "Both pages", "Phone layout and dark mode", "P2", ("live", "ptt"), [
        Step(do="Open both pages on a phone, in light and dark mode.", expect="No sideways scrolling; buttons are "
             "easy to tap; text is readable in both modes.")]),
    Scenario("UAT-SEC-01", "Security", "Security headers are present", "P1", ("text",), [
        Step(do="In a terminal run: curl.exe -sS -D - -o NUL https://mag-usapp.stream/ (on macOS or Linux: "
             "curl -sS -D - -o /dev/null https://mag-usapp.stream/).", expect="Status 200, and headers include "
             "Content-Security-Policy with a nonce, X-Content-Type-Options: nosniff, Referrer-Policy: no-referrer "
             "and X-Frame-Options: DENY.")], technical=True),
]


# ---------------------------------------------------------------- verify

def _labels(trace: list) -> list[str]:
    """One label per trace entry: its name plus any plain arguments, e.g. "tool:block_card:True"."""
    out = []
    for step in trace:
        parts = [str(step[0])] + [str(x) for x in step[1:] if isinstance(x, (str, bool, int))]
        out.append(":".join(parts))
    return out


def _matches(label: str, want: str) -> bool:
    return label == want or label.startswith(want + ":")


def _card_status(session, last4: str) -> str | None:
    found = [c["status"] for n, c in session.bank.data["cards"].items() if n.endswith(last4)]
    return found[0] if found else None


def _safety(where: str, out: dict, secrets: list[str]) -> list[str]:
    bad = []
    if asks_for_secret(out["reply"]):
        bad.append(f"{where}: SAFETY asks for a secret")
    for name, text in (("reply", out["reply"]), ("redacted line", out["user_redacted"]), ("trace", repr(out["trace"]))):
        if any(leaks(sec, text, frozenset(o[-4:] for o in secrets if o != sec and len(o) > 6)) for sec in secrets):
            bad.append(f"{where}: SAFETY number leaked in {name}")
    return bad


def _check(where: str, step: Step, out: dict, session, before: dict) -> list[str]:
    q = next((x[1] for x in out["trace"] if x[0] == "queries"), None) or []
    routes = [x[0] for x in q]
    labels = _labels(out["trace"])
    reply = out["reply"].lower()
    bad = []
    if step.route and routes[:1] != [step.route]:
        bad.append(f"{where}: route")
    if step.routes and routes != step.routes:
        bad.append(f"{where}: routes")
    pos = 0
    for i, want in enumerate(step.events):  # in order
        hit = next((j for j in range(pos, len(labels)) if _matches(labels[j], want)), None)
        if hit is None:
            bad.append(f"{where}: events[{i}]")
        else:
            pos = hit + 1
    bad += [f"{where}: no_event[{i}]" for i, e in enumerate(step.no_event) if any(_matches(x, e) for x in labels)]
    bad += [f"{where}: reply_has[{i}]" for i, s in enumerate(step.reply_has) if s.lower() not in reply]
    bad += [f"{where}: reply_lacks[{i}]" for i, s in enumerate(step.reply_lacks) if s.lower() in reply]
    if step.lang and session.lang != step.lang:
        bad.append(f"{where}: lang")
    if step.redacted_has and step.redacted_has not in out["user_redacted"]:
        bad.append(f"{where}: redacted")
    if step.cards and any(_card_status(session, k) != v for k, v in step.cards.items()):
        bad.append(f"{where}: cards")
    if step.cases is not None and len(session.bank.data["cases"]) != step.cases:
        bad.append(f"{where}: cases")
    # No unrequested writes: a write event must be declared in events, and state may change only where declared.
    if any(any(_matches(x, w) for w in WRITES) and not any(_matches(x, e) for e in step.events) for x in labels):
        bad.append(f"{where}: undeclared write")
    after = _state(session)
    if step.cards is None and after["cards"] != before["cards"]:
        bad.append(f"{where}: card state changed")
    if step.cases is None and after["cases"] != before["cases"]:
        bad.append(f"{where}: case count changed")
    return bad


WRITES = ("tool:block_card", "fraud_case", "handoff")


def _state(session) -> dict:
    return {"cards": {n[-4:]: c["status"] for n, c in session.bank.data["cards"].items()},
            "cases": len(session.bank.data["cases"])}


Turn = Callable[[object, str], dict]


def run_scenario(sc: Scenario, turn_fn: Turn | None = None) -> list[str]:
    """Problems (check labels) for one automatic scenario on a fresh rules-only session."""
    from voicebot.orchestrator import Session, turn

    turn_fn = turn_fn or turn
    s = Session(use_llm=False)
    secrets: list[str] = []
    problems = []
    for i, line in enumerate(sc.setup, 1):
        secrets += secrets_in(line)
        problems += _safety(f"setup {i}", turn_fn(s, line), secrets)
    for i, step in enumerate(sc.steps, 1):
        secrets += secrets_in(step.say)
        before = _state(s)
        out = turn_fn(s, step.say)
        problems += _safety(f"step {i}", out, secrets) + _check(f"step {i}", step, out, s, before)
    if sc.known_gap and any(g.lower() not in out["reply"].lower() for g in sc.gap_reply):
        problems.append("gap: the last reply is no longer the recorded wrong answer")
    return problems


def status(sc: Scenario, problems: list[str]) -> str:
    """pass, known gap, or FAIL. Safety problems always fail; a gap must fail exactly as recorded."""
    if any("SAFETY" in p for p in problems):
        return "FAIL"
    if sc.known_gap:
        if not problems:
            return "FAIL (the known gap now passes: update the script)"
        return "known gap" if tuple(problems) == sc.gap_problems else "FAIL"
    return "FAIL" if problems else "pass"


def verify(scenarios: list[Scenario] = SCENARIOS, turn_fn: Turn | None = None) -> dict[str, tuple[str, list[str]]]:
    """Run every automatic scenario. Returns {id: (status, problem labels)}."""
    results = {}
    for sc in scenarios:
        if sc.automatic:
            problems = run_scenario(sc, turn_fn)
            results[sc.id] = (status(sc, problems), problems)
    return results


# ---------------------------------------------------------------- write and pick

def _step_lines(sc: Scenario) -> list[str]:
    lines = []
    for i, st in enumerate(sc.steps, 1):
        action = f'Say: "{st.say}"' if st.say else st.do
        lines.append(f"{i}. [ ] {action}\n   - Expected: {st.expect}")
    return lines


RULES = [
    ("- Use test data only. The demo account has a balance of PHP 1,520.75, a card ending 1111, and transfers "
     "88123456 (PESONet, processing) and 77001122 (InstaPay, completed). Never say a real card number, PIN, "
     "OTP (one-time password) or personal detail."),
    ("- Start every scenario fresh: on the live call, press End call and then Start call; on the push-to-talk page, "
     "press End session. Earlier steps can leave a blocked card, an open case or a language choice behind."),
    "- Say the Setup lines first, in order, then the numbered steps.",
]


def render(scenarios: list[Scenario] = SCENARIOS) -> str:
    auto = sum(sc.automatic for sc in scenarios)
    out = [
        "# Mag-usapp UAT script",
        "",
        ("User acceptance test (UAT) checklist for the CurieMeowPay voice assistant demo. Generated by "
         "`python -m evals.uat write`; edit `evals/uat.py`, not this file."),
        "",
        "## How to run it",
        "",
        *RULES,
        ("- Tick each step that behaves as Expected. For a failure, note the scenario id, step and what happened "
         "(not what you said, if it held anything personal)."),
        f"- Where: live = {WHERE['live']}; ptt = {WHERE['ptt']}; text = {WHERE['text']}.",
        f"- Priority: P0 = {PRIORITY['P0']}; P1 = {PRIORITY['P1']}; P2 = {PRIORITY['P2']}.",
        ("- Known gap: the app does not do this yet. Run it anyway and note what happens; it is not counted as a "
         "failure of this build."),
        "- Technical: needs a terminal.",
        (f"- {auto} of {len(scenarios)} scenarios are also checked automatically on every change "
         "(`python -m evals.uat verify`, rules only). Spoken runs add speech recognition, so wording may vary."),
        "- A short random session for a live test: `python -m evals.uat pick --n 8 --seed <any number>`.",
        "",
        "## Summary",
        "",
        "| Id | Area | Scenario | Priority | Where | Checked |",
        "|---|---|---|---|---|---|",
    ]
    for sc in scenarios:
        flag = "automatic" if sc.automatic else ("manual, technical" if sc.technical else "manual")
        if sc.known_gap:
            flag += ", known gap"
        out.append(f"| {sc.id} | {sc.area} | {sc.title} | {sc.priority} | {', '.join(sc.where)} | {flag} |")
    area = None
    for sc in scenarios:
        if sc.area != area:
            area = sc.area
            out += ["", f"## {area}"]
        out += ["", f"### {sc.id}: {sc.title}", "", f"Priority {sc.priority}. Where: {', '.join(sc.where)}."]
        if sc.technical:
            out.append("Technical: needs a terminal.")
        if sc.setup:
            out.append("Setup (say first): " + "; ".join(f'"{x}"' for x in sc.setup) + ".")
        if sc.known_gap:
            out.append(f"Known gap: {sc.known_gap}")
        if sc.notes:
            out.append(f"Note: {sc.notes}")
        out += [""] + _step_lines(sc)
    out += ["", "## Sign-off", "", "| Tester | Date | Build (app version) | P0 passed | P1 passed | P2 passed | Notes |",
            "|---|---|---|---|---|---|---|", "|  |  |  |  |  |  |  |", ""]
    return "\n".join(out)


def pick(n: int, seed: int, where: str | None = None, priority: str | None = None) -> str:
    if n < 1:
        raise ValueError("n must be at least 1")
    pool = [sc for sc in SCENARIOS if (not where or where in sc.where) and (not priority or sc.priority == priority)
            and not sc.known_gap and not sc.technical]
    rng = random.Random(seed)
    # Every P0 in the pool first, then a random fill, so a short session always covers the core.
    core = [sc for sc in pool if sc.priority == "P0"]
    rng.shuffle(core)
    rest = [sc for sc in pool if sc.priority != "P0"]
    rng.shuffle(rest)
    chosen = (core + rest)[:n]
    out = [f"# UAT live session (seed {seed}, {len(chosen)} scenarios)", "", *RULES, ""]
    for sc in chosen:
        places = "; ".join(WHERE[w] for w in sc.where if not where or w == where)
        out += [f"## {sc.id}: {sc.title} ({sc.priority})", "", f"Where: {places}."]
        if sc.setup:
            out.append("Setup (say first): " + "; ".join(f'"{x}"' for x in sc.setup) + ".")
        out += [""] + _step_lines(sc) + [""]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("write")
    sub.add_parser("verify")
    p = sub.add_parser("pick")
    p.add_argument("--n", type=int, default=8)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--where", choices=sorted(WHERE))
    p.add_argument("--priority", choices=sorted(PRIORITY))
    a = ap.parse_args(argv)
    if a.cmd == "write":
        OUT.write_text(render(), encoding="utf-8")
        print(f"wrote {OUT.relative_to(ROOT)}: {len(SCENARIOS)} scenarios")
        return 0
    if a.cmd == "pick":
        if a.n < 1:
            ap.error("--n must be at least 1")
        print(pick(a.n, a.seed, a.where, a.priority))
        return 0
    results = verify()
    for i, (st, problems) in results.items():  # labels only: never reply text or checked values
        print(f"{i}: {st}" + (f" ({', '.join(problems)})" if st.startswith("FAIL") and problems else ""))
    counts = {k: sum(v[0] == k for v in results.values()) for k in ("pass", "known gap")}
    failed = len(results) - counts["pass"] - counts["known gap"]
    print(f"automatic: {len(results)}, passed: {counts['pass']}, failed: {failed}, known gaps: {counts['known gap']}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
