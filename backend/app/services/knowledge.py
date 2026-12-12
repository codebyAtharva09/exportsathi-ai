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


def with_itc2023_policy(row: dict | None) -> dict | None:
    """Replace the policy fields of a chapter 01-39 line with the ITC(HS) 2023 Schedule 2 entry, when that entry was found on its
    cited page of the official PDF. Lines with their own evidence entry (rice) and all other lines are returned unchanged."""
    from . import evidence

    if not row or len(row["hs_code"]) != 8:
        return row
    ev = evidence.policy(row["hs_code"])
    if not ev or "source_schedule" not in ev:
        return row
    cite = ev["citations"][0]
    kept = row["policy_note"] if row["policy"] != "Not reviewed" else ""  # a curated practical note (e.g. health certificate) is kept, labelled
    return dict(row, policy=ev["policy"], policy_note=ev["note"], policy_verified="yes", curated_note=kept,
                policy_source=f"{cite['title']}, p.{cite['page']}", policy_caveat=ev["caveat"])


def hs_lookup(code: str | None) -> dict | None:
    if not code:
        return None
    m = hs_master()
    if code in m:
        return with_itc2023_policy(m[code])
    line = tariff.get(code)
    if line:
        return with_itc2023_policy(_from_tariff(line))
    # Only an incomplete code may fall back to a line that starts with it; a full but unknown code is unknown.
    return next((r for k, r in m.items() if k.startswith(code[:6])), None) if len(code) < 8 else None


def _from_tariff(line: dict) -> dict:
    """A tariff line outside the curated master. Its export policy has not been reviewed, and says so."""
    # Context after the line's own text: the 6-digit sub-heading (where known) and the 4-digit heading, e.g. "Of seed quality (Seeds of cumin: ...; Seeds of anise ...)"
    ctx = [x for x in (line.get("subheading", ""), line["heading"]) if x and x.lower() != line["description"].lower()]
    desc = f"{line['description']} ({'; '.join(ctx)})" if ctx else line["description"]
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


@lru_cache
def _supplement() -> tuple:
    """The curated lines as (code, description, keywords) so the tariff search can match them too."""
    return tuple((k, r["description"], r["keywords"].replace(";", " ; ")) for k, r in hs_master().items())


def _rank(query: str, limit: int = 5) -> list[dict]:
    """Rank tariff lines for a product description (up to `limit`, best first).

    The text match runs over the whole tariff plus the curated lines (see services/tariff.py). A curated line whose own keywords
    appear in the query gets a small extra score, so reviewed lines rank above unreviewed ones with the same wording. Lines the
    tariff has since omitted are not offered. Scores below MIN_MATCH are dropped: the app then says
    there is no confident match instead of showing an unrelated code.
    """
    q = query.lower().strip()
    if q.replace(".", "").isdigit():
        code = q.replace(".", "")
        found = {k: r for k, r in hs_master().items() if k.startswith(code)}
        for k, ln in tariff.lines().items():
            if k.startswith(code) and k not in found and ln["status"] == "current":
                found[k] = _from_tariff(ln)
        return [dict(with_itc2023_policy(r), score=100) for r in found.values()][:limit]
    out = []
    for r in tariff.search(q, limit + 8, _supplement()):
        row = hs_master().get(r["hs_code"])
        score = r["score"]
        if row:
            hits = sum(1 for k in row["keywords"].split(";") if k and kw_hit(k, q))
            if hits and not r["heading_only"]:
                score = min(99, score + 10 * min(hits, 2))
            if row.get("line_status", "").startswith("omitted") or "legacy line" in row["description"]:
                continue  # a line the tariff has dropped is never offered as a candidate (look it up by code instead)
            out.append(dict(with_itc2023_policy(row), score=max(1, score), matched=r["matched"], heading_only=r["heading_only"]))
        else:
            out.append(dict(with_itc2023_policy(_from_tariff(r)), score=score, heading=r["heading"], heading_only=r["heading_only"], matched=r["matched"]))
    return sorted((r for r in out if r["score"] >= MIN_MATCH), key=lambda r: (-r["score"], r["hs_code"]))[:limit]


MEMORY_MIN = 90  # token_set_ratio between the new description and an earlier approved product
NARROW_GAP = 6  # candidates this close (in score points) to the best one are "close"
NARROW_MAX = 5


def _same_product(a: str, b: str) -> int:
    """Similarity of two product descriptions, 0 when one is only a fragment of the other ("rice" vs "basmati rice")."""
    ta, tb = set(re.findall(r"\w+", a.lower())), set(re.findall(r"\w+", b.lower()))
    if not ta or not tb or min(len(ta), len(tb)) / max(len(ta), len(tb)) < 0.6:
        return 0
    return round(fuzz.token_set_ratio(a.lower(), b.lower()))


