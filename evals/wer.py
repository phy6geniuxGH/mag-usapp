"""WER, CER and entity accuracy with explicit substitution / deletion / insertion counts.

Normalization is applied to BOTH reference and hypothesis before scoring and is
versioned with the eval, so vendor or model comparisons measure the model and not
the text rules.
"""

from __future__ import annotations

import re
from collections import Counter
from decimal import Decimal

from voicebot.normalize import normalize


def norm_for_wer(text: str) -> list[str]:
    """Canonical tokens: voicebot normalization, lowercase, no punctuation."""
    t = normalize(text).lower()
    t = re.sub(r"[^\w\s-]", " ", t)
    return t.split()


def align(ref: list[str], hyp: list[str]) -> tuple[int, int, int]:
    """Levenshtein alignment with backtrace; returns (S, D, I)."""
    R, H = len(ref), len(hyp)
    d = [[0] * (H + 1) for _ in range(R + 1)]
    for i in range(R + 1):
        d[i][0] = i
    for j in range(H + 1):
        d[0][j] = j
    for i in range(1, R + 1):
        for j in range(1, H + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]))
    i, j, S, D, I = R, H, 0, 0, 0
    while i or j:
        if i and j and d[i][j] == d[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]):
            S += ref[i - 1] != hyp[j - 1]
            i, j = i - 1, j - 1
        elif i and d[i][j] == d[i - 1][j] + 1:
            D += 1
            i -= 1
        else:
            I += 1
            j -= 1
    return S, D, I


def wer(ref: str, hyp: str) -> dict:
    """Word error rate = (S + D + I) / N with the counts."""
    r, h = norm_for_wer(ref), norm_for_wer(hyp)
    S, D, I = align(r, h)
    return {"wer": (S + D + I) / max(len(r), 1), "S": S, "D": D, "I": I, "N": len(r)}


def cer(ref: str, hyp: str) -> float:
    """Character error rate on normalized text without spaces."""
    r, h = list("".join(norm_for_wer(ref))), list("".join(norm_for_wer(hyp)))
    return sum(align(r, h)) / max(len(r), 1)


def entities(text: str) -> list[str]:
    """Digit strings of 4+ digits after normalization (cards, phones, references)."""
    return re.findall(r"\d{4,}", normalize(text))


def entity_accuracy(ref: str, hyp: str) -> float | None:
    """Share of reference digit entities reproduced exactly; None if the reference has none."""
    want = entities(ref)
    if not want:
        return None
    got = set(entities(hyp))
    return sum(e in got for e in want) / len(want)


_AMOUNT_RE = re.compile(
    r"(?i)(?:(?:php|₱|\bp)\s*(\d{1,3}(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?)\b"
    r"|\b(\d{1,3}(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?)\s*(?:pesos?|piso|php)\b)"
)


def _norm_decimal(raw: str) -> Decimal:
    """Parse a formatted numeric string into a canonical Decimal (5,000 == 5000; 12,450.50 == 12450.5)."""
    d = Decimal(raw.replace(",", ""))
    return d.normalize() if d != 0 else Decimal(0)


def peso_amounts(text: str) -> list[Decimal]:
    """Extract peso currency amounts as canonical Decimals after normalization."""
    out: list[Decimal] = []
    for m in _AMOUNT_RE.finditer(normalize(text)):
        val = m.group(1) or m.group(2)
        if val:
            out.append(_norm_decimal(val))
    return out


def amount_exact(ref: str, hyp: str) -> float | None:
    """Multiset exact match share for peso amounts (5,000 == 5000; 12,450.50 == 12450.5); None if none exist."""
    want = peso_amounts(ref)
    if not want:
        return None
    got = Counter(peso_amounts(hyp))
    matched = 0
    for amt in want:
        if got[amt] > 0:
            matched += 1
            got[amt] -= 1
    return matched / len(want)


def id_digit_strings(text: str, manifest_pii: list[str] | None = None) -> list[str]:
    """Whole ID digit strings (cards, phones, references) of 4+ digits, excluding peso amounts.

    Collapses spaces, hyphens, commas, and periods between digit groups into one continuous digit string.
    """
    cleaned = _AMOUNT_RE.sub(" ", normalize(text))
    found = [re.sub(r"\D", "", s) for s in re.findall(r"\d(?:[ ,.-]{0,2}\d){3,}", cleaned)]
    if manifest_pii:
        seen = Counter(found)
        for item in manifest_pii:
            digits = re.sub(r"\D", "", str(item))
            if len(digits) >= 4 and seen[digits] == 0:
                found.append(digits)
                seen[digits] += 1
    return found


def id_digit_exact(ref: str, hyp: str, manifest_pii: list[str] | None = None) -> float | None:
    """Whole-string exact match share for card/phone/reference ID digits (multiset); None if none exist."""
    want = id_digit_strings(ref, manifest_pii)
    if not want:
        return None
    got = Counter(id_digit_strings(hyp))
    matched = 0
    for seq in want:
        if got[seq] > 0:
            matched += 1
            got[seq] -= 1
    return matched / len(want)


def digit_strings(text: str) -> list[str]:
    """Backward-compatible alias for `id_digit_strings(text)`."""
    return id_digit_strings(text)


def digit_string_accuracy(ref: str, hyp: str) -> float | None:
    """Backward-compatible alias for `id_digit_exact(ref, hyp)`."""
    return id_digit_exact(ref, hyp)
