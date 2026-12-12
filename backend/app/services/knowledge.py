"""HS master, compliance rules engine and incentive estimator (deterministic, cited, versioned)."""
from __future__ import annotations

import csv
import re
from functools import lru_cache
from pathlib import Path

import yaml
from rapidfuzz import fuzz, process

KDIR = Path(__file__).resolve().parents[1] / "knowledge"
RATE_NOTE = ("Benefits are calculated only for lines whose rate has been verified against the current RoDTEP Appendix 4R / "
             "CBIC Drawback Schedule (source and effective date shown). Estimated eligibility is not confirmed entitlement.")
FX_NOTE = "Indicative conversion for estimation only; the Shipping Bill uses the CBIC-notified exchange rate."
INDICATIVE_FX = {"USD": 84.0, "EUR": 91.0, "GBP": 107.0, "AED": 22.9, "INR": 1.0}
SCHEME_BASIS = {"RoDTEP": "% of FOB value for the 8-digit line, subject to per-unit caps, claimed on the Shipping Bill (RoDTEP Appendix 4R)",
                "RoSCTL": "% of FOB value for apparel/made-ups (Chapters 61, 62, 63) under the RoSCTL schedule",
                "DBK": "All Industry Rate as % of FOB for the tariff item, per the CBIC Drawback Schedule"}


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


@lru_cache
def _kw_freq() -> dict[str, int]:
    freq: dict[str, int] = {}
    for r in hs_master().values():
        for k in filter(None, r["keywords"].split(";")):
            for w in {k, *k.split()}:
                freq[w] = freq.get(w, 0) + 1
    return freq


def kw_hit(k: str, q: str) -> bool:
    return bool(re.search(rf"\b{re.escape(k)}(?:s|es)?\b", q))


def hs_search(query: str, limit: int = 5) -> list[dict]:
    """Rank tariff lines for a product description.

    Score = fuzzy description match + keyword evidence, where a keyword shared by several lines (e.g. 'rice')
    counts less than a distinguishing one (e.g. 'basmati'). Generic-only matches therefore stay below the
    confidence needed to skip the clarifying question.
    """
    q = query.lower().strip()
    if q.replace(".", "").isdigit():
        code = q.replace(".", "")
        return [dict(r, score=100) for k, r in hs_master().items() if k.startswith(code)][:limit]
    choices = {k: f"{r['description']} {r['keywords'].replace(';', ' ')}" for k, r in hs_master().items()}
    ranked = process.extract(q, choices, scorer=fuzz.WRatio, limit=max(limit, 8))
    freq = _kw_freq()
    out = []
    for _, sc, key in ranked:
        row = hs_master()[key]
        kws = [k for k in row["keywords"].split(";") if k]
        specific = sum(1 for k in kws if kw_hit(k, q) and freq.get(k, 1) == 1)
        generic = sum(1 for k in kws if kw_hit(k, q) and freq.get(k, 1) > 1)
        neg = any(k.startswith("non-") and kw_hit(k[4:], q) for k in kws) and "non" not in q  # "basmati rice" is not "non-basmati"
        score = sc * 0.6 + 35 * min(specific, 2) + 5 * generic - (15 if neg else 0)
        out.append(dict(row, score=max(1, min(99, round(score)))))
    return sorted(out, key=lambda r: -r["score"])[:limit]


def compliance_plan(hs_codes: list[str], destination: str | None) -> dict:
    """Documents, registrations and destination rules that apply to this shipment, each with its source."""
    r = rules()
    docs = [dict(d, scope="all exports") for d in r["common_documents"]]
    regs = [dict(x, scope="all exports", verified=bool(x.get("verified"))) for x in r["common_registrations"]]
    policies = []
    for hs in hs_codes or []:
        row = hs_lookup(hs)
        ch = hs[:2]
        rule = r["chapters"].get(ch, {})
        for reg in rule.get("registrations", []):
            if reg.get("hs_prefix") and not hs.startswith(reg["hs_prefix"]):
                continue
            if reg["name"] not in {x["name"] for x in regs}:
                regs.append(dict(reg, scope=f"HS chapter {ch}", verified=bool(reg.get("verified"))))
        for d in rule.get("documents", []):
            if d["name"] not in {x["name"] for x in docs}:
                docs.append(dict(d, scope=f"HS chapter {ch}"))
        if row:
            policies.append({"hs_code": hs, "description": row["description"], "policy": row["policy"],
                             "note": row["policy_note"], "epc": row["epc"], "source": "ITC(HS) Schedule 2 (DGFT)",
                             "verified": row.get("policy_verified", "").lower() == "yes",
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
    """Assess RoDTEP/RoSCTL and Duty Drawback per HS line.

    A ₹ figure is produced ONLY when the line's rate is marked verified in hs_master.csv with its source and
    effective date. Otherwise the scheme is shown as 'Rate unavailable for verification'. Nothing is guessed.
    """
    fx = fx_to_inr or INDICATIVE_FX.get((currency or "INR").upper())
    lines, total, verified_lines, unverified_lines = [], 0.0, 0, 0
    for it in items or []:
        row = hs_lookup(it.get("hs_code"))
        amount = it.get("amount") or ((it.get("qty") or 0) * (it.get("unit_price") or 0))
        if not row:
            continue
        fob_inr = amount * fx if (amount and fx) else None
        scheme = "RoSCTL" if row["chapter"] in {"61", "62", "63"} else "RoDTEP"
        verified = row.get("rate_verified", "").lower() == "yes"
        schemes = []
        for name, col, basis in [(scheme, "rodtep_rate", SCHEME_BASIS[scheme]), ("Duty Drawback (AIR)", "drawback_rate", SCHEME_BASIS["DBK"])]:
            rate = row.get(col) or ""
            if verified and rate and fob_inr is not None:
                benefit = fob_inr * float(rate) / 100
                total += benefit
                schemes.append({"scheme": name, "status": "estimated", "rate_pct": float(rate), "benefit_inr": round(benefit), "basis": basis,
                                "source": row.get("rate_source"), "effective_date": row.get("rate_effective_date")})
            else:
                schemes.append({"scheme": name, "status": "rate_unavailable", "rate_pct": None, "benefit_inr": None, "basis": basis,
                                "message": "Rate unavailable for verification", "source": None, "effective_date": None})
        verified_lines += verified
        unverified_lines += not verified
        lines.append({"hs_code": row["hs_code"], "description": it.get("description") or row["description"], "fob_inr": round(fob_inr) if fob_inr else None,
                      "potentially_applicable": True, "schemes": schemes})
    status = "verified" if lines and not unverified_lines else "partial" if verified_lines else "unavailable"
    return {"status": status, "fx_rate": fx, "fx_note": FX_NOTE, "currency": currency, "lines": lines,
            "total_benefit_inr": round(total) if verified_lines else None, "note": RATE_NOTE,
            "other_schemes": [s for s in rules()["incentive_schemes"] if s["code"] in {"AA", "EPCG"}]}