def _approved_label(m: dict) -> str:
    from datetime import date

    at = str(m.get("approved_at") or "")[:10]
    try:
        d = date.fromisoformat(at)
        when = f" on {d.day} {d:%b}" + (f" {d.year}" if d.year != date.today().year else "")
    except ValueError:
        when = ""
    return f"Confirmed on approved shipment {m.get('reference') or ''}{when}".replace("  ", " ")


def _memory_hit(query: str, memory: list[dict] | None) -> tuple[dict, int] | None:
    """The most recent earlier approved product whose description closely matches the query."""
    best = None
    for m in memory or []:
        sc = _same_product(query, m.get("description") or "")
        if sc >= MEMORY_MIN and (best is None or sc >= best[1]):  # later entries are more recent, so they win a tie
            best = (m, sc)
    return best


def narrow(results: list[dict]) -> dict | None:
    """A short question when the best candidates are close, share a 4-digit heading and differ only at the 8-digit level.
    Every option is the official tariff text of that candidate; nothing is written by the app."""
    if len(results) < 2 or results[0].get("memory"):
        return None
    top = results[0]
    close = [r for r in results if r["score"] >= top["score"] - NARROW_GAP and r["hs_code"][:4] == top["hs_code"][:4] and not r.get("memory")]
    if len(close) < 2:
        return None
    opts = []
    for r in close[:NARROW_MAX]:
        ln = tariff.get(r["hs_code"]) or {}
        own = ln.get("description") or r["description"]
        sub = ln.get("subheading", "")
        label = f"{own} ({sub})" if sub and sub.lower() != own.lower() else own
        opts.append({"hs_code": r["hs_code"], "label": label[:1].upper() + label[1:]})
    return {"question": "Which describes your product?", "heading": (tariff.get(top["hs_code"]) or {}).get("heading", ""), "options": opts}


def hs_search_guided(query: str, limit: int = 5, memory: list[dict] | None = None) -> dict:
    """Ranked candidates plus, when relevant, product memory and a narrowing question.

    memory: products on earlier approved shipments ({description, hs_code, reference, approved_at}). A close match puts that
    confirmed code first, if it is still current in the tariff; if the tariff has omitted it, it is reported in `memory_removed`
    with the replacement codes and not suggested. Either way the person still has to confirm the code.
    """
    q = query.lower().strip()
    res = _rank(query, limit)
    removed = None
    hit = None if q.replace(".", "").isdigit() else _memory_hit(q, memory)
    if hit:
        from . import evidence

        m, sc = hit
        code = m.get("hs_code") or ""
        ts = evidence.tariff_status(code) if code else None
        row = hs_lookup(code) if re.fullmatch(r"\d{8}", code) else None
        info = {"label": _approved_label(m), "reference": m.get("reference"), "approved_at": m.get("approved_at"), "product": m.get("description")}
        if ts and ts["status"] == "omitted":
            removed = dict(info, hs_code=code, replaced_by=ts["replaced_by"], effective=ts["effective"],
                           label=f"{info['label']}: code {code} was omitted from the tariff w.e.f. {ts['effective']}. Choose a current line"
                                 + (f": {', '.join(ts['replaced_by'])}." if ts["replaced_by"] else "."))
        elif row:
            first = dict(row, score=sc, matched=[], heading_only=False, memory=info)
            res = ([first] + [r for r in res if r["hs_code"] != code])[:limit]
    return {"results": res, "narrow": narrow(res), "memory_removed": removed}


def hs_search(query: str, limit: int = 5, memory: list[dict] | None = None) -> list[dict]:
    """Ranked candidates for a product description; see _rank and hs_search_guided."""
    return hs_search_guided(query, limit, memory)["results"] if memory else _rank(query, limit)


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
            policies.append({"hs_code": hs, "description": row["description"], "policy": (ev or {}).get("policy") or row["policy"],
                             "note": ((ev or {}).get("statement") or row["policy_note"])
                                     + (f" Practical note (not from the schedule): {row['curated_note']}" if row.get("curated_note") else ""), "epc": row["epc"],
                             "source": (f"{ev['citations'][0]['title']}, p.{ev['citations'][0]['page']}" if ev and ev["citations"] else "ITC(HS) Schedule 2 (DGFT) - not verified"),
                             "citations": (ev or {}).get("citations", []), "caveat": (ev or {}).get("caveat"),
                             "verified": bool(ev and ev["verified"]),
                             "verification": (ev or {}).get("verification", "no_source"),
                             "severity": "action" if row["policy"] != "Free" or row["policy_note"] or (ev or {}).get("condition") else "ok"})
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
               exporter_category: str | None = None, fx_reference: str | None = None) -> dict:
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
            "exporter_categories": evidence.CATEGORY_LABEL, "fx_rate": fx, "fx_note": (f"Exchange rate entered by the user from {fx_reference}." if fx_to_inr and fx_reference else FX_NOTE), "fx_entered": bool(fx_to_inr), "currency": currency, "lines": lines,
            "total_benefit_inr": round(total) if estimated else None, "note": RATE_NOTE,
            "other_schemes": [s for s in rules()["incentive_schemes"] if s["code"] in {"AA", "EPCG"}]}
