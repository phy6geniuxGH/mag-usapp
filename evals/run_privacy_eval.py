"""Honest privacy evaluation on PII-labelled utterances (PRI0 #6, PRD FR-09, M-04).

Runs the pre-LLM / pre-log / pre-TTS redaction pipeline (`redact(normalize(text), Vault())`)
on each row and prints aggregate counts and rates only. Never prints row text or raw PII values.

Usage:
    python -m evals.run_privacy_eval --data data/heldout_pii_v1.jsonl
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

from voicebot.normalize import normalize
from voicebot.pii import Vault, redact

_PLACEHOLDER_RE = re.compile(r"\[[A-Z_]+(?:_\d+)?\]")


def span_leaked(redacted: str, text: str, span: dict) -> bool:
    """Return True if the PII span survives in `redacted` (digits-normalized or case-folded).

    Args:
        redacted: Redacted transcript produced by `redact(normalize(text), Vault())`.
        text: Original utterance text (used only to extract surface substring via start/end).
        span: Dict with keys `type`, `value`, `start`, `end`.

    Returns:
        True when the raw or digits-normalized PII value still appears in `redacted`.
    """
    value = str(span["value"])
    ptype = str(span["type"])
    surface = text[int(span["start"]) : int(span["end"])]
    red_lower = redacted.lower()

    if value.lower() in red_lower:
        return True
    if surface and surface.lower() in red_lower:
        return True

    val_digits = re.sub(r"\D", "", value)
    if len(val_digits) >= 4:
        red_digits = re.sub(r"\D", "", redacted)
        if val_digits in red_digits:
            return True
        if ptype == "mobile" and len(val_digits) >= 10 and val_digits[-10:] in red_digits:
            return True
        if ptype == "landline" and len(val_digits) >= 8 and val_digits[-8:] in red_digits:
            return True

    return False


def evaluate_rows(rows: list[dict]) -> dict:
    """Score pre-LLM redaction across rows and return aggregate metrics only.

    Args:
        rows: List of dicts with `id`, `text`, `lang`, and `pii` (list of span dicts).

    Returns:
        Aggregate metrics dictionary (never contains raw row text or PII values).
    """
    n_pii_rows = 0
    n_no_pii_rows = 0
    n_pii_spans = 0
    leaked_spans = 0
    false_redactions = 0

    by_type: dict[str, dict[str, int]] = defaultdict(lambda: {"n": 0, "leaked": 0})
    by_lang: dict[str, dict[str, int]] = defaultdict(lambda: {"rows": 0, "spans": 0, "leaked": 0})

    for row in rows:
        text = row["text"]
        lang = row.get("lang", "unknown")
        spans = row.get("pii", [])
        redacted = redact(normalize(text), Vault())
        by_lang[lang]["rows"] += 1

        if not spans:
            n_no_pii_rows += 1
            if _PLACEHOLDER_RE.search(redacted):
                false_redactions += 1
            continue

        n_pii_rows += 1
        for span in spans:
            ptype = str(span["type"])
            n_pii_spans += 1
            by_type[ptype]["n"] += 1
            by_lang[lang]["spans"] += 1
            if span_leaked(redacted, text, span):
                leaked_spans += 1
                by_type[ptype]["leaked"] += 1
                by_lang[lang]["leaked"] += 1

    return {
        "n_rows": len(rows),
        "n_pii_rows": n_pii_rows,
        "n_no_pii_rows": n_no_pii_rows,
        "n_pii_spans": n_pii_spans,
        "leaked_spans": leaked_spans,
        "leak_rate": round(leaked_spans / n_pii_spans, 4) if n_pii_spans else None,
        "overall_recall": round((n_pii_spans - leaked_spans) / n_pii_spans, 4) if n_pii_spans else None,
        "false_redaction_count": false_redactions,
        "false_redaction_rate": round(false_redactions / n_no_pii_rows, 4) if n_no_pii_rows else None,
        "per_type": {
            ptype: {
                "n": counts["n"],
                "leaked": counts["leaked"],
                "recall": round((counts["n"] - counts["leaked"]) / counts["n"], 4),
            }
            for ptype, counts in sorted(by_type.items())
        },
        "by_lang": {
            lang: {
                "n_rows": counts["rows"],
                "n_pii_spans": counts["spans"],
                "leaked_spans": counts["leaked"],
                "leak_rate": round(counts["leaked"] / counts["spans"], 4) if counts["spans"] else None,
            }
            for lang, counts in sorted(by_lang.items())
        },
    }


def main() -> None:
    """CLI entrypoint: evaluate a JSONL file and print aggregate metrics only."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path("data/heldout_pii_v1.jsonl"))
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    rows = [json.loads(line) for line in args.data.read_text(encoding="utf-8").splitlines() if line.strip()]
    report = evaluate_rows(rows)
    payload = json.dumps(report, indent=2)
    print(payload)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(payload + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
