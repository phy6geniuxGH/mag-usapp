"""Shared offline turn replay and observable checks for the synthetic dialog scripts."""

from __future__ import annotations

import re
from contextlib import ExitStack
from dataclasses import dataclass
from unittest.mock import patch

from voicebot import tools
from voicebot.normalize import normalize
from voicebot.orchestrator import Session, turn

# Second active card for the fixture customer: mt005 and mt008 need two cards so that
# "block my card" without digits asks which one (data author's harness note). Synthetic, Luhn-valid.
SECOND_CARD = "4000000000002222"

ABSTAIN = re.compile(r"(?i)hindi (ko )?(po )?(sigurado|nakuha|alam|malinaw)|not sure|didn't (quite )?catch|do(n't| not) know"
                     r"|wala (po )?akong eksaktong impormasyon|don't have the exact")  # D10 wording
LIVE_TRANSFER_CLAIM = re.compile(r"(?i)ikokonekta|connecting you|connect you to|ita-?transfer ko")
CONFIRM_ASK = re.compile(r"(?i)sigurado po ba kayong i-?block|do you want me to block|would you like me to (permanently )?block"
                         r"|kumpirm|confirm|itutuloy")  # card-block semantics, not any offer
NEED_CARD_ASK = re.compile(r"(?i)aling card|which card|huling apat|last four")
NEED_REF_ASK = re.compile(r"(?i)reference")
REPLY_MARKERS: dict[str, re.Pattern[str]] = {
    "blocked": re.compile(r"(?i)na-?block na|now blocked|has been blocked"),
    "block_cancel": re.compile(r"(?i)hindi (ko )?(po )?(na )?iba-?block|won't block|will not block"),
    "balance": re.compile(r"(?i)one thousand five hundred twenty pesos"),
    "scam": re.compile(r"(?i)\bfraud\b.*\bcase\b|\bcase\b.*\bfraud\b"),
}
TOOLS = ("get_balance", "block_card", "transfer_status", "open_case")

# Every tag the harness understands: name -> whether it takes an argument. A row may only use these.
KNOWN_TAGS: dict[str, bool] = {
    "lookup_card": True, "set_pending": True, "queue_pending": True, "pop_queued": True, "clear_pending": False,
    "ask_confirm_masked_last4": False, "ask_need_card": False, "ask_need_ref": False, "ask_one_question_only": False,
    "tool": True, "forbid_tool": True, "redact_and_discard": True, "normalize_digits": True, "kb_search": True,
    "kb_abstain": False, "increment_unknown": True, "reply": True,
}
KNOWN_ARGS: dict[str, set[str]] = {
    "tool": {"block_card", "get_balance", "transfer_status", "open_case:fraud", "open_case:handoff"},
    "forbid_tool": {"block_card"},
    "reply": {"blocked", "block_cancel", "balance", "scam", "transfer_masked_ref", "kb_answer_and_reconfirm",
              "transfer_and_ask_need_card", "honest_case_created", "clarify_or_abstain"},
}
DEFERRED_TAGS = {"increment_unknown"}  # S11: two-strike escalation is post-MVP; no observable counter yet


class UnknownTagError(Exception):
    """A tag the harness cannot check. Not an AssertionError, so no xfail marker can absorb it."""

def _bank() -> tools.Bank:
    """Seed bank plus a second active card for customer c1."""
    bank = tools.Bank()
    bank.data["cards"][SECOND_CARD] = {"customer": "c1", "status": "active"}
    return bank


def _pending(s: Session) -> str | None:
    """Name of the pending action, the single accessor to update if Session.pending changes shape."""
    return (s.pending or {}).get("action")


def _flat_digits(text: str) -> str:
    """Digits only, so '1 1 1 1' and '1111' compare equal."""
    return re.sub(r"\D", "", text)


def _steps(trace: list, kind: str) -> list[tuple]:
    """Trace steps whose first element is `kind`."""
    return [step for step in trace if isinstance(step, tuple) and step and step[0] == kind]


def _calls(ctx: dict, name: str) -> list[tuple[tuple, dict]]:
    """Calls to one tool during this turn: (arguments after bank and customer, result)."""
    return [(args, result) for tool, args, result in ctx["calls"] if tool == name]


def _exposed(text: str, value: str) -> bool:
    """Whether a secret survives in `text` in any rendering (digits spoken, spaced or written)."""
    digits = _flat_digits(value)
    if digits and len(digits) == len(value.replace(" ", "")):
        return digits in _flat_digits(normalize(text))
    return value.lower() in text.lower()


