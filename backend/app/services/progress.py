"""Where a shipment stands in the guided flow, and the one next thing to do."""
from __future__ import annotations

from ..models import Shipment
from . import approval, casefile, evidence

LABELS = {"commercial_invoice": "commercial invoice", "packing_list": "packing list"}


def product(s: Shipment) -> str:
    items = (s.golden_record or {}).get("items") or []
    return (items[0].get("description") if items else None) or ((s.intake or {}).get("fields") or {}).get("product") or ""


def _hs_open(s: Shipment) -> bool:
    if any(d.code == "hs_line_unconfirmed" and d.status == "open" for d in s.discrepancies):
        return True
    if s.confirmed_hs:
        return False
    items = (s.golden_record or {}).get("items") or []
    codes = [i.get("hs_code") or "" for i in items]
    if not s.documents or not codes or any(len(c) != 8 for c in codes):
        return True
    return any((ts := evidence.tariff_status(c)) and ts["status"] == "omitted" for c in set(codes))


def next_step(s: Shipment) -> tuple[str, str]:
    """(step, next_action): details | hs | documents | check | approve | done."""
    from .intake import REQUIRED

    fields = (s.intake or {}).get("fields")
    if not s.documents and not (fields and all(fields.get(k) for k in REQUIRED)):
        return "details", "Complete the shipment details"
    if s.documents and all(d.doc_type == "unknown" for d in s.documents):
        return "documents", "Upload a readable export document"
    if _hs_open(s):
        return "hs", ("Confirm the HS code for each goods line" if s.confirmed_hs else "Confirm the HS code")
    have = casefile.covers(s.documents)  # an "invoice cum packing list" is both
    missing = [LABELS[k] for k in LABELS if k not in have]
    if missing:
        return "documents", "Upload the " + " and the ".join(missing)
    open_ = [d for d in s.discrepancies if d.status in ("open", "review")]
    crit, warn = sum(d.severity == "critical" for d in open_), sum(d.severity == "warning" for d in open_)
    if crit:
        return "check", f"Resolve {crit} critical difference{'s' if crit != 1 else ''}"
    if warn:
        return "check", f"Review {warn} warning{'s' if warn != 1 else ''}"
    st = approval.state(s)["status"]
    if st == "approved":
        return "done", "Hand off for filing"
    if s.documents and not s.confirmed_hs:
        return "hs", "Confirm the HS code"
    return "approve", "Approve again: data changed" if st == "superseded" else "Approve the shipment data"
