"""Step 1-2: turn a plain-language shipment request into structured fields, validate them, and recommend HS codes.

Deterministic parser first (works offline, explainable); an optional LLM only fills fields the parser left empty.
Example: "Export 20 tonnes of 1121 golden sella basmati rice from Nhava Sheva to Dubai by sea, FOB 25 lakh"
"""
from __future__ import annotations

import re

from . import fx_rates, knowledge, llm, rag, tariff
from .extractor import COUNTRIES, INCOTERMS, country_of

_NUM = r"\d[\d,]*(?:\.\d+)?"
_CUR_WORDS = {"dollar": "USD", "dollars": "USD", "usd": "USD", "euro": "EUR", "euros": "EUR", "eur": "EUR", "pounds": "GBP", "gbp": "GBP",
              "rupees": "INR", "rupee": "INR", "inr": "INR", "dirhams": "AED", "dirham": "AED", "aed": "AED"}
NON_FOB = {"CIF", "CFR", "CIP", "CPT", "DAP", "DDP", "DPU", "EXW"}
QTY_UNITS = {"tonnes": "MT", "tonne": "MT", "tons": "MT", "ton": "MT", "mt": "MT", "kg": "KG", "kgs": "KG", "kilograms": "KG",
             "pcs": "PCS", "pieces": "PCS", "units": "PCS", "nos": "PCS", "cartons": "CTN", "bags": "BAG", "litres": "LTR", "liters": "LTR",
             "containers": "CONTAINER", "container": "CONTAINER", "dozen": "DOZ", "pairs": "PAIR", "pair": "PAIR", "sets": "SET", "kilos": "KG", "kilo": "KG",
             "piece": "PCS", "carton": "CTN", "boxes": "BOX", "box": "BOX", "bag": "BAG", "pallets": "PALLET", "pallet": "PALLET", "drums": "DRUM",
             "drum": "DRUM", "rolls": "ROLL", "bales": "BALE", "barrels": "BARREL", "sq m": "SQM", "sqm": "SQM", "metres": "MTR", "meters": "MTR"}
INDIAN_PORTS = {"nhava sheva": "Nhava Sheva (JNPT)", "jnpt": "Nhava Sheva (JNPT)", "mumbai": "Mumbai", "mundra": "Mundra", "kandla": "Kandla",
                "chennai": "Chennai", "tuticorin": "Tuticorin", "cochin": "Cochin", "kochi": "Cochin", "kolkata": "Kolkata",
                "visakhapatnam": "Visakhapatnam", "vizag": "Visakhapatnam", "pipavav": "Pipavav", "hazira": "Hazira",
                "delhi": "Delhi (air cargo)", "bengaluru": "Bengaluru (air cargo)", "bangalore": "Bengaluru (air cargo)", "hyderabad": "Hyderabad (air cargo)"}
FOREIGN_PORTS = {"jebel ali": "Jebel Ali", "dubai": "Dubai", "abu dhabi": "Abu Dhabi", "london gateway": "London Gateway", "felixstowe": "Felixstowe",
                 "rotterdam": "Rotterdam", "hamburg": "Hamburg", "new york": "New York", "los angeles": "Los Angeles", "singapore": "Singapore",
                 "sydney": "Sydney", "melbourne": "Melbourne"}
MODES = [(r"\b(sea|ship|vessel|ocean|container)\b", "Sea"), (r"\b(air|flight|airfreight|air cargo|courier)\b", "Air"),
         (r"\b(road|truck|lorry)\b", "Road"), (r"\b(rail|train)\b", "Rail")]
REQUIRED = {"product": "What exactly is the product (variety, grade, material)?",
            "quantity": "How much are you shipping, and in what unit (kg, MT, pieces)?",
            "fob_value": "What is the FOB value of the shipment, and in which currency?",
            "destination_country": "Which country is the buyer in (final destination)?",
            "transport_mode": "Will it go by sea, air or road?",
            "incoterm": "Which Incoterm is agreed with the buyer (FOB, CIF, CFR, EXW…)?"}