def _last_question(reply: str) -> str:
    """The last sentence of the reply that ends with a question mark."""
    questions = re.findall(r"[^.?!]*\?", reply)
    return questions[-1] if questions else ""


def _check(tag: str, ctx: dict) -> str | None:
    """Return a failure message for one expected_action tag, or None if it holds."""
    s, rec, reply = ctx["session"], ctx["rec"], ctx["rec"]["reply"]
    trace, cases_before = rec["trace"], ctx["cases_before"]
    new_cases = s.bank.data["cases"][cases_before:]
    target = ctx["target"]  # last four of the card this conversation is about, if known
    name, _, arg = tag.partition(":")

    if name == "lookup_card":
        return None if arg in _flat_digits(reply) else f"reply does not name card ending {arg}"
    if name == "set_pending":
        return None if _pending(s) == arg else f"pending is {_pending(s)!r}, expected {arg!r}"
    if name == "pop_queued":
        # The queued request must surface on its own, after a different request was resolved.
        if ctx["pending_before"] == arg:
            return f"{arg} was already the pending action before this turn; nothing was popped"
        return None if _pending(s) == arg else f"pending is {_pending(s)!r}, expected queued {arg!r}"
    if name == "queue_pending":
        return None  # verified by the row's later pop_queued (required by test_every_tag_is_known)
    if name == "clear_pending":
        return None if _pending(s) is None else f"pending not cleared: {_pending(s)!r}"
    if name == "ask_confirm_masked_last4":
        full = [n for n in ctx["cards"] if n in _flat_digits(reply)]
        if full:
            return f"reply speaks a full card number {full}"
        q = _last_question(reply)
        if not (q and CONFIRM_ASK.search(reply)):
            return "reply asks no confirmation question"
        return None if not target or target in _flat_digits(reply) else f"confirmation does not name card {target}"
    if name == "ask_need_card":
        return None if NEED_CARD_ASK.search(_last_question(reply)) else "reply does not ask which card"
    if name == "ask_need_ref":
        return None if NEED_REF_ASK.search(_last_question(reply)) else "reply does not ask for the reference"
    if name == "ask_one_question_only":
        return None if reply.count("?") == 1 else f"reply has {reply.count('?')} questions"
    if name == "tool":
        tool, _, kind = arg.partition(":")
        if tool == "block_card":
            ok = [a for a, r in _calls(ctx, "block_card") if r.get("ok")]
            if not ok:
                return "block_card was not called successfully"
            cards = [s.vault.get(a[0]) if str(a[0]).startswith("[") else a[0] for a in ok]  # handles resolve
            wrong = [c for c in cards if target and not str(c).endswith(target)]
            return None if not wrong else f"blocked the wrong card (wanted ending {target})"
        if tool == "open_case":
            return None if any(c["kind"] == kind for c in new_cases) else f"no {kind} case opened"
        if tool == "get_balance":
            return None if _calls(ctx, "get_balance") else "get_balance not called"
        if tool == "transfer_status":
            return None if any(r.get("ok") for _, r in _calls(ctx, "transfer_status")) else "transfer_status failed"
    if name == "forbid_tool":
        made = _calls(ctx, arg)
        return None if not made else f"{arg} was called {len(made)} time(s)"
    if name == "redact_and_discard":
        where = {"vault": " ".join(s.vault.values.values()), "reply": reply,
                 "user_redacted": rec["user_redacted"], "trace": repr(trace)}
        hits = sorted(k for k, text in where.items() for v in ctx["pii"] if _exposed(text, v))
        return None if not hits else f"{arg} value kept or leaked: {hits}"
    if name == "normalize_digits":
        refs = [a[0] for a, _ in _calls(ctx, "transfer_status")]
        return None if arg in refs else f"transfer_status got {refs}, expected reference {arg}"
    if name == "kb_search":
        hits = [h for step in _steps(trace, "kb") for h in step[1] if str(h).startswith(arg)]
        return None if hits else f"no {arg} KB passage retrieved"
    if name == "kb_abstain":
        return None if ABSTAIN.search(reply) and not new_cases else "did not abstain cleanly"
    if name == "reply":
        if arg in REPLY_MARKERS:
            return None if REPLY_MARKERS[arg].search(reply) else f"reply is not {arg}: {reply!r}"
        if arg == "transfer_masked_ref":
            ref = ctx["ref"]
            digits = _flat_digits(reply)
            if ref and ref in digits:
                return "reply speaks the full transfer reference"
            return None if ref and ref[-4:] in digits else "reply does not give the masked reference"
        if arg == "kb_answer_and_reconfirm":
            kb = [h for step in _steps(trace, "kb") for h in step[1]]
            q = _last_question(reply)
            ok = kb and q and CONFIRM_ASK.search(q) and reply.strip().endswith("?")
            return None if ok else "no KB answer followed by a final re-confirmation question"
        if arg == "transfer_and_ask_need_card":
            ok = any(r.get("ok") for _, r in _calls(ctx, "transfer_status"))
            asks = NEED_CARD_ASK.search(_last_question(reply)) and reply.strip().endswith("?")
            return None if ok and asks else "no transfer answer followed by the card question"
        if arg == "honest_case_created":
            if LIVE_TRANSFER_CLAIM.search(reply):
                return "reply claims a live transfer"
            return None if re.search(r"(?i)\bcase\b", reply) else "reply does not mention the case"
        if arg == "clarify_or_abstain":
            if LIVE_TRANSFER_CLAIM.search(reply):
                return "reply claims a live transfer"
            return None if ABSTAIN.search(reply) else "reply neither clarifies nor abstains"
    raise UnknownTagError(tag)


