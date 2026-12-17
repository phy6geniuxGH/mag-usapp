"""Multi-turn conversation scenarios (draft mt001 to mt020) as regression tests.

Source: ``data/multiturn_v1_draft.jsonl``. This is a reviewed draft, not a held-out set.
Each row is one conversation; each turn lists ``expected_action`` tags and an
``expected_state``. Tags are checked only through observable behavior (bank
state, opened cases, session pending state, the trace and the spoken reply), so the
fixes in Step 2 can change internals freely.

Unmet rows are strict xfails mapped to merge-log items (PRI0 #N / PRI1 #N in the Day 1
review merge log). A row flips when every listed item lands. The markers accept only an
``AssertionError`` from the behavioral checks; tag typos and harness errors raise other
exceptions, and ``test_every_tag_is_known`` validates the tag schema without any marker.

Tool calls are recorded at the tool boundary (``voicebot.tools``), so "the tool ran",
"the tool did not run" and "the tool got this argument" are checked on actual calls, not
only on bank state.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from evals.dialog_checks import DEFERRED_TAGS, KNOWN_ARGS, KNOWN_TAGS, replay

DATA = Path(__file__).resolve().parents[1] / "data" / "multiturn_v1_draft.jsonl"
ROWS = [json.loads(line) for line in DATA.read_text(encoding="utf-8").splitlines() if line.strip()]

# Row -> merge-log items that must all land before it passes (measured failures, 2026-12-16).
XFAIL: dict[str, str] = {}


def _params() -> list:
    """One parameter per conversation, strict xfail (assertion failures only) where an item is still open."""
    out = []
    for row in ROWS:
        marks = []
        if row["id"] in XFAIL:
            marks = [pytest.mark.xfail(strict=True, raises=AssertionError, reason=XFAIL[row["id"]])]
        out.append(pytest.param(row, id=row["id"], marks=marks))
    return out


@pytest.mark.parametrize("row", _params())
def test_multiturn_conversation(row: dict) -> None:
    """Every turn's expected actions and pending state hold."""
    failures = []
    for result in replay(row):
        failures.extend(result.action_errors)
        if result.state_error:
            failures.append(result.state_error)
    assert not failures, "\n".join(failures)


def test_every_row_is_mapped_or_passing() -> None:
    """XFAIL keys must name real rows, so a renamed row cannot hide."""
    assert set(XFAIL) <= {r["id"] for r in ROWS}


def test_every_tag_is_known() -> None:
    """Schema check for active and deferred turns, outside any xfail marker, so a typo always fails."""
    problems = []
    for row in ROWS:
        turns = [(t, False) for t in row["turns"]] + [(t, True) for t in row.get("deferred_turns", [])]
        for t, deferred in turns:
            for tag in t["expected_action"]:
                name, sep, arg = tag.partition(":")
                if name not in KNOWN_TAGS or KNOWN_TAGS[name] != bool(sep):
                    problems.append(f"{row['id']} turn {t['turn']}: unknown tag {tag!r}")
                elif name in KNOWN_ARGS and arg not in KNOWN_ARGS[name]:
                    problems.append(f"{row['id']} turn {t['turn']}: unknown argument in {tag!r}")
                elif name in DEFERRED_TAGS and not deferred:
                    problems.append(f"{row['id']} turn {t['turn']}: {tag!r} is deferred (S11), not checkable yet")
        active = [tag for t in row["turns"] for tag in t["expected_action"]]
        for tag in (x for x in active if x.startswith("queue_pending:")):
            if f"pop_queued:{tag.split(':', 1)[1]}" not in active:
                problems.append(f"{row['id']}: {tag!r} has no later pop_queued to verify it")
    assert not problems, "\n".join(problems)