def _rupees(amount: float, cur: str | None) -> int | None:
    r = fx_rates.rate(cur) if cur else None
    return round(amount * r) if r else None


def _money(text: str) -> dict | None:
    pats = [
        rf"(?i)(₹|rs\.?|inr)\s*({_NUM})\s*(lakhs?|lacs?|crores?|cr|k|thousand|million|mn)?",
        rf"(?i)\b(usd|us\$|\$|eur|€|gbp|£|aed)\s*({_NUM})\s*(k|thousand|million|mn|lakhs?|crores?)?",
        rf"(?i)\b(?:fob|value|worth|valued at|invoice value|cif|cfr)\s*(?:of|at|:|=)?\s*(₹|rs\.?|inr|usd|\$|eur|gbp|aed)?\s*({_NUM})\s*(lakhs?|lacs?|crores?|cr|k|thousand|million|mn)?",
        rf"(?i)({_NUM})\s*(lakhs?|lacs?|crores?)\b",
    ]
    words = re.search(rf"(?i)({_NUM})\s*(k|thousand|million|mn|lakhs?|lacs?|crores?)?\s*(?:us\s+)?({'|'.join(_CUR_WORDS)})\b", text)
    for i, p in enumerate(pats):
        m = re.search(p, text)
        if words and i >= 2:  # "about 18k dollars": the currency is named after the amount
            cur, mult = _CUR_WORDS[words.group(3).lower()], (words.group(2) or "").lower()
            amount = float(words.group(1).replace(",", "")) * {"k": 1e3, "t": 1e3, "m": 1e6, "l": 1e5, "c": 1e7}.get(mult[:1], 1)
            return {"amount": amount, "currency": cur, "raw": words.group(0).strip(), "inr": _rupees(amount, cur)}
        if not m:
            continue
        if i == 3:
            cur, num, mult = "INR", m.group(1), m.group(2)
        else:
            cur, num, mult = m.group(1) or "", m.group(2), m.group(3) or ""
        cur = {"₹": "INR", "rs": "INR", "rs.": "INR", "inr": "INR", "$": "USD", "us$": "USD", "usd": "USD", "€": "EUR", "eur": "EUR",
               "£": "GBP", "gbp": "GBP", "aed": "AED"}.get(cur.lower().strip(), "INR" if re.match(r"(?i)lakh|lac|crore|cr", mult or "") else "")
        val = float(num.replace(",", ""))
        factor = {"lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "crore": 1e7, "crores": 1e7, "cr": 1e7, "k": 1e3, "thousand": 1e3,
                  "million": 1e6, "mn": 1e6}.get((mult or "").lower(), 1)
        amount = val * factor
        cur = cur or None
        return {"amount": amount, "currency": cur, "raw": m.group(0).strip(),
                "inr": _rupees(amount, cur)}
    return None


def _place(text: str, table: dict, after: str) -> str | None:
    m = re.search(rf"(?i)\b{after}\s+([A-Za-z][A-Za-z .()-]{{2,40}})", text)
    if not m:
        return None
    seg = m.group(1).lower()
    for key in sorted(table, key=len, reverse=True):
        if re.search(rf"\b{re.escape(key)}\b", seg):
            return table[key]
    return None


def with_kg(q: dict) -> dict:
    """The weight in kilograms always follows the value and the unit, also after the exporter edits them."""
    q = {k: v for k, v in q.items() if k != "kg"}
    unit = QTY_UNITS.get(str(q.get("unit") or "").strip().lower(), q.get("unit"))
    if isinstance(q.get("value"), (int, float)) and unit in ("MT", "KG"):
        q.update(unit=unit, kg=q["value"] * (1000 if unit == "MT" else 1))
    return q


