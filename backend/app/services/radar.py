"""Regulatory radar, compliance passport, what-if comparison across markets, requirement map and masters.

Everything here is derived from the evidence register, the tariff change lists and the rule base. Nothing is invented:
an event or node is only as verified as the official page that backs it, and says so.
"""
from __future__ import annotations

import csv
import re
from collections import defaultdict
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Registration, Shipment
from . import evidence, knowledge, rag, tariff

CHANGES = knowledge.KDIR / "tariff_changes.csv"
SOON = 30  # days


# ------------------------------------------------------------------ helpers
def _codes(s: Shipment) -> set[str]:
    """8-digit codes this shipment relies on: the confirmed code, the golden record and every uploaded document."""
    out = {s.confirmed_hs} if s.confirmed_hs else set()
    lists = [(s.golden_record or {}).get("items") or []] + [(d.fields or {}).get("items") or [] for d in s.documents]
    out |= {i["hs_code"] for items in lists for i in items if len(i.get("hs_code") or "") == 8}
    return out


def _dest(s: Shipment) -> str | None:
    return (s.golden_record or {}).get("destination_country") or s.destination_country or ((s.intake or {}).get("fields") or {}).get("destination_country")


def _ref(s: Shipment, reason: str, impact: float | None = None) -> dict:
    return {"id": s.id, "reference": s.reference, "title": s.title, "reason": reason, "impact_inr": impact}


