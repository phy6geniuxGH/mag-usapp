"""Turn orchestrator: one caller utterance in, one spoken reply out.

Order of operations per turn (each step is in the trace):
1. normalize the final transcript (spoken digits -> digits, product terms);
2. redact PII into the session vault (the LLM and logs see placeholders only);
3. scam precedence: a fraud incident anywhere in the whole turn clears any pending action,
   opens a fraud case and ends the turn, before any other tool runs (PRI0 #2);
4. if an action is waiting for confirmation, handle yes/no;
5. split into ordered queries (multi-intent);
6. run each query's handler (tools for customer facts, KB for policy);
7. join the answers and apply the voice response policy.

Handlers are plain functions; deterministic templates are the default and the LLM
is used only for grounded KB answers and for segments the rules cannot label.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from voicebot import llm, tools
from voicebot.kb import build_index, load_chunks, search
from voicebot.nlu import (
    AFFIRM,
    DENY,
    FILLERS,
    TAGALOG_MARKERS,
    Query,
    detect_intents,
    fraud_signal,
    prevention_advice,
    reply_language,
    requested_language,
    split_queries,
    unsupported_language,
)
from voicebot.normalize import normalize
from voicebot.pii import Vault, leaked, mask_for_speech, redact
from voicebot.respond import for_speech, is_safe, speak_digits

KB_DIR = Path(__file__).resolve().parents[2] / "data" / "kb"
# Hand-off offer answers: a refusal anywhere in the turn, or nothing but acceptance words after the yes.
DENY_ANSWER = re.compile(r"(?i)^\W*(hindi|no|huwag|wag|cancel|ayaw|ayoko)(\s+(na|po|naman|thanks|salamat))*\s*(?:[,.!;]+|$)")
REFUSAL = re.compile(r"(?i)\b(wag|huwag|ayaw|ayoko|ayokong|ayaw kong|hindi|hinding|di|muna|mamaya|later|not now|"
                     r"don'?t|do not|no|never|cancel|stop|keep it active)\b")
# Cancelling a pending question: a cancel word anywhere in the turn ("Ay huwag na muna pala",
# "Sige po, pero wag muna"), or a turn that opens with no/hindi. A cancel always wins over a yes (PRI0 #3).
CANCEL = re.compile(r"(?i)\b(wag|huwag|ayaw|ayoko(ng)?|ayaw kong?|cancel|never ?mind|never|hindi na|not now|don'?t|"
                    r"do not|later|mamaya|stop|keep it active)\b|^\W*(no|hindi)\b")
# A block request that is itself negated ("Please never block my card", "huwag niyo i-block") is never armed.
# Plain "hindi" counts only next to the block verb, so "hindi ko mahanap, paki-block" still blocks.
NEGATED_BLOCK = re.compile(r"(?i)\b(never|don'?t|do not|huwag|wag|ayoko(ng)?|ayaw( kong?)?)\b"
                           r"|\bhindi\s+(?:\S+\s+){0,2}(i-?|ipa-?|pa-?|paki-?)?block")
# After a yes, only these words may follow for the yes to count as consent to the destructive action.
CONFIRM_ONLY = re.compile(r"(?i)(?:(?:po|opo|oo|sige|please|yes|go|ahead|ok(?:ay)?|na|lang|tuloy|proceed|do it|"
                          r"agad|salamat|thanks?|thank you)[\s,.!]*)*")
RESTATE = re.compile(r"(?i)(?<![\w-])(?:(?:paki-?|i-?|ipa-?|pa-?)?block|niyo|nyo|ninyo|mo|ko|my|the|this|that|it"
                     r"|yung|ang|card|debit|credit|ending|in|sa|nagtatapos|now|na|po|agad|please|ahead|\d{4}"
                     r"|\[CARD_\d+\])(?![\w-])")
ABOUT_CARD = re.compile(r"(?i)\b(card|replacement|kapalit|block|i-?block)\b")
_PIECES = re.compile(r"(?i)[,.;!?]+|\s+(?:pero|tapos|but|and then)\s+")
PENDING_TTL_S = 120.0  # a question left unanswered this long is dropped; the next "opo" acts on nothing
ACCEPT_ONLY = re.compile(r"(?i)(?:(?:po|sige|please|yes|go|ok(?:ay)?|i-?log(?: na)?|log it|paki-?log|na|lang|"
                         r"salamat|thanks?|thank you)[\s,.!]*)*")

T = {  # reply templates: (Taglish, English). Wording approved in D10; never claims a live transfer (PRI1 #12).
    "balance": ("Ang balance niyo po sa CurieMeowPay ay {amt}.", "Your CurieMeowPay balance is {amt}."),
    "confirm_block": ("Hindi na po ito maibabalik kapag na-block. Sigurado po ba kayong i-block ang {card}?",
                      "Once blocked, this cannot be undone. Would you like me to permanently block the {card}?"),
    "blocked": ("Na-block na po ang {card}. Puwede po kayong mag-request ng kapalit sa CurieMeowPay app.",
                "Your {card} is now blocked. You can request a replacement in the CurieMeowPay app."),
    "block_cancel": ("Sige po, hindi ko na iba-block ang card niyo.", "Okay, I won't block your card."),
    "need_card": ("Aling card po ang gusto niyong i-block? Pakisabi lang po ang last four digits.",
                  "Which card should I block? Just say the last four digits."),
    "need_ref": ("Ano po ang reference number ng transfer niyo?", "What is the reference number for your transfer?"),
    "transfer": ("Ang {rail} transfer niyo po na {amt}, na may reference {ref}, ay {status}. {eta}",
                 "Your {rail} transfer of {amt}, reference {ref}, is {status}. {eta}"),
    "not_found": ("Pasensya na po, wala akong nakitang ganoong record sa account niyo.",
                  "Sorry, I couldn't find a matching record on your account."),
    "scam": (("Pasensya na po sa nangyari. Binuksan ko na po ang case {case}; kokontakin po kayo ng aming fraud team. "
              "Tandaan po, hindi kailanman hihingin ng CurieMeowPay ang OTP, PIN, o MPIN niyo."),
             ("I'm sorry this happened. I opened case {case}; our fraud team will contact you. "
              "Please remember, CurieMeowPay will never ask for your OTP, PIN, or MPIN.")),
    "agent": ("Binuksan ko na po ang case {case}; kokontakin po kayo ng isang live agent.",
              "I opened case {case}; a live agent will contact you."),
    # A question: the next "opo" opens a hand-off case (pending action "offer_handoff").
    "kb_none": (("Pasensya na po, wala po akong eksaktong impormasyon tungkol diyan. "
                 "Gusto niyo po bang magpa-log ng case para sa live agent?"),
                ("I'm sorry, I don't have the exact policy details for that. "
                 "Would you like me to log a case for a live agent?")),
    "handoff_declined": ("Sige po, walang problema.", "Okay, no problem."),
    # kb_none without a question (D10 fallback wording), used when another question takes the turn.
    "kb_none_statement": (("Pasensya na po, wala po akong eksaktong impormasyon tungkol diyan. "
                           "Sabihin lang po kung gusto niyong magpa-log ng case para sa live agent."),
                          ("I'm sorry, I don't have the exact policy details for that. "
                           "Just tell me if you'd like me to log a case for a live agent.")),
    "goodbye": ("Salamat po sa pagtawag sa CurieMeowPay! Ingat po kayo.", "Thank you for calling CurieMeowPay! Take care."),
    "unknown": ("Pasensya na po, hindi ko po malinaw na nakuha. Tungkol po ba ito sa balance, card, transfer, o iba pa?",
                "Sorry, I didn't quite catch that. Is this about your balance, card, transfer, or something else?"),
    # Live call: part of the caller's answer to a yes/no question was lost, so the question is asked again.
    "unclear": ("Pasensya na po, medyo naputol at hindi ko narinig nang buo ang sagot niyo.",
                "Sorry, I didn't catch all of that."),
    "ordinals": (["Una,", "Pangalawa,", "Pangatlo,", "Pang-apat,"], ["First,", "Second,", "Third,", "Fourth,"]),
    # Live-demo findings (2026-12-18): greeting, language switch, repeat, complaint and case questions.
    "greeting": ("Hello po! Ano pong maitutulong ko sa inyo?", "Hello! How can I help you today?"),
    "language_ok": ("Sige po, mag-Tagalog po tayo. Ano pong maitutulong ko sa inyo?",
                    "Sure, I'll continue in English. How can I help you today?"),
    "language_unsupported": ("Pasensya na po, Tagalog at English lang po ang kaya ko. Alin po ang mas gusto niyong gamitin?",
                             "Sorry, I only speak Tagalog and English. Which one would you prefer?"),
    "repeat": ("Pasensya na po. Uulitin ko po: {last}", "Sorry about that. Here it is again: {last}"),
    "repeat_none": ("Pasensya na po. Ano po ang maitutulong ko sa inyo?", "Sorry about that. How can I help you?"),
    "repeat_question": ("Pasensya na po, uulitin ko po.", "Sorry, let me ask again."),
    "never_mind": ("Sige po, pasensya na po sa abala. May iba pa po ba akong maitutulong?",
                   "Okay, sorry for the trouble. Is there anything else I can help with?"),
    # Questions: the next "opo" opens a hand-off case (pending action "offer_handoff").
    "complaint": ("Pasensya na po talaga sa abala. Gusto niyo po bang magpa-log ng case para sa live agent?",
                  "I'm sorry for the trouble. Would you like me to log a case for a live agent?"),
    "case_none": (("Wala pa po akong nabuksang case sa tawag na ito. "
                   "Gusto niyo po bang magpa-log ng case para sa live agent?"),
                  "I haven't opened a case on this call yet. Would you like me to log a case for a live agent?"),
    "case_not_found": (("Pasensya na po, hindi ko po mahanap ang case na iyan sa tawag na ito. "
                        "Gusto niyo po bang magpa-log ng case para sa live agent?"),
                       ("Sorry, I can't find that case on this call. "
                        "Would you like me to log a case for a live agent?")),
    # The same offers as statements, used when another question takes the turn.
    "complaint_statement": (("Pasensya na po talaga sa abala. "
                             "Sabihin lang po kung gusto niyong magpa-log ng case para sa live agent."),
                            "I'm sorry for the trouble. Just tell me if you'd like me to log a case for a live agent."),
    "case_none_statement": ("Wala pa po akong nabuksang case sa tawag na ito.", "I haven't opened a case on this call yet."),
    "case_not_found_statement": ("Pasensya na po, hindi ko po mahanap ang case na iyan sa tawag na ito.",
                                 "Sorry, I can't find that case on this call."),
    # The callback time is a fictional demo value per case kind (CASE_SLA), also in data/kb/security*.md.
    "case_status": ("Bukas pa po ang case {case}. Kokontakin po kayo ng {team} sa loob ng {sla}.",
                    "Case {case} is still open. {team} will contact you within {sla}."),
    "case_why": ("Binuksan ko po ang case {case} para {purpose}.", "I opened case {case} so {purpose}."),
}
CASE_SLA = {"fraud": ("fictional demo timeframe na dalawampu't apat na oras",
                      "a fictional demo timeframe of twenty-four hours"),
            "handoff": ("fictional demo timeframe na dalawang araw ng trabaho",
                        "a fictional demo timeframe of two business days")}
CASE_TEAM = {"fraud": ("aming fraud team", "Our fraud team"), "handoff": ("isang live agent", "A live agent")}
CASE_PURPOSE = {"fraud": ("ma-review ng aming fraud team ang nireport niyo at maprotektahan ang account niyo",
                          "our fraud team can review what you reported and protect your account"),
                "handoff": ("kontakin po kayo ng isang live agent", "a live agent can contact you")}
_WHY = re.compile(r"(?i)\b(bakit|why)\b")
FRAUD_TEAM_NAMED = re.compile(r"(?i)\bfraud\b")
AGENT_NAMED = re.compile(r"(?i)\b(agent|representative|operator|tao)\b")
CASE_FOLLOW_UP = re.compile(r"(?i)\b(katagal|matagal|how (long|soon)|resulta|results?|outcome|feedback|update|eta|"
                            r"malaman|malalaman|balikan|babalikan|makabalik|pabalik|callback|hear back|gets? back|"
                            r"kailan|kelan|when|tatawag|kokontak\w*|mangyayari|what happens|aabutin|hihintayin|"
                            r"ilang (oras|araw)|wait\b.{0,30}\b(hours?|days?|oras|araw|longer|update|callback))\b")
# "wait" alone is a pause ("Wait lang"), never a follow-up; it counts only with a time or update after it.
# Words a bare follow-up may contain besides the timing or result word ("Uh gano ka kaya katagal bago ko malaman
# ang resulta?", "How long until I know the result?"). Anything else names a subject of its own.
FOLLOW_UP_WORDS = {
    "gano", "gaano", "ganon", "ganong", "katagal", "kaya", "bago", "malaman", "malalaman", "resulta", "balikan",
    "babalikan", "makabalik", "kontakin", "kokontakin", "kailan", "o", "or", "at", "and", "tanong", "is", "it", "s",
    "how", "long", "until", "when", "will", "would", "i", "we", "know", "hear", "back", "result", "results",
    "does", "do", "take", "the", "my", "me", "you", "your", "from", "about", "before", "get", "be", "a", "to",
    "can", "niyo", "ninyo", "nyo", "ka", "kayo", "ako", "natin", "namin",
    # Callback and status words (refine_v2): "Kailan kaya sila tatawag pabalik sa akin?", "May update na po ba?"
    "matagal", "soon", "outcome", "feedback", "update", "eta", "pabalik", "callback", "call", "tatawag", "kokontak",
    "kelan", "mangyayari", "what", "happens", "next", "after", "this", "ito", "aabutin", "hihintayin", "wait",
    "need", "have", "ilang", "oras", "araw", "hours", "days", "longer", "isang", "linggo", "ngayon", "ngayong",
    "bukas", "resolve", "ma", "mag", "reply", "review", "imbestigasyon", "investigation", "someone", "gets",
    "expect", "any", "idea", "sila", "nila", "sa", "akin", "ng", "ang", "na", "pa", "mga", "para", "kung", "naging",
    "ano", "so", "may", "for", "an", "team", "ba", "bang", "po", "pwede", "puwede", "ko",
}
# A case question that names a case number, a vaulted reference or asks why: never merged with another one.
CASE_SPECIFIC = re.compile(r"(?i)\b\d{1,5}\b|\[(?:REF|ACCOUNT)_\d+\]|\b(FRD|HND|CMP)\b|\b(bakit|why)\b")
OTHER_TOPIC = re.compile(r"(?i)(cash[- ]?in|deposit|withdraw|cash[- ]?out|\bfees?\b|\bsingil\b|\blimit\b|\bcards?\b"
                         r"|\bsubscriptions?\b|\bhotline\b|\bbalance\b|\bpolicy\b)")
TRANSFER_WORD = re.compile(r"(?i)\b(transfer|pinadala|nagpadala|padala|dumating|pumasok|sent money|instapay|pesonet)\b")
# A KB question on one of these topics is answered only from a passage on that topic. Until the owner adds
# cash-in, subscription and contact facts, the bot says it has no details and offers a live agent, instead of
# answering a deposit question with the cash-out passage (live demo).
RAIL = re.compile(r"(?i)\b(instapay|pesonet)\b")
RAIL_ASPECT = re.compile(r"(?i)\b(fee|fees|singil|charge|bayad|magkano|how much|free|libre|katagal|how long|"
                         r"dumating|arrive|cut-?off)\b")
GENERAL_POLICY = re.compile(r"(?i)\b(hold|dispute[ds]?|pinagdududahan|limit|lock)\b")
KB_TOPICS = [
    re.compile(r"(?i)(cash[- ]?in|deposit)"),  # no leading \b: "magdeposit" is one word
    re.compile(r"(?i)\bsubscriptions?\b"),
    re.compile(r"(?i)\b(hotline|contact (number|details|info))\b"),
]
_LIMIT_QUERY = re.compile(r"(?i)\b(limits?|cap|maximum)\b")
_CASHOUT_QUERY = re.compile(r"(?i)\b(cash[- ]?out|withdraw\w*|atm|outlet)\b")
# Limit periods: a limit question naming a period must match a passage for that period (and a cash-out-only
# daily limit must not answer a general wallet daily limit question).
_LIMIT_PERIODS = [
    (re.compile(r"(?i)\b(daily|per day|a day|bawat araw|kada araw|araw[- ]?araw)\b"),
     re.compile(r"(?i)\b(per day|bawat araw|daily)\b"), True),
    (re.compile(r"(?i)\b(weekly|per week|a week|bawat linggo|kada linggo)\b"),
     re.compile(r"(?i)\b(per week|bawat linggo|weekly)\b"), False),
    (re.compile(r"(?i)\b(monthly|per month|a month|bawat buwan|kada buwan)\b"),
     re.compile(r"(?i)\b(per month|bawat buwan|monthly)\b"), False),
    (re.compile(r"(?i)\b(yearly|annual(?:ly)?|per year|a year|bawat taon|kada taon)\b"),
     re.compile(r"(?i)\b(per year|bawat taon|annual|yearly)\b"), False),
    (re.compile(r"(?i)\b(per[- ]?transaction|single[- ]?transaction|bawat transaksyon|kada transaksyon)\b"),
     re.compile(r"(?i)\blimit\b[^.,;]{0,30}\b(per transaction|bawat transaksyon)\b"
                r"|\b(per[- ]?transaction|bawat transaksyon)\s+limit\b"), False),
]


def _filter_limit_hits(query: str, hits: list) -> list:
    """Drop KB passages whose limit period or kind does not cover what `query` asks for."""
    kept = hits
    for q_pat, h_pat, check_cashout in _LIMIT_PERIODS:
        if q_pat.search(query):
            kept = [h for h in kept if h_pat.search(h.text) and (
                not check_cashout or not _CASHOUT_QUERY.search(h.text) or _CASHOUT_QUERY.search(query))]
    for rail in {r.lower() for r in RAIL.findall(query)}:
        kept = [h for h in kept if rail in h.text.lower() and _LIMIT_QUERY.search(h.text)]
    if _CASHOUT_QUERY.search(query):
        kept = [h for h in kept if _CASHOUT_QUERY.search(h.text) and _LIMIT_QUERY.search(h.text)]
    return kept
# Phrases about understanding, set aside before looking for a refusal (see _refuses).
COMPREHENSION = re.compile(
    r"(?i)\bhindi (?:po )?(?:mo|kita|ko)(?:\s+(?:po|ba|ako))*\s+\w*intindi\w*"
    r"|\b(?:i|you)\s+(?:don'?t|do not|didn'?t|did not|can'?t|cannot)\s+(?:understand|get (?:it|that)"
    r"|catch (?:it|that)|know how)\b")
# The model's no-answer marker in any case or spacing ("NO_ANSWER", "no answer", "No-Answer.").
_NO_ANSWER = re.compile(r"(?i)\bno[\s_-]*answer\b")


@dataclass
class Session:
    """Per-call state. `customer` comes from authentication, never from speech."""

    customer: str = "c1"
    bank: tools.Bank = field(default_factory=tools.Bank)
    vault: Vault = field(default_factory=Vault)
    pending: dict | None = None
    pending_at: float = 0.0  # monotonic time the pending question was last asked
    queue: list[Query] = field(default_factory=list)  # later requests from the same turn, asked one at a time
    lang: str = "tl"
    lang_locked: bool = False  # the caller asked for a language: keep it instead of mirroring each turn
    use_llm: bool = True
    turns: list[dict] = field(default_factory=list)
    last_reply: str = ""  # the last reply spoken, other than a repeat, so "pakiulit" never nests repeats


_INDEX: dict | None = None


def kb_index() -> dict:
    """Build the KB index once per process."""
    global _INDEX
    if _INDEX is None:
        _INDEX = build_index(load_chunks(KB_DIR))
    return _INDEX


def _security_warning(lang: str, trace: list) -> str:
    """Read the complete credential warning, including the second sentence, from the security guide."""
    for chunk in kb_index()["chunks"]:
        if chunk.lang == lang and chunk.doc_id in {"security", "security-tl"} and "MPIN" in chunk.text:
            trace.append(("kb", [f"{chunk.doc_id}@{chunk.version}"]))
            return chunk.text
    # Keep the safety instruction available even if the guide is missing.
    return ("Huwag kailanman ibahagi ang OTP, PIN o MPIN mo." if lang == "tl"
            else "Never share your OTP, PIN or MPIN.")


def say(key: str, lang: str, **kw: str) -> str:
    """Fill a template in the session language."""
    return T[key][0 if lang == "tl" else 1].format(**kw)


def _card_from(q: Query, s: Session) -> str | None:
    """Find the card this query names and return its vault handle, "NO_MATCH", or None.

    The tools layer resolves handles and checks ownership; this function never keeps a raw
    number. A full number is accepted only if it is one of this customer's cards (checked
    before any confirmation is offered); a long number that is not a valid card never matches.
    """
    ph = re.search(r"\[CARD_\d+\]", q.text)
    if ph:
        return ph.group(0) if tools.owns_card(s.bank, s.customer, ph.group(0), s.vault) else "NO_MATCH"
    if re.search(r"\[ACCOUNT_\d+\]", q.text):
        return "NO_MATCH"
    last4 = re.search(r"\b(\d{4})\b", q.text)
    if last4:
        mine = tools.card_handles(s.bank, s.customer, s.vault, last4=last4.group(1))
        return mine[0] if len(mine) == 1 else "NO_MATCH"
    return None


def _ask_again(pending: dict, s: Session) -> str:
    """The question that armed `pending`, asked again."""
    if pending["action"] == "block_card":
        return say("confirm_block", s.lang, card=mask_for_speech(pending["card"], s.vault))
    if pending["action"] == "offer_handoff" and pending.get("ask"):
        return say(pending["ask"], s.lang)
    return say({"need_card": "need_card", "need_ref": "need_ref"}.get(pending["action"], "kb_none"), s.lang)


def _consents(red: str, held: dict, s: Session) -> bool:
    """Whether the whole turn consents to the pending block, not only its first word.

    A clean yes ("Opo, sige na po", "Yes po, go ahead") or a yes that restates the same action
    ("Okay po, i-block niyo na yung 1111") consents. A question, another request, a hedge
    ("Opo, sandali lang") or a different card does not; the turn is then handled as a non-answer.
    """
    if not AFFIRM.search(red) or "?" in red:
        return False
    rest = AFFIRM.sub("", red).strip(" ,.!")
    if CONFIRM_ONLY.fullmatch(rest):
        return True
    if NEGATED_BLOCK.search(rest) or not re.search(r"(?i)(?<![\w])(?:paki-?|i-?|ipa-?|pa-?)?block\b", rest):
        return False  # an instruction in the present ("block", "i-block"), never a report ("blocked")
    if len(re.findall(r"\b\d{4}\b|\[CARD_\d+\]", rest)) > 1:
        return False  # two cards named: ambiguous, so ask again
    if re.search(r"(?i)\bblocked\b", rest):
        return False
    # An unconditional restatement only: once the block verb and card words are removed, nothing but
    # acceptance words may remain ("but wait", "tomorrow", "if I cannot find it" all withhold consent).
    leftover = " ".join(RESTATE.sub(" ", re.sub(r"[^\w\s\[\]-]", " ", rest)).split())
    if leftover and not CONFIRM_ONLY.fullmatch(leftover):
        return False
    named = _card_from(Query(rest, "block_card"), s)
    return named is None or named == held["card"]


def _queue_safe(q: Query, s: Session) -> Query:
    """A queued request keeps transfer references behind vault handles, never in plain text (PRI1 #9)."""
    return Query(re.sub(r"\b\d{6,12}\b", lambda m: s.vault.put("REF", m.group(0)), q.text), q.intent)


def _without_cancels(text: str) -> str:
    """Drop the pieces of a turn that cancel or refuse, keeping any separate request.

    "Ay wag na po, ibang concern pala, magkano na lang balance ko?" keeps the balance question;
    "hindi na pala po, wag niyo na i-block" keeps nothing, so a refused action is never armed.
    """
    return ", ".join(p.strip() for p in _PIECES.split(text) if p and p.strip() and not CANCEL.search(p))


def _refuses(red: str) -> bool:
    """Whether the turn refuses or cancels, once phrases about understanding are set aside.

    "Hindi ko po naintindihan" and "you don't know how to help" are not refusals; "Huwag na, pakiulit" and
    "No, you don't understand" are.
    """
    rest = COMPREHENSION.sub(" ", red)
    return bool(CANCEL.search(rest) or REFUSAL.search(rest) or DENY.search(rest))


def _offer(s: Session, key: str) -> str:
    """Ask whether to log a case for a live agent; a yes opens a hand-off case."""
    s.pending = {"action": "offer_handoff", "ask": key, "statement": f"{key}_statement"}
    return say(key, s.lang)


def _case_follow_up(q: Query) -> bool:
    """A bare timing or result question ("Gano ka kaya katagal bago ko malaman ang resulta?", "How long?").

    With a case open on this call it is about that case (live Session 3). It must name nothing else: once the
    timing and result words, fillers and function words are set aside, no word may be left, so "Gaano katagal
    ang hold sa disputed funds?" or "How long is the lock?" stay policy questions.
    """
    if q.intent not in (None, "kb_question") or not CASE_FOLLOW_UP.search(q.text):
        return False
    if OTHER_TOPIC.search(q.text) or TRANSFER_WORD.search(q.text):
        return False
    words = re.findall(r"[a-z]+", q.text.lower())
    return not [w for w in words if w not in FOLLOW_UP_WORDS and w not in TAGALOG_MARKERS and w not in FILLERS]


def _rule_queries(red: str, s: Session) -> list[Query]:
    """The turn's queries as the rules label them, with case follow-ups resolved (no model call)."""
    queries = split_queries(red) if red else []
    # The whole-turn check found no incident, so a scam topic word here is a safety question.
    queries = [Query(q.text, "kb_question") if q.intent == "report_scam" else q for q in queries]
    if not (any(_case_follow_up(q) for q in queries) and tools.list_cases(s.bank, s.customer)):
        return queries
    queries = [Query(q.text, "case_info") if _case_follow_up(q) else q for q in queries]
    merged: list[Query] = []
    for q in queries:
        # "yung case ticket ko, gaano katagal ...": one question, one answer. Two named cases, or a "why"
        # beside a timing question, stay separate requests with their own answers.
        if (merged and q.intent == "case_info" and merged[-1].intent == "case_info"
                and not any(CASE_SPECIFIC.search(x.text) for x in (merged[-1], q))):
            merged[-1] = Query(f"{merged[-1].text} {q.text}", "case_info")
        else:
            merged.append(q)
    return merged


def _case_info(q: Query, s: Session, trace: list) -> str:
    """Answer about a case this call opened: its number, why it was opened, or its status.

    A number the caller names (a 4-digit case number, or a vaulted reference) must be one of this call's
    cases; anything else is "not found". Every case stays open: the store has no status or callback time yet.
    """
    cases = tools.list_cases(s.bank, s.customer)
    # Every explicit number counts; only a 4-digit one can match a case, so "case 123" or "12345" is not found.
    named = {m.group(1) for m in re.finditer(r"\b(\d{1,5})\b", q.text)}
    named |= {re.sub(r"\D", "", s.vault.get(h) or "") for h in re.findall(r"\[(?:REF|ACCOUNT)_\d+\]", q.text)}
    # Any other identifier (a card, phone or email handle), a case prefix, or more than one number makes the
    # question about something specific; it is never answered with the latest case.
    other_id = re.search(r"\[(?!(?:REF|ACCOUNT)_)[A-Z]+_\d+\]", q.text)
    prefix = {m.group(1).upper() for m in re.finditer(r"(?i)\b(FRD|HND|CMP)\b", q.text)}
    trace.append(("tool", "list_cases", len(cases)))
    if named or other_id or prefix:
        found = [c for c in cases if c["id"].split("-")[1] in named
                 and (not prefix or prefix == {c["id"].split("-")[0]})]
        if len(named) != 1 or other_id or len(found) != 1:
            return _offer(s, "case_not_found")
        case = found[0]
    elif cases:
        # "When will the fraud team call me back?" with both kinds open: the latest case of the team named.
        # A team with no case of its kind is never answered with the other team's case.
        team = ("fraud" if FRAUD_TEAM_NAMED.search(q.text)
                else "handoff" if AGENT_NAMED.search(q.text) else None)
        mine = [c for c in cases if team is None or (c["kind"] == "fraud") == (team == "fraud")]
        if not mine:
            return _offer(s, "case_none")
        case = mine[-1]
    else:
        return _offer(s, "case_none")
    kind = "fraud" if case["kind"] == "fraud" else "handoff"
    i = 0 if s.lang == "tl" else 1
    number = speak_digits(case["id"].split("-")[1])
    if _WHY.search(q.text):
        return say("case_why", s.lang, case=number, purpose=CASE_PURPOSE[kind][i])
    return say("case_status", s.lang, case=number, team=CASE_TEAM[kind][i], sla=CASE_SLA[kind][i])


def handle(q: Query, s: Session, trace: list) -> str:
    """Run one query and return its reply text (before the speech policy)."""
    lang = s.lang
    if q.intent == "greeting":
        return say("greeting", lang)
    if q.intent == "language":
        asked = requested_language(q.text)
        if asked:  # a request with no recognised (or only a rejected) language changes nothing
            s.lang, s.lang_locked = asked, True
            trace.append(("language", s.lang))
            return say("language_ok", s.lang)
        if unsupported_language(q.text):
            trace.append(("language", "unsupported"))
            return say("language_unsupported", s.lang)
        trace.append(("language", s.lang))
        return say("language_ok", s.lang)
    if q.intent == "repeat":
        trace.append(("repeat", bool(s.last_reply)))
        return say("repeat", lang, last=s.last_reply) if s.last_reply else say("repeat_none", lang)
    if q.intent == "complaint":
        return _offer(s, "complaint")
    if q.intent == "never_mind":
        return say("never_mind", lang)
    if q.intent == "case_info":
        return _case_info(q, s, trace)
    if q.intent == "check_balance":
        r = tools.get_balance(s.bank, s.customer); trace.append(("tool", "get_balance", r["ok"]))
        return say("balance", lang, amt=f"PHP {r['balance']:,.2f}")
    if q.intent == "block_card":
        if NEGATED_BLOCK.search(q.text):
            trace.append(("negated_action", "block_card"))
            return say("block_cancel", lang)
        ph = _card_from(q, s)
        if ph is None:
            owned = tools.card_handles(s.bank, s.customer, s.vault, active_only=True)
            ph = owned[0] if len(owned) == 1 else None
        if ph is None:
            s.pending = {"action": "need_card"}
            return say("need_card", lang)
        if ph == "NO_MATCH":
            trace.append(("card_lookup", "no_match"))
            s.pending = {"action": "need_card"}
            return f'{say("not_found", lang)} {say("need_card", lang)}'
        s.pending = {"action": "block_card", "card": ph}  # a vault handle, never the raw number (PRI0 #4)
        trace.append(("confirm", "block_card"))
        return say("confirm_block", lang, card=mask_for_speech(ph, s.vault))
    if q.intent == "transfer_status":
        ref = re.search(r"\b(\d{6,12})\b", q.text)
        handle_ref = re.search(r"\[(?:REF|ACCOUNT)_\d+\]", q.text)  # references are vault handles (PRI1 #9)
        if not ref and not handle_ref and not TRANSFER_WORD.search(q.text) and tools.list_cases(s.bank, s.customer):
            # "Anong reference number?" right after a case was opened asks for the case number, not a transfer.
            return _case_info(q, s, trace)
        r = tools.transfer_status(s.bank, s.customer,
                                  ref.group(1) if ref else (s.vault.get(handle_ref.group(0)) if handle_ref else None))
        trace.append(("tool", "transfer_status", r.get("reason", "ok")))
        if not r["ok"]:
            s.pending = {"action": "need_ref"}  # no reference, or a wrong one: ask again (slot repair)
            if r["reason"] == "need_reference":
                return say("need_ref", lang)
            return f'{say("not_found", lang)} {say("need_ref", lang)}'
        status = {"processing": "pinoproseso pa" if lang == "tl" else "still processing",
                  "completed": "kumpleto na" if lang == "tl" else "completed"}[r["status"]]
        eta = "" if r["status"] == "completed" else (
            f"Inaasahan po itong darating sa {r['eta']}." if lang == "tl" else f"It should arrive by the {r['eta']}.")
        last4 = speak_digits(r["reference"][-4:])  # never the full reference in speech (PRI1 #9)
        return say("transfer", lang, rail=r["rail"], amt=f"PHP {r['amount']:,.2f}", ref=f"ending in {last4}",
                   status=status, eta=eta)
    if q.intent == "kb_question":
        if prevention_advice(q.text):
            return _security_warning(lang, trace)
        hits = search(kb_index(), q.text, k=3)
        trace.append(("kb", [f"{h.doc_id}@{h.version}" for h in hits]))
        for topic in (t for t in KB_TOPICS if t.search(q.text)):
            # A topic question uses only passages on that topic; with none, the bot says it has no details.
            on_topic = [h for h in hits if topic.search(h.text)]
            if len(on_topic) < len(hits):
                trace.append(("kb_off_topic", len(hits) - len(on_topic)))
            hits = on_topic
        if _LIMIT_QUERY.search(q.text) and hits:
            kept = _filter_limit_hits(q.text, hits)
            if len(kept) < len(hits):
                trace.append(("kb_off_topic", len(hits) - len(kept)))
            hits = kept
        if not hits:
            s.pending = {"action": "offer_handoff"}
            return say("kb_none", lang)
        rails = {r.lower() for r in RAIL.findall(q.text)}
        if len(rails) == 1 and RAIL_ASPECT.search(q.text) and not GENERAL_POLICY.search(q.text):
            # "Magkano ang PESONet?": that rail's passage first. Nothing is dropped, so dispute and limit
            # evidence stays available.
            rail = next(iter(rails))
            hits = sorted(hits, key=lambda h: rail not in h.text.lower())
        ans = llm.grounded_answer(q.text, [h.text for h in hits], lang) if s.use_llm else None
        trace.append(("llm", ans is not None))
        if ans is not None and _NO_ANSWER.search(ans):  # the passages do not answer it: offer a case, honestly
            trace.append(("kb_no_answer", True))
            s.pending = {"action": "offer_handoff"}
            return say("kb_none", lang)
        if ans is not None:
            ans = redact(normalize(ans), Vault())  # model output is checked like caller input: no raw identifiers
        if ans is None:  # extractive fallback: first sentence of the best passage in the caller's language
            best = next((h for h in hits if h.lang == lang), hits[0])
            ans = re.split(r"(?<=[.;])\s+", best.text)[0].rstrip(";")
            ans = ans if ans.endswith((".", "?", "!")) else ans + "."
        return ans
    if q.intent == "talk_to_agent":
        r = tools.open_case(s.bank, s.customer, "handoff", q.text); trace.append(("handoff", r["case_id"]))
        return say("agent", lang, case=speak_digits(r["case_id"].split("-")[1]))
    if q.intent == "goodbye":
        return say("goodbye", lang)
    return say("unknown", lang)


def turn(s: Session, transcript: str, incomplete: bool = False) -> dict:
    """Process one final transcript. Returns reply text, spoken text and a trace.

    `incomplete`: part of the caller's speech was lost (a failed or blank speech segment in the live call). Expiry,
    scam precedence and cancellation still apply to the words that were heard, but a yes is never taken as consent
    to a block or a hand-off: the question is asked again.
    """
    t0 = time.perf_counter()
    trace: list = []
    norm = normalize(transcript)
    red = redact(norm, s.vault)
    trace.append(("redacted", red))
    explicit = requested_language(red) if "language" in detect_intents(red) else None
    if explicit:  # "Check my balance in English": the named language holds until the caller asks for another
        s.lang, s.lang_locked = explicit, True
    elif not s.lang_locked:
        s.lang = reply_language(red, s.lang)
    replies: list[str] = []
    if s.pending and s.pending_at and time.monotonic() - s.pending_at > PENDING_TTL_S:
        trace.append(("pending_expired", s.pending["action"]))  # a stale question is never acted on
        s.pending = None
        s.queue.clear()

    # Model labels, one call per segment text per turn (reused after pending handling).
    labels: dict[str, str | None] = {}

    def model_label(text: str) -> str | None:
        if text not in labels:
            labels[text] = llm.classify(text)
        return labels[text]

    # Scam precedence (PRI0 #2): checked on the whole turn before any pending action or tool,
    # so "Oo, may unauthorized transfer" never confirms a block, and a signal in any segment wins.
    # With a pending action and more than a bare yes or no, the model sees the whole turn (with its
    # affirmation, for context) and any segment the rules cannot label, before the pending step, so
    # a model-detected incident is never preceded by the pending mutation (R-01).
    incident = fraud_signal(red)
    if not incident and "[OTP]" in red:
        # The redactor discards offered OTPs, PINs and MPINs under the same marker.
        # A disclosure is never consent, including when prefixed by a yes.
        s.pending = None
        s.queue.clear()
        trace.append(("credential_warning", True))
        return _finish(s, red, [_security_warning(s.lang, trace)], trace, t0)

    model_fraud = False
    if s.pending and s.use_llm and not incident and not prevention_advice(red):
        rest = AFFIRM.sub("", DENY.sub("", red)).strip(" ,.")
        if rest:
            model_fraud = model_label(red) == "report_scam" or any(
                model_label(q.text) == "report_scam" for q in split_queries(rest) if not q.intent)
    if model_fraud or incident:
        if s.pending:
            trace.append(("pending_cleared", s.pending["action"]))
        s.pending = None
        s.queue.clear()  # an older queued request never revives after a fraud report
        r = tools.open_case(s.bank, s.customer, "fraud", red); trace.append(("fraud_case", r["case_id"]))
        trace.append(("queries", [("report_scam", red)]))
        if model_fraud:
            trace.append(("model_fraud", True))
        return _finish(s, red, [say("scam", s.lang, case=speak_digits(r["case_id"].split("-")[1]))], trace, t0)

    # Confirmation lifecycle (PRI0 #3). The question asked last turn is answered (yes, no, slot value),
    # cancelled, asked again, or replaced by a new topic. It never silently survives a turn.
    held = s.pending
    reask: str | None = None  # set when the turn neither answers nor replaces the question
    # A repeat request or a complaint keeps the question open only when nothing else in the turn refuses or
    # cancels: "Hindi ko naintindihan" is about understanding, "Huwag na, pakiulit" is still a cancel (PRI0 #3).
    refuses = held is not None and _refuses(red)
    if held and not refuses and detect_intents(red) == ["repeat"] and not AFFIRM.search(red):
        # "Hindi ko po naintindihan" / "say that again" while a question is open: ask it again, keep it open.
        trace.append(("repeat_question", held["action"]))
        replies.append(say("repeat_question", s.lang))
        reask, red = _ask_again(held, s), ""
    elif (held and not refuses and held["action"] == "offer_handoff" and "complaint" in detect_intents(red)
          and not AFFIRM.search(red)):
        # "Hindi mo ba ako maintindihan?" after the hand-off offer is more frustration, not a "no": offer again.
        trace.append(("complaint_reoffer", held["action"]))
        reask, red = _offer(s, "complaint"), ""
    elif held and held["action"] != "offer_handoff" and CANCEL.search(red):
        trace.append(("pending_cancelled", held["action"]))
        replies.append(say("block_cancel" if held["action"] in {"block_card", "need_card"} else "handoff_declined",
                           s.lang))
        s.pending = None
        s.queue.clear()
        red = _without_cancels(red)  # a separate request in the same turn is still handled
    elif held and held["action"] == "block_card" and _consents(red, held, s) and incomplete:
        # A yes with part of the answer lost ("opo ... [lost] huwag na pala"): refuse the consent, ask again.
        trace.append(("incomplete_answer", held["action"]))
        replies.append(say("unclear", s.lang))
        reask, red = _ask_again(held, s), ""
    elif held and held["action"] == "block_card" and _consents(red, held, s):
        ph = held["card"]  # the tool resolves the handle and rechecks ownership
        r = tools.block_card(s.bank, s.customer, ph, vault=s.vault); trace.append(("tool", "block_card", r["ok"]))
        replies.append(say("blocked", s.lang, card=mask_for_speech(ph, s.vault)) if r["ok"] else say("not_found", s.lang))
        s.pending = None
        # The yes may restate the action ("Opo, i-block na po"); only a different request is handled.
        rest = AFFIRM.sub("", red).strip(" ,.!")
        red = ". ".join(q.text for q in split_queries(rest) if q.intent not in (None, "block_card")) if rest else ""
    elif s.pending and s.pending["action"] == "offer_handoff":
        # Answer to kb_none's "log a case for a live agent?". Only a clean yes opens a case. A refusal
        # anywhere ("Opo, pero wag muna") declines; a yes followed by a new request ("Okay, check my
        # balance") drops the offer and handles the request. The offer never outlives this turn.
        # Strip a denial only when it stands alone as the answer ("No, ...", "Hindi na po, ..."). A denial
        # that starts a sentence ("Huwag niyo i-block yung card ko") stays, so that clause is filtered out.
        rest = AFFIRM.sub("", DENY_ANSWER.sub("", red)).strip(" ,.!")
        if DENY.search(red) or REFUSAL.search(rest):
            replies.append(say("handoff_declined", s.lang))
            # Keep only clauses that are positive requests: "No, do not block my card" must not arm a
            # block, while "hindi na, pero check my balance" still answers the balance.
            # A complaint or repeat clause beside the refusal ("No, you're so slow") never re-asks the offer.
            keep = [q.text for q in split_queries(rest)
                    if q.intent and q.intent not in {"complaint", "repeat"} and not REFUSAL.search(q.text)]
            red = ". ".join(keep)
        elif AFFIRM.search(red) and ACCEPT_ONLY.fullmatch(rest) and incomplete:
            # A clean yes, but part of the answer was lost: open nothing, ask again (the refusal check ran first).
            trace.append(("incomplete_answer", held["action"]))
            replies.append(say("unclear", s.lang))
            reask, red = _ask_again(held, s), ""
        elif AFFIRM.search(red) and ACCEPT_ONLY.fullmatch(rest):
            r = tools.open_case(s.bank, s.customer, "handoff", "caller accepted a hand-off after kb_none")
            trace.append(("handoff", r["case_id"]))
            replies.append(say("agent", s.lang, case=speak_digits(r["case_id"].split("-")[1])))
            red = ""
        elif AFFIRM.search(red):
            red = rest  # a yes that carries a new request: handle the request, open nothing
        s.pending = held if reask else None  # only the incomplete-yes re-ask keeps the offer
    elif s.pending and s.pending["action"] == "need_ref" and re.search(r"\d{6,12}|\[(?:REF|ACCOUNT)_\d+\]", red):
        red = f"transfer {red}"
        s.pending = None
    elif s.pending and s.pending["action"] == "need_card" and re.search(r"\b\d{4}\b|\[CARD_\d+\]", red):
        red = f"block card {red}"
        s.pending = None
    elif held:
        intents = detect_intents(red)
        if (held["action"] == "block_card" and "kb_question" in intents and set(intents) <= {"block_card", "kb_question"}
                and ABOUT_CARD.search(red)):
            # A question about the action before confirming ("magkano ang replacement fee bago ko i-block?"):
            # answer it, then ask for the confirmation again.
            out = handle(Query(red, "kb_question"), s, trace)
            replies.append(say("kb_none_statement", s.lang) if s.pending is not held else out)
            s.pending = held
            reask, red = _ask_again(held, s), ""
        elif any(q.intent for q in _rule_queries(red, s)):  # a case follow-up is a new topic too
            trace.append(("pending_dropped", held["action"]))  # a new topic replaces the unanswered question
            s.pending = None
            s.queue.clear()
        else:
            reask, red = _ask_again(held, s), ""  # nothing recognised: ask the same question again

    queries = _rule_queries(red, s)
    queries = [q if q.intent or not s.use_llm else Query(q.text, model_label(q.text)) for q in queries]
    if any(q.intent not in (None, "greeting") for q in queries):  # "Hello, check my balance": just answer
        queries = [q for q in queries if q.intent != "greeting"]
    trace.append(("queries", [(q.intent, q.text) for q in queries]))

    if any(q.intent == "report_scam" for q in queries):  # the LLM labelled a segment the rules missed
        r = tools.open_case(s.bank, s.customer, "fraud", red); trace.append(("fraud_case", r["case_id"]))
        s.pending = None
        s.queue.clear()
        return _finish(s, red, [say("scam", s.lang, case=speak_digits(r["case_id"].split("-")[1]))], trace, t0)

    answered, asks = [], []  # asks: (reply, the pending action it arms)
    for q in queries:
        if not q.intent and replies:
            continue
        before = s.pending
        out = handle(q, s, trace)
        if s.pending is not before and s.pending:
            asks.append((out, s.pending, q))
        else:
            answered.append(out)
    # A request queued in an earlier turn is taken up once nothing else is being asked.
    while not asks and not reask and s.pending is None and s.queue:
        q = s.queue.pop(0)
        out = handle(q, s, trace)
        if s.pending:
            asks.append((out, s.pending, q))
        else:
            answered.append(out)
    # One question per turn, last. The first action question is asked and later action requests are
    # queued, so none is lost. A card or transfer prompt outranks the hand-off offer; a demoted offer
    # is spoken as a statement, so no question is left that the session could act on.
    actions = [a for a in asks if a[1]["action"] != "offer_handoff"]
    chosen = (actions or asks)[0] if asks else None
    if chosen:
        answered += [say(a[1].get("statement", "kb_none_statement"), s.lang)
                     for a in asks if a is not chosen and a[1]["action"] == "offer_handoff"]
        later = [_queue_safe(a[2], s) for a in actions if a is not chosen]
        if later:
            s.queue = later + s.queue
            trace.append(("queued", [q.intent for q in later]))
        s.pending = chosen[1]
    if len(answered) > 1:
        ords = T["ordinals"][0 if s.lang == "tl" else 1]
        answered = [f"{ords[min(i, len(ords) - 1)]} {a[0].lower()}{a[1:]}" for i, a in enumerate(answered)]
    replies += answered
    question = chosen[0] if chosen else reask
    if question:
        replies.append(question)
    return _finish(s, red, replies, trace, t0, question=question)


def _question_spoken(question: str, spoken: str) -> bool:
    """Whether the question sentence of `question` survived the speech policy into `spoken`."""
    q = next((p for p in re.split(r"(?<=[.?!])\s+", question) if p.endswith("?")), "")
    tail = " ".join(q.casefold().split()[-4:])
    return bool(tail) and tail in spoken.casefold()


def _finish(s: Session, red: str, replies: list[str], trace: list, t0: float, question: str | None = None) -> dict:
    """Apply the voice response policy and the safety check, then record the turn.

    A pending action is kept only if the question that armed it is actually spoken; the
    sentence cap can cut it, and an unheard question must not make the next "opo" act.
    """
    text = " ".join(replies)
    spoken = for_speech(text, max_sentences=4)
    # Outbound guard (PRI0 #5): no credential request, no placeholder and no raw vault value is spoken.
    raw = [v for v in s.vault.values.values() if re.search(r"\d{6,}|@", re.sub(r"[ -]", "", v))]
    if not is_safe(spoken) or re.search(r"(?i)\[[a-z]+_?\d*\]", spoken) or leaked(spoken, raw):
        spoken = say("kb_none", s.lang); trace.append(("blocked_unsafe_reply", True))
        s.pending = {"action": "offer_handoff"}  # the fallback asks a question; a yes must be honoured
    elif question and s.pending and not _question_spoken(question, spoken):
        trace.append(("pending_dropped", s.pending["action"])); s.pending = None
    if s.pending:
        s.pending_at = time.monotonic()
    if not any(step[0] == "repeat" for step in trace):
        s.last_reply = spoken
    # Show the whole redacted turn, not what is left after a yes or a cancel was consumed (the live page
    # showed an empty "You (redacted)" line when "Oo" confirmed a block).
    heard = next((step[1] for step in trace if step[0] == "redacted"), red)
    rec = {"user_redacted": heard, "reply": spoken, "trace": trace, "ms": round((time.perf_counter() - t0) * 1000, 1)}
    s.turns.append(rec)
    return rec