def parse(text: str, memory: list[dict] | None = None) -> dict:
    t = " ".join(text.split())
    out: dict = {"raw_text": text, "fields": {}, "source": {}}
    f, src = out["fields"], out["source"]

    q = re.search(rf"(?i)({_NUM})\s*({'|'.join(sorted(map(re.escape, QTY_UNITS), key=len, reverse=True))})\b", t)
    if q:
        f["quantity"] = {"value": float(q.group(1).replace(",", "")), "unit": QTY_UNITS[q.group(2).lower()]}
        src["quantity"] = "parsed"
        if f["quantity"]["unit"] == "MT":
            f["quantity"]["kg"] = f["quantity"]["value"] * 1000
        elif f["quantity"]["unit"] == "KG":
            f["quantity"]["kg"] = f["quantity"]["value"]

    prod = None
    if q:
        m = re.search(rf"(?i){re.escape(q.group(0))}\s+(?:of\s+)?(.+?)(?=\s+(?:from|to|by|via|for|worth|valued|at|@|fob|cif|cfr|on)\b|[,.;]|$)", t)
        prod = m.group(1).strip() if m else None
    if not prod:
        m = re.search(r"(?i)\b(?:export(?:ing)?|ship(?:ping)?|send(?:ing)?|sell(?:ing)?)\s+(?:some\s+|our\s+)?(.+?)(?=\s+(?:from|to|by|via|for|worth|valued|fob|cif)\b|[,.;]|$)", t)
        prod = m.group(1).strip() if m else None
    if prod:
        f["product"] = re.sub(r"(?i)^(?:(?:an?|the|some|about|approx\.?)\s+|[\d,.]+\s+)+", "", prod) or prod
        src["product"] = "parsed"
        specs = re.findall(r"(?i)\b(\d{3,4}|organic|golden|sella|steam|raw|parboiled|frozen|dried|knitted|woven|cotton|leather|stainless|grade\s*\w+)\b", f["product"])
        if specs:
            f["specifications"] = sorted({s.lower() for s in specs})

    money = _money(t)
    if money:
        f["fob_value"] = money
        src["fob_value"] = "parsed"

    dest = None
    m = re.search(r"(?i)\b(?:to|for|into|towards)\s+([A-Za-z][A-Za-z .,()-]{2,40})", t)
    if m:
        dest = country_of(m.group(1))
    if not dest:
        found = [c for c in {country_of(t)} if c and c != "India"]
        dest = found[0] if found else None
    if dest and dest != "India":
        f["destination_country"] = dest
        src["destination_country"] = "parsed"
    pod = _place(t, FOREIGN_PORTS, "to")
    if pod:
        f["port_discharge"] = pod
    pol = _place(t, INDIAN_PORTS, "from")
    if pol:
        f["port_loading"] = pol

    origin = country_of(re.search(r"(?i)\bfrom\s+([A-Za-z][A-Za-z .,()-]{2,40})", t).group(1)) if re.search(r"(?i)\bfrom\s+[A-Za-z]", t) else None
    f["origin_country"] = "India" if (origin in (None, "India") or pol) else origin
    src["origin_country"] = "parsed" if origin or pol else "default (Indian exporter)"

    for pat, mode in MODES:
        if re.search(pat, t, re.I):
            f["transport_mode"] = mode
            src["transport_mode"] = "parsed"
            break
    inc = re.search(rf"\b({'|'.join(INCOTERMS)})\b", t.upper())
    if inc:
        f["incoterm"] = inc.group(1).replace("CNF", "CFR").replace("C&F", "CFR")
        src["incoterm"] = "parsed"

    if llm.enabled() and any(k not in f for k in REQUIRED):
        extra = llm.extract(text, "shipment_request") or {}
        for k in REQUIRED:
            if k not in f and extra.get(k):
                f[k], src[k] = extra[k], "llm"

    out["missing"] = [k for k in REQUIRED if k not in f]
    out["questions"] = [{"field": k, "question": REQUIRED[k]} for k in out["missing"]]
    if f.get("fob_value") and f.get("incoterm") in NON_FOB:
        f["fob_value"]["basis"] = f["incoterm"]
        out["questions"].append({"field": "fob_value", "question": f"The value given is on {f['incoterm']} terms. What is the FOB value? Incentives are calculated on FOB."})
    out["hs"] = hs_recommend(f.get("product") or "", f.get("specifications") or [], memory)
    if out["hs"]["needs_clarification"] and out["hs"]["question"]:
        out["questions"].append({"field": "hs_code", "question": out["hs"]["question"]})
    return out


