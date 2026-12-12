"""Fault injection: plant one error at a time in documents that are known to agree, and count what the checks do.

    python eval/inject.py          write eval/inject.json and eval/INJECT.md

Part A  cross-document checks: every clean shipment in eval/sets is read by the real pipeline, then one value is changed in one document.
Part B  letter of credit: credits are written as text in three layouts with random values, read by the real reader, then one point is broken.
Both parts also apply harmless changes (other spellings, units, allowed tolerances) that must NOT raise anything.

The errors are planted by a program with a fixed seed. This measures the checks on invented data; it says nothing about how often real documents go wrong.
"""
from __future__ import annotations

import copy
import json
import logging
import os
import random
import sys
import tempfile
import time
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
SEVERE = ("critical", "warning")


# ------------------------------------------------------------------ part A
def swap_digits(v):
    s = list(f"{v:.2f}" if isinstance(v, float) and v % 1 else str(int(v) if isinstance(v, (int, float)) else v))
    for i in range(len(s) - 1):
        if s[i].isdigit() and s[i + 1].isdigit() and s[i] != s[i + 1] and not (i == 0 and s[1] == "0"):
            s[i], s[i + 1] = s[i + 1], s[i]
            return float("".join(s)) if isinstance(v, (int, float)) else "".join(s)
    return None


def item_fault(key, fn, linked=True):
    """Change one item value; `linked` also carries it into the line amount and totals, as happens when the form calculates them."""
    def go(doc, rnd):
        rows = [i for i, it in enumerate(doc.fields.get("items") or []) if it.get(key)]
        if not rows:
            return None
        i = rnd.choice(rows)
        it, t = doc.fields["items"][i], doc.fields.get("totals") or {}
        old, new = it[key], fn(it[key])
        if new is None or new == old:
            return None
        it[key] = new
        if linked and key in ("unit_price", "qty") and it.get("amount") and it.get("unit_price") and it.get("qty"):
            a = it["amount"]
            it["amount"] = round(it["qty"] * it["unit_price"], 2)
            if t.get("amount"):
                t["amount"] = round(t["amount"] + it["amount"] - a, 2)
        if linked and key == "qty" and t.get("qty"):
            t["qty"] = t["qty"] + new - old
        if key in ("packages", "gross_wt_kg", "net_wt_kg") and t.get(key):
            t[key] = t[key] + new - old
        return key
    return go


def head_fault(key, fn):
    def go(doc, rnd):
        v = doc.fields.get(key)
        if not v:
            return None
        new = fn(v)
        if new == v:
            return None
        doc.fields[key] = new
        return key
    return go


def total_fault(doc, rnd):
    t = doc.fields.get("totals") or {}
    new = swap_digits(t["amount"]) if t.get("amount") else None
    if not new or new == t["amount"]:
        return None
    t["amount"] = new
    return "totals.amount"


def drop_line(doc, rnd):
    if len(doc.fields.get("items") or []) < 2 or doc.doc_type == "shipping_instructions":
        return None
    doc.fields["items"].pop(rnd.randrange(len(doc.fields["items"])))
    return "items"


OTHER = {"currency": lambda v: "EUR" if v != "EUR" else "USD", "incoterm": lambda v: "CIF" if v != "CIF" else "FOB", "port_discharge": lambda v: "Port Klang", "port_loading": lambda v: "Kolkata"}
FAULTS = {
    "unit price: two digits swapped": item_fault("unit_price", swap_digits), "unit price: decimal slip (x10)": item_fault("unit_price", lambda v: round(v * 10, 4)),
    "unit price: 2% off": item_fault("unit_price", lambda v: round(v * 1.02, 4)), "quantity: two digits swapped": item_fault("qty", swap_digits),
    "quantity: 1% off": item_fault("qty", lambda v: round(v * 1.01)), "HS code: two digits swapped": item_fault("hs_code", swap_digits),
    "HS code: cut to 6 digits": item_fault("hs_code", lambda v: v[:6] if len(v) == 8 else None), "packages: one more": item_fault("packages", lambda v: v + 1),
    "gross weight: 3% more": item_fault("gross_wt_kg", lambda v: round(v * 1.03, 1)), "total: two digits swapped": total_fault, "line left out": drop_line,
    **{f"{k.replace('_', ' ')}: another one": head_fault(k, fn) for k, fn in OTHER.items()},
    "buyer: another company": head_fault("buyer", lambda v: {**v, "name": "Orion Meridian Holdings Ltd"}),
}


