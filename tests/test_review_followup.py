"""Follow-up regressions using in-memory or synthetic fixtures only."""

import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

from evals import run_text_eval
from voicebot import llm
from voicebot.orchestrator import Session, turn
from voicebot.respond import is_safe


def test_general_fraud_advice_does_not_open_case() -> None:
    """A general safety question should leave the case ledger unchanged."""
    session = Session(use_llm=False)
    turn(session, "Paano po ako makakaiwas sa phishing?")
    assert session.bank.data["cases"] == []


def test_confirmation_advances_to_the_next_pending_request() -> None:
    """Resolve the first action and then request the remaining slot."""
    session = Session(use_llm=False)
    turn(session, "Paki-block ang card ko, tapos i-track po yung transfer ko")
    result = turn(session, "Opo")
    assert session.bank.data["cards"]["4111111111111111"]["status"] == "blocked"
    assert "reference number" in result["reply"].lower()


def test_pending_card_does_not_store_full_identifier() -> None:
    """Keep the target behind a handle after creating a confirmation."""
    session = Session(use_llm=False)
    turn(session, "Paki-block po ang card 4111111111111111")
    assert session.pending is not None
    assert "4111111111111111" not in repr(session.pending)


@pytest.mark.parametrize(
    "reply",
    [
        "Ano po ang PIN ninyo?",
        "Please provide your CVV.",
        "Can you tell me the CVC?",
        "Ano ang expiry date ng card mo?",
    ],
)
def test_guard_rejects_additional_credential_requests(reply: str) -> None:
    """Reject the additional credential classes and noun-first wording."""
    assert not is_safe(reply)


def test_final_reply_guard_blocks_model_credential_question(monkeypatch: pytest.MonkeyPatch) -> None:
    """Exercise the actual reply boundary with an offline model double."""
    unsafe_reply = "Ano po ang PIN ninyo?"
    monkeypatch.setattr(llm, "grounded_answer", lambda *_args: unsafe_reply)
    result = turn(Session(), "Magkano po ang fee sa InstaPay?")
    assert unsafe_reply not in result["reply"]


def _eval_one(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pii: list[str]) -> dict:
    """Run the normal reporter against one independent fixture."""
    data = tmp_path / "synthetic.jsonl"
    text = f"Check balance po, email ko {pii[0]}" if pii else "Check balance po"
    row = {"text": text, "intents": ["check_balance"], "pii": pii, "lang": "tl"}
    data.write_text(json.dumps(row) + "\n", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["run_text_eval", "--data", str(data)])
    run_text_eval.main()
    return json.loads(data.with_suffix(".report.json").read_text(encoding="utf-8"))


def test_pii_leak_rate_is_unmeasured_without_labels(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A file with zero PII labels cannot establish a leak rate."""
    report = _eval_one(tmp_path, monkeypatch, [])
    assert report.get("pii_leak_rate") is None


def test_eval_detects_trace_only_leak(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Treat a leak confined to trace metadata as a failing exposure."""
    marker = "testria@example.invalid"
    monkeypatch.setattr(run_text_eval, "turn", lambda *_args: {
        "ms": 0.0,
        "user_redacted": "Check balance po",
        "reply": "Synthetic safe reply.",
        "trace": [("diagnostic", marker)],
    })
    assert _eval_one(tmp_path, monkeypatch, [marker])["pii_leak_rate"] == 1.0


@pytest.fixture
def web_server() -> ModuleType:
    """Load the server when the optional web dependencies are installed."""
    pytest.importorskip("fastapi")
    pytest.importorskip("python_multipart")
    from voicebot.web import server

    return server


def test_session_id_has_room_for_at_least_128_random_bits(web_server: ModuleType) -> None:
    """Require at least the encoded length of a 128-bit opaque token."""
    session_id, _ = web_server._session(None)
    assert len(session_id) >= 22


def test_expired_session_is_not_reused(web_server: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    """A demo session should expire within a day of inactivity."""
    now = 100_000.0

    def clock() -> float:
        return now

    monkeypatch.setattr(web_server.time, "monotonic", clock)
    monkeypatch.setattr(web_server.time, "time", clock)
    previous_id, previous = web_server._session(None)
    now += 86_400
    current_id, current = web_server._session(previous_id)
    assert current_id != previous_id
    assert current is not previous
