"""Evidence-backed regulatory answers: every statement carries document, page and a live verification status.

Rules decide, retrieval proves, the text explains:
  * evidence.yaml says WHICH official page supports a statement;
  * rag.verify() re-checks that page of the indexed official PDF every time;
  * a ₹ calculation is produced only when the rate is verified on its page AND the line and the scheme are
    confirmed in force on the shipment date by an indexed official document. Otherwise the rate (if found)
    is shown with its citation and the reason the calculation is withheld.
"""
from __future__ import annotations

import csv
import re
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

import yaml

from . import rag, tariff

KFILE = Path(__file__).resolve().parents[1] / "knowledge" / "evidence.yaml"
UNAVAILABLE = "Rate unavailable for verification"


@lru_cache
def register() -> dict:
    with open(KFILE, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _d(s: str | None) -> date | None:
    return datetime.strptime(s, "%Y-%m-%d").date() if s else None


def parse_date(v) -> date | None:
    """Shipment/invoice dates as they appear on documents (dd-mm-yyyy, dd/mm/yyyy, yyyy-mm-dd, 08 Dec 2026)."""
    if not v:
        return None
    if isinstance(v, date):
        return v
    s = str(v).strip()
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y-%m-%d", "%d %b %Y", "%d %B %Y", "%d-%b-%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    from .extractor import to_date

    return to_date(s)


def cite(c: dict | None) -> dict | None:
    if not c:
        return None
    return rag.verify(c["doc"], int(c["page"]), list(c.get("tokens") or []), c.get("window"))


def _claim(block: dict | None) -> dict | None:
    if not block:
        return None
    cites = [x for x in (cite(block.get("cite")), cite(block.get("corroboration"))) if x]
    primary = cites[0] if cites else None
    return {"statement": block.get("statement"), "citations": cites, "caveat": block.get("caveat"),
            "verification": primary["verification"] if primary else "no_source",
            "verified": bool(primary and primary["verification"] == "verified_on_page")}


def tariff_status(hs: str) -> dict | None:
    blk = (register().get("lines") or {}).get(hs, {}).get("tariff_status")
    if not blk:
        line = tariff.get(hs)
        if not line or line["status"] == "current":
            return None
        eff = line["status"].split(":")[1]
        now_listed = tariff.siblings(hs)
        out = _claim({"statement": f"Tariff item {hs} is omitted w.e.f. {eff}. Lines now listed under the same sub-heading: {', '.join(now_listed) or 'none found'}.",
                      "cite": {"doc": line["source_doc"], "page": line["page"], "tokens": [hs, "Omitted"], "window": 30}})
        out.update(status="omitted", effective=eff, replaced_by=now_listed)
        return out
    out = _claim(blk)
    out.update(status=blk["status"], effective=blk.get("effective"), replaced_by=blk.get("replaced_by") or [])
    return out


ITC2023_DOC = "itchs2023_schedule2_ch01_39_notification60_2023"
ITC2023_CAVEAT = ("Read from ITC(HS) 2023 Schedule-2 Export Policy (Notification 60/2023). Later DGFT notifications may have amended this "
                  "policy; check the current DGFT notification before shipping.")


@lru_cache
def _itc2023() -> dict[str, dict]:
    """Export policy per 8-digit line of chapters 01-39, built from the 2023 schedule by scripts/build_export_policy.py."""
    path = KFILE.parent / "export_policy.csv"
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as fh:
        return {r["hs_code"]: r for r in csv.DictReader(fh)}


@lru_cache(maxsize=None)
def _itc2023_policy(hs: str) -> dict | None:
    """The 2023 schedule's policy for a line, shown as verified only when the code and its policy word are found together on the
    cited page of the indexed PDF. Rice (heading 1006) is never taken from here: later notifications govern it."""
    row = _itc2023().get(hs)
    if not row or hs.startswith("1006"):
        return None
    cond = row["condition"]
    tokens = [hs, row["policy"]] + ([cond[:40]] if cond else [])
    c = rag.verify(ITC2023_DOC, int(row["page"]), tokens, 2500)
    ok = c["verification"] == "verified_on_page"
    parts = [f"{row['policy']}." if not cond else f"{row['policy']} - {cond}."]
    if row["chapter_condition"]:
        parts.append(f"Chapter policy condition {row['chapter_condition']}")
    return {"statement": " ".join(parts), "citations": [c], "caveat": ITC2023_CAVEAT, "verification": c["verification"], "verified": ok,
            "policy": row["policy"], "condition": cond, "note": " ".join(x for x in (cond, row["chapter_condition"]) if x), "source_schedule": "ITC(HS) 2023 Schedule 2"}


def policy(hs: str) -> dict | None:
    blk = (register().get("lines") or {}).get(hs, {}).get("policy")
    if blk:
        return _claim(blk)
    got = _itc2023_policy(hs)
    return got if got and got["verified"] else None


CATEGORIES = {"DTA": "4R", "AA": "4RE", "EOU": "4RE", "SEZ": "4RE"}
CATEGORY_LABEL = {"DTA": "Domestic Tariff Area unit", "AA": "Advance Authorisation holder", "EOU": "Export Oriented Unit", "SEZ": "Special Economic Zone unit"}


def scheme_periods() -> list[dict]:
    """RoDTEP applicability windows, each with its citation re-verified."""
    out = []
    for p in register()["schemes"]["rodtep_periods"]:
        c = cite(p["cite"])
        out.append({"id": p["id"], "categories": p["categories"], "from": p["from"], "to": p["to"], "statement": p["statement"],
                    "citation": c, "verified": c["verification"] == "verified_on_page"})
    return out


def scheme_validity(on: date | None = None, category: str | None = None) -> dict:
    """Is RoDTEP in force on `on` for `category`? Returns the covering period (if any) with its citation."""
    periods = scheme_periods()
    last = max((p for p in periods if p["verified"]), key=lambda p: p["to"], default=None)
    hit = None
    if on:
        hit = next((p for p in periods if p["verified"] and _d(p["from"]) <= on <= _d(p["to"])
                    and (category is None or category in p["categories"])), None)
    return {"in_force": bool(hit), "period": hit, "valid_to": last["to"] if last else None,
            "beyond": register()["schemes"].get("rodtep_beyond"), "periods": periods,
            "verified": bool(last), "citations": [hit["citation"]] if hit else ([last["citation"]] if last else [])}


def _modifier(hs: str, on: date) -> tuple[float, list[dict], list[str]]:
    """Temporary rate changes (e.g. Notification 60/2025-26) in force on `on` for this chapter, with citations.
    Returns (factor, citations, notes). Superseded or chapter-excluded modifiers return factor 1 with a note."""
    factor, cites, notes = 1.0, [], []
    for m in register()["schemes"].get("rodtep_modifiers") or []:
        if not (_d(m["from"]) <= on <= _d(m["to"])):
            continue
        c = cite(m["cite"])
        if c["verification"] != "verified_on_page":
            raise ValueError(f"modifier {m['id']} citation not verified")
        if hs[:2] in (m.get("excluded_chapters") or []):
            ex = cite(m["exclusion_cite"])
            cites += [c, ex]
            notes.append(f"{m['statement']} Not applied: Chapter {hs[:2]} excluded by corrigendum ({ex['verification'].replace('_', ' ')}).")
            continue
        factor *= m["factor"]
        cites.append(c)
        notes.append(m["statement"])
    return factor, cites, notes


def _listed_rate(hs: str, base: dict, category: str | None) -> dict | None:
    """Rate printed for a line in Appendix 4R (or a later change list) that has no reviewed rate history yet.
    It is shown with its page for reference; no benefit is calculated from it."""
    line = tariff.get(hs)
    if not line or line["status"] != "current" or CATEGORIES.get((category or "DTA").upper()) != "4R":
        return None
    c = cite({"doc": line["source_doc"], "page": line["page"], "tokens": [hs, line["rodtep_4r"]], "window": 400})
    if c["verification"] != "verified_on_page":
        return None
    pct = re.fullmatch(r"([\d.]+)\s*%", line["rodtep_4r"])
    cap = f", capped at Rs {line['cap']} per {line['uqc']}" if line["cap"] else ""
    return dict(base, status="rate_found_not_applied", appendix="4R", citations=[c], source=f"{c['title']}, p.{c['page']}",
                effective_date=c.get("effective_date"), rate_pct=float(pct[1]) if pct else None, rate_text=line["rodtep_4r"],
                message=f"Listed at {line['rodtep_4r']}{cap} in Appendix 4R (DTA units). Shown for reference: changes to this line since that list have "
                        "not been reviewed, so no benefit is calculated.")


def rodtep(hs: str, fob_inr: float | None, on: date, category: str | None = None) -> dict:
    """RoDTEP for one line and one exporter category.

    status: estimated | needs_input (exporter category unknown) | rate_found_not_applied | rate_unavailable.
    The rate is taken ONLY from the appendix that matches the category (DTA -> 4R; AA/EOU/SEZ -> 4RE)."""
    base = {"scheme": "RoDTEP", "basis": "% of FOB value for the 8-digit line: Appendix 4R (DTA units) or Appendix 4RE (AA/EOU/SEZ)",
            "benefit_inr": None, "rate_pct": None, "citations": [], "source": None, "effective_date": None, "appendix": None,
            "exporter_category": category}
    blocks = ((register().get("lines") or {}).get(hs) or {}).get("rodtep") or {}
    if not blocks:
        listed = _listed_rate(hs, base, category)
        if listed:
            return listed
        return dict(base, status="rate_unavailable", message=UNAVAILABLE,
                    reason="No official schedule page for this tariff line is in the verified source set.")
    options = []
    for appx, blk in blocks.items():
        if appx not in ("4R", "4RE"):
            continue
        c = cite(blk["cite"])
        options.append({"appendix": appx, "categories": blk["categories"], "rate_pct": blk["rate_pct"] if c["verification"] == "verified_on_page" else None,
                        "valid_from": blk.get("valid_from"), "valid_to": blk.get("valid_to"), "citation": c, "statement": blk.get("statement")})
    base["options"] = options
    if not category:
        listed = "; ".join(f"Appendix {o['appendix']} ({'/'.join(o['categories'])}): {o['rate_pct']}%" for o in options if o["rate_pct"] is not None)
        return dict(base, status="needs_input", citations=[o["citation"] for o in options],
                    message=f"Exporter category needed before RoDTEP can be assessed (DTA uses Appendix 4R; AA/EOU/SEZ use Appendix 4RE). Cited rates: {listed or 'none verified'}.")
    category = category.upper()
    if category not in CATEGORIES:
        return dict(base, status="needs_input", message=f"Unknown exporter category '{category}'. Use DTA, AA, EOU or SEZ.")
    appx = CATEGORIES[category]
    opt = next((o for o in options if o["appendix"] == appx and category in o["categories"]), None)
    base["appendix"] = appx
    if not opt:
        return dict(base, status="rate_unavailable", message=UNAVAILABLE,
                    reason=f"No verified Appendix {appx} entry for {hs} (needed for a {CATEGORY_LABEL[category]}). A rate from the other appendix is never used.")
    c = opt["citation"]
    base.update(citations=[c], source=f"{c['title']}, p.{c['page']}", effective_date=opt["valid_from"])
    if opt["rate_pct"] is None:
        return dict(base, status="rate_unavailable", message=UNAVAILABLE, reason=f"Cited rate could not be found on {c['title']} p.{c['page']}.")
    rate = opt["rate_pct"]
    base["rate_pct"] = rate
    vf, vt = _d(opt["valid_from"]), _d(opt["valid_to"])
    if vf and on < vf:
        return dict(base, status="rate_found_not_applied", message=f"Appendix {appx} rate {rate}% applies from {vf:%d.%m.%Y}; shipment date {on:%d.%m.%Y} is earlier.")
    if vt and on > vt:
        ts = tariff_status(hs)
        why = f"line omitted w.e.f. {_d(ts['effective']):%d.%m.%Y}" if ts and ts["status"] == "omitted" else f"rate valid until {vt:%d.%m.%Y}"
        return dict(base, status="rate_found_not_applied",
                    message=f"{rate}% was the Appendix {appx} rate for {hs} until {vt:%d.%m.%Y} ({why}); it does not apply on {on:%d.%m.%Y}.")
    # later schedule changes checked for this line
    blk = blocks
    for chk in blk.get("not_amended_by") or []:
        a = rag.absent(chk["doc"], chk["tokens"])
        base["citations"].append(a)
        if a["verification"] != "verified_absent":
            return dict(base, status="rate_found_not_applied", message=f"A later schedule change may affect {hs} ({a['title']}); review before calculating.")
    sv = scheme_validity(on, category)
    if not sv["in_force"]:
        cov = [p for p in sv["periods"] if p["verified"] and _d(p["from"]) <= on <= _d(p["to"])]
        why = (f"the RoDTEP period covering {on:%d.%m.%Y} does not include {CATEGORY_LABEL[category]}s" if cov
               else f"no official notification in the source set covers {on:%d.%m.%Y} (latest verified period ends {_d(sv['valid_to']):%d.%m.%Y}). {sv['beyond'] or ''}")
        return dict(base, status="rate_found_not_applied", message=f"Appendix {appx} rate {rate}% verified, but {why} No benefit is calculated.")
    base["citations"].append(sv["period"]["citation"])
    try:
        factor, mcites, notes = _modifier(hs, on)
    except ValueError as exc:
        return dict(base, status="rate_found_not_applied", message=f"Rate verified, but a temporary rate change could not be verified ({exc}).")
    base["citations"] += mcites
    eff = rate * factor
    if fob_inr is None:
        return dict(base, status="rate_found_not_applied", message="Rate verified; FOB value in INR is needed to calculate the benefit.")
    p = sv["period"]
    return dict(base, status="estimated", rate_pct=round(eff, 4), benefit_inr=round(fob_inr * eff / 100),
                message=(f"Appendix {appx} ({CATEGORY_LABEL[category]}): {eff:g}% of FOB, verified on page; scheme in force on {on:%d.%m.%Y} "
                         f"under {p['statement'].split(':')[0]} ({_d(p['from']):%d.%m.%Y}-{_d(p['to']):%d.%m.%Y}). "
                         + (" ".join(notes) + " " if notes else "") + "No per-unit value cap is printed on the cited row."))


INDICATIVE = ("Indicative only, not added to the total: the cited rate is as first notified, and later amendments to this schedule "
              "are not all in the source set. Confirm with your customs broker before claiming.")


def _pieces(desc: str | None, items: list[dict]) -> dict | None:
    d = (desc or "").lower()
    return next((it for it in items if it.get("match") and it["match"] in d and not re.search(r"spandex|lycra|elastane|blend", d)), None)


def drawback(hs: str, qty_kg: float | None, bag_kg: float | None, on: date, fob_inr: float | None = None, pieces: float | None = None,
             description: str | None = None) -> dict:
    """Duty Drawback (AIR) under 77/2023. The matching schedule item is shown with its citation and, when the inputs are known,
    an indicative amount. It never becomes a verified figure while amendments to 77/2023 are not all in the source set."""
    base = {"scheme": "Duty Drawback (AIR)", "basis": "All Industry Rate per the CBIC Drawback Schedule (Notification 77/2023-Customs (N.T.))",
            "benefit_inr": None, "indicative_inr": None, "rate_pct": None, "citations": [], "source": None, "effective_date": None}
    blk = (register().get("drawback") or {}).get((hs or "")[:4])
    if not blk:
        return dict(base, status="rate_unavailable", message=UNAVAILABLE,
                    reason="This heading's Drawback entry is not in the verified evidence register.")
    cites = [cite(c) for c in blk["cites"]]
    sch = register()["schemes"]["drawback_77_2023"]
    cites.append(cite(sch["cite"]))
    base.update(citations=cites, source="Notification 77/2023-Customs (N.T.), pp." + ", ".join(str(c["page"]) for c in cites),
                effective_date=sch["valid_from"])
    if any(c["verification"] != "verified_on_page" for c in cites):
        return dict(base, status="rate_unavailable", message=UNAVAILABLE, reason="A cited Drawback page could not be verified.")
    base["candidate_items"] = blk["items"]
    if "rate_pct" in blk["items"][0]:  # % of FOB with a per-piece cap (garments)
        it = _pieces(description, blk["items"])
        if not it:
            return dict(base, status="rate_found_not_applied", message="The Drawback item depends on the fabric; it could not be matched from the description.")
        base.update(matched_item=it, rate_pct=it["rate_pct"], rate_text=f"{it['rate_pct']}% of FOB, at most ₹{it['cap_inr_per_piece']:g} per piece (item {it['item']})")
        if not (fob_inr and pieces):
            return dict(base, status="rate_found_not_applied", message=f"Item {it['item']}: {base['rate_text']}. FOB value in ₹ and the number of pieces are needed for an amount.")
        amt = min(fob_inr * it["rate_pct"] / 100, it["cap_inr_per_piece"] * pieces)
        capped = amt < fob_inr * it["rate_pct"] / 100
        return dict(base, status="indicative", indicative_inr=round(amt),
                    message=f"About ₹{round(amt):,} (item {it['item']}: {it['rate_pct']}% of FOB{', limited by the cap of ₹' + format(it['cap_inr_per_piece'], 'g') + ' per piece' if capped else ''}). " + INDICATIVE)
    match = None
    if bag_kg:
        for it in blk["items"]:
            if ("max_kg" in it or "min_kg" in it) and bag_kg > it.get("min_kg", 0) and bag_kg <= it.get("max_kg", 1e9):
                match = it
                break
    base["matched_item"] = match
    if not match:
        return dict(base, status="rate_found_not_applied", message="The Drawback rate for rice depends on bag size and material; packing not determined.")
    base["rate_text"] = f"₹{match['rate_inr_per_mt']:g} {blk['unit']} (item {match['item']}: {match['packing']})"
    if not qty_kg:
        return dict(base, status="rate_found_not_applied", message=f"Item {match['item']} at ₹{match['rate_inr_per_mt']:g} per MT if the {bag_kg:g} kg bags are plastic; the weight is needed for an amount.")
    amt = qty_kg / 1000 * match["rate_inr_per_mt"]
    return dict(base, status="indicative", indicative_inr=round(amt),
                message=f"About ₹{round(amt):,} if the {bag_kg:g} kg bags are plastic (item {match['item']}: ₹{match['rate_inr_per_mt']:g} per MT × {qty_kg / 1000:g} MT). " + INDICATIVE)


def rosctl(hs: str, fob_inr: float | None, pieces: float | None, description: str | None) -> dict:
    """RoSCTL for garments: State levies (capped per piece) plus Central levies, from a secondary copy of the 2019 Gazette. Indicative only."""
    base = {"scheme": "RoSCTL", "basis": "Ministry of Textiles RoSCTL rates (Schedules 1 and 2, 8 March 2019)", "benefit_inr": None, "indicative_inr": None,
            "rate_pct": None, "citations": [], "source": None, "effective_date": "2019-03-07"}
    reg = register().get("rosctl") or {}
    blk = reg.get((hs or "")[:4])
    if not blk:
        return dict(base, status="rate_unavailable", message=UNAVAILABLE, reason="This line's RoSCTL rate is not in the evidence register yet.")
    cites = [cite(c) for c in blk["cites"]]
    base.update(citations=cites, source="Ministry of Textiles notification of 8 March 2019 (secondary copy, not an official host), pp." + ", ".join(str(c["page"]) for c in cites))
    if any(c["verification"] != "verified_on_page" for c in cites):
        return dict(base, status="rate_unavailable", message=UNAVAILABLE, reason="A cited RoSCTL page could not be verified.")
    it = _pieces(description, blk["items"])
    if not it:
        return dict(base, status="rate_found_not_applied", message="The RoSCTL item depends on the fabric; it could not be matched from the description.")
    base.update(matched_item=it, rate_pct=round(it["state_pct"] + it["central_pct"], 2),
                rate_text=f"State {it['state_pct']}% (at most ₹{it['state_cap_inr_per_piece']:g} per piece) + Central {it['central_pct']}% of FOB (item {it['item']})")
    if not (fob_inr and pieces):
        return dict(base, status="rate_found_not_applied", message=base["rate_text"] + ". FOB value in ₹ and the number of pieces are needed for an amount.")
    state = min(fob_inr * it["state_pct"] / 100, it["state_cap_inr_per_piece"] * pieces)
    amt = state + fob_inr * it["central_pct"] / 100
    return dict(base, status="indicative", indicative_inr=round(amt),
                message=f"About ₹{round(amt):,}: State levies ₹{round(state):,} ({it['state_pct']}%, at most ₹{it['state_cap_inr_per_piece']:g} per piece) + Central levies "
                        f"₹{round(fob_inr * it['central_pct'] / 100):,} ({it['central_pct']}%). Indicative only, not added to the total: taken from a copy of the 2019 Gazette that is not "
                        f"on an official host. {reg.get('valid_note', '')}")


def line_evidence(hs: str, on: date | None = None) -> dict:
    on = on or date.today()
    return {"hs_code": hs, "as_of": on.isoformat(), "tariff_status": tariff_status(hs), "policy": policy(hs),
            "rodtep": {c: rodtep(hs, None, on, c) for c in ("DTA", "AA", "EOU", "SEZ")} | {"unspecified": rodtep(hs, None, on)},
            "rodtep_validity": scheme_validity(on), "destination_conditions": destination_conditions(hs, None),
            "drawback": drawback(hs, None, None, on)}


def bag_weight(golden: dict | None) -> float | None:
    """Net kg per package from the packing list totals, when both are known (e.g. 20,000 kg in 800 bags = 25 kg)."""
    if not golden:
        return None
    t = golden.get("totals") or {}
    pk, net = t.get("packages"), t.get("net_wt_kg")
    try:
        if pk and net and float(pk) > 0:
            return round(float(net) / float(pk), 2)
    except (TypeError, ValueError):
        return None
    m = re.search(r"(\d+(?:\.\d+)?)\s*kg", str(golden.get("packing") or ""), re.I)
    return float(m.group(1)) if m else None


def destination_conditions(hs: str, destination: str | None) -> list[dict]:
    """Destination-dependent export-policy conditions for this line (e.g. EIC inspection for rice to Europe)."""
    reg = register()
    eu, other = set(reg.get("eu_members") or []), set(reg.get("other_european") or [])
    out = []
    for pc in reg.get("policy_conditions") or []:
        if hs not in pc["hs"]:
            continue
        c = cite(pc["cite"])
        hist = [dict(cite(x["cite"]), statement=x["statement"]) for x in pc.get("supersedes") or []]
        dest = {"United Kingdom": "UK", "Britain": "UK", "Great Britain": "UK"}.get((destination or "").strip(), (destination or "").strip())
        bloc = "EU" if dest in eu else dest
        if not dest:
            applies, sev, note = None, "check", "Destination not known; condition shown for reference."
        elif bloc in pc["required_for"]:
            applies, sev, note = True, "action", f"Required for {dest}."
        elif dest in other:
            until = _d(pc["exempt"]["until"])
            applies, sev, note = False, "ok", f"{dest}: not mandatory till {until:%d.%m.%Y}."
        else:
            applies, sev, note = False, "ok", f"Not applicable: {dest} is not a European destination named in the notification."
        out.append({"id": pc["id"], "name": pc["name"], "statement": pc["statement"], "effective": pc["effective"], "applies": applies,
                    "severity": sev, "note": note, "citations": [c], "supersedes": hist,
                    "verified": c["verification"] == "verified_on_page", "verification": c["verification"]})
    return out