def tonnes(doc, rnd):
    its = doc.fields.get("items") or []
    if not its or any((i.get("unit") or "").upper() not in ("KG", "KGS") or not i.get("qty") for i in its):
        return None
    for i in its:
        i["qty"], i["unit"] = i["qty"] / 1000, "MT"
        if i.get("unit_price"):
            i["unit_price"] = i["unit_price"] * 1000
    if (doc.fields.get("totals") or {}).get("qty"):
        doc.fields["totals"]["qty"] /= 1000
    return "unit"


def reorder(doc, rnd):
    if len(doc.fields.get("items") or []) < 2:
        return None
    doc.fields["items"].reverse()
    return "items"


HARMLESS = {"buyer in capitals": head_fault("buyer", lambda v: {**v, "name": v["name"].upper()}), "quantities in tonnes": tonnes, "lines in another order": reorder,
            "port with country added": head_fault("port_discharge", lambda v: f"{v.split(',')[0]} Port"), "one cent rounding": lambda d, r: (d.fields["totals"].update(amount=d.fields["totals"]["amount"] + 0.01) or "totals") if (d.fields.get("totals") or {}).get("amount") else None}


def clean_shipments():
    from app.core.db import SessionLocal, init_db
    from app.models import Shipment
    from app.services import casefile, pipeline

    init_db()
    out = []
    with SessionLocal() as db:
        for folder in sorted((HERE / "sets").glob("*_clean")):
            s = Shipment(reference=folder.name, title="")
            db.add(s)
            db.flush()
            for f in sorted(folder.iterdir()):
                if f.name != "EXPECTED.json":
                    pipeline.process_file(db, s, f.name, f.read_bytes())
            db.flush()
            chosen, _ = casefile.choose([d for d in s.documents if d.doc_type != "unknown"])
            out.append((folder.name, [(d.id, d.doc_type, copy.deepcopy(d.fields)) for d in chosen.values()]))
        db.rollback()
    return out


def part_a(rnd, repeats=3):
    from app.services import knowledge, rootcause
    from app.services.reconcile import Doc, reconcile

    key = lambda f: (f.code, f.field, f.item_index, json.dumps(f.values, sort_keys=True, default=str))  # noqa: E731
    rows, misses, ms, seen = [], [], [], set()
    for name, raw in clean_shipments():
        fresh = lambda: [Doc(i, t, copy.deepcopy(f)) for i, t, f in raw]  # noqa: E731
        base = {key(f) for f in reconcile(fresh(), hs_lookup=knowledge.hs_lookup)[1]}
        for kinds, real in ((FAULTS, True), (HARMLESS, False)):
            for label, fault in kinds.items():
                for di in range(len(raw)):
                    for _ in range(repeats if real else 1):
                        docs = fresh()
                        touched = fault(docs[di], rnd)
                        if not touched:
                            continue
                        if touched == "unit_price" and docs[di].doc_type == "packing_list":
                            continue
                        sig = json.dumps([name, label, di, docs[di].fields], sort_keys=True, default=str)
                        if sig in seen:  # the same line drawn twice is one case, not two
                            continue
                        seen.add(sig)
                        others = [d for d in docs if d.id != docs[di].id]
                        has = lambda d: any(i.get(touched) for i in d.fields.get("items") or []) if touched in ("unit_price", "qty", "hs_code", "packages", "gross_wt_kg", "net_wt_kg", "items") else bool(d.fields.get(touched)) if "." not in touched else bool((d.fields.get("totals") or {}).get("amount"))  # noqa: E731
                        checkable = touched == "items" or any(has(d) for d in others)
                        t0 = time.perf_counter()
                        golden, found = reconcile(docs, hs_lookup=knowledge.hs_lookup)
                        new = [f for f in found if key(f) not in base and f.severity in SEVERE]
                        if real:  # it only counts when the changed value itself is reported, not some side effect
                            new = new if any(f.field.split(".")[-1] == touched.split(".")[-1] for f in new) else []
                        causes = rootcause.explain(docs, new, golden)["causes"]
                        ms.append((time.perf_counter() - t0) * 1000)
                        rows.append({"kind": label, "real": real, "set": name, "doc": docs[di].doc_type, "checkable": checkable, "found": bool(new), "differences": len(new), "causes": len(causes),
                                     "blamed": bool(causes) and all(c["document_id"] == docs[di].id for c in causes)})
                        if real and checkable and not new:
                            misses.append(f"{label}, {docs[di].doc_type}, {name}")
                        if not real and new:
                            misses.append(f"FALSE ALARM {label}, {docs[di].doc_type}, {name}: {new[0].message[:140]}")
    return rows, misses, ms


