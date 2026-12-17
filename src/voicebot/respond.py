"""Voice response policy: what the bot is allowed to say, and how it is spoken.

The LLM (or a template) writes the content; this module makes it fit for speech:
- at most N sentences, one question, no markdown, links or citations;
- money read as words ("one thousand five hundred twenty pesos and seventy-five centavos");
- reference numbers read digit by digit;
- no PII placeholders or raw values: masked forms only ("card ending in 1 1 1 1");
- a final safety check that blocks any reply asking for an OTP, PIN or password.
"""

from __future__ import annotations

import re

ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
        "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]

CREDENTIAL = re.compile(
    r"(?i)\b(otp|pin|mpin|password|passcode|one[- ]time|cvv|cvc|cvv2|security code|verification code"
    r"|expiry|expiration|exp date|card number|numero ng card)\b")
_CRED = CREDENTIAL.pattern[4:]
_REQUEST = (r"(?:send|give|share|type|enter|provide|say|tell|read|recite|spell|basahin|banggitin|confirm|verify|ibigay|sabihin|pakisabi|i-?type"
            r"|paki-?type|ilagay|i-?send|paki-?send|i-?confirm|kumpirmahin|i-?verify|ano|what|what's|i need|we need"
            r"|kailangan (?:ko|namin)|paste|input|key in|i-?paste|i-?input)")
_POLITE = r"(?:please|paki-?\w*)"


def _asks(words: str) -> re.Pattern[str]:
    """A request near a credential, verb first ("tell me your MPIN") or noun first ("Your PIN, please")."""
    return re.compile(r"(?i)\b" + words + r"\b\W+(?:\w+\W+){0,4}?" + _CRED
                      + r"|" + _CRED + r"\W+(?:\w+\W+){0,3}?" + words + r"\b")


ASKS_CREDENTIAL = _asks(r"(?:" + _REQUEST + r"|" + _POLITE + r")")
ASKS_STRONG = _asks(_REQUEST)  # inside a warning, "please" alone is politeness ("Please do not share your PIN")
# A warning about a credential ("hindi kailanman hihingin ang OTP", "never share your PIN"): a negation
# right before the verb, with no comma in between, so "Don't worry, just tell me your PIN" is not a warning.
WARNING = re.compile(
    r"(?i)\b(never|huwag|wag|hindi|don'?t|do not|not|won'?t|will not)\b"
    r"(\s+(?:ever|kailanman|po|na|kami|namin|we|i|will|natin))*\s+"  # only filler between, never "hesitate to"
    r"(ask|share|give|send|type|enter|provide|say|tell|request|hihingin|hingin|hihingi|ibigay|ibahagi|i-?type"
    r"|sabihin|i-?send)\b")


def number_words(n: int) -> str:
    """English words for 0 <= n < 1e9."""
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + ("-" + ONES[n % 10] if n % 10 else "")
    for size, name in ((1_000_000, "million"), (1_000, "thousand"), (100, "hundred")):
        if n >= size:
            head, rest = divmod(n, size)
            return f"{number_words(head)} {name}" + (f" {number_words(rest)}" if rest else "")
    return str(n)


def speak_amount(amount: float) -> str:
    """Read a peso amount aloud.

    Example:
        >>> speak_amount(1520.75)
        'one thousand five hundred twenty pesos and seventy-five centavos'
    """
    pesos = int(amount)
    cents = round((amount - pesos) * 100)
    out = f"{number_words(pesos)} peso{'s' if pesos != 1 else ''}"
    return out + (f" and {number_words(cents)} centavos" if cents else "")


def speak_digits(digits: str) -> str:
    """Read a reference number digit by digit, grouped in fours for the listener."""
    d = re.sub(r"\D", "", digits)
    return ", ".join(" ".join(d[i:i + 4]) for i in range(0, len(d), 4))


def for_speech(text: str, max_sentences: int = 3) -> str:
    """Make reply text safe and natural for TTS.

    Args:
        text: Reply content (may contain PHP amounts, markdown or placeholders).
        max_sentences: Hard cap on sentences spoken in one turn.

    Returns:
        Text ready for TTS.
    """
    t = re.sub(r"(?i)\[[a-z]+_?\d+\]|\[(?:otp|password)\]", "the details you gave", text)  # never speak a placeholder
    t = re.sub(r"[*_#`>]|\[(?:doc|source)[^\]]*\]|https?://\S+", "", t)
    t = re.sub(r"PHP\s?([\d,]+(?:\.\d{1,2})?)", lambda m: speak_amount(float(m.group(1).replace(",", ""))), t)
    t = re.sub(r"\s+", " ", t).strip()
    sentences = re.split(r"(?<=[.?!])\s+", t)
    questions = [s for s in sentences if s.endswith("?")]
    if questions:  # one question per turn, spoken last, so the caller answers what they just heard
        sentences = [s for s in sentences if not s.endswith("?")] + [questions[-1]]
    kept = sentences[:max_sentences]
    if questions and questions[-1] not in kept:  # the cap never drops the turn's question (PRI0 #3)
        kept = sentences[:max_sentences - 1] + [questions[-1]]
    return " ".join(kept)


def is_safe(reply: str) -> bool:
    """False if the reply asks the caller for a credential (warnings that mention it are fine).

    Each sentence is judged on its own. A sentence that names a credential is unsafe when it asks
    for it (a request verb or "ano"/"what" before it) or is a question, unless it is a warning.

    Example:
        >>> is_safe("Ano ang MPIN mo?"), is_safe("Hindi kailanman hihingin ang OTP niyo.")
        (False, True)
    """
    for sentence in re.split(r"(?<=[.?!])\s+", reply):
        if not CREDENTIAL.search(sentence):
            continue
        # The exemption covers only the negated verb itself: "Never share your PIN and please tell me
        # your MPIN" loses "Never share" and is still a request.
        rest = WARNING.sub(" ", sentence)
        asks = ASKS_STRONG if rest != sentence else ASKS_CREDENTIAL
        if asks.search(rest) or sentence.rstrip().endswith("?"):
            return False
    return True