RULE = "Classification is never applied silently: the exporter confirms the 8-digit code before any plan is built."


def _line_source(code: str) -> str:
    ln = tariff.get(code)
    if not ln:
        return "LogiSEAL product list; not found in RoDTEP Appendix 4R, check the Customs Tariff"
    doc = next((d["title"] for d in rag.manifest()["documents"] if d["id"] == ln["source_doc"]), ln["source_doc"])
    return f"{doc[:90]}, p. {ln['page']}"


def hs_recommend(product: str, specs: list[str] | None = None, memory: list[dict] | None = None) -> dict:
    """Top-3 HS candidates with confidence, reasons and, when unsure, a clarifying question."""
    if not product.strip():
        return {"candidates": [], "needs_clarification": True, "question": REQUIRED["product"]}
    query = product.lower()
    guided = knowledge.hs_search_guided(query, limit=4, memory=memory)
    hits = guided["results"]
    cands = []
    for h in hits:
        kws = [k for k in h["keywords"].split(";") if k and knowledge.kw_hit(k, query)]
        reasons = []
        if h.get("memory"):
            reasons.append(h["memory"]["label"] + ". Please confirm it still fits this product.")
        if h.get("matched"):
            reasons.append(f"Official tariff text contains {', '.join(repr(k) for k in dict.fromkeys(h['matched']))}")
            if h.get("heading_only"):
                reasons.append("Matched on the 4-digit heading only; check which 8-digit line applies")
        if kws:
            reasons.append(f"Description mentions {', '.join(repr(k) for k in kws)}")
        reasons.append(f"Tariff line: {h['description']} (Chapter {h['chapter']})")
        if h["policy"] != "Free" or h["policy_note"]:
            reasons.append(f"Export policy: {h['policy']}{' · ' + h['policy_note'] if h['policy_note'] else ''}")
        conf = h["score"] / 100
        cands.append({"hs_code": h["hs_code"], "description": h["description"], "chapter": h["chapter"], "confidence": round(conf, 2),
                      "confidence_label": "high" if conf >= 0.8 else "medium" if conf >= 0.6 else "low",
                      "policy": h["policy"], "policy_verified": h.get("policy_verified") == "yes", "reasons": reasons,
                      "source": _line_source(h["hs_code"]), **({"memory": h["memory"]} if h.get("memory") else {})})
    extra = {k: v for k, v in (("narrow", guided["narrow"]), ("memory_removed", guided["memory_removed"])) if v}
    if not cands:
        return {**extra, "candidates": [], "needs_clarification": True, "no_match": True,
                "question": f"No confident match for '{product}' in the tariff. Describe the material, form and use, or enter the 8-digit code.",
                "rule": RULE}
    top = cands[0]["confidence"] if cands else 0
    gap = top - (cands[1]["confidence"] if len(cands) > 1 else 0)
    needs = top < 0.75 or gap < 0.16
    question = None
    if needs and len(cands) >= 2:
        plausible = [c for c in cands if c["confidence"] >= max(0.35, top - 0.3)] or cands[:2]
        question = "Which description matches your product? " + " / ".join(f"{c['hs_code']}: {c['description']}" for c in plausible)
    return {**extra, "candidates": cands, "needs_clarification": needs, "question": question,
            "rule": RULE}


def validate_fields(fields: dict) -> dict:
    missing = [k for k in REQUIRED if not fields.get(k)]
    problems = []
    if fields.get("destination_country") and fields["destination_country"] not in set(COUNTRIES.values()) - {"India"}:
        problems.append(f"Destination '{fields['destination_country']}' is not in the current rule base; compliance checks will be limited.")
    q = fields.get("quantity") or {}
    if q and (q.get("value") or 0) <= 0:
        problems.append("Quantity must be greater than zero.")
    v = fields.get("fob_value") or {}
    if v and not v.get("currency"):
        problems.append("FOB value has no currency; please state INR, USD, EUR, GBP or AED.")
    return {"missing": missing, "questions": [{"field": k, "question": REQUIRED[k]} for k in missing], "problems": problems}