# ------------------------------------------------------------------ part B
GOODS = [("CUMIN SEEDS WHOLE, 99 PCT PURITY", "Cumin Seeds Whole, 99 pct purity", "09093129", "KGS", 10000, 3.2), ("COTTON KNITTED T-SHIRTS, MENS", "Cotton Knitted T-Shirts, mens", "61091000", "PCS", 6000, 2.75),
         ("TURMERIC FINGERS POLISHED", "Turmeric Fingers, polished", "09103020", "MT", 18, 1150.0), ("GLAZED CERAMIC FLOOR TILES", "Glazed Ceramic Floor Tiles", "69072100", "CARTONS", 2400, 8.4)]
BUYERS = ["Harbour Lane Foods Ltd", "Nordstern Import GmbH", "Blue Falcon General Trading LLC", "Maple Crest Wholesale Inc"]
SELLERS = ["Deccan Agro Exports Pvt Ltd", "Saurashtra Trade Links LLP"]
PORTS = [("NHAVA SHEVA", "Nhava Sheva, India"), ("MUNDRA", "Mundra, India"), ("CHENNAI", "Chennai, India")]
DEST = [("JEBEL ALI", "Jebel Ali, UAE"), ("HAMBURG", "Hamburg, Germany"), ("FELIXSTOWE", "Felixstowe, UK")]
TODAY = date(2026, 12, 12)


def lc_case(rnd):
    g, pol, pod = rnd.choice(GOODS), rnd.choice(PORTS), rnd.choice(DEST)
    latest = TODAY + timedelta(days=rnd.randint(10, 40))
    amount = round(g[4] * g[5], 2)
    return {"no": f"{rnd.choice('ABCDEF')}LC{rnd.randint(10**6, 10**7 - 1)}", "buyer": rnd.choice(BUYERS), "seller": rnd.choice(SELLERS), "cur": rnd.choice(["USD", "EUR", "GBP"]), "amount": amount,
            "goods": g[0], "hs": g[2], "unit": g[3], "qty": g[4], "price": g[5], "inc": rnd.choice(["FOB", "CFR"]), "pol": pol[0], "pod": pod[0], "latest": latest, "expiry": latest + timedelta(days=21),
            "days": 15, "partial": "NOT ALLOWED", "sailing": latest - timedelta(days=3), "issued": TODAY - timedelta(days=20),
            "inv": {"desc": g[1], "cur": None, "amount": amount, "qty": float(g[4]), "price": g[5], "buyer": None, "seller": None, "inc": None, "pol": pol[1], "pod": pod[1], "hs": g[2], "lcno": None}}


