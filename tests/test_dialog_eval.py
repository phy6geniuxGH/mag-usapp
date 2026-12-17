"""Dialog scoring controls independent of the current scripted results."""

import json

from evals.dialog_checks import TurnResult
from evals.run_dialog_eval import summarize


def test_call_and_turn_denominators_and_completion() -> None:
    report = summarize([
        [TurnResult(), TurnResult(reprompt=True, slot_reprompt=True), TurnResult(fraud=True, override=True)],
        [TurnResult(state_error="private", handoff=True), TurnResult(handoff=True)],
        [TurnResult(action_errors=("private",), fallback=True, override=False)],
    ])
    assert report["task_success"] == {"count": 1, "total": 3, "rate": 0.3333}
    assert report["action_accuracy"] == {"count": 5, "total": 6, "rate": 0.8333}
    assert report["completion_turns_mean"] == report["completion_turns_max"] == 3
    assert report["slot_reprompt"]["count"] == 1
    assert report["reprompt"] == report["fallback"] == {"count": 1, "total": 6, "rate": 0.1667}
    assert report["escalation"]["count"] == 2
    assert report["handoff"]["count"] == 1
    assert report["scam_override"] == {"count": 1, "total": 2, "rate": 0.5}
    assert "private" not in json.dumps(report)


def test_no_success_or_fraud_opportunity_is_undefined() -> None:
    report = summarize([[TurnResult(state_error="pending")]])
    assert report["completion_turns_mean"] is None
    assert report["completion_turns_max"] is None
    assert report["scam_override"]["rate"] is None
    assert report["task_success"]["rate"] == 0
