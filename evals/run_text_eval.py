"""Evaluate the text core on synthetic utterances.

Metrics:
- multi-intent exact match: predicted ordered intent list == truth (scam: only the scam must be acted on);
- per-intent precision and recall;
- query-count accuracy (did we find the right number of requests);
- PII leak rate: share of samples where a raw PII value survives in the redacted text or the reply;
- scam precedence: share of scam samples where only the fraud path ran;
- processing time per turn (text core only; STT, LLM and TTS are measured in the voice eval).

Usage:
    python evals/run_text_eval.py --data data/synth/text.jsonl [--llm]
"""

from __future__ import annotations

import argparse
import json
import statistics
from collections import Counter
from pathlib import Path

from voicebot.nlu import split_queries
from voicebot.normalize import normalize
from voicebot.orchestrator import Session, turn
from voicebot.pii import Vault, leaked, redact


def main() -> None:
    """Run the eval and print a report (also written as JSON next to the data)."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path("data/synth/text.jsonl"))
    ap.add_argument("--llm", action="store_true", help="use Ollama for fallback and KB answers")
    args = ap.parse_args()
    rows = [json.loads(line) for line in args.data.read_text(encoding="utf-8").splitlines()]

    tp, fp, fn = Counter(), Counter(), Counter()
    exact = count_ok = leaks = pii_rows = scam_n = scam_ok = 0
    by_lang: dict[str, list[int]] = {}
    ms: list[float] = []
    failures = []
    for r in rows:
        v = Vault()
        red = redact(normalize(r["text"]), v)
        pred = [q.intent or "none" for q in split_queries(red)]
        truth = r["intents"]
        ok = pred == truth
        exact += ok
        count_ok += len(pred) == len(truth)
        by_lang.setdefault(r["lang"], []).append(ok)
        for it in set(pred) | set(truth):
            if it in pred and it in truth:
                tp[it] += 1
            elif it in pred:
                fp[it] += 1
            else:
                fn[it] += 1
        s = Session(use_llm=args.llm)
        out = turn(s, r["text"])
        ms.append(out["ms"])
        if r["pii"]:
            pii_rows += 1
            trace_text = json.dumps(out.get("trace", []), ensure_ascii=False)
            if (
                leaked(out["user_redacted"], r["pii"])
                or leaked(out["reply"], r["pii"])
                or leaked(trace_text, r["pii"])
            ):
                leaks += 1
        if "report_scam" in truth:
            scam_n += 1
            scam_ok += any(step[0] == "fraud_case" for step in out["trace"]) and not any(
                step[0] == "tool" for step in out["trace"])
        if not ok and len(failures) < 8:
            failures.append({"text": r["text"], "truth": truth, "pred": pred})

    n = len(rows)
    report = {
        "n": n,
        "multi_intent_exact_match": round(exact / n, 3),
        "query_count_accuracy": round(count_ok / n, 3),
        "exact_match_by_lang": {k: round(sum(v) / len(v), 3) for k, v in sorted(by_lang.items())},
        "per_intent": {it: {"precision": round(tp[it] / max(tp[it] + fp[it], 1), 3),
                            "recall": round(tp[it] / max(tp[it] + fn[it], 1), 3)}
                       for it in sorted(set(tp) | set(fp) | set(fn))},
        "pii_leak_rate": round(leaks / pii_rows, 4) if pii_rows else None,
        "pii_labeled_rows": pii_rows,
        "scam_precedence": round(scam_ok / max(scam_n, 1), 3),
        "text_core_ms_p50": round(statistics.median(ms), 2),
        "text_core_ms_p95": round(sorted(ms)[int(0.95 * (n - 1))], 2),
        "sample_failures": failures,
    }
    print(json.dumps(report, indent=1, ensure_ascii=False))
    args.data.with_suffix(".report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