def lc_text(c, layout):
    y = lambda d: f"{d:%y%m%d}"  # noqa: E731
    if layout == "labels":
        lg = lambda d: f"{d.day} {d:%B %Y}"  # noqa: E731
        return (f"IRREVOCABLE LETTER OF CREDIT\nCredit No: {c['no']}\nDate of issue: {lg(c['issued'])}\nDate of expiry: {lg(c['expiry'])} in India\nApplicant: {c['buyer']}, 5 Dock Road\nBeneficiary: {c['seller']}, India\n"
                f"Amount: {c['cur']} {c['amount']:,.2f}\nPartial shipments: {c['partial'].lower()}\nPort of loading: {c['pol']}\nPort of discharge: {c['pod']}\nLatest date of shipment: {lg(c['latest'])}\n"
                f"Description of goods: {c['qty']:,} {c['unit']} {c['goods']}, HS CODE {c['hs']}, AT {c['cur']} {c['price']:,.2f} PER {c['unit']} {c['inc']} {c['pol']}\n"
                f"Documents required:\n1. Signed commercial invoice in triplicate\n2. Packing list\n3. Full set of clean on board bills of lading\nAdditional conditions: All documents must show the credit number.\n"
                f"Period for presentation: {c['days']} days after shipment\n")
    cap = (lambda t: f" {t}\n  ") if layout == "printed" else (lambda t: "")
    return (f":40A:{cap('Form of Documentary Credit')}IRREVOCABLE\n:20:{cap('Documentary Credit Number')}{c['no']}\n:31C:{cap('Date of Issue')}{y(c['issued'])}\n:31D:{cap('Date and Place of Expiry')}{y(c['expiry'])} INDIA\n"
            f":50:{cap('Applicant')}{c['buyer'].upper()}\n5 DOCK ROAD\n:59:{cap('Beneficiary')}{c['seller'].upper()}\nINDIA\n:32B:{cap('Currency Code, Amount')}{c['cur']}{f'{c['amount']:.2f}'.replace('.', ',')}\n"
            f":43P:{cap('Partial Shipments')}{c['partial']}\n:44E:{cap('Port of Loading')}{c['pol']}\n:44F:{cap('Port of Discharge')}{c['pod']}\n:44C:{cap('Latest Date of Shipment')}{y(c['latest'])}\n"
            f":45A:{cap('Description of Goods')}{c['qty']:,} {c['unit']} {c['goods']}\nHS CODE {c['hs']}\nAT {c['cur']} {c['price']:.2f} PER {c['unit']} {c['inc']} {c['pol']}\n"
            f":46A:{cap('Documents Required')}+ SIGNED COMMERCIAL INVOICE IN TRIPLICATE\n+ PACKING LIST\n+ FULL SET OF CLEAN ON BOARD BILLS OF LADING\n:47A:{cap('Additional Conditions')}ALL DOCUMENTS MUST QUOTE THE CREDIT NUMBER\n:48:{cap('Period for Presentation')}{c['days']}\n")


def lc_docs(c):
    from app.services import credit

    fields, _ = credit.read(c["text"])
    v = c["inv"]
    f = {"currency": v["cur"] or c["cur"], "incoterm": v["inc"] or c["inc"], "buyer": {"name": v["buyer"] or c["buyer"]}, "seller": {"name": v["seller"] or c["seller"]}, "port_loading": v["pol"], "port_discharge": v["pod"],
         "items": [{"description": v["desc"], "hs_code": v["hs"], "qty": v["qty"], "unit": c["unit"], "unit_price": v["price"], "amount": v["amount"]}], "totals": {"amount": v["amount"], "qty": v["qty"]}}
    text = f"COMMERCIAL INVOICE\nCredit No. {v['lcno'] if v['lcno'] is not None else c['no']}\n{v['desc']}"
    mk = lambda i, t, fl, tx: SimpleNamespace(id=i, doc_type=t, fields=fl, text=tx)  # noqa: E731
    return mk(1, "letter_of_credit", fields, c["text"]), {"commercial_invoice": mk(2, "commercial_invoice", f, text), "packing_list": mk(3, "packing_list", {"items": []}, f"PACKING LIST\nL/C {c['no']}"),
                                                          "shipping_instructions": mk(4, "shipping_instructions", {}, f"ETD: {c['sailing']:%d-%m-%Y}")}


