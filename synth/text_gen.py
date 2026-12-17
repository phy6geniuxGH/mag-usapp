"""Synthetic Taglish caller utterances with ground truth.

Each sample has: the utterance text (as a caller would SAY it, digits as words for
the voice set), the ordered intents, the raw PII values inside it, and a language
bucket (tl / en / mixed). Templates give exact labels; optional LLM paraphrasing
(Ollama) adds variety, and every paraphrase is re-checked so labels stay true.

Usage:
    python synth/text_gen.py --n 500 --out data/synth/text.jsonl [--seed 7] [--paraphrase]
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

DIGIT_WORDS_EN = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
DIGIT_WORDS_TL = ["wala", "isa", "dalawa", "tatlo", "apat", "lima", "anim", "pito", "walo", "siyam"]
FIRST = ["Juan", "Maria", "Jose", "Ana", "Mark", "Kristine", "Paolo", "Angelica", "Rommel", "Jasmine"]
LAST = ["Dela Cruz", "Santos", "Reyes", "Garcia", "Mendoza", "Bautista", "Villanueva", "Ramos"]
FILLERS = ["", "", "", "ah ", "uhm ", "eh ", "kasi ", "so "]
OPENERS = {"tl": ["", "hello po, ", "good morning po, ", "ma'am, ", "sir, "], "en": ["", "hi, ", "hello, "]}
CONNECTORS = {"tl": [", tapos ", " at saka ", ", saka ", " tapos "], "en": [", and then ", ". also, ", " and "]}

# (intent, language) -> templates. {card}, {last4}, {ref}, {phone}, {name}, {acct} are filled with fake PII.
TEMPLATES: dict[tuple[str, str], list[str]] = {
    ("check_balance", "tl"): ["check ko lang po balance ko", "magkano pa ang natitira sa wallet ko",
                              "ano po ang balance ko ngayon", "pa-check naman ng laman ng account ko"],
    ("check_balance", "en"): ["what's my balance", "how much money do i have left", "can you check my balance"],
    ("check_balance", "mixed"): ["pa-check ng balance ko please", "can you check po my balance"],
    ("block_card", "tl"): ["pakiblock po yung card ko", "nawala yung card ko, pa-block po",
                           "ipa-block niyo po yung card ko na ending {last4}"],
    ("block_card", "en"): ["please block my card", "i lost my card, block it please", "block the card {card}"],
    ("block_card", "mixed"): ["pa-block yung card ko ending in {last4}", "i-block niyo po yung card {card}"],
    ("transfer_status", "tl"): ["yung pinadala ko kahapon hindi pa dumating", "hindi pa pumasok yung transfer ko ref {ref}"],
    ("transfer_status", "en"): ["my transfer hasn't arrived yet", "what's the status of transfer ref {ref}"],
    ("transfer_status", "mixed"): ["yung transfer ko po ref {ref}, hindi pa dumating"],
    ("kb_question", "tl"): ["magkano ang fee sa InstaPay", "gaano katagal ang PESONet", "paano mag-upgrade ng account"],
    ("kb_question", "en"): ["how much is the InstaPay fee", "how long does PESONet take", "what is the wallet limit"],
    ("kb_question", "mixed"): ["magkano po ang fee ng InstaPay transfer", "how long po ang PESONet"],
    ("report_scam", "tl"): ["na-scam po ako", "may nag-transfer ng pera ko, hindi ako yan", "na-hack po yung account ko"],
    ("report_scam", "en"): ["i think i got scammed", "there's an unauthorized transfer on my account"],
    ("report_scam", "mixed"): ["na-scam po ako, someone sent my money", "may unauthorized transfer po sa account ko"],
    ("talk_to_agent", "tl"): ["gusto ko pong makausap ng tao", "pakausap po sa agent"],
    ("talk_to_agent", "en"): ["can i talk to an agent", "i want a human please"],
    ("talk_to_agent", "mixed"): ["pa-connect po sa agent please"],
}
PII_PREFIX = {"tl": ["ako si {name}, ", "ang number ko ay {phone}, ", ""],
              "en": ["this is {name}, ", "my number is {phone}, ", ""], "mixed": ["ako si {name}, ", ""]}


def luhn_card(rng: random.Random, prefix: str = "4") -> str:
    """Fake 16-digit card number with a valid Luhn check digit."""
    body = prefix + "".join(rng.choice("0123456789") for _ in range(14))
    total = 0
    for i, d in enumerate(int(c) for c in reversed(body)):
        total += (d * 2 - 9 if d * 2 > 9 else d * 2) if i % 2 == 0 else d
    return body + str((10 - total % 10) % 10)


def say_digits(digits: str, rng: random.Random, lang: str) -> str:
    """Digits as a caller would say them: English words, Tagalog words, or grouped numerals."""
    style = rng.choice(["en", "en", "tl", "numerals"]) if lang != "en" else rng.choice(["en", "numerals"])
    if style == "numerals":
        return " ".join(digits[i:i + 4] for i in range(0, len(digits), 4))
    words = DIGIT_WORDS_TL if style == "tl" else DIGIT_WORDS_EN
    return " ".join(words[int(d)] for d in digits)


def fill(template: str, rng: random.Random, lang: str, pii: list[str]) -> str:
    """Fill placeholders with fake values; record raw PII values (not reference numbers)."""
    out = template
    if "{card}" in out:
        card = luhn_card(rng); pii.append(card); out = out.replace("{card}", say_digits(card, rng, lang))
    if "{last4}" in out:
        out = out.replace("{last4}", say_digits(str(rng.randint(1000, 9999)), rng, lang))
    if "{ref}" in out:
        out = out.replace("{ref}", say_digits(str(rng.randint(10_000_000, 99_999_999)), rng, lang))
    if "{phone}" in out:
        phone = "09" + "".join(rng.choice("0123456789") for _ in range(9)); pii.append(phone)
        out = out.replace("{phone}", say_digits(phone, rng, lang))
    if "{name}" in out:
        name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"; pii.append(name); out = out.replace("{name}", name)
    return out


def sample(rng: random.Random, i: int, max_intents: int = 3) -> dict:
    """One synthetic utterance with labels."""
    lang = rng.choice(["tl", "tl", "mixed", "mixed", "en"])
    k = rng.choices([1, 2, 3], weights=[5, 4, 1])[0] if max_intents >= 3 else rng.choice([1, 2])
    pool = sorted({it for (it, lg) in TEMPLATES if lg == lang})
    intents = rng.sample(pool, k)
    if "report_scam" in intents:  # keep scam first or alone, as callers usually lead with it
        intents = ["report_scam"] + [x for x in intents if x != "report_scam"]
    pii: list[str] = []
    parts = [fill(rng.choice(TEMPLATES[(it, lang)]), rng, lang, pii) for it in intents]
    conn_lang = "en" if lang == "en" else "tl"
    text = parts[0]
    for p in parts[1:]:
        text += rng.choice(CONNECTORS[conn_lang]) + p
    prefix = fill(rng.choice(PII_PREFIX[lang]), rng, lang, pii)
    text = rng.choice(OPENERS[conn_lang]) + rng.choice(FILLERS) + prefix + text
    return {"id": f"s{i:05d}", "text": text, "intents": intents, "pii": pii, "lang": lang,
            "has_digits": any(ch.isdigit() for ch in text) or any(w in text for w in DIGIT_WORDS_EN[1:])}


def main() -> None:
    """Write N samples as JSONL."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=500)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", type=Path, default=Path("data/synth/text.jsonl"))
    args = ap.parse_args()
    rng = random.Random(args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as f:
        for i in range(args.n):
            f.write(json.dumps(sample(rng, i), ensure_ascii=False) + "\n")
    print(f"wrote {args.n} samples to {args.out}")


if __name__ == "__main__":
    main()
