"""What earlier shipments to the same buyer say about this one.

Only values a named person approved are used as reference, and nothing here changes a document, a finding or the
readiness score: a new price is usually a new deal, not a mistake. A changed bank account is the exception: the
shipment can be approved only with a written reason, which goes into the history and the proof pack.
"""
from __future__ import annotations

from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import AuditLog, Shipment
from . import approval, knowledge
from .reconcile import _company, _same_company, fmt

TERMS = {"currency": "Currency", "incoterm": "Incoterm", "payment_terms": "Payment terms", "port_loading": "Port of loading", "port_discharge": "Port of discharge"}
FIELDS = {**TERMS, "hs_code": "HS code", "qty": "Quantity", "unit_price": "Unit price", "amount": "Amount", "net_wt_kg": "Net weight", "gross_wt_kg": "Gross weight",
          "packages": "Packages", "totals.amount": "Total value", "totals.qty": "Total quantity", "totals.net_wt_kg": "Total net weight",
          "totals.gross_wt_kg": "Total gross weight", "totals.packages": "Total packages", "buyer": "Buyer name", "seller": "Seller name", "destination_country": "Destination country"}


def _flat(v) -> str:
    return " ".join(str(v).lower().split())


def _numbers(s: Shipment) -> tuple:
    g = s.golden_record or {}
    return tuple(_flat(g.get(k) or "") for k in ("purchase_order_doc_no", "commercial_invoice_doc_no"))


def _bank(s: Shipment) -> str | None:
    used = ((s.analysis or {}).get("documents_used") or {}).get("commercial_invoice")
    d = next((d for d in s.documents if d.id == used), None)
    return (d.fields or {}).get("bank_account") if d else None


def _mask(v: str) -> str:
    return f"ending {v[-4:]}"


def earlier(db: Session, s: Shipment) -> list[Shipment]:
    """Shipments to the same buyer created before this one, newest first. The same papers loaded again are not history."""
    if not s.buyer:
        return []
    me, mine = _company(s.buyer), _numbers(s)
    return [o for o in db.scalars(select(Shipment).where(Shipment.id < s.id).order_by(Shipment.id.desc())).all()
            if o.buyer and _same_company(me, _company(o.buyer)) and not (any(mine) and _numbers(o) == mine)]


def _approved(past: list[Shipment]) -> list[Shipment]:
    return sorted((o for o in past if approval.is_approved(o)), key=lambda o: str((o.approval or {}).get("at")), reverse=True)


def _last_bank(good: list[Shipment]) -> tuple[Shipment, str] | None:
    return next(((o, a) for o in good if (a := _bank(o))), None)


def bank_change(db: Session, s: Shipment) -> dict | None:
    """The invoice names another bank account than the last approved shipment to this buyer. Approval then needs a written reason."""
    acct, prev = _bank(s), _last_bank(_approved(earlier(db, s)))
    if not acct or not prev or acct == prev[1]:
        return None
    return {"now": _mask(acct), "before": _mask(prev[1]), "reference": prev[0].reference}


def reference(db: Session, s: Shipment) -> dict:
    past = earlier(db, s)
    good = _approved(past)
    g, rows = s.golden_record or {}, []

    def add(label: str, now, before, o: Shipment, same: bool, note: str = "", alert: bool = False) -> None:
        rows.append({"label": label, "now": now, "before": before, "same": same, "note": note, "alert": alert and not same,
                     "shipment_id": o.id, "reference": o.reference, "approved_at": (o.approval or {}).get("at")})

    acct = _bank(s)
    prev = _last_bank(good)
    if acct and prev:
        add("Bank account on the invoice", _mask(acct), _mask(prev[1]), prev[0], acct == prev[1],
            "Check it with your own accounts team before this invoice goes out.", alert=True)
    for k, label in TERMS.items():
        o = next((o for o in good if (o.golden_record or {}).get(k)), None)
        if o and g.get(k):
            before = o.golden_record[k]
            add(label, g[k], before, o, _flat(g[k]) == _flat(before))
    for it in g.get("items") or []:
        desc = it.get("description") or ""
        hit = next(((o, p) for o in good for p in (o.golden_record or {}).get("items") or []
                    if knowledge._same_product(desc, p.get("description") or "") >= knowledge.MEMORY_MIN), None)
        if not hit:
            continue
        o, p = hit
        cur, was = g.get("currency"), (o.golden_record or {}).get("currency")
        a, b = it.get("unit_price"), p.get("unit_price")
        if a and b:
            unit = lambda c, v, x: f"{c or ''} {fmt(v)} per {(x.get('unit') or 'unit')}".strip()  # noqa: E731
            like = cur == was and (it.get("unit") or "") == (p.get("unit") or "")
            pct = (a - b) / b * 100
            add(f"Unit price: {desc}", unit(cur, a, it), unit(was, b, p), o, like and abs(pct) < 0.05,
                (f"{abs(pct):.1f}% {'higher' if pct > 0 else 'lower'}" if like and abs(pct) >= 0.05 else "" if like else "Different currency or unit, so not compared."))
        if it.get("hs_code") and p.get("hs_code"):
            add(f"HS code: {desc}", it["hs_code"], p["hs_code"], o, it["hs_code"] == p["hs_code"])

    fixed: dict[str, set[int]] = defaultdict(set)
    if past:
        for a in db.scalars(select(AuditLog).where(AuditLog.action == "suggestion_applied", AuditLog.shipment_id.in_([o.id for o in past]))).all():
            f = (a.detail or {}).get("field")
            if f in FIELDS:
                fixed[f].add(a.shipment_id)
    mistakes = sorted(({"label": FIELDS[f], "shipments": len(ids)} for f, ids in fixed.items()), key=lambda x: (-x["shipments"], x["label"]))
    rows.sort(key=lambda r: (not r["alert"], r["same"]))
    return {"buyer": s.buyer, "earlier": len(past), "approved": len(good), "rows": rows, "mistakes": mistakes[:5],
            "shipments": [{"id": o.id, "reference": o.reference, "title": o.title, "approved": approval.is_approved(o), "created_at": o.created_at} for o in past[:8]]}