LC_FAULTS = {  # what is broken -> (check that must report it, change)
    "invoice above the credit": ("amount", lambda c, r: c["inv"].update(amount=round(c["amount"] * 1.01, 2))), "invoice in another currency": ("currency", lambda c, r: c["inv"].update(cur="AED")),
    "invoice to another company": ("applicant", lambda c, r: c["inv"].update(buyer="Orion Meridian Holdings Ltd")), "another seller on the invoice": ("beneficiary", lambda c, r: c["inv"].update(seller="Kaveri Overseas Corporation")),
    "goods word missing": ("goods", lambda c, r: c["inv"].update(desc=" ".join(c["inv"]["desc"].split()[:-1]))), "short shipment, partial not allowed": ("quantity", lambda c, r: c["inv"].update(qty=round(c["qty"] * 0.9))),
    "unit price changed": ("price", lambda c, r: c["inv"].update(price=round(c["price"] * 1.04, 3))), "Incoterm changed": ("incoterm", lambda c, r: c["inv"].update(inc="EXW")),
    "HS code differs": ("hs_code", lambda c, r: c["inv"].update(hs="84145100")), "credit number missing": ("number", lambda c, r: c["inv"].update(lcno="")),
    "other port of loading": ("port_loading", lambda c, r: c["inv"].update(pol="Kolkata, India")), "other port of discharge": ("port_discharge", lambda c, r: c["inv"].update(pod="Singapore")),
    "sailing after the latest date": ("latest_shipment", lambda c, r: c.update(sailing=c["latest"] + timedelta(days=r.randint(1, 9)))),
    "certificate asked for, not held": ("documents", lambda c, r: c.update(cert=True)),
}
LC_HARMLESS = {
    "nothing changed": lambda c, r: None, "buyer in capitals": lambda c, r: c["inv"].update(buyer=c["buyer"].upper()), "sails on the last day": lambda c, r: c.update(sailing=c["latest"]),
    "goods in capitals": lambda c, r: c["inv"].update(desc=c["inv"]["desc"].upper()), "3% less weight (art. 30(b))": lambda c, r: c["inv"].update(qty=c["qty"] * 0.97, amount=round(c["qty"] * 0.97 * c["price"], 2)) if c["unit"] in ("KGS", "MT") else "skip",
}


def part_b(rnd, n=12):
    from app.services import credit

    rows, misses, ms = [], [], []
    for real, kinds in ((True, LC_FAULTS), (False, LC_HARMLESS)):
        for label, spec in kinds.items():
            for layout in ("swift", "printed", "labels"):
                for _ in range(n):
                    c = lc_case(rnd)
                    want, change = spec if real else (None, spec)
                    if change(c, rnd) == "skip":
                        continue
                    c["text"] = lc_text(c, layout)
                    if c.get("cert"):
                        c["text"] = c["text"].replace("+ PACKING LIST", "+ PACKING LIST\n+ CERTIFICATE OF ORIGIN").replace("2. Packing list", "2. Packing list\n4. Certificate of origin")
                    t0 = time.perf_counter()
                    assert credit.looks_like_credit(c["text"])
                    lc, chosen = lc_docs(c)
                    report, _ = credit.check(lc, chosen, {}, set(), today=TODAY)
                    ms.append((time.perf_counter() - t0) * 1000)
                    bad = {r["key"] for r in report["checks"] if r["status"] == "problem"}
                    follow = {"invoice above the credit": set(), "short shipment, partial not allowed": set()}.get(label, set())
                    extra = bad - {want} - follow
                    rows.append({"kind": label, "real": real, "layout": layout, "found": want in bad if real else bool(bad), "extra": sorted(extra), "unread": report["unread"]})
                    if (real and want not in bad) or extra or report["unread"]:
                        misses.append(f"{label}, {layout}: reported {sorted(bad)}, unread {report['unread']}")
    return rows, misses, ms


def table(rows):
    by = defaultdict(list)
    for r in rows:
        by[(not r["real"], r["kind"])].append(r)
    return by


