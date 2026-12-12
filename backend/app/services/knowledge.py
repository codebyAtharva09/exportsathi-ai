"""HS master, compliance rules engine and incentive estimator (deterministic, cited, versioned)."""
from __future__ import annotations

import csv
import re
from functools import lru_cache
from pathlib import Path

import yaml
from rapidfuzz import fuzz, process

from . import tariff

MIN_MATCH = 45  # below this the app says "no confident match" instead of showing an unrelated code
KDIR = Path(__file__).resolve().parents[1] / "knowledge"
RATE_NOTE = ("A benefit is calculated only when the rate is found on the cited page of the official schedule AND the tariff line "
             "and the scheme are confirmed in force on the shipment date by an official document in the source set. "
             "Otherwise the cited rate is shown without a figure. Estimated eligibility is not confirmed entitlement.")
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
    if code in m:
        return m[code]
    line = tariff.get(code)
    if line:
        return _from_tariff(line)
    # Only an incomplete code may fall back to a line that starts with it; a full but unknown code is unknown.
    return next((r for k, r in m.items() if k.startswith(code[:6])), None) if len(code) < 8 else None


def _from_tariff(line: dict) -> dict:
    """A tariff line outside the curated master. Its export policy has not been reviewed, and says so."""
    desc = f"{line['description']} ({line['heading']})" if line["heading"] and line["description"].lower() != line["heading"].lower() else line["description"]
    return {"hs_code": line["hs_code"], "description": desc, "chapter": line["hs_code"][:2], "policy": "Not reviewed",
            "policy_note": "Export policy for this line has not been reviewed here; check ITC(HS) Schedule 2 before shipping.",
            "policy_verified": "no", "epc": "", "line_status": line["status"], "keywords": ""}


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
    q = re.sub(r"\([^)]*\)", " ", query.lower()).strip() or query.lower().strip()  # "(1121 golden sella)" is variety, not the product
    thing = tariff.words(q)
    if q.replace(".", "").isdigit():
        code = q.replace(".", "")
        found = {k: r for k, r in hs_master().items() if k.startswith(code)}
        for k, ln in tariff.lines().items():
            if k.startswith(code) and k not in found and ln["status"] == "current":
                found[k] = _from_tariff(ln)
        return [dict(r, score=100) for r in found.values()][:limit]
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
        omitted = row.get("line_status", "").startswith("omitted")  # legacy tariff line: keep visible, rank below current lines
        if not specific and not generic:  # spelling similarity alone is not evidence
            continue
        score = sc * 0.6 + 35 * min(specific, 2) + 5 * generic - (15 if neg else 0) - (20 if omitted else 0)
        # A product word the line does not cover ("ceramic TILES" against ceramic tableware) counts against it.
        have = set(tariff.words(f"{row['description']} {row['keywords'].replace(';', ' ')}"))
        if thing and tariff.known(thing[-1]) and not any(thing[-1] in h or h in thing[-1] for h in have):
            score -= 22
        out.append(dict(row, score=max(1, min(99, round(score)))))
    full = tariff.search(q, max(limit + 3, 30))
    by_code = {r["hs_code"]: r for r in out}
    for r in full:  # a curated line also found in the full tariff keeps the higher of the two scores
        if r["hs_code"] in by_code and r["score"] > by_code[r["hs_code"]]["score"]:
            by_code[r["hs_code"]].update(score=r["score"], matched=r["matched"])
    out += [dict(_from_tariff(r), score=r["score"], heading=r["heading"], heading_only=r["heading_only"], matched=r["matched"])
            for r in full[:limit + 3] if r["hs_code"] not in by_code]
    return sorted((r for r in out if r["score"] >= MIN_MATCH), key=lambda r: -r["score"])[:limit]


