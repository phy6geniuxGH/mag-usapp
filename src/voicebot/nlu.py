"""Intent detection and multi-query splitting for Taglish utterances.

One continuous utterance can hold several requests:
"check ko lang balance ko, tapos pakiblock na rin yung card ko".
`split_queries` cuts the utterance at connectors (tapos, and then, saka, also ...)
and at "at"/"and" only when both sides carry their own intent. Each segment gets
one intent; segments without an intent (for example a bare account number) are
merged into the segment before them as context.

The rules are the fast, explainable path. `voicebot.llm.classify` is the fallback
for segments the rules cannot label.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_UNSUPPORTED_LANG = (
    r"(?:cebuano|bisaya|binisaya|visayan|ilocano|ilokano|iloco|hiligaynon|ilonggo|kapampangan|pampango|"
    r"bikol|bicolano|waray|pangasinan|pangasinense|chavacano|maranao|tausug|maguindanao|"
    r"japanese|nihongo|chinese|mandarin|cantonese|fookien|hokkien|korean|spanish|espanyol|french|german|"
    r"arabic|indonesian|bahasa|malay|thai|vietnamese|italian|portuguese|russian)"
)
_ANY_LANG = rf"(?:english|tagalog|filipino|taglish|{_UNSUPPORTED_LANG})"

INTENT_PATTERNS: dict[str, list[str]] = {
    # Checked first: a scam report overrides every other request in the turn.
    "report_scam": [r"\bna-?scam\b", r"\bscam(med)?\b", r"\bna-?ha(c)?k\b", r"\bhacked\b", r"\bbudol\b",
                    r"\bhindi ako (yan|yun|ang nag)", r"\bunauthori[sz]ed\b", r"\bphishing\b",
                    r"\bmay kumuha\b", r"\bnanakawan\b"],
    "talk_to_agent": [r"\bagent\b", r"\boperator\b", r"\brepresentative\b", r"\b(human|tao)\b",
                      r"\bkausap(in)? (ng|ang) tao\b"],
    # A loss counts only when the card itself is the object: "nawala ko yung debit card ko", "naiwan ko sa taxi
    # yung card", "I lost my debit card"; never "nawala ang resibo ng card" or "I lost my phone not my card".
    "block_card": [r"\b(i-?|pa-?|paki-?|ipa-?)?block\b", r"\bnawala\w* (ang |yung )?card",
                   (r"\blost (?:my |the |our |a )?(?:(?:debit|credit|prepaid|virtual|physical|atm|"
                    r"curiemeowpay)\s+)?cards?\b"),
                   (r"\b(nawala|naiwala|naiwan|nahulog)(?:\s+(?:ko|po|namin))*(?:\s+sa\s+\w+){0,2}"
                    r"(?:\s+(?:ang|yung|ng|un|iyong|po|ko))*(?:\s+(?:debit|credit|prepaid|virtual|physical|atm))?"
                    r"\s+card\b"),
                   r"\bcard\b.*\b(nawala|ninakaw|stolen|lost)\b", r"\bfreeze\b",
                   r"\b(i-|pa-?|paki-?|ipa-?)lock\b.{0,30}\bcard\b"],  # "pa-lock ng card"; "the lock" stays a question
    "kb_question": [r"\bfee\b", r"\bsingil\b", r"\bcharge\b", r"\blimit\b", r"\bpaano\b", r"\bhow (do|can) i\b",
                    r"\bga?a?no(['’]?ng)?(\s+\w+){0,3}\s+katagal\b", r"\bhow long\b", r"\bpolicy\b", r"\bmagkano ang (bayad|fee)",
                    r"\b(mag[- ]?|pa[- ]?)?withdraw\b", r"\b(mag[- ]?|pa[- ]?)?cash[- ]?out\b",
                    r"\bkunin (ang |yung )?pera\b", r"\b(mag[- ]?)?labas ng pera\b",
                    # Cash-in, card products, subscriptions and contact channels are policy questions too.
                    r"\b(mag-?|nag-?|pa-?)?deposit\b", r"\b(mag-?|nag-?)?cash[- ]?in\b",
                    r"\b(debit|credit|prepaid|virtual|physical)\b.{0,20}\bcards?\b",
                    r"\bcards?\b.{0,30}\b(debit|credit|prepaid)\b", r"\bsubscriptions?\b",
                    r"\b(meron|may) (ba |po )*kayong (\w+ )?cards?\b", r"\b(debit or credit|credit or debit)\b",
                    r"\b(contact (details|number|info)|hotline)\b"],
    "transfer_status": [r"\btransfer\b", r"\b(pinadala|nagpadala|padala)\b", r"\bdumating\b", r"\bpumasok\b",
                        r"\bsent money\b", r"\bref(erence)?\b"],
    # A case or ticket this call opened, its status, or when the team calls back. It outranks transfer_status
    # only when no transfer is named, and kb_question only for callback questions (see detect_intents).
    "case_info": [r"(?<!in )\bcase\b", r"\bti[ck]?ket\b", r"\b(makabalik|babalikan|kokontakin|kontakin)\b",
                  r"\b(call me back|contact me|get back to me)\b"],
    "check_balance": [r"\bbalance\b", r"\bnatitira\b", r"\blaman\b", r"\bpera ko\b",
                      r"\bmagkano (pa )?(ang |yung )?(pera|natitira|laman)", r"\bhow much (money )?do i have\b"],
    # The caller is upset with this call ("you don't understand me", insults): apologise and offer a live agent.
    "complaint": [r"\bhindi mo (ba |po )?(ako )?\w*intindi\w*", r"\byou (don'?t|do not|can'?t|cannot) understand\b",
                  r"\bgalit na ako\b", r"\bnakakainis\b", r"\bhindi mo (binibigay|ibinibigay)\b", r"\bano ba (yan|yun)\b",
                  r"\b(slow|stupid|useless|dumb|bobo|tanga|walang kwenta)\b", r"\bdon'?t bother\b"],
    "language": [
        rf"\b(speak|talk|usap|reply|answer|sumagot|sagot|switch(?: to)?|use|gamitin|marunong)\b.{{0,30}}\b{_ANY_LANG}\b",
        rf"\b(in|sa) {_ANY_LANG}\b",
        rf"\bmag-?{_ANY_LANG}\b",
        rf"\b{_ANY_LANG} (please|na lang|po|lang|naman|instead)\b",
        rf"\b(pwede|puwede|can you|do you)\b.{{0,20}}\b{_UNSUPPORTED_LANG}\b",
    ],
    # The caller did not understand the last reply, or asks to hear it again.
    "repeat": [r"\bhindi (po )?(kita|ko)( po)? \w*intindi\w*", r"\b(paki-?ulit|ulitin|ano ulit|ano po ulit)\b",
               r"\b(say (that|it) again|repeat (that|it|please)|come again)\b",
               r"\bi (don'?t|do not|didn'?t|did not) (understand|get (it|that)|catch (it|that))\b",
               r"\bwhat do you mean\b", r"\bano(ng| ang)? ibig (mo(ng)? |niyo(ng)? )?sabihin\b"],
    "greeting": [r"^\W*(hello|hi|hey|helo|hallo)\b", r"\bgood (morning|afternoon|evening|day)\b",
                 r"\bmagandang (umaga|hapon|gabi|araw)\b", r"\bka?u?mustas?\b",
                 r"\b(can you hear me|are you there|naririnig mo ba ako|nandi?yan ka ba)\b"],
    # Giving up on the current request without ending the call ("ay huwag na nga lang", "never mind").
    # Only at the start of the turn, after at most a few fillers, so a later "wag na" inside a request is not one.
    "never_mind": [r"^\W*(?:(?:ay|ah|eh|teka|sige|okay|ok)\W+)*(huwag|wag) na\b(?!\s+(?:po\s+)?(?:i-|pa-|paki))",
                   (r"^\W*(?:(?:actually|oh|okay|ok|wait)\W+)*(never ?mind|forget (it|about it)|scratch that|"
                    r"disregard (that|it)|skip it)\b"),
                   r"^\W*(?:(?:ay|ah|eh|teka|sige|okay|ok)\W+)*(hindi na (po )?(pala )?kailangan|balewala na)\b",
                   r"^\W*cancel na (lang )?(po )?(yun|iyon|yan)\b",
                   r"^\W*(ay |ah )?(hayaan|kalimutan) mo na( lang)?( po)?\W*$"],
    "goodbye": [r"\bsalamat\b", r"\bthank(s| you)\b", r"\bbye\b", r"\bpaalam\b", r"\bi'?m done\b", r"\bi am done\b",
                r"\bthat'?s all\b", r"\bthat is all\b", r"^\W*(okay,? |ok,? )?(yun|iyon|yon) lang( po)?\W*$",
                r"^\W*(okay,? |ok,? )?wala na( po)?( akong| ako)?( iba| ibang tanong)?\W*$"],
}
LANGUAGE_TARGET = re.compile(r"(?i)\b(english|tagalog|filipino|taglish)\b")
UNSUPPORTED_LANGUAGE = re.compile(rf"(?i)\b{_UNSUPPORTED_LANG}\b")
SECRET = (r"\b(otp|one[- ]time (pin|password)|m?pin|password|passcode|cvv|cvc|card code|security code"
          r"|verification code)\b")
# Keyword cues: an incident word. Ignored when negated ("walang unauthorized transfer") or inside a
# general question with no first-person marker ("Is a hacked account covered?") (R-03).
FRAUD_KEYWORD = [re.compile(p, re.IGNORECASE) for p in (
    r"\bna-?scam\b", r"\bscammed\b", r"\bna-?ha(c)?k\b", r"\bhacked\b", r"\bbudol\b", r"\bunauthori[sz]ed\b",
)]
# Act cues: the caller reports something that happened to them. Any one of these is a fraud turn.
FRAUD_ACT = [re.compile(p, re.IGNORECASE) for p in (
    r"\bhindi (naman |po )*ako (yan|yun|ang nag)", r"\bnot me\b", r"\bi (did not|didn't) (make|send|authori[sz]e)\b",
    r"\bmay kumuha\b", r"\bnanakawan\b",
    r"\bmay nag-?log ?in\b", r"\bsomeone logged in\b",
    # Someone asked for a secret ("humihingi ng OTP", "ibigay ko raw ang MPIN", "asked for my CVV").
    r"\b(humihingi|hinihingi|hiningi|humingi|nanghihingi)\b.{0,40}" + SECRET,
    # Someone called or messaged about a secret ("May tumawag at hinihi yung OTP ko": STT cut the verb).
    r"\bmay (tumawag|nag-?text|nag-?message|nagme-?message|nag-?chat)\b.{0,40}" + SECRET,
    r"\bsomeone (called|texted|messaged)\b.{0,40}" + SECRET,
    r"\b(raw|daw)\b.{0,30}" + SECRET,
    r"\b(ask(ed|ing)? (me )?for|wants? my|requested)\b.{0,30}" + SECRET,
    # The caller already gave a secret away ("nabigay ko yung OTP").
    r"\b(nabigay|binigay|ibinigay|naibigay|gave|shared|told them)\b.{0,30}" + SECRET,
)]
# Money taken without a fraud word ("Someone drained my wallet", "naubos ang laman ng wallet ko") (R-04).
# Ignored when negated ("Nobody drained my account") or when the caller did it ("I emptied my wallet to pay
# rent", "naubos ko ang pambayad"). A purpose alone proves nothing ("someone drained my wallet, pambayad ko
# sana sa tuition" is still theft), so only an actor marker suppresses.
FRAUD_LOSS = [re.compile(p, re.IGNORECASE) for p in (
    r"\b(drained|emptied|wiped out)\b.{0,20}\b(wallet|account|balance|savings)\b",
    r"\b(naubos|nasimot|biglang nabawasan|nawala)\b.{0,25}\b(wallet|pera|laman|balance|account)\b",
    # Theft verbs only: "nakuha" and "took" also describe an expected receipt ("nakuha na ni Ana ang pera").
    r"\b(ninakaw|stole|stolen)\b.{0,25}\b(wallet|pera|laman|balance|account|money|savings)\b",
)]
# Impersonation: someone posed as the bank, an agent or the fraud team. A how-to question with no victim marker
# ("Paano malalaman kung nagpapanggap ang tumatawag?") is advice, not an incident.
FRAUD_IMPERSONATION = [re.compile(p, re.IGNORECASE) for p in (
    r"\b(nagpanggap|nagpapanggap|nagkunwari|pretend(ed|ing)? to be|claim(ed|ing)? to be|posing as|posed as)\b",
    (r"\b(tumawag|nag-?text|nag-?message|called|texted|messaged)\b.{0,40}\b(taga|from)\b.{0,20}"
     r"\b(fraud|curiemeowpay|bank|bangko)\b.{0,30}\b(daw|raw|kuno|supposedly|allegedly)\b"),
    r"\b(fake|pekeng|peke na)\s+(fraud|agent|curiemeowpay|bank|bangko)\b",
)]
_ADVICE = re.compile(r"(?i)\b(paano|how (do|can|should|would) (i|you|we)|tips?|ways? to|what if|paano kung|"
                     r"ano ang (dapat|gagawin)|what should)\b")
# Evidence that it happened, not a possessive alone: "protect my account" is still advice.
_VICTIM = re.compile(r"(?i)\b(sa akin|sakin|me|us|sa amin)\b|\b(otp|pin|mpin|password) ko\b"
                     r"|\b(nabigay|binigay|ibinigay|gave|shared|nakuha|kinuha|took|stole|ninakaw|nawala|lost)\b")
# A fake agent is a scam topic, not a request to talk to one ("Ano ang gagawin kung may pekeng agent?").
_FAKE_AGENT = re.compile(r"(?i)\b(fake|pekeng|peke na|scam|nagpapanggap na|nagpanggap na|pretending to be|"
                         r"posing as|claiming to be)\s+(?:an?\s+|na\s+)?(?:live\s+)?agent\b")
_SELF_ACTOR = re.compile(r"(?i)\b(i|ako|we|kami)\s+(?:[^\s,.;!?]+\s+)?$")
_SELF_AFTER = re.compile(r"(?i)^\S+\s+(ko|namin)\b")  # "naubos ko", "inubos namin"
FRAUD_INCIDENT = FRAUD_KEYWORD + FRAUD_ACT + FRAUD_LOSS
# A general question: no first-person marker and a policy word. "May unauthorized transfer ba sa
# account?" has neither and stays an incident.
_GENERAL = re.compile(r"(?i)\b(covered|policy|refund(ed)?|ever|usually|in general|what happens|what if|paano kung"
                      r"|ano ang (policy|patakaran)|patakaran)\b")
# Topic words: a fraud clause unless that clause only asks how to stay safe.
FRAUD_TOPIC = re.compile(r"(?i)\b(scam|phishing|fraud|manloloko)\b")
# Only a question about how to reach the fraud team ("Anong contact details ng fraud team?") is exempt; a
# report that names a fake "fraud team" or "fraud department" stays an incident.
_FRAUD_TEAM = re.compile(r"(?i)\bfraud\s+(?:team|department|dept|unit|hotline)\b")
_CONTACT_QUESTION = re.compile(
    r"(?i)\b(contact (details|number|info)|hotline|phone number|email address|numero|"
    r"paano (ko )?(sila |kayo )?(ma-?)?(contact|kontakin|tawagan|maabot)|"
    r"how (do|can) i (reach|contact|call))\b")
SAFETY_ADVICE = re.compile(
    r"(?i)\b(paano|how (do|can|should) i|tips?|ways? to)\b.{0,40}"
    r"\b(iwas|umiwas|makaiwas|makakaiwas|maii?wasan|avoid|protect|spot|ligtas|safe)"
)
_PREVENTION_TIPS = re.compile(
    r"(?i)\b(?:(?:phishing|scams?|fraud)\s+(?:prevention\s+)?tips?|tips? (?:on|against|for) (?:phishing|scams?|fraud))\b"
)


def prevention_advice(text: str) -> bool:
    """Recognize requests for scam prevention guidance, including short topic phrases."""
    return bool(_PREVENTION_TIPS.search(text) or (
        SAFETY_ADVICE.search(text) and re.search(r"(?i)\b(phishing|scams?|fraud|manloloko)\b", text)
    ))


# Clause boundaries: sentence marks, or a turn-taking conjunction.
_CLAUSE = re.compile(r"(?<=[.?!;])\s+|\s+(?:pero|tapos|but|and then)\s+", re.IGNORECASE)
_NEGATED = re.compile(r"(?i)\b(walang|wala|no|never|hindi|not|without|wasn't|isn't|nobody|no one|walang sinuman)\s+(?:[^\s,.;!?]+\s+){0,2}$")  # never across a comma
_FIRST_PERSON = re.compile(r"(?i)\b(i|me|my|mine|ko|ako|akin|namin|amin|kami)\b")


def _clause_incident(clause: str) -> bool:
    if any(p.search(clause) for p in FRAUD_ACT):
        return True
    if any(p.search(clause) for p in FRAUD_IMPERSONATION) and (_VICTIM.search(clause) or not _ADVICE.search(clause)):
        return True
    for p in FRAUD_LOSS:
        for m in p.finditer(clause):
            before = clause[:m.start()]
            if not (_NEGATED.search(before) or _SELF_ACTOR.search(before) or _SELF_AFTER.search(m.group(0))):
                return True
    general_q = (clause.rstrip().endswith("?") and not _FIRST_PERSON.search(clause)
                 and bool(_GENERAL.search(clause)))
    for p in FRAUD_KEYWORD + [FRAUD_TOPIC]:
        for m in p.finditer(clause):
            if general_q or _NEGATED.search(clause[:m.start()]):
                continue
            if p is FRAUD_TOPIC and prevention_advice(clause):
                continue
            if (p is FRAUD_TOPIC and _FRAUD_TEAM.match(clause, m.start()) and _CONTACT_QUESTION.search(clause)):
                continue  # asks how to reach the fraud team; any loss or deception cue was checked above
            if p is FRAUD_TOPIC and _case_status_question(clause, m.start()):
                continue  # asks about a fraud case already open; any new incident cue was checked above
            return True
    return False


# A status question about a case already open: "How many hours for fraud case 1001?", "Kailan tatawag ang fraud
# team?", "Please tell me when the agent will call", "When will the fraud team update me?". It is an allowlist:
# a timing word with a callback verb or a case number, or "status of case 1001". Any demand for money,
# deception, taking or request phrasing rules it out, so "the fraud team demanded money for a status update"
# stays an incident and "Have an agent call me when available" stays a request.
_FRAUD_CASE_REF = re.compile(r"(?i)\bfraud\s+(?:case|ti[ck]?ket|report)\b")
_CASE_NUMBER = re.compile(r"(?i)\b(?:case|ti[ck]?ket|report)\s*(?:number\s*|no\.?\s*|#\s*)?\d{3,}\b")
_STATUS_TIMING = re.compile(r"(?i)\b(kailan|kelan|when|how (long|soon|many (hours|days))|ga?a?no(ng)? katagal|"
                            r"ilang (oras|araw)|matagal pa)\b")
_CALLBACK_VERB = re.compile(r"(?i)\b(call\w*|tatawag|tumawag|tawagan|contact|kokontak\w*|kontakin|kokontakin|"
                            r"get back|gets back|balikan|babalikan|makabalik|hear back|reply|respond|sasagot|"
                            r"mag-?update|update (me|us|ako|kami)|send (me|us) (an )?update)\b")
_CASE_STATUS = re.compile(r"(?i)\bstatus\b.{0,30}\b(case|ti[ck]?ket)\s*\d{3,}|\b(case|ti[ck]?ket)\s*\d{3,}.{0,20}"
                          r"\bstatus\b|\bupdate (on|sa|about|tungkol sa) (my |ang |yung )?(fraud )?(case|ti[ck]?ket)"
                          r"\s*\d{3,}")
_MONEY_OR_DECEPTION = re.compile(
    r"(?i)\b(demand\w*|hingi\w*|hiningi|humingi|humihingi|hinihingi|nanghihingi|money|pera|cash|pay|paid|payment|"
    r"\w*bayad\w*|\w*singil\w*|fees?|pinadala|nagpadala|ipadala|pesos?|php|trick\w*|niloko|nilinlang|scam\w*|fake|"
    r"peke\w*|nagpanggap|nagpapanggap|pretend\w*|posing|threat\w*|asked|ask(ing)? for|kinuha|kumuha|took|"
    r"stole\w*|ninakaw|used|ginamit|otp|pin|mpin|password|cvv|link)\b")
# "report ko sa fraud team", "I want to report": the caller is reporting, not asking about a case.
_REPORTING = re.compile(r"(?i)\b(i-?report|report (ko|it|this)|(want|need) to report|mag-?report)\b")
_REQUESTING = re.compile(
    r"(?i)\b(talk|speak|makausap|kausapin|connect|ipasa|gusto|want|need|can i|pwede|puwede|paki\w*|"
    # A scheduling verb with its object ("schedule an agent callback"); the noun ("on the schedule") stays a question.
    r"(arrange|schedule|set up|book|request)\s+(?:(?:me|us)\s+)?(?:(?:an?|the|my)\s+)?(?:live\s+)?"
    r"(agent|callback|call|call-?back|someone|appointment)|i-schedule|pa-?schedule|"
    r"have (an? |the )?(agent|someone|fraud team)|ask (an? )?agent|pa-?tawag\w*|ipatawag|"
    r"(call|contact|tawagan) (me|ako|kami)( back)? (when|kapag|pag|once|as soon))\b"
    r"|^\W*(?:please\W+)?(call|contact|tawagan) (me|ako)\b")


def case_status_question(text: str) -> bool:
    """Whether `text` asks when an open case will be called back or updated, and nothing more."""
    if _MONEY_OR_DECEPTION.search(text) or _REPORTING.search(text) or _REQUESTING.search(text):
        return False
    if _CASE_STATUS.search(text):
        return True
    return bool(_STATUS_TIMING.search(text) and (_CALLBACK_VERB.search(text) or _CASE_NUMBER.search(text)))


def _case_status_question(clause: str, at: int) -> bool:
    """Whether the fraud word at `at` names the fraud team or a fraud case in a status question."""
    return bool((_FRAUD_CASE_REF.match(clause, at) or _FRAUD_TEAM.match(clause, at)) and case_status_question(clause))


def fraud_case_status(text: str) -> bool:
    """A status question about the fraud team or a fraud case anywhere in the turn."""
    return any(_case_status_question(text, m.start()) for m in FRAUD_TOPIC.finditer(text))

def fraud_signal(text: str) -> bool:
    """Decide whether a whole turn reports a fraud incident (scam precedence, PRI0 #2).

    Runs on the full redacted turn before splitting, so a signal in any clause wins. Each clause
    is judged on its own (R-02): a safety question in one clause does not hide an incident in
    another, a general safety question ("paano makaiwas sa phishing?") is not an incident, and
    negated or generic mentions ("walang unauthorized transfer") are not either (R-03).

    Args:
        text: Normalized, redacted utterance (one full turn).

    Returns:
        True if the turn must go to the fraud path before anything else.

    Example:
        >>> fraud_signal("May nag-message na ibigay ko raw ang MPIN"), fraud_signal("Paano makaiwas sa phishing?")
        (True, False)
    """
    return any(_clause_incident(c) for c in _CLAUSE.split(text) if c and c.strip())


AFFIRM = re.compile(r"(?i)^\W*(oo|opo|yes|yup|sige|tama|go|ok(ay)?|g)\b")
DENY = re.compile(r"(?i)^\W*(hindi|no|huwag|wag|cancel|ayaw)\b")

STRONG_SPLIT = re.compile(
    r"(?i)\s*(?:[.;?!]+|,?\s*\b(?:tapos|and then|at saka|atsaka|tsaka|saka|then|also|pati na rin|plus)\b)\s*"
)
SOFT_SPLIT = re.compile(r"(?i)\s*,\s*|\s+(?:at|and)\s+")

TAGALOG_MARKERS = {"ang", "ng", "ko", "po", "yung", "na", "sa", "mo", "ba", "lang", "naman", "pa", "ako",
                   "hindi", "paki", "tapos", "kasi", "rin", "din", "nga", "niyo", "ninyo", "opo", "sige",
                   # Common question and pronoun words, so "Okay, pwede ba akong mag-withdraw ngayon?" reads as
                   # Taglish. "may" is left out: it also starts English questions ("May I know ...").
                   "pwede", "puwede", "akong", "ngayon", "mag", "nag", "ano", "anong", "bakit", "saan", "kailan",
                   "meron", "wala", "kita", "ka", "ito", "yan", "yun", "nila", "kayo", "namin", "natin", "akin",
                   "gusto", "bang", "oo"}


@dataclass(frozen=True)
class Query:
    """One request inside an utterance."""

    text: str
    intent: str | None


_CUTOFF = re.compile(r"(?i)\bcut[- ]?off\b")
_TRANSFER_WORD = re.compile(r"(?i)\b(transfer|pinadala|nagpadala|padala|dumating|pumasok|sent money|instapay|pesonet)\b")
_CALLBACK = re.compile(r"(?i)\b(makabalik|babalikan|kokontakin|kontakin|call me back|contact me|get back to me)\b")
_CASE_NOUN = re.compile(r"(?i)(?<!in )\bcase\b|\bti[ck]?ket\b")
_TIMING = re.compile(r"(?i)\bkatagal\b|\bhow long\b|\bkailan\b|\bwhen\b")
_BLOCK_VERB = re.compile(r"(?i)\b(i-?|pa-?|paki-?|ipa-?)?block\b|\bfreeze\b|\b(i-|pa-?|paki-?|ipa-?)lock\b")
# A hypothetical ("What if I lost my card?") or a denied loss ("Hindi ko nawala yung card").
_HYPOTHETICAL_LOSS = re.compile(
    r"(?i)\b(what if|paano kung|kung sakali|in case|just in case|kapag|pag)\b"
    r"|\b(?:hindi|di|not|didn'?t|did not|never|wala(?:ng)?)\s+(?:\w+\s+){0,2}(?:nawala|naiwala|naiwan|nahulog|lost)\b")
# Rejecting a language, or being unable to speak it ("I can't speak English", "hindi ako marunong mag-English").
# Only a negation about the language itself counts: "not (in) English", "hindi Tagalog", "huwag sa English",
# "I can't speak English", "I don't want English", "hindi ako marunong mag-Tagalog". An unrelated complaint
# before a request ("I can't hear you English please") is not a rejection.
_NEGATED_LANGUAGE = re.compile(
    r"(?i)\b(?:(?:not|no|hindi|di|huwag|wag|ayaw|ayoko)(?:\s+(?:in|sa|ng|na))?"
    r"|(?:can'?t|cannot|can not|unable to|don'?t|do not|(?:hindi|di)(?:\s+(?:ako|po))+\s+marunong|hindi marunong)"
    r"(?:\s+(?:speak|talk|understand|want|use|know|like|prefer|read))?(?:\s+(?:in|sa|ng))?)"
    r"\s+(?:mag-?)?$")


def requested_language(text: str) -> str | None:
    """The language the caller asks for ("en" or "tl"), skipping one they reject or cannot speak.

    "Not in English, sa Tagalog na lang" and "I can't speak English, Tagalog please" ask for Tagalog. A negation
    reaches only the language right after it, never past an earlier language, so "not English Tagalog please"
    still asks for Tagalog. None when no language is asked for.
    """
    start = 0
    for m in LANGUAGE_TARGET.finditer(text):
        if not _NEGATED_LANGUAGE.search(text[start:m.start()]):
            return "en" if m.group(1).lower() == "english" else "tl"
        start = m.end()
    return None


def unsupported_language(text: str) -> bool:
    """True when `text` asks for an unsupported language (skipping any language the caller rejects)."""
    start = 0
    for m in UNSUPPORTED_LANGUAGE.finditer(text):
        if not _NEGATED_LANGUAGE.search(text[start:m.start()]):
            return True
        start = m.end()
    return False


_TRANSFER_STATUS_CUE = re.compile(
    r"(?i)\bref(erence)?\b|\[REF_\d+\]|\b\d{6,12}\b|\bstatus\b|\bpending\b"
    # Apostrophe optional and straight or curly: didn't, didn’t, didnt, did not.
    r"|\b(?:(?:has|have|did|was|were|is)(?:n['’]?t|\s+not)|not(?:\s+yet)?)"
    r"\s+(?:yet\s+)?(?:arrived?|received?|credited|posted)\b"
    r"|\bhindi\s+(?:(?:ko|po|namin|pa)\s+){1,3}(?:dumating|pumasok|natanggap|nakarating)\b"
    r"|\bwala\s+pa\b"
)


def detect_intents(text: str) -> list[str]:
    """Return every intent whose patterns match, in priority order."""
    hits = [name for name, pats in INTENT_PATTERNS.items() if any(re.search(p, text, re.IGNORECASE) for p in pats)]
    if not hits and prevention_advice(text):
        hits.append("kb_question")
    if "talk_to_agent" in hits and _FAKE_AGENT.search(text) and not re.search(
            r"(?i)\b(real|totoong|live)\s+(agent|tao)\b|\b(talk|speak|makausap|kausapin)\b", text):
        hits.remove("talk_to_agent")
    if "block_card" in hits and not _BLOCK_VERB.search(text) and _HYPOTHETICAL_LOSS.search(text):
        # "What if I lost my debit card?", "Hindi ko nawala yung card": a question or a denial, not a loss.
        hits.remove("block_card")
    if "talk_to_agent" in hits and case_status_question(text):
        # "How soon will an agent call about ticket 1001?", "Can you tell me when the agent will call?": a status
        # question about the hand-off case, never a request that opens another one.
        at = hits.index("talk_to_agent")
        hits.remove("talk_to_agent")
        if "case_info" in hits:
            hits.remove("case_info")
        hits.insert(at, "case_info")
    if "case_info" in hits and "transfer_status" in hits and not _TRANSFER_WORD.search(text):
        # "reference ticket para sa concern ko": a case question. "In case my transfer did not arrive" stays a
        # transfer question, because it names the transfer.
        hits.remove("case_info")
        hits.insert(hits.index("transfer_status"), "case_info")
    if "case_info" in hits and "kb_question" in hits and (
            _CALLBACK.search(text) or (_CASE_NOUN.search(text) and _TIMING.search(text))):
        # "Gaano katagal ang case 1002?": the timing of a named case is looked up in the case store.
        # "gaano katagal bago kayo makabalik": a callback question, not a policy one. Action intents keep priority.
        hits.remove("case_info")
        hits.insert(hits.index("kb_question"), "case_info")
    if "kb_question" not in hits and _CUTOFF.search(text) and not _TRANSFER_STATUS_CUE.search(text):
        idx = hits.index("transfer_status") if "transfer_status" in hits else len(hits)
        hits.insert(idx, "kb_question")
    if fraud_case_status(text):
        # "When will the fraud team update me?": the open fraud case answers it, before any other reading.
        hits = ["case_info"] + [h for h in hits if h not in ("case_info", "report_scam")]
    return hits


def first_intent(text: str) -> str | None:
    """Return the highest-priority intent in `text`, or None."""
    hits = detect_intents(text)
    return hits[0] if hits else None


def split_queries(text: str) -> list[Query]:
    """Split one utterance into ordered queries with intents.

    Args:
        text: Normalized, redacted utterance.

    Returns:
        Queries in the order spoken. Segments with no intent are merged into the
        previous query (or the next one, if they come first).

    Example:
        >>> [q.intent for q in split_queries("balance ko po, tapos pakiblock yung card ko")]
        ['check_balance', 'block_card']
    """
    pieces = [p for p in STRONG_SPLIT.split(text) if p and p.strip()]
    segments: list[str] = []
    for piece in pieces:
        atoms = [a for a in SOFT_SPLIT.split(piece) if a.strip()]
        # Commas and "at"/"and" split only between atoms that each carry an intent;
        # an atom without one ("yung card ko na [CARD_1]") stays attached to its neighbour.
        # A scam phrase often contains other trigger words ("may nag-transfer ng pera ko, hindi ako yan"),
        # so a piece with a scam signal is kept whole and handled as one scam report.
        if sum(first_intent(a) is not None for a in atoms) > 1 and first_intent(piece) != "report_scam":
            segments.extend(atoms)
        else:
            segments.append(piece)
    queries: list[Query] = []
    carry = ""
    for seg in (s.strip(" ,") for s in segments):
        intent = first_intent(seg)
        if intent is None:
            if queries:
                last = queries[-1]
                queries[-1] = Query(f"{last.text} {seg}".strip(), last.intent)
            else:
                carry = f"{carry} {seg}".strip()
            continue
        ref_pat = r"\b\d{6,12}\b|\[(?:REF|ACCOUNT)_\d+\]"
        if intent == "case_info":
            ref_pat += r"|\b\d{4}\b"  # "case 1001, at ng case 1002": two cases are two questions
        refs = (set(re.findall(ref_pat, queries[-1].text)), set(re.findall(ref_pat, seg))) if queries else ()
        distinct = bool(refs) and all(refs) and refs[0] != refs[1]  # two references are two requests
        if queries and queries[-1].intent == intent and intent != "kb_question" and not distinct:
            last = queries[-1]
            queries[-1] = Query(f"{last.text} {seg}", intent)  # same request said twice
            continue
        queries.append(Query(f"{carry} {seg}".strip(), intent))
        carry = ""
    if not queries:
        queries.append(Query(text.strip(), None))
    elif carry:
        queries[0] = Query(f"{carry} {queries[0].text}", queries[0].intent)
    return queries


def tagalog_share(text: str) -> float:
    """Share of tokens that are common Tagalog function words (a cheap language cue)."""
    words = re.findall(r"[a-z]+", text.lower())
    return sum(w in TAGALOG_MARKERS for w in words) / max(len(words), 1)


# Words that say nothing about the language ("Ah, okay, salamat!" is Tagalog, not English).
FILLERS = {"ah", "uh", "um", "umm", "oh", "eh", "okay", "ok", "sige", "yes", "no", "hello", "hi"}
# Any one of these decides Tagalog, however short the turn.
TAGALOG_DECIDERS = {"salamat", "po", "opo", "pwede", "puwede", "ba", "ko", "niyo", "yung", "ano", "paano", "gaano",
                    "gano"}


def reply_language(text: str, current: str = "en") -> str:
    """Mirror the caller's language, ignoring fillers.

    A Tagalog decider word, or a Tagalog marker share of at least 0.15, gives Taglish. A turn of two words or
    fewer (fillers aside) with neither keeps `current`, the call's language so far. Anything longer is English.
    """
    words = [w for w in re.findall(r"[a-z]+", text.lower()) if w not in FILLERS]
    if any(w in TAGALOG_DECIDERS for w in words):
        return "tl"
    if len(words) <= 2:
        return current
    return "tl" if sum(w in TAGALOG_MARKERS for w in words) / len(words) >= 0.15 else "en"
