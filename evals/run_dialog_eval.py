"""Score synthetic conversations offline with python -m evals.run_dialog_eval.

A task succeeds if every active turn passes every expected_action check and
matches expected_state.pending after the turn, including the final state.
Deferred turns are excluded. Action accuracy checks tags alone. Completion
length is the successful script's active turn count. A repeated question for
the same pending slot or confirmation counts as a re-prompt. Slot-only
re-prompts count card and reference questions. Fallback means
spoken clarification or abstention, using the regression harness marker.
These rates divide by all active turns. Escalation counts calls with an actual
fraud or handoff case, with handoffs also counted separately. Scam override
counts scripts expecting a fraud case after turn one. All such turns must
pass their checks, clear pending and open only one fraud case with no other
tool call. Rates without eligible observations are null.

Only group statistics are printed and saved. Run in a standalone process
because the shared harness temporarily wraps the real tools.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from evals.dialog_checks import TurnResult, replay

DATA = Path(__file__).resolve().parents[1] / "data" / "multiturn_v1_draft.jsonl"


def _ratio(n: int, total: int) -> float | None:
    return round(n / total, 4) if total else None


def summarize(calls: list[list[TurnResult]]) -> dict:
    """Count calls once and turns individually, including turns in failed calls."""
    if any(not call for call in calls):
        raise ValueError("Every call needs at least one active turn")
    turns = [t for call in calls for t in call]
    lengths = [len(call) for call in calls if all(not t.action_errors and not t.state_error for t in call)]
    overrides = [[t.override for t in call if t.override is not None] for call in calls]
    eligible = [checks for checks in overrides if checks]

    def metric(count: int, total: int) -> dict:
        return {"count": count, "total": total, "rate": _ratio(count, total)}

    return {
        "calls": len(calls),
        "turns": len(turns),
        "task_success": metric(len(lengths), len(calls)),
        "action_accuracy": metric(sum(not t.action_errors for t in turns), len(turns)),
        "completion_turns_mean": _ratio(sum(lengths), len(lengths)),
        "completion_turns_max": max(lengths, default=None),
        "reprompt": metric(sum(t.reprompt for t in turns), len(turns)),
        "slot_reprompt": metric(sum(t.slot_reprompt for t in turns), len(turns)),
        "fallback": metric(sum(t.fallback for t in turns), len(turns)),
        "escalation": metric(sum(any(t.handoff or t.fraud for t in call) for call in calls), len(calls)),
        "handoff": metric(sum(any(t.handoff for t in call) for call in calls), len(calls)),
        "scam_override": metric(sum(all(checks) for checks in eligible), len(eligible)),
    }


def evaluate(rows: list[dict]) -> dict:
    """Replay once per script and aggregate the same observations by category and language."""
    calls = [replay(row) for row in rows]
    report = {"overall": summarize(calls)}
    for key in ("category", "lang"):
        groups = defaultdict(list)
        for row, call in zip(rows, calls, strict=True):
            groups[row[key]].append(call)
        report[f"by_{key}"] = {name: summarize(group) for name, group in sorted(groups.items())}
    return report


def main() -> None:
    """Write identical aggregate JSON to stdout and an ignored report file."""
    date = datetime.now(timezone(timedelta(hours=8))).strftime("%y%m%d")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DATA.parent / f"dialog_{date}.report.json")
    args = parser.parse_args()
    rows = [json.loads(line) for line in DATA.read_text(encoding="utf-8").splitlines() if line.strip()]
    if sorted(row["id"] for row in rows) != [f"mt{i:03}" for i in range(1, 21)]:
        raise ValueError("Expected exactly one script each for mt001 through mt020")
    payload = json.dumps(evaluate(rows), indent=2)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(payload + "\n", encoding="utf-8")
    print(payload)


if __name__ == "__main__":
    main()
