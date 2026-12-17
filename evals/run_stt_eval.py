"""STT eval on the synthetic voice manifest: WER/CER per bucket, entity accuracy,
downstream intent match and STT latency percentiles.

Buckets: language (tl / mixed / en) x channel (clean / noise_10db / phone) x has_digits.
Corpus-level WER per bucket = sum of errors / sum of reference words.

Usage:
    python evals/run_stt_eval.py --manifest data/synth/audio/manifest.jsonl [--backend mlx]
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from evals.wer import amount_exact, cer, entity_accuracy, id_digit_exact, wer
from voicebot.nlu import split_queries
from voicebot.normalize import normalize
from voicebot.pii import Vault, redact
from voicebot.speech.audio import decode
from voicebot.speech.stt import transcribe


def main() -> None:
    """Transcribe every clip, score it and print a bucketed report."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", type=Path, default=Path("data/synth/audio/manifest.jsonl"))
    ap.add_argument("--backend", default=None)
    ap.add_argument("--language", default="tl", help="Whisper language; 'auto' to let it detect")
    args = ap.parse_args()
    rows = [json.loads(x) for x in args.manifest.read_text(encoding="utf-8").splitlines()]
    agg: dict[str, dict] = defaultdict(
        lambda: {"err": 0, "N": 0, "cer": [], "ent": [], "id_dig": [], "amt": [], "intent": [], "ms": []}
    )
    out_rows = []
    for r in rows:
        hyp, info = transcribe(decode(Path(r["audio"]).read_bytes()), args.backend,
                               None if args.language == "auto" else args.language)
        w = wer(r["text"], hyp)
        ent = entity_accuracy(r["text"], hyp)
        id_dig = id_digit_exact(r["text"], hyp, r.get("pii")) if r.get("has_digits") else None
        amt = amount_exact(r["text"], hyp)
        pred = [q.intent for q in split_queries(redact(normalize(hyp), Vault()))]
        keys = (
            "ALL",
            f"lang={r['lang']}",
            f"channel={r['channel']}",
            f"digits={r['has_digits']}",
            f"lang={r['lang']}|channel={r['channel']}",
        )
        for key in keys:
            a = agg[key]
            a["err"] += w["S"] + w["D"] + w["I"]; a["N"] += w["N"]
            a["cer"].append(cer(r["text"], hyp)); a["intent"].append(pred == r["intents"]); a["ms"].append(info["ms"])
            if ent is not None:
                a["ent"].append(ent)
            if id_dig is not None:
                a["id_dig"].append(id_dig)
            if amt is not None:
                a["amt"].append(amt)
        out_rows.append({"id": r["id"], "channel": r["channel"], "ref": r["text"], "hyp": hyp, **w,
                         "entity_acc": ent, "id_digit_exact": id_dig, "amount_exact": amt,
                         "intent_ok": pred == r["intents"], "stt_ms": info["ms"]})
    report = {k: {"WER": round(a["err"] / max(a["N"], 1), 3), "CER": round(float(np.mean(a["cer"])), 3),
                  "entity_acc": round(float(np.mean(a["ent"])), 3) if a["ent"] else None,
                  "id_digit_exact": round(float(np.mean(a["id_dig"])), 3) if a["id_dig"] else None,
                  "id_digit_n": len(a["id_dig"]),
                  "amount_exact": round(float(np.mean(a["amt"])), 3) if a["amt"] else None,
                  "amount_n": len(a["amt"]),
                  "intent_exact": round(float(np.mean(a["intent"])), 3), "n": len(a["ms"]),
                  "stt_ms_p50": round(float(np.percentile(a["ms"], 50))),
                  "stt_ms_p95": round(float(np.percentile(a["ms"], 95)))} for k, a in sorted(agg.items())}
    print(json.dumps(report, indent=1))
    base = args.manifest.with_name("stt_eval")
    base.with_suffix(".json").write_text(json.dumps(report, indent=1))
    base.with_suffix(".rows.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in out_rows))


if __name__ == "__main__":
    main()
