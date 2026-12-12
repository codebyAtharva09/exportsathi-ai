"""Which mistakes are behind the differences?

One wrong unit price also makes the line amount and the invoice total wrong, so it shows up as three differences. This module
works back from the differences to the few mistakes that explain them, and proves each link by arithmetic. A difference is only
attached to a cause when the numbers add up; anything left over stands on its own. Nothing here is a probability.
"""
from __future__ import annotations

import re

from .extractor import DOC_LABELS
from .reconcile import FIELD_LABELS, Doc, Finding, fmt

MEASURES = {"total_net_wt_kg_mismatch": "net_wt_kg", "total_gross_wt_kg_mismatch": "gross_wt_kg", "total_packages_mismatch": "packages"}


def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _near(a: float | None, b: float | None, rel: float = 0.002) -> bool:
    return a is not None and b is not None and abs(a - b) <= max(0.01, rel * max(abs(a), abs(b)))


def slip(wrong, right) -> str | None:
    """How a value was probably mistyped, when the digits themselves show it."""
    a, b = re.sub(r"\D", "", fmt(wrong)), re.sub(r"\D", "", fmt(right))
    if not a or not b or a == b and not _num(wrong):
        return None
    if isinstance(wrong, str):
        if b.startswith(a) and len(a) < len(b):
            return f"cut short to {len(a)} digits"
    else:
        for f, say in ((1000, "1,000 times"), (100, "100 times"), (10, "10 times")):
            if _near(wrong, right * f, 1e-6):
                return f"{say} too large: a decimal point or unit slip"
            if _near(wrong * f, right, 1e-6):
                return f"{say} too small: a decimal point or unit slip"
    if len(a) == len(b):
        d = [i for i in range(len(a)) if a[i] != b[i]]
        if len(d) == 2 and d[1] == d[0] + 1 and a[d[0]] == b[d[1]] and a[d[1]] == b[d[0]]:
            return "two digits swapped while typing"
        if len(d) == 1:
            return "a single digit wrong"
    return None