def compliance_plan(hs_codes: list[str], destination: str | None) -> dict:
    """Documents, registrations and destination rules that apply to this shipment, each with its source."""
    from . import evidence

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
            ev = evidence.policy(hs)
            policies.append({"hs_code": hs, "description": row["description"], "policy": row["policy"],
                             "note": (ev or {}).get("statement") or row["policy_note"], "epc": row["epc"],
                             "source": (f"{ev['citations'][0]['title']}, p.{ev['citations'][0]['page']}" if ev and ev["citations"] else "ITC(HS) Schedule 2 (DGFT) - not verified"),
                             "citations": (ev or {}).get("citations", []), "caveat": (ev or {}).get("caveat"),
                             "verified": bool(ev and ev["verified"]),
                             "verification": (ev or {}).get("verification", "no_source"),
                             "severity": "action" if row["policy"] != "Free" or row["policy_note"] else "ok"})
            for dc in evidence.destination_conditions(hs, destination):
                policies.append({"hs_code": hs, "name": dc["name"] if dc["applies"] else None, "title": dc["name"], "description": row["description"],
                                 "policy": "Condition (" + ("applies" if dc["applies"] else "not applicable" if dc["applies"] is False else "check") + ")",
                                 "note": f"{dc['statement']} {dc['note']}", "epc": row["epc"],
                                 "source": f"{dc['citations'][0]['title']}, p.{dc['citations'][0]['page']}",
                                 "citations": dc["citations"] + dc["supersedes"][:1], "verified": dc["verified"], "verification": dc["verification"],
                                 "effective": dc["effective"], "severity": dc["severity"]})
            ts = evidence.tariff_status(hs)
            if ts and ts["status"] == "omitted":
                policies.append({"hs_code": hs, "name": f"Reclassify: tariff line {hs} omitted", "description": row["description"],
                                 "policy": "Omitted", "note": ts["statement"], "epc": row["epc"],
                                 "source": f"{ts['citations'][0]['title']}, p.{ts['citations'][0]['page']}", "citations": ts["citations"],
                                 "verified": ts["verified"], "verification": ts["verification"], "replaced_by": ts["replaced_by"],
                                 "severity": "action"})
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


def incentives(items: list[dict], currency: str | None, fx_to_inr: float | None = None, on=None, golden: dict | None = None,
               exporter_category: str | None = None) -> dict:
    """Assess RoDTEP/RoSCTL and Duty Drawback per HS line from the evidence register (see services/evidence.py).

    A ₹ figure is produced ONLY when the rate is verified on its official page and the line and scheme are confirmed
    in force on the shipment date. Otherwise the cited rate (if any) is shown with the reason no figure is given, or
    'Rate unavailable for verification'. Nothing is guessed.
    """
    from datetime import date

    from . import evidence

    on = evidence.parse_date(on) or date.today()
    fx = fx_to_inr or INDICATIVE_FX.get((currency or "INR").upper())
    bag = evidence.bag_weight(golden)
    lines, total, estimated = [], 0.0, 0
    any_rate_found = False
    for it in items or []:
        row = hs_lookup(it.get("hs_code"))
        if not row:
            continue
        hs = it.get("hs_code") if hs_master().get(it.get("hs_code") or "") or tariff.get(it.get("hs_code")) else row["hs_code"]
        amount = it.get("amount") or ((it.get("qty") or 0) * (it.get("unit_price") or 0))
        fob_inr = amount * fx if (amount and fx) else None
        qty_kg = it.get("net_wt_kg") or (it.get("qty") if str(it.get("unit") or "").lower() in {"kg", "kgs"} else None)
        if row["chapter"] in {"61", "62", "63"}:
            first = {"scheme": "RoSCTL", "basis": SCHEME_BASIS["RoSCTL"], "status": "rate_unavailable", "message": evidence.UNAVAILABLE,
                     "reason": "The RoSCTL schedule is not in the verified source set.", "rate_pct": None, "benefit_inr": None,
                     "citations": [], "source": None, "effective_date": None}
        else:
            first = evidence.rodtep(hs, fob_inr, on, exporter_category)
            term = str((golden or {}).get("incoterm") or "FOB").upper()
            if first["status"] == "estimated" and term not in {"FOB", "FCA", "FAS"}:
                first.update(status="rate_found_not_applied", benefit_inr=None,
                             message=f"Rate {first['rate_pct']}% verified, but the invoice value is on {term} terms. RoDTEP is a % of FOB value; "
                                     "enter the FOB value (without freight and insurance) to calculate the benefit.")
        schemes = [first, evidence.drawback(hs, qty_kg, bag, on)]
        for sc in schemes:
            if sc["status"] == "estimated":
                total += sc["benefit_inr"]
                estimated += 1
            any_rate_found |= sc["status"] != "rate_unavailable"
        lines.append({"hs_code": hs, "description": it.get("description") or row["description"], "fob_inr": round(fob_inr) if fob_inr else None,
                      "potentially_applicable": True, "tariff_status": evidence.tariff_status(hs), "schemes": schemes})
    needs = any(sc["status"] == "needs_input" for ln in lines for sc in ln["schemes"])
    status = "verified" if estimated else "needs_input" if needs else "cited_not_calculated" if any_rate_found else "unavailable"
    return {"status": status, "as_of": on.isoformat(), "exporter_category": exporter_category,
            "exporter_categories": evidence.CATEGORY_LABEL, "fx_rate": fx, "fx_note": FX_NOTE, "currency": currency, "lines": lines,
            "total_benefit_inr": round(total) if estimated else None, "note": RATE_NOTE,
            "other_schemes": [s for s in rules()["incentive_schemes"] if s["code"] in {"AA", "EPCG"}]}
