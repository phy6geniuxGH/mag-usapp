"""Text normalization for Taglish speech-to-text output.

STT returns words such as "zero nine one seven" or "insta pay". Downstream steps
(PII redaction, intent detection, tools) need canonical text: digits as digits,
known product terms in one spelling, whitespace collapsed. Normalization runs on
final transcripts, before PII redaction, so spoken numbers are caught too.
"""

from __future__ import annotations

import re

DIGIT_WORDS: dict[str, str] = {
    # English
    "zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
    # Tagalog
    "wala": "0", "isa": "1", "dalawa": "2", "tatlo": "3", "apat": "4",
    "lima": "5", "anim": "6", "pito": "7", "walo": "8", "siyam": "9",
    # Spanish-derived, common in Taglish speech
    "uno": "1", "dos": "2", "tres": "3", "kwatro": "4", "singko": "5",
    "sais": "6", "siyete": "7", "otso": "8", "nuwebe": "9",
}
MULTIPLIERS: dict[str, int] = {"double": 2, "triple": 3}

TERM_FIXES: list[tuple[str, str]] = [
    (r"\binsta\s*pay\b", "InstaPay"),
    (r"\bpeso\s*net\b|\bpesonet\b", "PESONet"),
    (r"\bo\s*t\s*p\b", "OTP"),
    (r"\bp\s*i\s*n\b", "PIN"),
    (r"\bm\s*pin\b", "MPIN"),
]

_WORD = "|".join(DIGIT_WORDS)
_PART = rf"\b(?:\d+|(?:(?:double|triple)[ -])?(?:{_WORD}))\b"
_RUN = re.compile(rf"{_PART}(?:[ ,.!?-]+{_PART})*", re.IGNORECASE)
_IDENTIFIER = re.compile(r"\b(?:ref|reference|otp|m?pin|number|mobile|account|card|code)\b", re.IGNORECASE)
_SENTENCE = re.compile(r"([.!?]+ *)")
_GROUPS = re.compile(r"\b\d{1,4}(?: \d{1,4}){2,}\b")


def _join_digit_runs(match: re.Match[str], min_run: int) -> str:
    """Join a spoken run, including numeral fragments and pauses inside it."""
    raw = match.group()
    if match.string[match.end():match.end() + 1] == "@":
        return raw  # Preserve email local parts like five.1234.
    before = match.string[max(0, match.start() - 20):match.start()].lower().rstrip()
    after = match.string[match.end():match.end() + 20].lower().lstrip()
    identifier = bool(_IDENTIFIER.search(before))

    # Outside an identifier, require two spoken digits in the next sentence.
    # Normalize each side independently so an earlier number remains protected.
    pieces = _SENTENCE.split(raw)
    out = []
    start = 0
    for i in range(1, len(pieces), 2):
        following = re.split(r"[ ,-]+", pieces[i + 1].lower())
        if not identifier and sum(word in DIGIT_WORDS for word in following) < 2:
            out.append(_join_run("".join(pieces[start:i]), min_run, before, "", identifier))
            out.append(pieces[i])
            start = i + 1
            before = ""
    out.append(_join_run("".join(pieces[start:]), min_run, before, after, identifier))
    return "".join(out)


def _join_run(raw: str, min_run: int, before: str, after: str, identifier: bool) -> str:
    """Expand digit words inside a single candidate number."""
    parts = re.split(r"[ ,.!?-]+", raw.lower())
    words = sum(part in DIGIT_WORDS for part in parts)
    if not words:
        # Only merge three or more short groups separated by spaces.
        def join_groups(groups: re.Match[str]) -> str:
            digits = groups[0].replace(" ", "")
            return digits if len(digits) >= min_run else groups[0]

        return _GROUPS.sub(join_groups, raw)

    digits = []
    repeat = 1
    for part in parts:
        if part in MULTIPLIERS:
            repeat = MULTIPLIERS[part]
        else:
            digits.append(DIGIT_WORDS.get(part, part) * repeat)
            repeat = 1
    joined = "".join(digits)
    if len(joined) < min_run:
        return raw

    # A lone word beside an amount or in a name/count is ambiguous.
    if words == 1 and len(parts) == 2:
        if before.endswith(("\u20b1", "php")) or re.search(r"\b(?:si|named|name is)$", before):
            return raw
        if not identifier and re.match(r"(?:pesos?|times|beses|lang|na|moment|more)\b", after):
            return raw
    return joined


def normalize(text: str, min_digit_run: int = 4) -> str:
    """Normalize one final transcript.

    Args:
        text: Raw STT text.
        min_digit_run: Minimum length for spoken digit runs to become digits.

    Returns:
        Normalized text, safe to pass to PII redaction.

    Example:
        >>> normalize("ang number ko ay zero nine one seven one two three four five six seven")
        'ang number ko ay 09171234567'
    """
    t = re.sub(r"\s+", " ", text).strip()
    for pattern, repl in TERM_FIXES:
        t = re.sub(pattern, repl, t, flags=re.IGNORECASE)
    return _RUN.sub(lambda m: _join_digit_runs(m, min_digit_run), t)
