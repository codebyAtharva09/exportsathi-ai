"""Evidence-backed regulatory answers: every statement carries document, page and a live verification status.

Rules decide, retrieval proves, the text explains:
  * evidence.yaml says WHICH official page supports a statement;
  * rag.verify() re-checks that page of the indexed official PDF every time;
  * a ₹ calculation is produced only when the rate is verified on its page AND the line and the scheme are
    confirmed in force on the shipment date by an indexed official document. Otherwise the rate (if found)
    is shown with its citation and the reason the calculation is withheld.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

import yaml

from . import rag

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
    return None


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
        return None
    out = _claim(blk)
    out.update(status=blk["status"], effective=blk.get("effective"), replaced_by=blk.get("replaced_by") or [])
    return out


def policy(hs: str) -> dict | None:
    return _claim((register().get("lines") or {}).get(hs, {}).get("policy"))


def scheme_validity() -> dict:
    blk = register()["schemes"]["rodtep_validity"]
    out = _claim(blk)
    out.update(valid_to=blk["valid_to"], beyond=blk.get("beyond"))
    return out


def rodtep(hs: str, fob_inr: float | None, on: date, appendix: str = "4R") -> dict:
    """RoDTEP for one line. Returns a scheme entry with status estimated / rate_found_not_applied / rate_unavailable."""
    key = "rodtep" if appendix == "4R" else "rodtep_4re"
    blk = (register().get("lines") or {}).get(hs, {}).get(key)
    base = {"scheme": "RoDTEP", "basis": "% of FOB value for the 8-digit line (Appendix 4R, DTA units)", "benefit_inr": None,
            "rate_pct": None, "citations": [], "source": None, "effective_date": None}
    if not blk:
        return dict(base, status="rate_unavailable", message=UNAVAILABLE,
                    reason="No official schedule page for this tariff line is in the verified source set.")
    c = cite(blk["cite"])
    base.update(citations=[c], source=f"{c['title']}, p.{c['page']}", effective_date=blk.get("valid_from"))
    if c["verification"] != "verified_on_page":
        return dict(base, status="rate_unavailable", message=UNAVAILABLE,
                    reason=f"Cited rate could not be found on {c['title']} p.{c['page']}.")
    base["rate_pct"] = blk["rate_pct"]
    vf, vt = _d(blk.get("valid_from")), _d(blk.get("valid_to"))
    if vf and on < vf:
        return dict(base, status="rate_found_not_applied", message=f"{blk['rate_pct']}% applies from {vf:%d.%m.%Y}; shipment date {on:%d.%m.%Y} is earlier.")
    if vt and on > vt:
        ts = tariff_status(hs)
        why = f"line omitted w.e.f. {_d(ts['effective']):%d.%m.%Y}" if ts and ts["status"] == "omitted" else f"rate valid until {vt:%d.%m.%Y}"
        return dict(base, status="rate_found_not_applied",
                    message=f"{blk['rate_pct']}% was the Appendix 4R rate for {hs} until {vt:%d.%m.%Y} ({why}); it does not apply on {on:%d.%m.%Y}.")
    sv = scheme_validity()
    base["citations"].append(sv["citations"][0])
    if not sv["verified"]:
        return dict(base, status="rate_found_not_applied", message="Rate found, but the scheme-validity notification could not be verified.")
    if on > _d(sv["valid_to"]):
        return dict(base, status="rate_found_not_applied",
                    message=(f"Rate {blk['rate_pct']}% verified (Appendix {appendix}, w.e.f. {vf:%d.%m.%Y}), but RoDTEP applicability on "
                             f"{on:%d.%m.%Y} is not confirmed: the latest official notification in the source set runs to "
                             f"{_d(sv['valid_to']):%d.%m.%Y}. {sv['beyond']} No benefit is calculated."))
    if fob_inr is None:
        return dict(base, status="rate_found_not_applied", message="Rate verified; FOB value in INR is needed to calculate the benefit.")
    return dict(base, status="estimated", benefit_inr=round(fob_inr * blk["rate_pct"] / 100),
                message=f"{blk['rate_pct']}% of FOB, verified on page and in force on {on:%d.%m.%Y}. No per-unit value cap is printed on the cited row.")


def drawback(hs: str, qty_kg: float | None, bag_kg: float | None, on: date) -> dict:
    """Duty Drawback (AIR) under 77/2023. Rates depend on packing, so the matching item is shown with its citation.
    Calculation stays disabled while amendments to 77/2023 are not in the source set."""
    base = {"scheme": "Duty Drawback (AIR)", "basis": "All Industry Rate per the CBIC Drawback Schedule (Notification 77/2023-Customs (N.T.))",
            "benefit_inr": None, "rate_pct": None, "citations": [], "source": None, "effective_date": None}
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
    match = None
    if bag_kg:
        for it in blk["items"]:
            if "max_kg" in it or "min_kg" in it:
                if (bag_kg > it.get("min_kg", 0)) and (bag_kg <= it.get("max_kg", 1e9)):
                    match = it
                    break
    base["candidate_items"] = blk["items"]
    base["matched_item"] = match
    if match:
        base["rate_text"] = f"₹{match['rate_inr_per_mt']:g} {blk['unit']} (item {match['item']}: {match['packing']})"
    msg = (f"Candidate item {match['item']} at ₹{match['rate_inr_per_mt']:g} per MT applies only if the {bag_kg:g} kg bags are plastic "
           f"(incl. laminated) bags. " if match else "The Drawback rate for rice depends on bag size and material; packing not determined. ")
    if not sch.get("amendments_reviewed"):
        msg += "Rates are as originally notified (in force from 30.10.2023); later amendments are not in the source set, so no benefit is calculated."
        return dict(base, status="rate_found_not_applied", message=msg)
    return dict(base, status="rate_found_not_applied", message=msg)


def line_evidence(hs: str, on: date | None = None) -> dict:
    on = on or date.today()
    return {"hs_code": hs, "as_of": on.isoformat(), "tariff_status": tariff_status(hs), "policy": policy(hs),
            "rodtep": rodtep(hs, None, on), "rodtep_validity": scheme_validity(), "drawback": drawback(hs, None, None, on)}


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
