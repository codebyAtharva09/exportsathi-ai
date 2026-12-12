"""Which shipment needs attention first. A fixed points table, so every priority can be explained line by line."""
from __future__ import annotations

import math

from ..models import Shipment
from . import approval, impact


def priority(s: Shipment) -> dict:
    """Return {score 0-100, level, reasons[]}. Higher score = look at it sooner."""
    reasons: list[tuple[int, str]] = []
    discs = s.discrepancies
    crit = sum(1 for d in discs if d.status == "open" and d.severity == "critical")
    review = sum(1 for d in discs if d.status == "review")
    removed = any(d.status == "open" and d.code == "hs_line_omitted" for d in discs)
    if removed:
        reasons.append((20, "HS code on the documents was removed from the tariff"))
    if crit:
        reasons.append((min(40, 10 * crit), f"{crit} critical difference{'s' if crit != 1 else ''} open"))
    if review:
        reasons.append((min(20, 10 * review), f"{review} item{'s' if review != 1 else ''} waiting for manual review"))
    stake = impact.at_stake(s)
    if stake and stake.get("inr"):
        # about 5 points at ₹10,000 at stake, 20 points at ₹10 lakh or more
        pts = int(max(0, min(20, 5 * (math.log10(abs(stake["inr"])) - 3))))
        if pts:
            reasons.append((pts, f"Invoice differs from the agreed total by {stake['currency']} {abs(stake['amount']):,.0f}"))
    types = {d.doc_type for d in s.documents}
    if s.documents and not {"commercial_invoice", "packing_list"} <= types:
        reasons.append((10, "Commercial invoice or packing list missing"))
    st = approval.state(s)["status"]
    if st == "superseded":
        reasons.append((15, "Data changed after approval; needs approving again"))
    score = min(100, sum(p for p, _ in reasons))
    if st == "approved" and score == 0:
        level = "done"
    else:
        level = "high" if score >= 40 else "medium" if score >= 20 else "low"
    return {"score": score, "level": level, "reasons": [r for _, r in sorted(reasons, key=lambda x: ("removed from the tariff" not in x[1], -x[0]))]}  # a removed code blocks everything else, so it is named first
