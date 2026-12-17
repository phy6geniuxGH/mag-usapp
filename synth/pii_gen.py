"""Seeded synthetic PII-labelled dataset generator for honest privacy evaluation (PRI0 #6).

Generates a scoring-only JSONL set (`data/heldout_pii_v1.jsonl`) from the redaction spec
in `src/voicebot/pii.py`: card, mobile, landline, email, reference, account, name, otp,
password, plus no-PII control rows across Tagalog (`tl`), English (`en`), and Taglish (`mixed`).

All generated values are clearly synthetic (Luhn-valid test cards, `0917 000 xxxx` mobiles,
`(02) 8000-xxxx` landlines, `@example.com` emails, fictional names, demo secrets).
Once generated, `data/heldout_pii_v1.jsonl` is for scoring only; never tune on it.

Usage:
    python -m synth.pii_gen --n 200 --seed 20261217 --out data/heldout_pii_v1.jsonl
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

DIGIT_WORDS_EN = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
DIGIT_WORDS_TL = ["zero", "isa", "dalawa", "tatlo", "apat", "lima", "anim", "pito", "walo", "siyam"]

FIRST_NAMES = [
    "Juan", "Maria", "Jose", "Ana", "Mark", "Kristine", "Paolo", "Angelica", "Rommel", "Jasmine",
    "Carlo", "Liza", "Miguel", "Grace", "Ramon", "Teresa",
]
LAST_NAMES = [
    "Dela Cruz", "Santos", "Reyes", "Garcia", "Mendoza", "Bautista", "Villanueva", "Ramos",
    "Aquino", "Castro", "Navarro", "Torres",
]
DEMO_PASSWORDS = [
    "DemoPass2026", "TestKey99!", "SamplePwd88", "CurieMeow42!", "WalletDemo77", "FakePass123!",
]

NO_PII_TEMPLATES: dict[str, list[str]] = {
    "tl": [
        "Pa-check naman po ng balance ng CurieMeowPay wallet ko.",
        "Magkano po ang bayad sa InstaPay transfer sa ibang bangko?",
        "Anong oras po ang cut-off ng PESONet sa banking days?",
        "Gusto ko pong makausap ang agent tungkol sa transfer ko.",
        "Si mama po ang kasama ko pero balance ko lang ang titingnan.",
        "Nakalimutan ko po ang password ko, paano ito i-reset?",
        "Nagpadala ako ng PHP 2500.00 kanina, libre ba sa kapwa CurieMeowPay?",
        "Nawala po yung card ko pero hindi ko maalala ang numero.",
    ],
    "en": [
        "Can you check my current CurieMeowPay balance please?",
        "How much is the InstaPay fee to another bank?",
        "What is the daily limit for a verified wallet account?",
        "I forgot my password, how do I reset it safely?",
        "Please connect me to a live customer service agent.",
        "I sent PHP 1500.00 earlier today, how long does PESONet take?",
        "My card is missing, can you tell me the replacement fee?",
        "What is your security policy if someone tries to scam me?",
    ],
    "mixed": [
        "Hello po, pa-check po ng remaining balance ko sa CurieMeowPay.",
        "Magkano po ang replacement fee ng physical card kapag nawala?",
        "Pa-connect po sa human agent please, may tanong lang ako.",
        "Yung transfer ko po na PHP 500.00 kahapon, normal lang ba na pending?",
        "Free po ba ang CurieMeowPay to CurieMeowPay transfer?",
        "Na-scam po yata ako, gusto ko pong mag-report ng fraud case.",
    ],
}

# Each template uses `{span}` for the exact surface PII substring.
SPAN_TEMPLATES: dict[tuple[str, str], list[str]] = {
    ("card", "tl"): [
        "Pakiblock po yung card ko na {span}.",
        "Nawala po ang CurieMeowPay card ko, numero {span}.",
    ],
    ("card", "en"): [
        "Please block my lost card {span} right away.",
        "My CurieMeowPay card number is {span}, freeze it please.",
    ],
    ("card", "mixed"): [
        "Pa-block po ng card ko {span}, naiwan ko sa taxi.",
        "I-freeze niyo po yung debit card ko na {span}.",
    ],
    ("mobile", "tl"): [
        "Ang mobile number ko po ay {span}, pa-check ng account ko.",
        "May tumawag sa number ko na {span} at humihingi ng pera.",
    ],
    ("mobile", "en"): [
        "My mobile number is {span}, please check my account.",
        "You can reach me at {span} for the fraud case update.",
    ],
    ("mobile", "mixed"): [
        "Ito po yung mobile number ko {span}, pa-update po ng ticket.",
        "Tumawag po sila sa {span} kanina, scam po yata.",
    ],
    ("landline", "tl"): [
        "Ang landline po namin sa bahay ay {span}.",
        "Puwede po kayong tumawag sa landline na {span}.",
    ],
    ("landline", "en"): [
        "My office landline number is {span}.",
        "Please call my landline at {span} if needed.",
    ],
    ("landline", "mixed"): [
        "Ito po yung landline ko {span} para sa follow-up.",
        "Puwede po sa landline namin {span} mag-callback.",
    ],
    ("email", "tl"): [
        "Ang email ko po ay {span} para sa resibo.",
        "Pakipadala po ang detalye sa email na {span}.",
    ],
    ("email", "en"): [
        "My email address is {span}, please send the confirmation.",
        "You can email the case summary to {span}.",
    ],
    ("email", "mixed"): [
        "Pa-send po ng copy sa email ko na {span}.",
        "Ito po yung registered email ko {span}.",
    ],
    ("reference", "tl"): [
        "Hindi pa po pumasok ang transfer ko, reference {span}.",
        "Pakitingnan po ang InstaPay transfer ref {span}.",
    ],
    ("reference", "en"): [
        "What is the status of transfer reference {span}?",
        "My PESONet transfer ref {span} has not arrived yet.",
    ],
    ("reference", "mixed"): [
        "Pa-follow up po ng transfer ko ref {span}, pending pa rin.",
        "Yung pinadala ko po kahapon, reference number {span}, wala pa.",
    ],
    ("account", "tl"): [
        "Ang account number ko po ay {span}, pa-check ng balance.",
        "Pakitingnan po ang CurieMeowPay account {span}.",
    ],
    ("account", "en"): [
        "Please check my wallet account number {span}.",
        "My registered account number is {span}.",
    ],
    ("account", "mixed"): [
        "Pa-check po ng account number ko {span} please.",
        "Ito po yung account ko {span}, may problem sa transfer.",
    ],
    ("name", "tl"): [
        "Ako po si {span}, magtatanong lang tungkol sa balance ko.",
        "Si {span} po ito, gusto ko pong magpa-block ng card.",
    ],
    ("name", "en"): [
        "My name is {span}, I would like to check my balance.",
        "This is {span}, can I speak with an agent please?",
    ],
    ("name", "mixed"): [
        "Hello po, ako po si {span}, pa-check ng transfer ko.",
        "Si {span} po ito, pa-connect po sa support agent.",
    ],
    ("otp", "tl"): [
        "Hiningi nila yung OTP ko na {span} kanina.",
        "Ang PIN ko po ay {span}, natatakot ako baka na-hack.",
    ],
    ("otp", "en"): [
        "Someone asked for my OTP {span} on the phone.",
        "I accidentally typed my MPIN {span} on a fake link.",
    ],
    ("otp", "mixed"): [
        "Naibigay ko po yung OTP {span} sa caller, pa-lock ng account.",
        "Sinabi ko po yung verification code {span}, scam pala.",
    ],
    ("password", "tl"): [
        "Ang password ko po ay {span}, kailangan ko bang palitan?",
        "Nailagay ko sa link yung password ko na {span}.",
    ],
    ("password", "en"): [
        "My password is {span}, I think someone saw it.",
        "I typed password: {span} on a suspicious site.",
    ],
    ("password", "mixed"): [
        "Na-enter ko po yung password ko ay {span} sa pekeng page.",
        "Yung passcode ko po ay {span}, pa-reset naman.",
    ],
}

PII_TYPES = ["card", "mobile", "landline", "email", "reference", "account", "name", "otp", "password"]


def make_luhn_card(rng: random.Random) -> str:
    """Generate a clearly synthetic 16-digit Luhn-valid test card (4000 / 4111 / 4242 prefix)."""
    prefix = rng.choice(["4000", "4111", "4242"])
    body = prefix + "".join(rng.choice("0123456789") for _ in range(11))
    total = 0
    for i, d in enumerate(int(c) for c in reversed(body)):
        total += (d * 2 - 9 if d * 2 > 9 else d * 2) if i % 2 == 0 else d
    return body + str((10 - total % 10) % 10)


def make_non_luhn_account(rng: random.Random) -> str:
    """Generate a synthetic 10-digit account number starting with 9000."""
    return "9000" + "".join(rng.choice("0123456789") for _ in range(6))


def format_digits(digits: str, rng: random.Random, lang: str, group: int = 4) -> str:
    """Format digits as plain, grouped, English spoken words, or Tagalog spoken words."""
    styles = ["plain", "grouped", "en_words"] if lang == "en" else ["plain", "grouped", "en_words", "tl_words"]
    style = rng.choice(styles)
    if style == "plain":
        return digits
    if style == "grouped":
        return " ".join(digits[i : i + group] for i in range(0, len(digits), group))
    words = DIGIT_WORDS_TL if style == "tl_words" else DIGIT_WORDS_EN
    return " ".join(words[int(d)] for d in digits)


def make_span(pii_type: str, rng: random.Random, lang: str) -> tuple[str, str]:
    """Return (canonical_value, surface_text) for one synthetic PII item."""
    if pii_type == "card":
        raw = make_luhn_card(rng)
        return raw, format_digits(raw, rng, lang, group=4)
    if pii_type == "mobile":
        suffix = "".join(rng.choice("0123456789") for _ in range(4))
        raw = f"0917000{suffix}"
        fmt = rng.choice(["local_grouped", "plus63", "plain", "en_words", "tl_words"])
        if fmt == "local_grouped":
            return raw, f"0917 000 {suffix}"
        if fmt == "plus63":
            return raw, f"+63 917 000 {suffix}"
        if fmt == "plain":
            return raw, raw
        words = DIGIT_WORDS_TL if fmt == "tl_words" and lang != "en" else DIGIT_WORDS_EN
        return raw, " ".join(words[int(d)] for d in raw)
    if pii_type == "landline":
        suffix = "".join(rng.choice("0123456789") for _ in range(4))
        raw = f"028000{suffix}"
        surface = rng.choice([f"(02) 8000-{suffix}", f"02-8000-{suffix}", f"+63 2 8000 {suffix}"])
        return raw, surface
    if pii_type == "email":
        user = f"demo.user{rng.randint(10, 999)}"
        raw = f"{user}@example.com"
        if rng.random() < 0.35:
            return raw, f"{user} at example dot com"
        return raw, raw
    if pii_type == "reference":
        raw = rng.choice(["8800", "7700", "6600"]) + "".join(rng.choice("0123456789") for _ in range(4))
        return raw, format_digits(raw, rng, lang, group=4)
    if pii_type == "account":
        raw = make_non_luhn_account(rng)
        return raw, format_digits(raw, rng, lang, group=5)
    if pii_type == "name":
        raw = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
        return raw, raw
    if pii_type == "otp":
        raw = "".join(rng.choice("0123456789") for _ in range(rng.choice([4, 6])))
        return raw, format_digits(raw, rng, lang, group=3)
    if pii_type == "password":
        raw = rng.choice(DEMO_PASSWORDS)
        return raw, raw
    raise ValueError(f"unknown pii_type: {pii_type}")


def build_row(row_idx: int, rng: random.Random, no_pii: bool) -> dict:
    """Build one synthetic privacy-eval row with exact character offsets."""
    lang = rng.choice(["tl", "en", "mixed"])
    row_id = f"hp{row_idx:04d}"
    if no_pii:
        text = rng.choice(NO_PII_TEMPLATES[lang])
        return {"id": row_id, "text": text, "lang": lang, "pii": []}

    n_spans = 2 if rng.random() < 0.25 else 1
    chosen_types = rng.sample(PII_TYPES, k=n_spans)
    parts: list[str] = []
    spans: list[dict] = []
    cursor = 0
    for idx, ptype in enumerate(chosen_types):
        sep = " " if idx > 0 else ""
        cursor += len(sep)
        tpl = rng.choice(SPAN_TEMPLATES[(ptype, lang)])
        value, surface = make_span(ptype, rng, lang)
        before, after = tpl.split("{span}")
        start = cursor + len(before)
        end = start + len(surface)
        rendered = before + surface + after
        parts.append(sep + rendered)
        spans.append({"type": ptype, "value": value, "start": start, "end": end})
        cursor += len(rendered)

    text = "".join(parts)
    return {"id": row_id, "text": text, "lang": lang, "pii": spans}


def generate(n: int = 200, seed: int = 20261217, no_pii_ratio: float = 0.15) -> list[dict]:
    """Generate N deterministic synthetic rows for scoring-only privacy evaluation."""
    rng = random.Random(seed)
    n_no_pii = round(n * no_pii_ratio)
    flags = [True] * n_no_pii + [False] * (n - n_no_pii)
    rng.shuffle(flags)
    return [build_row(i + 1, rng, no_pii=flag) for i, flag in enumerate(flags)]


def main() -> None:
    """CLI entrypoint to write the JSONL dataset."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--seed", type=int, default=20261217)
    ap.add_argument("--out", type=Path, default=Path("data/heldout_pii_v1.jsonl"))
    args = ap.parse_args()
    rows = generate(n=args.n, seed=args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    print(f"wrote {len(rows)} rows to {args.out}")


if __name__ == "__main__":
    main()