# ------------------------------------------------------------------ radar
def events(db: Session) -> list[dict]:
    ships = db.scalars(select(Shipment)).all()
    out = []
    by_doc: dict[str, list[dict]] = defaultdict(list)
    with open(CHANGES, encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            by_doc[r["doc"]].append(r)
    titles = {d["id"]: d["title"] for d in rag.manifest()["documents"]}
    for doc, rows in by_doc.items():
        eff = min(r["effective"] for r in rows)
        n = {k: sum(1 for r in rows if r["change"] == k) for k in ("added", "omitted", "re-described")}
        omitted = {r["hs_code"]: r for r in rows if r["change"] == "omitted"}
        first = next((r for r in rows if r["change"] == "omitted"), rows[0])
        affected = []
        for s in ships:
            used = sorted(_codes(s) & omitted.keys())
            if used:
                affected.append(_ref(s, "Uses " + ", ".join(f"{c} ({omitted[c]['description']})" for c in used) + f", omitted w.e.f. {eff}. Reclassify before filing."))
        out.append({"id": f"tariff:{doc}", "kind": "Tariff lines", "title": titles.get(doc, doc), "effective": eff,
                    "summary": f"{n['added']} lines added, {n['omitted']} omitted" + (f", {n['re-described']} re-described" if n["re-described"] else "")
                               + " in the RoDTEP tariff schedule.",
                    "chapters": sorted({r["hs_code"][:2] for r in rows}),
                    "citation": rag.verify(doc, int(first["page"]), [first["hs_code"]]), "affected": affected})
    for pc in evidence.register().get("policy_conditions") or []:
        affected = []
        for s in ships:
            dest = _dest(s)
            if dest and any(c["id"] == pc["id"] and c["applies"] for hs in _codes(s) & set(pc["hs"]) for c in evidence.destination_conditions(hs, dest)):
                affected.append(_ref(s, f"Ships {', '.join(sorted(_codes(s) & set(pc['hs'])))} to {dest}: {pc['name']} applies."))
        out.append({"id": f"policy:{pc['id']}", "kind": "Export policy", "title": pc["name"], "effective": pc["effective"], "summary": pc["statement"],
                    "chapters": sorted({h[:2] for h in pc["hs"]}), "citation": evidence.cite(pc["cite"]), "affected": affected})
    sv = evidence.scheme_validity()
    if sv["valid_to"]:
        affected = []
        for s in ships:
            tot = ((s.analysis or {}).get("incentives") or {}).get("total_benefit_inr")
            if tot:
                affected.append(_ref(s, f"Its RoDTEP estimate of Rs {tot:,} depends on the scheme being in force; the verified notifications end on {sv['valid_to']}.", tot))
        out.append({"id": "scheme:rodtep", "kind": "Scheme validity", "title": f"RoDTEP verified in force until {sv['valid_to']}", "effective": sv["valid_to"],
                    "summary": sv["beyond"] or "No notification beyond this date was found in the source set.", "chapters": [],
                    "citation": (sv["citations"] or [None])[0], "affected": affected})
    return sorted(out, key=lambda e: (e["effective"], e["id"]), reverse=True)


# ------------------------------------------------------------------ compliance passport
def kinds() -> list[str]:
    """Registrations an exporter holds once (per-contract registrations are excluded: they belong to a shipment)."""
    r = knowledge.rules()
    names = [x["name"] for x in r["common_registrations"]] + [x["name"] for ch in r["chapters"].values() for x in ch.get("registrations", [])]
    return [n for n in dict.fromkeys(names) if "contract registration" not in n.lower()]


def _status(valid_to: str, today: date) -> tuple[int | None, str]:
    if not valid_to:
        return None, "no expiry"
    left = (date.fromisoformat(valid_to) - today).days
    return left, "expired" if left < 0 else "expiring" if left <= SOON else "valid"


def passport(db: Session, today: date | None = None) -> dict:
    today = today or date.today()
    regs = []
    for r in db.scalars(select(Registration).order_by(Registration.kind)).all():
        left, st = _status(r.valid_to, today)
        regs.append({"id": r.id, "kind": r.kind, "number": r.number, "valid_to": r.valid_to or None, "days_left": left, "status": st})
    return {"kinds": kinds(), "registrations": regs}


def valid_kinds(db: Session) -> set[str]:
    """Registration kinds on file and not expired."""
    return {r["kind"] for r in passport(db)["registrations"] if r["status"] != "expired"}


def set_registration(db: Session, kind: str, number: str, valid_to: str | None) -> str:
    """Upsert one registration per kind. Raises ValueError for an unknown kind or a bad date."""
    if kind not in kinds():
        raise ValueError(f"Unknown registration '{kind}'. Choose one of: {', '.join(kinds())}")
    if valid_to:
        try:
            date.fromisoformat(valid_to)
        except ValueError:
            raise ValueError("valid_to must be an ISO date (YYYY-MM-DD)") from None
    row = db.scalar(select(Registration).where(Registration.kind == kind))
    if row:
        row.number, row.valid_to = number, valid_to or ""
    else:
        db.add(Registration(kind=kind, number=number, valid_to=valid_to or ""))
    db.flush()
    return kind


def needing(db: Session, kind: str) -> list[Shipment]:
    return [s for s in db.scalars(select(Shipment)).all()
            if kind in {r["name"] for r in ((s.analysis or {}).get("compliance") or {}).get("registrations", [])}]


# ------------------------------------------------------------------ what-if: same goods, other markets and exporter categories
def _items(s: Shipment) -> list[dict]:
    items = (s.golden_record or {}).get("items") or []
    return [dict(i, hs_code=s.confirmed_hs or i.get("hs_code")) if len(items) == 1 else i for i in items]


def what_if(s: Shipment) -> dict:
    g, codes = s.golden_record or {}, sorted(_codes(s))
    cur = _dest(s)
    markets = []
    for dest, d in knowledge.rules()["destinations"].items():
        plan = knowledge.compliance_plan(codes, dest)
        acts = [x["name"] for x in plan["destination_rules"] + plan["policies"] if x.get("name") and x.get("severity") in ("action", "info")
                and not x["name"].startswith("Claim ") and not x["name"].startswith("Reclassify")]
        markets.append({"destination": dest, "current": dest == cur, "fta": d.get("fta"), "origin_certificate": d.get("coo"), "actions": list(dict.fromkeys(acts))})
    ship_date = g.get("commercial_invoice_date") or g.get("purchase_order_date")
    cats = []
    for cat, label in evidence.CATEGORY_LABEL.items():
        inc = knowledge.incentives(_items(s), g.get("currency"), on=ship_date, golden=g, exporter_category=cat)
        rates = [sc["rate_pct"] for ln in inc["lines"] for sc in ln["schemes"][:1] if sc.get("rate_pct") is not None]
        cats.append({"category": cat, "label": label, "total_inr": inc["total_benefit_inr"], "rates": rates})
    note = ("Compares the same goods across the markets in the rule base and RoDTEP across exporter categories. Figures appear only where the rate "
            "and the scheme are verified; otherwise the total is empty.")
    if not codes:
        note = "No HS code is known for this shipment yet, so only destination-independent rules are compared. " + note
    return {"hs_codes": codes, "note": note, "markets": markets, "categories": cats}


# ------------------------------------------------------------------ requirement map
def requirement_map(hs: str, destination: str | None, category: str | None) -> dict | None:
    if not re.fullmatch(r"\d{8}", hs or "") or not knowledge.hs_lookup(hs):
        return None
    row, plan = knowledge.hs_lookup(hs), knowledge.compliance_plan([hs], destination)
    nodes, edges = [], []

    def node(id, col, type, label, detail="", verified=False, citations=None, source=None):
        nodes.append({"id": id, "col": col, "type": type, "label": label, "detail": detail, "verified": bool(verified), "citations": citations or [], "source": source})

    def edge(a, b, why):
        edges.append({"from": a, "to": b, "why": why})

    line = tariff.get(hs)
    ts = evidence.tariff_status(hs)
    node("hs", 0, "hs_line", hs, f"{row['description']}" + (f". Tariff status: {ts['status']}." if ts else ""), bool(line) or bool(ts and ts["verified"]),
         (ts or {}).get("citations"), f"{line['source_doc']}, p.{line['page']}" if line else "ExportSathi product list")
    node("chapter", 1, "chapter", f"Chapter {hs[:2]}", "Registrations and documents the rule base attaches to this HS chapter.", False, [], "Rule base " + plan["rule_version"])
    edge("hs", "chapter", "First two digits of the HS code")
    dest = knowledge.rules()["destinations"].get(destination or "")
    if destination:
        node("market", 1, "market", destination, (f"FTA: {dest['fta']}. " if dest and dest.get("fta") else "") + (f"Origin certificate: {dest['coo']}" if dest else
             "Destination not in the rule base; destination rules are not available."), bool(dest), [], "Rule base")
        edge("hs", "market", "Destination of the shipment")
    for i, p in enumerate(plan["policies"]):
        nid = f"policy:{i}"
        node(nid, 2, "policy", p.get("title") or p.get("name") or f"Export policy: {p['policy']}", p.get("note") or "", p.get("verified"), p.get("citations"), p.get("source"))
        conditional = p.get("title") is not None
        edge("market" if conditional and destination else "hs", nid, "Depends on the destination" if conditional else "ITC(HS) export policy for the line")
    for r in plan["registrations"]:
        nid = f"reg:{r['name']}"
        node(nid, 2, "registration", r["name"], f"Scope: {r['scope']}. Severity: {r['severity']}.", r.get("verified"), [], r.get("source"))
        edge("chapter" if r["scope"].startswith("HS chapter") else "hs", nid, r["scope"])
    rod = evidence.rodtep(hs, None, date.today(), category)
    node("scheme:rodtep", 2, "scheme", "RoDTEP", rod["message"] + (f" {rod['reason']}" if rod.get("reason") else ""),
         rod["status"] != "rate_unavailable" and all(c.get("verification") in ("verified_on_page", "verified_absent") for c in rod["citations"]) and bool(rod["citations"]),
         rod["citations"], rod.get("source"))
    edge("hs", "scheme:rodtep", "Incentive attached to the 8-digit line" + (f" ({category})" if category else ""))
    for d in plan["documents"]:
        nid = f"doc:{d['name']}"
        node(nid, 3, "document", d["name"], d.get("note") or "", False, [], f"Rule base ({d['scope']})")
        edge("market" if destination and d["name"] == "Certificate of Origin" else "chapter" if d["scope"].startswith("HS chapter") else "hs", nid, d["scope"])
    for i, r in enumerate(plan["destination_rules"]):
        nid = f"rule:{i}"
        node(nid, 3, "market_rule", r["name"], f"Severity: {r['severity']}", r.get("verified"), [], r.get("source"))
        edge("market", nid, f"Rule for {destination}")
    return {"hs_code": hs, "destination": destination, "nodes": nodes, "edges": edges}


# ------------------------------------------------------------------ masters (from approved shipments only)
def product_memory(db: Session, exclude: int | None = None) -> list[dict]:
    """Products on approved shipments with the HS code the exporter confirmed for them, oldest first (so the latest wins a tie)."""
    from . import approval

    out = []
    for s in db.scalars(select(Shipment).order_by(Shipment.updated_at)).all():
        if s.id == exclude or not approval.is_approved(s):
            continue
        for it in _items(s):
            if it.get("description") and re.fullmatch(r"\d{8}", it.get("hs_code") or ""):
                out.append({"description": it["description"], "hs_code": it["hs_code"], "reference": s.reference, "approved_at": (s.approval or {}).get("at")})
    return out


def masters(db: Session) -> dict:
    from . import approval

    ships = [s for s in db.scalars(select(Shipment).order_by(Shipment.updated_at)).all() if approval.is_approved(s)]
    exp: dict[str, dict] = {}
    cust: dict[str, dict] = {}
    prod: dict[str, dict] = {}
    for s in ships:  # oldest first, so the last write is the most recent shipment
        g = s.golden_record or {}
        sd, bd = g.get("seller_details") or {}, g.get("buyer_details") or {}
        for book, name, rec in ((exp, sd.get("name") or g.get("seller"), {"address": sd.get("address"), "iec": sd.get("iec"), "gstin": sd.get("gstin")}),
                                (cust, bd.get("name") or g.get("buyer"), {"address": bd.get("address")})):
            if name:
                e = book.setdefault(name.strip().lower(), {"shipments": 0})
                e.update(name=name, **rec, country=g.get("destination_country") if book is cust else "India", port_discharge=g.get("port_discharge"),
                         incoterm=g.get("incoterm"), currency=g.get("currency"), last_reference=s.reference)
                e["shipments"] += 1
        for it in g.get("items") or []:
            if it.get("description"):
                prod[it["description"].strip().lower()] = {"description": it["description"], "hs_code": it.get("hs_code"), "unit": it.get("unit"),
                                                          "last_price": it.get("unit_price"), "currency": g.get("currency"), "last_reference": s.reference}
    return {"customers": list(cust.values()), "exporters": list(exp.values()), "products": list(prod.values())}
