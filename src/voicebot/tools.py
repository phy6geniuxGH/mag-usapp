"""Mock core-banking tools. Business rules live here, not in prompts.

Every tool takes the authenticated customer ID from the session (never from the
model's arguments) and re-checks ownership. Raw PII arrives only through the
session vault.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from voicebot.pii import Vault

SEED = {
    "customers": {"c1": {"name": "Juan", "wallet_balance": 1520.75, "status": "active"}},
    "cards": {"4111111111111111": {"customer": "c1", "status": "active"},
              "5500005555555559": {"customer": "c2", "status": "active"}},
    "transfers": {"88123456": {"customer": "c1", "rail": "PESONet", "amount": 2500.0, "status": "processing",
                               "eta": "next banking day"},
                  "77001122": {"customer": "c1", "rail": "InstaPay", "amount": 500.0, "status": "completed",
                               "eta": "done"}},
    "cases": [],
}


@dataclass
class Bank:
    """In-memory bank. Use a fresh copy per session or per eval trial.

    `data` holds full card numbers, so it is left out of `repr`: printing a bank or a
    session in a log or traceback shows only counts (PRI0 #4, R-09).
    """

    data: dict = field(default_factory=lambda: copy.deepcopy(SEED), repr=False)

    def __repr__(self) -> str:
        return "Bank(" + ", ".join(f"{k}={len(v)}" for k, v in self.data.items()) + ")"


_UNRESOLVED = ""  # a supplied reference that cannot be resolved: never treated as "no card given"


def _resolve(card_ref: str | None, vault: Vault | None) -> str | None:
    """Turn a vault handle such as "[CARD_1]" into the raw number.

    Returns None only when no card was supplied. A supplied handle that is not a CARD handle,
    or that the vault cannot resolve, returns `_UNRESOLVED`, so callers fail closed instead of
    falling back to the customer's only card.
    """
    if card_ref is None:
        return None
    if card_ref.startswith("["):
        if vault is None or not re.fullmatch(r"\[CARD_\d+\]", card_ref):
            return _UNRESOLVED
        return vault.get(card_ref) or _UNRESOLVED
    return card_ref


def owns_card(bank: Bank, customer: str, card_ref: str | None, vault: Vault | None = None) -> bool:
    """Whether a card (raw number or vault handle) exists and belongs to the customer."""
    card = bank.data["cards"].get(_resolve(card_ref, vault) or "")
    return bool(card) and card["customer"] == customer


def _find_cards(bank: Bank, customer: str, last4: str | None = None, active_only: bool = False) -> list[str]:
    return [n for n, c in bank.data["cards"].items()
            if c["customer"] == customer and (last4 is None or n.endswith(last4))
            and (not active_only or c["status"] == "active")]


def card_handles(bank: Bank, customer: str, vault: Vault, last4: str | None = None,
                 active_only: bool = False) -> list[str]:
    """Vault handles for the customer's cards, optionally those ending in `last4` or still active.

    Raw numbers stay behind the tool boundary: they go straight into the session vault.
    """
    return [vault.put("CARD", n) for n in _find_cards(bank, customer, last4, active_only)]


def get_balance(bank: Bank, customer: str) -> dict:
    """Return the wallet balance of the authenticated customer."""
    c = bank.data["customers"].get(customer)
    return {"ok": bool(c), "balance": c["wallet_balance"] if c else None}


def block_card(bank: Bank, customer: str, card_number: str | None, vault: Vault | None = None) -> dict:
    """Block a card the customer owns. Idempotent: blocking twice is not an error.

    `card_number` may be a vault handle; it is resolved here, at the tool boundary.
    """
    card_number = _resolve(card_number, vault)
    if card_number == _UNRESOLVED:
        return {"ok": False, "reason": "not_found"}  # fail closed: never fall back to another card
    if card_number is None:
        owned = _find_cards(bank, customer, active_only=True)
        if len(owned) != 1:
            return {"ok": False, "reason": "need_card"}
        card_number = owned[0]
    card = bank.data["cards"].get(card_number)
    if not card or card["customer"] != customer:
        return {"ok": False, "reason": "not_found"}  # same answer for "not yours" and "does not exist"
    card["status"] = "blocked"
    return {"ok": True, "last4": card_number[-4:]}


def transfer_status(bank: Bank, customer: str, reference: str | None) -> dict:
    """Look up a transfer by reference number for the authenticated customer."""
    if not reference:
        return {"ok": False, "reason": "need_reference"}
    t = bank.data["transfers"].get(reference)
    if not t or t["customer"] != customer:
        return {"ok": False, "reason": "not_found"}
    return {"ok": True, **{k: t[k] for k in ("rail", "amount", "status", "eta")}, "reference": reference}


def open_case(bank: Bank, customer: str, kind: str, summary: str) -> dict:
    """Open a fraud or complaint case with a tracking number."""
    prefix = {"fraud": "FRD", "complaint": "CMP", "handoff": "HND"}[kind]
    case_id = f"{prefix}-{1001 + len(bank.data['cases'])}"
    bank.data["cases"].append({"id": case_id, "customer": customer, "kind": kind, "summary": summary})
    return {"ok": True, "case_id": case_id}


def list_cases(bank: Bank, customer: str) -> list[dict]:
    """This customer's cases, oldest first, as id and kind only (no summary text). Every case stays open."""
    return [{"id": c["id"], "kind": c["kind"], "status": "open"} for c in bank.data["cases"] if c["customer"] == customer]
