"""Human approval of shipment data, and what depends on it.

A named person approves the reconciled data. The approval is tied to a fingerprint of that data, so any later change
(a new document, a correction, another HS code) supersedes it, and it stays superseded until a person approves again,
also when the old value comes back. Generated documents are marked DRAFT until approved,
and earlier versions are kept and reported as superseded when the data behind them changed.
"""
from __future__ import annotations

import hashlib
import json

from ..models import Shipment, now


REASON_RULE = "Write at least 10 characters and two words."


def real_reason(text: str | None) -> str | None:
    """The written reason when it says something: at least 10 characters and 2 words with letters (of any language). Otherwise None."""
    t = (text or "").strip()
    return t if len(t) >= 10 and sum(any(c.isalpha() for c in w) for w in t.split()) >= 2 else None


def _digest(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:16]


def fingerprint(s: Shipment) -> str:
    """The data that generated documents are built from."""
    g = {k: v for k, v in (s.golden_record or {}).items() if k != "sources"}
    return _digest(g, s.confirmed_hs)


def reviewed(s: Shipment) -> str:
    """Everything the approver looked at: the data, the set of documents, the declared details and the exporter category."""
    i = s.intake or {}
    docs = sorted((d.filename, d.doc_type, _digest({k: v for k, v in (d.fields or {}).items() if not k.startswith("_")})) for d in s.documents)
    return _digest(fingerprint(s), docs, i.get("fields"), i.get("exporter_category"))


def blockers(s: Shipment) -> list[str]:
    out = []
    if not s.documents:
        out.append("No documents have been uploaded")
    else:
        from .casefile import covers

        have = covers(s.documents)
        missing = [n for k, n in (("commercial_invoice", "commercial invoice"), ("packing_list", "packing list")) if k not in have]
        if missing:  # FTP 2023 para 2.06: both are mandatory for every export
            out.append(f"No readable {' or '.join(missing)} has been uploaded")
    n = sum(1 for d in s.discrepancies if d.status == "open" and d.severity == "critical")
    if n:
        out.append(f"{n} critical discrepanc{'y is' if n == 1 else 'ies are'} still open")
    r = sum(1 for d in s.discrepancies if d.status == "review")
    if r:
        out.append(f"{r} item{' is' if r == 1 else 's are'} marked for manual review")
    if s.documents and not s.confirmed_hs:  # the documents agreeing on a code does not make it right
        out.append("The HS code has not been confirmed by a person")
    return out


def broken(a: dict) -> bool:
    """A change after this approval was recorded. Approvals stored by older versions carry only the superseded_logged mark."""
    return bool(a.get("broken_at") or a.get("superseded_logged"))


def note_change(s: Shipment) -> bool:
    """Called after every change: records the moment the approved data became different. True when the seal broke just now."""
    a = s.approval or {}
    if not a or broken(a) or a.get("fingerprint") == reviewed(s):
        return False
    s.approval = {**a, "broken_at": now().isoformat(), "superseded_logged": True}
    return True


def state(s: Shipment) -> dict:
    a = s.approval or {}
    if not a:
        return {"status": "not_approved", "by": None, "role": None, "at": None, "blockers": blockers(s)}
    ok = not broken(a) and a.get("fingerprint") == reviewed(s)
    return {"status": "approved" if ok else "superseded", "by": a["by"], "role": a.get("role"), "at": a["at"], "blockers": blockers(s), "bank_change": a.get("bank_change"), "broken_at": a.get("broken_at")}


def approve(s: Shipment, by: str, role: str, bank_change: dict | None = None) -> dict:
    """bank_change: the account on the invoice differs from the last approved order, and the reason the approver gave for accepting it."""
    s.approval = {"by": by, "role": role, "at": now().isoformat(), "fingerprint": reviewed(s), **({"bank_change": bank_change} if bank_change else {})}
    return state(s)


def is_approved(s: Shipment) -> bool:
    return state(s)["status"] == "approved"
