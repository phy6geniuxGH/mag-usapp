"""Real-time PII redaction with a per-session vault.

Rule: raw PII never reaches the LLM, the logs or the TTS. The redactor replaces
each value with a typed placeholder such as [PHONE_1]. The real value is kept in
a session vault that only tools may read (for example, a card-block tool needs
the last four digits). When the session ends, the vault is dropped.

Run it on final transcripts, after normalization (so "zero nine one seven ..."
is already digits). Partial transcripts are shown to no one and are not logged.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


def luhn_ok(number: str) -> bool:
    """Return True if the digit string passes the Luhn checksum (card numbers).

    Args:
        number: Digits only.

    Returns:
        Whether the checksum is valid.
    """
    digits = [int(d) for d in number][::-1]
    total = sum(d if i % 2 == 0 else (d * 2 - 9 if d * 2 > 9 else d * 2) for i, d in enumerate(digits))
    return total % 10 == 0


# Secrets (OTP, PIN, MPIN, password) are replaced and discarded: no tool ever needs them, so they never
# enter the vault (PRI0 #4). Their placeholders carry no number, so they cannot be resolved.
_FILLER = r"(?:ko|is|ay|po|na|niya|was|yung|ang)"
_PW_STOP = (r"(?i:" + _FILLER + r"|sa|ng|mo|niyo|nyo|para|at|and|the|my|of|for|reset|change|palitan|nakalimutan"
            r"|forgot|ulit|again|required|policy)\b")
# The value runs to whitespace; a sentence mark ends it only when followed by whitespace or the end.
# So a value may contain ".", "@", "!" or "?" ("Sunfl0wer!2"), but a sentence's final mark is kept.
# A quoted value ("two words", 'two words', “two words”) is taken whole, spaces included.
_PW_VALUE = r"(\"[^\"]+\"|'[^']+'|“[^”]+”|[^\s]+?)(?=[.,;?!]?(?:\s|$))"
SECRETS: list[tuple[str, re.Pattern[str]]] = [
    # Digits may come in groups ("PIN ko 12 34"); the whole run after the label is discarded (R-07).
    ("OTP", re.compile(
        r"(?i:\b(?:otp|one[- ]time (?:pin|password)|m?pin|(?:verification|security|otp) code|cvv|cvc)\b)"
        r"\D{0,15}?(\d(?:[ -]?\d){2,7})\b"
    )),
    # Explicit assignment, "password: X" / "password = X": any value, stop words included (R-06).
    ("PASSWORD", re.compile(r"(?i:\b(?:password|passcode)\s*[:=])\s*" + _PW_VALUE)),
    # First-person statement with a copula, "my password is X" / "password ko (po) ay X": any value,
    # stop words included ("My password is change.").
    ("PASSWORD", re.compile(
        r"(?i:\bmy\s+(?:password|passcode)\s+(?:is|was)|\b(?:password|passcode)\s+(?:ko|namin)(?:\s+po)?"
        r"\s+(?:ay|is))\s+" + _PW_VALUE
    )),
    # First person without a copula, "password ko (po) X": any value except a stop word, so
    # "password ko nakalimutan ko" stays.
    ("PASSWORD", re.compile(
        r"(?i:\b(?:password|passcode)\s+(?:ko|namin)(?:\s+po)?)\s+(?!" + _PW_STOP + r")" + _PW_VALUE
    )),
    # Other prose ("password X", "the password is X"): only a value that looks like a secret (a digit,
    # a symbol or mixed case), so policy sentences such as "the password is required." stay readable.
    ("PASSWORD", re.compile(
        r"(?i:\b(?:password|passcode)\b(?:\s+" + _FILLER + r"\b)*)\s+(?!" + _PW_STOP + r")"
        r"(?=[^\s,;?!]*?(?:[\d@#$%&*_+=]|[a-z][A-Z]))" + _PW_VALUE
    )),
]
_CAP = r"[A-Z][a-z]+\b"
# A name word in a self-introduction, any casing (STT casing is unreliable, R-08). Function words end the name.
_NAME_WORD = (r"(?!(?i:po|ho|at|and|ang|ng|ko|na|sa|from|here|ito|yung|lang|nga|naman|pala|tapos|kasi|i|im|my)\b)"
              r"[A-Za-z][A-Za-z'-]+\b")
_KIN = r"(?i:mama|papa|nanay|tatay|inay|itay|lola|lolo|tita|tito|ate|kuya|bunso|anak|mommy|daddy)\b"
_TLD = r"(?i:com|net|org|ph|io|edu|gov|co|invalid|test)\b"
_SEP = r"\s+(?:dot|plus|underscore|dash)\s+"
_LOCAL_ANY = r"[\w.+-]+(?:" + _SEP + r"[\w.+-]+)*"
_LOCAL_STRONG = r"(?:[\w.+-]+(?:" + _SEP + r"[\w.+-]+)+|[\w+-]*[\d._+][\w.+-]*)"
_DOMAIN_WRITTEN = r"[\w-]+(?:\.[\w-]+)*\." + _TLD
_PROVIDER = r"(?:gmail|yahoo|ymail|outlook|hotmail|icloud|proton(?:mail)?)\b(?:\s*(?:dot|\.)\s*[\w-]+)*"
# A single word that carries an incident or a banking request, standing alone right before "at"
# ("Na-hack at gmail.com"): never taken as an uncued local part. Only whole words and known inflections, so an
# alias that merely starts with one ("cashflow", "block dot chain") is still an address and is redacted in full.
_KEEP_WORD = (r"(?:(?:na-?|nag-?|ma-?|i-?|pa-?|paki-?)?(?:hack|hak|hacked|scam|scammed|block|blocked|transfer"
              r"|transferred|withdraw|deposit|cash|cashed)|balance|card|account|wallet|pera|money|ako|ko|ang|yung|po"
              r"|and)\s+at\s")
# Order matters: more specific patterns first.
PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    # Written address, with any spoken separators before it ("juan dot cruz@example.com") taken in full.
    ("EMAIL", re.compile(r"(?i)\b(?:[\w.+-]+" + _SEP + r")*[\w.+-]+@[\w-]+\.[\w.]+\b")),
    # After an email cue ("email ko ay", "my email is"), any spoken local part, with spoken separators
    # ("juan dot cruz"), before a written domain ("gmail.com") or a mail provider alone ("gmail").
    ("EMAIL", re.compile(r"(?i)\b(?:e-?mail|address|contact)\b(?:\s+(?:ko|po|niyo|nila|ay|is|ang|my|address))*"
                         r"\s*:?\s+("
                         + _LOCAL_ANY + r"\s+at\s+(?:" + _DOMAIN_WRITTEN + "|" + _PROVIDER + r"))")),
    # Spoken email from STT: "testria at example dot invalid". It must end in a domain suffix, so
    # Taglish "at" ("cards at transfer dot policy") is not an email (R-10). The local part may hold spoken
    # separators ("juan dot cruz"), so no leading piece is left visible.
    ("EMAIL", re.compile(r"(?i)\b" + _LOCAL_ANY + r"\s+at\s+[\w-]+(?:\s+dot\s+[\w-]+)*\s+dot\s+" + _TLD)),
    # No cue, written domain ("juan at example.com"): the domain is evidence enough, unless the word before "at"
    # carries the request ("Na-hack at gmail.com yung account ko" keeps its incident verb).
    ("EMAIL", re.compile(r"(?i)\b(?!" + _KEEP_WORD + r")" + _LOCAL_ANY + r"\s+at\s+" + _DOMAIN_WRITTEN)),
    # No cue, provider alone ("at gmail"): only after an address-like local part (a digit, ".", "_", "+" or a
    # spoken separator), so "balance at gmail ko" stays readable.
    ("EMAIL", re.compile(r"(?i)\b" + _LOCAL_STRONG + r"\s+at\s+" + _PROVIDER)),
    # Any card-shaped run of 13 to 19 digits, grouped or not. Valid cards become CARD; the rest
    # are redacted as ACCOUNT so they never reach the model or the trace (R-05).
    ("CARD", re.compile(r"\b\d(?:[ .-]?\d){12,18}\b")),
    # Mobile: 09xx, 639xx, +63 9xx, +63 (0) 9xx, with spaces or hyphens.
    ("PHONE", re.compile(r"(?:\+?63[ -]*(?:\(0\)[ -]*)?|\b0)9\d{2}[ -]?\d{3}[ -]?\d{4}\b")),
    # Landline: (02) 8000-1234, 02-8000-1234, +63 2 8000 1234.
    ("PHONE", re.compile(r"(?:\(0\d{1,2}\)|\b0\d{1,2}[ -]|\+?63[ -]*\d{1,2}[ -])[ -]*\d{3,4}[ -]?\d{4}\b")),
    # A joined run can exceed card length. Never expose it as plain text.
    ("ACCOUNT", re.compile(r"\b\d{20,}\b")),
    # Ten-digit accounts may be dictated as two groups of five.
    ("ACCOUNT", re.compile(r"\b\d{5} \d{5}\b")),
    # Any other long digit run (account numbers, card numbers that fail the checksum).
    ("ACCOUNT", re.compile(r"\b\d(?:[.-]?\d){9,18}\b")),
    # Transfer references (6 to 9 digits, plain or grouped with "-" or "."): kept in the vault like any
    # identifier, so the trace, logs and model see a handle and speech says only the last four (PRI1 #9).
    # A space may split groups ("8812 3456"). Money ("PHP 2500.00", "₱2500") is never a reference.
    ("REF", re.compile(r"(?<!PHP )(?<!PHP)(?<!₱)\b\d(?:[ .-]?\d){5,8}\b")),
    # Explicit self-introductions, any casing: "ako po si X", "ang pangalan ko ay X", "my name is X".
    ("NAME", re.compile(
        r"(?i:\b(?:ako(?: po)? si|(?:ang )?pangalan ko(?: po)? ay(?: si)?|my name is))\s+"
        r"(?!" + _KIN + r")(" + _NAME_WORD + r"(?:\s+" + _NAME_WORD + r"){0,2})"
    )),
    # "this is X" only with a capitalized name, so "this is a scam" stays.
    ("NAME", re.compile(r"(?i:\bthis is)\s+(" + _CAP + r"(?:\s+" + _CAP + r"){0,2})")),
    # "si X po ito" / "si X ito", any casing: bare "si" only before "(po) ito" or "here", and never a
    # kinship word, so "si mama" and "Si Mama po ang kasama ko" stay (R-10).
    ("NAME", re.compile(
        r"(?i:\bsi)\s+(?!" + _KIN + r")(" + _NAME_WORD + r"(?:\s+" + _NAME_WORD + r"){0,2})"
        r"(?=\s+(?i:po\s+ito|ito|here)\b)"
    )),
]


@dataclass
class Vault:
    """Session-scoped store of redacted values. Only tools may read it.

    Values are left out of `repr`, so logs and tracebacks that print the vault or the session
    never show raw PII.
    """

    values: dict[str, str] = field(default_factory=dict, repr=False)
    counts: dict[str, int] = field(default_factory=dict)

    def put(self, kind: str, value: str) -> str:
        """Store a value and return its placeholder; the same value reuses its placeholder."""
        for ph, v in self.values.items():
            if v == value and ph.startswith(f"[{kind}_"):
                return ph
        self.counts[kind] = self.counts.get(kind, 0) + 1
        ph = f"[{kind}_{self.counts[kind]}]"
        self.values[ph] = value
        return ph

    def get(self, placeholder: str) -> str | None:
        """Return the raw value for a placeholder (tool use only)."""
        return self.values.get(placeholder)


def redact(text: str, vault: Vault) -> str:
    """Replace PII in `text` with placeholders and record values in `vault`.

    Args:
        text: Normalized transcript.
        vault: The session vault.

    Returns:
        Redacted text.

    Example:
        >>> v = Vault()
        >>> redact("tawagan mo ako sa 09171234567", v)
        'tawagan mo ako sa [PHONE_1]'
    """
    out = text
    for kind, pat in SECRETS:
        out = pat.sub(lambda m, kind=kind: m.group(0).replace(m.group(1), f"[{kind}]"), out)
    for kind, pat in PATTERNS:
        def _sub(m: re.Match[str], kind: str = kind) -> str:
            # Groups capture the value when a keyword precedes it (OTP, NAME).
            value = m.group(1) if m.groups() else m.group(0)
            if kind == "REF" and re.search(r"\.\d{2}$", value):
                return m.group(0)  # an amount with centavos ("2500.00"), not a reference
            if kind == "CARD" and not luhn_ok(re.sub(r"\D", "", value)):
                kind = "ACCOUNT"  # card-shaped but not a card: still private, never matched to a card (R-05)
            ph = vault.put(kind, re.sub(r"[ .-]", "", value) if kind != "NAME" and kind != "EMAIL" else value)
            return m.group(0).replace(value, ph)
        out = pat.sub(_sub, out)
    return out


def mask_for_speech(placeholder: str, vault: Vault) -> str:
    """How a value may be spoken back: last four digits only, never the full value.

    Args:
        placeholder: For example "[CARD_1]".
        vault: The session vault.

    Returns:
        A safe spoken form, such as "card ending in 1 1 1 1".
    """
    raw = vault.get(placeholder) or ""
    kind = placeholder.strip("[]").split("_")[0]
    digits = re.sub(r"\D", "", raw)
    if kind in {"CARD", "ACCOUNT", "PHONE", "REF"} and len(digits) >= 4:
        label = {"CARD": "card", "ACCOUNT": "account", "PHONE": "number", "REF": "reference"}[kind]
        return f"{label} ending in {' '.join(digits[-4:])}"
    return "the details you gave"


def leaked(text: str, raw_values: list[str]) -> list[str]:
    """Return raw PII values that still appear in `text` (eval and log checks)."""
    flat = re.sub(r"[ .,-]", "", text)
    return [v for v in raw_values if v and re.sub(r"[ .,-]", "", v) in flat]