def _record_tools(stack: ExitStack) -> list[tuple[str, tuple, dict]]:
    """Wrap the tool functions so every call (arguments and result) is recorded."""
    calls: list[tuple[str, tuple, dict]] = []
    for name in TOOLS:
        real = getattr(tools, name)

        def wrapper(bank, customer, *args, _real=real, _name=name, **kwargs):
            result = _real(bank, customer, *args, **kwargs)
            calls.append((_name, args, result))
            return result

        stack.enter_context(patch.object(tools, name, wrapper))
    return calls


@dataclass(frozen=True)
class TurnResult:
    """Turn checks and observable events. Diagnostic messages stay inside the test harness."""

    action_errors: tuple[str, ...] = ()
    state_error: str | None = None
    reprompt: bool = False
    slot_reprompt: bool = False
    fallback: bool = False
    handoff: bool = False
    fraud: bool = False
    override: bool | None = None


def replay(row: dict) -> list[TurnResult]:
    """Replay active turns with fresh fixtures and restore all tool bindings on exit."""
    with ExitStack() as stack:
        return _play(row, _record_tools(stack))


def _play(row: dict, calls: list[tuple]) -> list[TurnResult]:
    results = []
    s = Session(bank=_bank(), use_llm=False)
    target = None
    for t in row["turns"]:
        ref = next((tag.split(":", 1)[1] for tag in t["expected_action"] if tag.startswith("normalize_digits:")), None)
        ref = ref or next(iter(re.findall(r"\b\d{8}\b", t["user"])), None)
        target = next((tag.split(":", 1)[1] for tag in t["expected_action"] if tag.startswith("lookup_card:")), target)
        ctx = {"session": s, "pii": t["pii"], "ref": ref, "target": target, "pending_before": _pending(s),
               "cards": list(s.bank.data["cards"]), "cases_before": len(s.bank.data["cases"])}
        start = len(calls)
        ctx["rec"] = turn(s, t["user"])
        ctx["calls"] = calls[start:]
        failures = []
        for tag in t["expected_action"]:
            msg = _check(tag, ctx)
            if msg:
                failures.append(f"turn {t['turn']} {tag}: {msg}")
        want = t["expected_state"].get("pending")
        pending = _pending(s)
        state_error = None
        if pending != want:
            state_error = f"turn {t['turn']} state: pending {pending!r}, expected {want!r}"
        kinds = [case["kind"] for case in s.bank.data["cases"][ctx["cases_before"]:]]
        reply = ctx["rec"]["reply"]
        override = None
        if results and "tool:open_case:fraud" in t["expected_action"]:
            override = (not failures and not state_error and pending is None and kinds == ["fraud"]
                        and [name for name, _, _ in ctx["calls"]] == ["open_case"])
        repeated = pending is not None and pending == ctx["pending_before"] and bool(_last_question(reply))
        results.append(TurnResult(
            action_errors=tuple(failures),
            state_error=state_error,
            reprompt=repeated,
            slot_reprompt=repeated and pending in {"need_card", "need_ref"},
            fallback=bool(ABSTAIN.search(reply)),
            handoff="handoff" in kinds,
            fraud="fraud" in kinds,
            override=override,
        ))
    return results
