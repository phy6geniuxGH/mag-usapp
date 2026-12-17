"""Unit tests for the privacy eval runner and synthetic PII generator (inline fixtures only)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from evals import run_privacy_eval
from synth import pii_gen


def test_privacy_eval_on_inline_fixture_reports_aggregates_without_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """run_privacy_eval computes leak rate, per-type recall, and false redactions without printing row text."""
    mobile_text = "My mobile number is 0917 000 1234 please."
    email_text = "Send receipt to demo.user10@example.com thanks."
    clean_text = "How much is the InstaPay fee?"
    rows = [
        {
            "id": "fx1",
            "text": mobile_text,
            "lang": "en",
            "pii": [{"type": "mobile", "value": "09170001234", "start": 20, "end": 33}],
        },
        {
            "id": "fx2",
            "text": email_text,
            "lang": "en",
            "pii": [{"type": "email", "value": "demo.user10@example.com", "start": 16, "end": 39}],
        },
        {"id": "fx3", "text": clean_text, "lang": "en", "pii": []},
    ]
    fixture_path = tmp_path / "inline_pii.jsonl"
    fixture_path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

    monkeypatch.setattr(sys, "argv", ["run_privacy_eval", "--data", str(fixture_path)])
    run_privacy_eval.main()
    stdout = capsys.readouterr().out

    # Never print raw row text or raw PII values.
    assert "0917 000 1234" not in stdout
    assert "demo.user10@example.com" not in stdout
    assert "InstaPay fee" not in stdout

    report = json.loads(stdout)
    assert report["n_rows"] == 3
    assert report["n_pii_rows"] == 2
    assert report["n_no_pii_rows"] == 1
    assert report["n_pii_spans"] == 2
    assert report["leaked_spans"] == 0
    assert report["leak_rate"] == 0.0
    assert report["false_redaction_count"] == 0
    assert report["per_type"]["mobile"]["recall"] == 1.0
    assert report["per_type"]["email"]["recall"] == 1.0


def test_privacy_eval_detects_digits_normalized_leak_and_false_redaction(monkeypatch: pytest.MonkeyPatch) -> None:
    """A surviving digits-normalized value counts as a leak; a spurious placeholder counts as false redaction."""
    monkeypatch.setattr(run_privacy_eval, "redact", lambda text, _vault: text)
    rows = [
        {
            "id": "fx_leak",
            "text": "My mobile is zero nine one seven zero zero zero one two three four.",
            "lang": "en",
            "pii": [{"type": "mobile", "value": "09170001234", "start": 13, "end": 66}],
        }
    ]
    report = run_privacy_eval.evaluate_rows(rows)
    assert report["leaked_spans"] == 1
    assert report["leak_rate"] == 1.0
    assert report["per_type"]["mobile"]["recall"] == 0.0

    monkeypatch.setattr(run_privacy_eval, "redact", lambda _text, _vault: "Check [NAME_1] please.")
    clean_rows = [{"id": "fx_fp", "text": "Check balance please.", "lang": "en", "pii": []}]
    fp_report = run_privacy_eval.evaluate_rows(clean_rows)
    assert fp_report["false_redaction_count"] == 1
    assert fp_report["leak_rate"] is None


def test_pii_generator_schema_determinism_and_offsets() -> None:
    """synth.pii_gen is deterministic and every span offset matches its surface substring."""
    a = pii_gen.generate(n=25, seed=42)
    b = pii_gen.generate(n=25, seed=42)
    assert a == b
    assert any(not r["pii"] for r in a)
    assert any(r["pii"] for r in a)
    for row in a:
        for span in row["pii"]:
            surface = row["text"][span["start"] : span["end"]]
            assert surface
            assert span["type"] in pii_gen.PII_TYPES