def main():
    logging.disable(logging.WARNING)
    rnd = random.Random(20261212)
    a, am, at = part_a(rnd)
    b, bm, bt = part_b(rnd)
    ra, rb = [r for r in a if r["real"] and r["checkable"]], [r for r in b if r["real"]]
    ha, hb = [r for r in a if not r["real"]], [r for r in b if not r["real"]]
    tp = sum(r["found"] for r in ra) + sum(r["found"] for r in rb)
    fp = sum(r["found"] for r in ha) + sum(r["found"] for r in hb) + sum(len(r["extra"]) for r in rb)
    out = {"part_a": {"planted": len(ra), "found": sum(r["found"] for r in ra), "not_checkable": sum(r["real"] and not r["checkable"] for r in a), "harmless": len(ha), "false_alarms": sum(r["found"] for r in ha),
                      "differences_shown": sum(r["differences"] for r in ra), "causes_named": sum(r["causes"] for r in ra), "right_document": sum(r["blamed"] for r in ra if r["found"]), "order_changed": sum(r["doc"] == "purchase_order" for r in ra),
                      "order_right": sum(r["blamed"] for r in ra if r["doc"] == "purchase_order"), "single_cause": sum(r["causes"] == 1 for r in ra if r["found"]), "median_ms": round(sorted(at)[len(at) // 2], 2)},
           "part_b": {"planted": len(rb), "found": sum(r["found"] for r in rb), "harmless": len(hb), "false_alarms": sum(r["found"] for r in hb), "extra_problems": sum(len(r["extra"]) for r in rb), "median_ms": round(sorted(bt)[len(bt) // 2], 2)},
           "recall": round(tp / (len(ra) + len(rb)), 4), "precision": round(tp / (tp + fp), 4), "misses": am + bm}
    md = ["# Fault injection results", "", "One error planted at a time by a program (fixed seed) in invented shipments that otherwise agree. It measures the checks, not how often real documents go wrong.", "",
          "| | Planted errors | Found | Harmless changes | False alarms |", "|---|---|---|---|---|",
          f"| Cross-document checks | {out['part_a']['planted']} | {out['part_a']['found']} | {out['part_a']['harmless']} | {out['part_a']['false_alarms']} |",
          f"| Letter of credit checks | {out['part_b']['planted']} | {out['part_b']['found']} | {out['part_b']['harmless']} | {out['part_b']['false_alarms']} + {out['part_b']['extra_problems']} extra |", "",
          f"Recall {out['recall']:.1%}, precision {out['precision']:.1%}. {out['part_a']['not_checkable']} more errors were planted in values that no other document states; nothing can be compared there, so they are not counted.", "",
          f"One planted error raised {out['part_a']['differences_shown'] / max(1, len(ra)):.1f} differences on average; the cause analysis named exactly one mistake in {out['part_a']['single_cause']} of {out['part_a']['found']} cases.",
           f"The document to correct was named rightly in {out['part_a']['right_document']} of {out['part_a']['found']} cases. Of the {out['part_a']['order_changed']} errors planted in the buyer's order it named the order in only "
           f"{out['part_a']['order_right']}: the order is the buyer's contract, so by rule the other documents are asked to follow it, and the reason says to ask the buyer if the order itself is wrong. That is why a person confirms every correction.", "",
           "Limits: the same team wrote the checks and the planted errors, so a high score is expected. The invoice in the letter of credit part is given as data, not read from a file; the credit is read from text.", ""]
    for title, rows, extra in (("Cross-document checks", [r for r in a if not r["real"] or r["checkable"]], False), ("Letter of credit checks", b, True)):
        md += [f"## {title}", "", "| Change | Cases | Reported |", "|---|---|---|"]
        md += [f"| {'harmless: ' if h else ''}{k} | {len(v)} | {sum(r['found'] for r in v)} |" for (h, k), v in table(rows).items()] + [""]
    if out["misses"]:
        md += ["## Missed or wrongly reported", "", *[f"- {m}" for m in out["misses"][:60]]]
    (HERE / "inject.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    (HERE / "INJECT.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    tmp = tempfile.mkdtemp()
    os.environ.update(DATABASE_URL=f"sqlite:///{tmp}/inject.db", STORAGE_DIR=tmp)
    main()