def explain(docs: list[Doc], findings: list[Finding], golden: dict) -> dict:
    """{differences, causes: [{title, detail, document_id, covers: [[code, field, item_index], ...]}]}"""
    todo = [f for f in findings if f.severity != "info"]
    by_id = {d.id: d for d in docs}
    items = golden.get("items") or []
    used: set[int] = set()
    causes: list[dict] = []
    proofs: list[str] = []
    money: dict[int, list[tuple[float, dict]]] = {}  # document id -> [(effect on its total, cause)]

    def targets(f: Finding) -> list[Doc]:
        return [by_id[i] for i in f.suggestion.get("apply_to") or [] if i in by_id]

    def take(cause: dict, f: Finding) -> None:
        if id(f) not in used:
            used.add(id(f))
            cause["covers"].append([f.code, f.field, f.item_index])

    def find(code: str, item: int | None = None, doc: Doc | None = None) -> list[Finding]:
        return [f for f in todo if f.code == code and id(f) not in used and (item is None or f.item_index == item) and (doc is None or doc.id in (f.suggestion.get("apply_to") or []))]

    def cause(title: str, f: Finding, doc: Doc | None, detail: str = "") -> dict:
        c = {"title": title, "detail": detail, "document_id": doc.id if doc else None, "severity": f.severity, "covers": []}
        causes.append(c)
        take(c, f)
        return c

    def line(doc: Doc, f: Finding) -> dict:
        pos = (f.suggestion.get("item_positions") or {}).get(str(doc.id))
        its = doc.fields.get("items") or []
        return its[pos] if pos is not None and pos < len(its) else {}

    # 1. HS code removed from the tariff: every other HS difference that only moves between the old and the new code is the same mistake
    removed: set[str] = set()
    for f in find("hs_line_omitted"):
        old = {str(v) for k, v in f.values.items() if k != "replaced_by"}
        removed |= old
        c = cause(f"HS code {', '.join(sorted(old))} no longer exists", f, None, "It was removed from the tariff, so every document that carries it is wrong even though they agree with each other.")
        for g in find("item_hs_code_mismatch"):
            if {str(v) for v in g.values.values()} <= old | {str(g.suggestion.get("value"))} and str(g.suggestion.get("value")) not in old:
                take(c, g)

    # 2. single wrong cells, with the differences that follow from them
    for f in find("item_unit_price_mismatch"):
        for d in targets(f):
            it, right = line(d, f), _num(f.suggestion.get("value"))
            wrong, g = _num(it.get("unit_price")), items[f.item_index] if f.item_index is not None and f.item_index < len(items) else {}
            if wrong is None or right is None:
                continue
            q = _num(g.get("qty")) or _num(it.get("qty")) or 0
            s = slip(wrong, right)
            c = cause(f"Unit price on the {DOC_LABELS[d.doc_type].lower()}: {fmt(wrong)} should be {fmt(right)}", f, d, f"'{g.get('description')}'" + (f". Looks like {s}" if s else ""))
            money.setdefault(d.id, []).append(((wrong - right) * q, c))
    for f in find("item_qty_mismatch"):
        for d in targets(f):
            it, right = line(d, f), _num(f.suggestion.get("value"))
            wrong, g = _num(it.get("qty")), items[f.item_index] if f.item_index is not None and f.item_index < len(items) else {}
            if wrong is None or right is None:
                continue
            s = slip(wrong, right)
            c = cause(f"Quantity on the {DOC_LABELS[d.doc_type].lower()}: {fmt(wrong)} should be {fmt(right)}", f, d, f"'{g.get('description')}'" + (f". Looks like {s}" if s else ""))
            price = _num(it.get("unit_price"))
            if price:
                money.setdefault(d.id, []).append(((wrong - right) * price, c))
            tot = d.fields.get("totals") or {}
            gt = golden.get("totals") or {}
            if _near((_num(tot.get("qty")) or 0) - (_num(gt.get("qty")) or 0), wrong - right):
                for x in find("total_qty_mismatch", doc=d):
                    take(c, x)
            for code, key in MEASURES.items():  # weight and packages that moved by the same share of this line
                per = _num(g.get(key))
                have, should = _num(tot.get(key)), _num(gt.get(key))
                if per and right and have is not None and should is not None and _near(have - should, per * (wrong - right) / right, 0.05):
                    for x in find(code, doc=d):
                        take(c, x)

    # 3. line amounts that are exactly what the wrong price or quantity gives
    for doc_id, parts in money.items():
        d = by_id[doc_id]
        for f in [x for x in todo if x.code == "item_amount_mismatch" and doc_id in (x.suggestion.get("apply_to") or []) and id(x) not in used]:
            mine = [(e, c) for e, c in parts if any(cv[2] == f.item_index and cv[0].startswith("item_") for cv in c["covers"])]
            have, right = _num(line(d, f).get("amount")), _num(f.suggestion.get("value"))
            if mine and have is not None and right is not None and _near(have - right, sum(e for e, _ in mine)):
                take(mine[0][1], f)

    # 4. the document total: wrong lines plus freight and insurance that only this document carries
    for f in [x for x in todo if x.code == "total_amount_mismatch" and id(x) not in used]:
        for d in targets(f):
            have, right = _num((d.fields.get("totals") or {}).get("amount")), _num(f.suggestion.get("value"))
            if have is None or right is None:
                continue
            gap, parts = have - right, money.get(d.id, [])
            extra = sum(_num(c.get("amount")) or 0 for c in d.fields.get("charges") or [])
            cur = golden.get("currency") or ""
            lines = " + ".join(fmt(round(e, 2)) for e, _ in parts)
            if parts and _near(gap, sum(e for e, _ in parts)):
                take(max(parts, key=lambda x: abs(x[0]))[1], f)
                proof = f"{cur} {fmt(round(gap, 2))} gap in the {DOC_LABELS[d.doc_type].lower()} total = {lines}. Fully explained."
            elif extra and _near(gap, extra + sum(e for e, _ in parts)):
                inc = next((c for c in causes if any(cv[0] == "incoterm_mismatch" for cv in c["covers"])), None)
                t = next(iter(find("incoterm_mismatch", doc=d)), None)
                if inc is None and t is not None:
                    inc = cause(f"The {DOC_LABELS[d.doc_type].lower()} is priced on {d.fields.get('incoterm')} terms, the order on {golden.get('incoterm')}", t, d, f"It adds {cur} {fmt(extra)} of freight or insurance.")
                if inc is None:
                    inc = cause(f"The {DOC_LABELS[d.doc_type].lower()} adds {cur} {fmt(extra)} of charges the order does not have", f, d)
                take(inc, f)
                proof = f"{cur} {fmt(round(gap, 2))} gap in the {DOC_LABELS[d.doc_type].lower()} total = {fmt(extra)} charges" + (f" + {lines}" if lines else "") + ". Fully explained."
            else:
                continue
            for e, c in parts:
                c["effect"] = {"amount": round(e, 2), "currency": cur}
            proofs.append(proof)

    # 5. a short HS code is the same mistake as the HS difference on that line
    for f in find("hs_incomplete"):
        doc_type = next(iter(f.values), None)
        val = str(f.values.get(doc_type))
        same = next((x for x in todo if x.code == "item_hs_code_mismatch" and str((x.values or {}).get(doc_type)) == val), None)
        if same is not None and id(same) not in used:
            right = same.suggestion.get("value")
            right = str(right) if right else None  # no value when the documents' code was removed from the tariff
            c = cause(f"HS code on the {DOC_LABELS.get(doc_type, 'document').lower()}: {val} " + ("is not a full 8-digit code" if not right or right in removed else f"should be {right}"),
                      same, None, (slip(val, right) or "").capitalize() if right else "")
            take(c, f)

    # 6. everything else stands on its own
    for f in todo:
        if id(f) in used:
            continue
        ds = targets(f)
        right = f.suggestion.get("value")
        if f.code.endswith("_mismatch") and right is not None and ds:
            wrong = (f.values or {}).get(ds[0].doc_type)
            s = slip(wrong, right) if wrong is not None and f.field in ("hs_code", "qty", "amount", "unit_price") or f.field.startswith("totals.") and wrong is not None else None
            name = FIELD_LABELS.get(f.field.split(".")[-1], f.field)
            name = f"Total {name.lower()}" if f.field.startswith("totals.") else name
            cause(f"{name} on the {' and '.join(DOC_LABELS[d.doc_type].lower() for d in ds)}: {fmt(wrong)} should be {fmt(right)}", f, ds[0], s.capitalize() if s else "")
        else:
            cause(f.message.split(". Source:")[0][:220], f, ds[0] if ds else None)
    order = {"critical": 0, "warning": 1}
    causes.sort(key=lambda c: (order.get(c["severity"], 2), -len(c["covers"])))
    return {"differences": len(todo), "causes": causes, "proofs": proofs}
