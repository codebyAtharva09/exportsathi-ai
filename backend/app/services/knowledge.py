"""HS master, compliance rules engine and incentive estimator (deterministic, cited, versioned)."""
from __future__ import annotations

import csv
import re
from functools import lru_cache
from pathlib import Path

import yaml
from rapidfuzz import fuzz, process

KDIR = Path(__file__).resolve().parents[1] / "knowledge"
RATE_NOTE = "Indicative rate from the ExportSathi master; confirm against the current RoDTEP Appendix 4R / Drawback schedule before filing."


@lru_cache
def hs_master() -> dict[str, dict]:
    with open(KDIR / "hs_master.csv", encoding="utf-8") as fh:
        return {r["hs_code"]: r for r in csv.DictReader(fh)}


@lru_cache
def rules() -> dict:
    with open(KDIR / "rules.yaml", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def hs_lookup(code: str | None) -> dict | None:
    if not code:
        return None
    m = hs_master()
    return m.get(code) or next((r for k, r in m.items() if k.startswith(code[:6])), None)


def hs_search(query: str, limit: int = 5) -> list[dict]:
    """Rank tariff lines for a product description (keywords + fuzzy description match)."""
    q = query.lower().strip()
    if q.replace(".", "").isdigit():
        code = q.replace(".", "")
        return [dict(r, score=100) for k, r in hs_master().items() if k.startswith(code)][:limit]
    choices = {k: f"{r['description']} {r['keywords'].replace(';', ' ')}" for k, r in hs_master().items()}
    ranked = process.extract(q, choices, scorer=fuzz.WRatio, limit=limit)
    out = []
    for _, sc, key in ranked:
        row = hs_master()[key]
        kws = [k for k in row["keywords"].split(";") if k]
        hits = sum(1 for k in kws if re.search(rf"\b{re.escape(k)}\b", q))
        bonus = 12 * hits - (25 if any(k.startswith("non-") for k in kws) and "non" not in q else 0)
        out.append(dict(row, score=min(99, round(sc * 0.85 + bonus))))
    return sorted(out, key=lambda r: -r["score"])


def compliance_plan(hs_codes: list[str], destination: str | None) -> dict:
    """Documents, registrations and destination rules that apply to this shipment, each with its source."""
    r = rules()
    docs = [dict(d, scope="all exports") for d in r["common_documents"]]
    regs = [dict(x, scope="all exports") for x in r["common_registrations"]]
    policies = []
    for hs in hs_codes or []:
        row = hs_lookup(hs)
        ch = hs[:2]
        rule = r["chapters"].get(ch, {})
        for reg in rule.get("registrations", []):
            if reg.get("hs_prefix") and not hs.startswith(reg["hs_prefix"]):
                continue
            if reg["name"] not in {x["name"] for x in regs}:
                regs.append(dict(reg, scope=f"HS chapter {ch}"))
        for d in rule.get("documents", []):
            if d["name"] not in {x["name"] for x in docs}:
                docs.append(dict(d, scope=f"HS chapter {ch}"))
        if row:
            policies.append({"hs_code": hs, "description": row["description"], "policy": row["policy"],
                             "note": row["policy_note"], "epc": row["epc"], "source": "ITC(HS) Schedule 2 (DGFT)",
                             "severity": "action" if row["policy"] != "Free" or row["policy_note"] else "ok"})
    dest = r["destinations"].get(destination or "", {})
    dest_rules = []
    if dest:
        coo = next((d for d in docs if d["name"] == "Certificate of Origin"), None)
        if coo:
            coo["note"] = dest["coo"]
        if dest.get("fta"):
            dest_rules.append({"name": f"Claim {dest['fta']} benefits for the buyer", "severity": "ok", "source": dest["fta"]})
        if any(h[:2] in r["food_chapters"] for h in hs_codes or []) and dest.get("food_rule"):
            dest_rules.append(dict(dest["food_rule"], source=f"Import rules, {destination}"))
    actions = sum(1 for x in regs + dest_rules + policies if x.get("severity") == "action")
    return {"rule_version": r["version"], "policies": policies, "documents": docs, "registrations": regs,
            "destination_rules": dest_rules, "fta": dest.get("fta"), "action_count": actions}


def incentives(items: list[dict], currency: str | None, fx_to_inr: float | None = None) -> dict:
    """Estimate RoDTEP/RoSCTL and Drawback on FOB value per HS line (indicative)."""
    fx = fx_to_inr or {"USD": 84.0, "EUR": 91.0, "GBP": 107.0, "AED": 22.9, "INR": 1.0}.get((currency or "USD").upper(), 84.0)
    lines, total = [], 0.0
    for it in items or []:
        row = hs_lookup(it.get("hs_code"))
        amount = it.get("amount") or ((it.get("qty") or 0) * (it.get("unit_price") or 0))
        if not row or not amount:
            continue
        fob_inr = amount * fx
        scheme = "RoSCTL" if row["chapter"] in {"61", "62", "63"} else "RoDTEP"
        r1, r2 = float(row["rodtep_rate"] or 0), float(row["drawback_rate"] or 0)
        b1, b2 = fob_inr * r1 / 100, fob_inr * r2 / 100
        total += b1 + b2
        lines.append({"hs_code": row["hs_code"], "description": it.get("description") or row["description"], "fob_inr": round(fob_inr),
                      "schemes": [{"scheme": scheme, "rate_pct": r1, "benefit_inr": round(b1)},
                                  {"scheme": "Duty Drawback", "rate_pct": r2, "benefit_inr": round(b2)}]})
    return {"fx_rate": fx, "currency": currency, "lines": lines, "total_benefit_inr": round(total), "note": RATE_NOTE,
            "other_schemes": [s for s in rules()["incentive_schemes"] if s["code"] in {"AA", "EPCG"}]}
