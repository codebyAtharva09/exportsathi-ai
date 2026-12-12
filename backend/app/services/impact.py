"""What a discrepancy is worth in money, worked out from the findings at response time (nothing is stored).

amount = value on the document minus the suggested value, signed (positive = the document overstates). Only money findings
get an impact: total amount, item amount, unit price, and quantity when a unit price is known. Findings are never added up
(they overlap: a wrong price also makes the line amount and the total wrong); `at_stake` is the one safe headline number.
"""
from __future__ import annotations

from ..models import Discrepancy, Shipment
from . import fx_rates
from .reconcile import fmt

MONEY = {"total_amount_mismatch", "item_amount_mismatch", "item_unit_price_mismatch", "item_qty_mismatch", "arithmetic", "total_vs_lines"}


def _inr(s: Shipment, amount: float, cur: str | None) -> tuple[int | None, str]:
    """Rupees at the rate this shipment already uses, so every figure on it agrees; otherwise at the ICEGATE rate held now."""
    inc = (s.analysis or {}).get("incentives") or {}
    if inc.get("fx_rate") and (inc.get("currency") or "").upper() == (cur or "").upper():
        fx, why = inc["fx_rate"], inc.get("fx_note") or ""
    else:
        fx, why = (fx_rates.rate(cur) if cur else None), fx_rates.note()
    if not fx:
        return None, "no ICEGATE rate for this currency, so no INR figure"
    return round(amount * fx), f"converted at {fmt(float(fx))} INR per {cur}. {why}".rstrip(". ")


def _num(v) -> float | None:
    try:
        return None if v is None or isinstance(v, bool) else float(v)
    except (TypeError, ValueError):
        return None


def _rodtep_rate(s: Shipment, item_index: int | None) -> float | None:
    """RoDTEP % for the line, only when its status is 'estimated' (a verified rate on an official page)."""
    items = (s.golden_record or {}).get("items") or []
    if item_index is None or item_index >= len(items):
        return None
    desc = items[item_index].get("description")
    for ln in ((s.analysis or {}).get("incentives") or {}).get("lines") or []:
        if ln.get("description") == desc:
            for sc in ln.get("schemes") or []:
                if sc.get("scheme") == "RoDTEP" and sc.get("status") == "estimated" and sc.get("rate_pct") is not None:
                    return float(sc["rate_pct"])
    return None


def of(s: Shipment, d: Discrepancy) -> dict | None:
    """{amount, currency, inr, rodtep_inr, basis} for one finding, or None."""
    if d.code not in MONEY:
        return None
    sug, g = d.suggestion or {}, s.golden_record or {}
    new = _num(sug.get("value"))
    if new is None:
        return None
    docs = {x.id: x for x in s.documents}
    wrong = next((i for i in sug.get("apply_to", []) if i in docs), None)
    if wrong is None:
        return None
    dt = docs[wrong].doc_type
    old = _num((d.values or {}).get(dt))
    cur = g.get("currency")
    if old is None or not cur:
        return None
    unit = ""
    item = (g.get("items") or [None])[d.item_index] if d.item_index is not None and d.item_index < len(g.get("items") or []) else None
    if d.code in {"total_amount_mismatch", "total_vs_lines"} or d.code in {"item_amount_mismatch", "arithmetic"}:
        amount = old - new
        basis = f"{fmt(old)} on the document minus {fmt(new)} suggested = {fmt(round(amount, 2))} {cur}"
    elif d.code == "item_unit_price_mismatch":
        qty = _num((item or {}).get("qty"))
        if not qty:
            return None
        unit = f" {(item or {}).get('unit') or ''}".rstrip()
        amount = (old - new) * qty
        basis = f"({fmt(old)} - {fmt(new)}) per unit x {fmt(qty)}{unit} = {fmt(round(amount, 2))} {cur}"
    else:  # item_qty_mismatch: only when a unit price is known
        price = _num((item or {}).get("unit_price"))
        if not price:
            return None
        unit = f" {(item or {}).get('unit') or ''}".rstrip()
        amount = (old - new) * price
        basis = f"({fmt(old)} - {fmt(new)}){unit} x {fmt(price)} {cur} per unit = {fmt(round(amount, 2))} {cur}"
    amount = round(amount, 2)
    inr, fx_note = _inr(s, amount, cur)
    rate = _rodtep_rate(s, d.item_index) if d.code != "total_amount_mismatch" and d.code != "total_vs_lines" else None
    rodtep = round(inr * rate / 100) if (rate is not None and inr is not None) else None
    if rodtep is not None:
        basis += f"; RoDTEP at the verified {rate}% rate on {fmt(inr)} INR = {fmt(rodtep)} INR"
    return {"amount": amount, "currency": cur, "inr": inr, "rodtep_inr": rodtep, "basis": f"{basis}; {fx_note}."}


def annotate(s: Shipment) -> None:
    """Attach `impact` to each discrepancy of the shipment for the response (a plain attribute, not a column)."""
    for d in s.discrepancies:
        d.impact = of(s, d)


def at_stake(s: Shipment) -> dict | None:
    """Only the difference between the invoice total and the agreed total; None when they agree or either is missing."""
    g = s.golden_record or {}
    agreed, cur = _num((g.get("totals") or {}).get("amount")), g.get("currency")
    inv_id = ((s.analysis or {}).get("documents_used") or {}).get("commercial_invoice")
    inv = next((x for x in s.documents if x.id == inv_id), None)
    total = _num(((inv.fields if inv else {}) or {}).get("totals", {}).get("amount")) if inv else None
    if agreed is None or total is None or not cur or (inv.fields.get("currency") or cur) != cur or abs(total - agreed) <= max(0.005 * agreed, 1):
        return None
    diff = round(total - agreed, 2)
    return {"amount": diff, "currency": cur, "inr": _inr(s, diff, cur)[0]}
