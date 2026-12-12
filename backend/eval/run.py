"""Accuracy check: run the real pipeline on the frozen synthetic sets in eval/sets and compare with EXPECTED.json.

    python eval/run.py                run everything, write eval/results.json and eval/RESULTS.md
    python eval/run.py --baseline     also freeze these numbers as eval/baseline.json (the "before" column)
    python eval/run.py --sets s01,s05 only these sets (nothing is written)

Reports field accuracy, planted errors caught and FALSE alarms, per format. A temporary database and storage folder are used.
Fields are scored as the documents are written (a reader can see them), never as the app might wish them to be.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from collections import defaultdict
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
SETS = HERE / "sets"
SEVERE = ("critical", "warning")
SUFFIX = r"\b(pvt|private|ltd|limited|llc|llp|inc|gmbh|bv|pte|pty|co|company|the)\b"


def norm(s) -> str:
    return re.sub(r"\s+", " ", re.sub(SUFFIX, " ", re.sub(r"[^a-z0-9 ]", " ", str(s).lower()))).strip()


def same_text(exp, got, loose: bool = False) -> bool:
    from rapidfuzz import fuzz

    if got in (None, ""):
        return False
    a, b = norm(exp), norm(got)
    return a == b or fuzz.ratio(a, b) >= (80 if loose else 88)


def same_num(exp, got) -> bool:
    try:
        return abs(float(exp) - float(got)) <= max(0.01, 0.001 * abs(float(exp)))
    except (TypeError, ValueError):
        return False


def same_unit(exp, got) -> bool:
    u = lambda x: re.sub(r"[^A-Z]", "", str(x or "").upper()).rstrip("S") or "?"  # noqa: E731  KG = KGS, CTN = CTNS
    return u(exp) == u(got)


def doc_date(f: dict):
    from app.services import evidence

    return f.get("date_iso") or (evidence.parse_date(f.get("date")).isoformat() if evidence.parse_date(f.get("date")) else None)


def score_doc(exp: dict, doc) -> list:
    """[(field, expected, got, ok)] for one document."""
    f = doc.fields or {}
    out = []

    def add(name, e, g, ok):
        out.append((name, e, g, bool(ok)))

    add("doc_type", exp["doc_type"], doc.doc_type, exp["doc_type"] == doc.doc_type)
    if "doc_no" in exp:
        add("doc_no", exp["doc_no"], f.get("doc_no"), re.sub(r"\s", "", str(f.get("doc_no") or "")).upper() == re.sub(r"\s", "", exp["doc_no"]).upper())
    if "date" in exp:
        got = doc_date(f)
        add("date", exp["date"], got or f.get("date"), got == exp["date"])
    for side in ("buyer", "seller"):
        if side in exp:
            got = (f.get(side) or {}).get("name")
            add(side, exp[side], got, same_text(exp[side], got))
    for k in ("iec", "gstin"):
        if f"seller_{k}" in exp:
            got = (f.get("seller") or {}).get(k)
            add(f"seller_{k}", exp[f"seller_{k}"], got, got == exp[f"seller_{k}"])
    for k in ("currency", "incoterm", "destination_country"):
        if k in exp:
            add(k, exp[k], f.get(k), f.get(k) == exp[k])
    for k in ("port_loading", "port_discharge", "payment_terms"):
        if k in exp:
            add(k, exp[k], f.get(k), same_text(exp[k], f.get(k), loose=True))
    items = f.get("items") or []
    if exp["items"] or items:
        add("item_count", len(exp["items"]), len(items), len(exp["items"]) == len(items))
    for i, e in enumerate(exp["items"]):
        g = items[i] if i < len(items) else {}
        for k, v in e.items():
            got = g.get(k)
            if k == "description":
                from rapidfuzz import fuzz

                ok = bool(got) and fuzz.token_set_ratio(norm(v), norm(got)) >= 80
            elif k == "unit":
                ok = same_unit(v, got)
            elif k == "hs_code":
                ok = re.sub(r"\D", "", str(got or "")) == v
            else:
                ok = same_num(v, got)
            add(f"item.{k}", v, got, ok)
    for k, v in exp["totals"].items():
        got = (f.get("totals") or {}).get(k)
        add(f"totals.{k}", v, got, same_num(v, got))
    return out


def error_caught(err: dict, findings: list, types: dict) -> dict | None:
    """The finding on the most specific field first (the planted field itself, then the totals it disturbs)."""
    for field in err["fields"]:
        for fd in findings:
            if fd["field"] == field and types[err["doc"]] in (fd["values"] or {}):
                return fd
    return None


def explained(fd: dict, errors: list, types: dict) -> bool:
    return any(fd["field"] in e["fields"] and types[e["doc"]] in (fd["values"] or {}) for e in errors)


def legit_missing(fd: dict, meta: dict) -> bool:
    """A 'missing field' warning is correct when the document really does not contain that field."""
    if fd["code"] != "missing_field":
        return False
    dt = next(iter(fd["values"] or {}), None)
    exp = next((d["expected"] for d in meta["documents"] if d["expected"]["doc_type"] == dt), None)
    return exp is not None and fd["field"] not in exp and not (fd["field"] == "hs_codes" and exp.get("items"))


def run_set(db, meta: dict) -> dict:
    from app.models import Shipment
    from app.services import pipeline

    folder = SETS / meta["id"]
    s = Shipment(reference=f"EVAL-{meta['id']}", title=meta["id"])
    db.add(s)
    db.flush()
    docs = []
    for d in meta["documents"]:
        docs += pipeline.process_file(db, s, d["file"], (folder / d["file"]).read_bytes())
    db.flush()
    pipeline.analyze(db, s)
    db.commit()
    expected = {d["file"]: d["expected"] for d in meta["documents"]}
    scored = []
    for doc in docs:
        scored.append({"file": doc.filename, "format": next(d["format"] for d in meta["documents"] if d["file"] == doc.filename), "fields": score_doc(expected[doc.filename], doc)})
    types = {d["expected"]["doc_type"]: d["expected"]["doc_type"] for d in meta["documents"]}
    fmt_of = {d["expected"]["doc_type"]: d["format"] for d in meta["documents"]}
    findings = [{"code": x.code, "field": x.field, "severity": x.severity, "values": x.values, "suggestion": x.suggestion, "message": x.message}
                for x in s.discrepancies if x.status == "open" and x.severity in SEVERE]
    caught = []
    for e in meta["errors"]:
        fd = error_caught(e, findings, types)
        sv = (fd or {}).get("suggestion", {}).get("value")
        fix = None if sv is None else (same_num(e["truth"], sv) if isinstance(e["truth"], (int, float)) else str(sv) == str(e["truth"]))
        caught.append({"id": e["id"], "format": fmt_of[e["doc"]], "what": e["what"], "caught": fd is not None, "by": fd and fd["code"], "fix_ok": fix})
    false = [fd for fd in findings if not explained(fd, meta["errors"], types) and not legit_missing(fd, meta)]
    result = {"id": meta["id"], "clean": not meta["errors"], "docs": scored, "errors": caught, "false_alarms": [{"code": x["code"], "field": x["field"], "message": x["message"], "formats": sorted({fmt_of[t] for t in (x["values"] or {}) if t in fmt_of} or {"none"})} for x in false],
              "findings": len(findings)}
    return result


def summarise(sets: list) -> dict:
    by_fmt: dict = defaultdict(lambda: [0, 0])
    by_field: dict = defaultdict(lambda: [0, 0])
    tot = [0, 0]
    failures = []
    for st in sets:
        for d in st["docs"]:
            for name, e, g, ok in d["fields"]:
                by_fmt[d["format"]][1] += 1
                by_field[name][1] += 1
                tot[1] += 1
                if ok:
                    by_fmt[d["format"]][0] += 1
                    by_field[name][0] += 1
                    tot[0] += 1
                else:
                    failures.append({"set": st["id"], "file": d["file"], "format": d["format"], "field": name, "expected": e, "got": g})
    errs = [e for st in sets for e in st["errors"]]
    clean = [st for st in sets if st["clean"]]
    ef: dict = defaultdict(lambda: [0, 0, 0])  # per format: planted, caught, false alarms
    for st in sets:
        for e in st["errors"]:
            ef[e["format"]][0] += 1
            ef[e["format"]][1] += e["caught"]
        for fa_ in st["false_alarms"]:
            for fm in fa_["formats"]:
                ef[fm][2] += 1
    pct = lambda a, b: round(100 * a / b, 1) if b else None  # noqa: E731
    return {"fields": {"correct": tot[0], "total": tot[1], "accuracy_pct": pct(*tot)},
            "by_format": {k: {"correct": v[0], "total": v[1], "accuracy_pct": pct(*v), "errors_planted": ef[k][0], "errors_caught": ef[k][1], "false_alarms": ef[k][2]}
                          for k, v in sorted(by_fmt.items())},
            "by_field": {k: {"correct": v[0], "total": v[1], "accuracy_pct": pct(*v)} for k, v in sorted(by_field.items(), key=lambda kv: kv[1][0] / kv[1][1])},
            "planted_errors": {"planted": len(errs), "caught": sum(e["caught"] for e in errs), "with_correct_fix": sum(1 for e in errs if e["fix_ok"]),
                               "with_wrong_fix": sum(1 for e in errs if e["fix_ok"] is False)},
            "false_alarms": {"clean_sets": len(clean), "clean_sets_with_no_alarm": sum(1 for st in clean if not st["false_alarms"]),
                             "alarms_in_clean_sets": sum(len(st["false_alarms"]) for st in clean),
                             "alarms_in_error_sets": sum(len(st["false_alarms"]) for st in sets if not st["clean"]),
                             "per_set": {st["id"]: len(st["false_alarms"]) for st in sets}},
            "failures": failures}


def evaluate(ids: list | None = None) -> dict:
    """Run the pipeline on the frozen sets. Uses whatever database the caller configured (the script uses a temporary one)."""
    from sqlalchemy import select

    from app.core.db import SessionLocal, init_db
    from app.models import Shipment

    init_db()
    metas = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(SETS.glob("*/EXPECTED.json"))]
    metas = [m for m in metas if not ids or any(m["id"].startswith(i) for i in ids)]
    db = SessionLocal()
    sets = []
    try:
        for m in metas:
            sets.append(run_set(db, m))
    finally:
        from sqlalchemy import text

        for sh in db.scalars(select(Shipment).where(Shipment.reference.like("EVAL-%"))).all():
            for d in sh.documents:
                db.execute(text("DELETE FROM doc_fts WHERE doc_id = :i"), {"i": d.id})
            db.delete(sh)
        db.commit()
        db.close()
    return {"date": date.today().isoformat(), "sets": sets, **summarise(sets)}


def table(rows: list, head: list) -> str:
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(str(c) for c in r) + " |" for r in rows])


def markdown(res: dict, base: dict | None) -> str:
    f, p, fa = res["fields"], res["planted_errors"], res["false_alarms"]
    L = [f"# Accuracy check ({res['date']})", "",
         "Synthetic documents written the way different exporters write them (labels, dates, units, freight and insurance lines, totals in words, multi-page tables, "
         "European number formats), frozen in `eval/sets/`, then measured. Every company, number and address is invented; identifiers are placeholders and e-mails use example.com. "
         "These numbers describe this synthetic collection only; they are not a promise for real documents.", ""]
    if base:
        b = base
        L += [f"## Before and after the extractor and reconciliation fixes (first run on {b['date']})", "",
              table([["Fields read correctly", f"{b['fields']['correct']} / {b['fields']['total']} ({b['fields']['accuracy_pct']}%)", f"{f['correct']} / {f['total']} ({f['accuracy_pct']}%)"],
                     ["Planted errors caught", f"{b['planted_errors']['caught']} / {b['planted_errors']['planted']}", f"{p['caught']} / {p['planted']}"],
                     ["Caught with the right fix suggested", b["planted_errors"]["with_correct_fix"], p["with_correct_fix"]],
                     ["False alarms on clean sets", b["false_alarms"]["alarms_in_clean_sets"], fa["alarms_in_clean_sets"]],
                     ["Clean sets with no false alarm", f"{b['false_alarms']['clean_sets_with_no_alarm']} / {b['false_alarms']['clean_sets']}", f"{fa['clean_sets_with_no_alarm']} / {fa['clean_sets']}"],
                     ["False alarms on sets with planted errors", b["false_alarms"]["alarms_in_error_sets"], fa["alarms_in_error_sets"]]], ["", "Before", "After"]), ""]
    else:
        L += [table([["Fields read correctly", f"{f['correct']} / {f['total']} ({f['accuracy_pct']}%)"], ["Planted errors caught", f"{p['caught']} / {p['planted']}"],
                     ["False alarms on clean sets", fa["alarms_in_clean_sets"]], ["False alarms on sets with planted errors", fa["alarms_in_error_sets"]]], ["", "Now"]), ""]
    L += ["## Field accuracy by document format", "",
          table([[k, v["correct"], v["total"], (f"{base['by_format'][k]['accuracy_pct']}% -> " if base and k in base["by_format"] else "") + f"{v['accuracy_pct']}%",
                  f"{v['errors_caught']} / {v['errors_planted']}", (f"{base['by_format'][k]['false_alarms']} -> " if base and k in base["by_format"] else "") + str(v["false_alarms"])]
                 for k, v in res["by_format"].items()],
                ["Format", "Correct", "Total", "Accuracy" + (" (before -> after)" if base else ""), "Planted errors caught", "False alarms" + (" (before -> after)" if base else "")]), "",
          "False alarms are attributed to the format of every document the finding involves, so one alarm can count under two formats.", "",
          "## Field accuracy by field (weakest first)", "",
          table([[k, v["correct"], v["total"], f"{v['accuracy_pct']}%"] for k, v in res["by_field"].items()], ["Field", "Correct", "Total", "Accuracy"]), "",
          "## Planted errors", "",
          table([[st["id"], e["id"], e["what"], "caught" if e["caught"] else "MISSED", e["by"] or "", {True: "yes", False: "NO", None: "n/a"}[e["fix_ok"]]]
                 for st in res["sets"] for e in st["errors"]], ["Set", "Error", "What was planted", "Result", "Found by", "Right fix suggested"]), "",
          "## False alarms (open critical or warning findings that match no planted error)", ""]
    rows = [[st["id"], "clean" if st["clean"] else "errors", fa_["code"], fa_["field"], fa_["message"][:140]] for st in res["sets"] for fa_ in st["false_alarms"]]
    L += [table(rows, ["Set", "Kind", "Code", "Field", "Message"]) if rows else "None.", ""]
    L += ["## Fields still read wrongly", "", f"{len(res['failures'])} of {f['total']} fields. Grouped by field and format:", ""]
    g: dict = defaultdict(list)
    for x in res["failures"]:
        g[(x["field"], x["format"])].append(x)
    L += [table([[k[0], k[1], len(v), f"{v[0]['set']}: expected `{v[0]['expected']}`, got `{v[0]['got']}`"] for k, v in sorted(g.items(), key=lambda kv: -len(kv[1]))[:40]],
                ["Field", "Format", "Count", "Example"]), ""]
    hp, hf = res.get("holdout"), HERE / "holdout_first.json"
    if hp:
        h0 = json.loads(hf.read_text(encoding="utf-8")) if hf.exists() else None
        fa_n = lambda r: r["false_alarms"]["alarms_in_clean_sets"] + r["false_alarms"]["alarms_in_error_sets"]  # noqa: E731
        rows = [["Fields read correctly", *( [f"{h0['fields']['correct']} / {h0['fields']['total']} ({h0['fields']['accuracy_pct']}%)"] if h0 else []), f"{hp['fields']['correct']} / {hp['fields']['total']} ({hp['fields']['accuracy_pct']}%)"],
                ["Planted errors caught", *([f"{h0['planted_errors']['caught']} / {h0['planted_errors']['planted']}"] if h0 else []), f"{hp['planted_errors']['caught']} / {hp['planted_errors']['planted']}"],
                ["False alarms", *([fa_n(h0)] if h0 else []), fa_n(hp)]]
        L += ["## Held-out sets (s15 to s17)", "",
              "Written after the first round of fixes, in layouts not used in s01-s14, and run once before any further change (the 'first run' column). "
              "They are the fairer estimate of how the app behaves on documents it has not been tuned on.", "",
              table(rows, ["", *(["First run on these sets"] if h0 else []), "Now"]), ""]
        hrows = [[x["id"], e["id"], "caught" if e["caught"] else "MISSED"] for x in hp["sets"] for e in x["errors"]]
        L += [table(hrows, ["Set", "Error", "Result"]), ""] if hrows else []
        hfail = defaultdict(list)
        for x in hp["failures"]:
            hfail[(x["set"], x["file"], x["field"])].append(x)
        L += ["Fields still wrong in the held-out sets: " + ("; ".join(f"{k[1]} {k[2]} (expected `{v[0]['expected']}`, got `{v[0]['got']}`)" for k, v in hfail.items()) or "none"), ""]
    notes = HERE / "notes.md"
    if notes.exists():
        L += ["## Notes", "", notes.read_text(encoding="utf-8").strip(), ""]
    return "\n".join(L)


def latest() -> dict | None:
    p = HERE / "results.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def main(argv: list) -> int:
    tmp = tempfile.mkdtemp(prefix="exportsathi_eval_")
    os.environ["DATABASE_URL"] = f"sqlite:///{Path(tmp).as_posix()}/eval.db"
    os.environ["STORAGE_DIR"] = f"{Path(tmp).as_posix()}/files"
    ids = None
    if "--sets" in argv:
        ids = argv[argv.index("--sets") + 1].split(",")
    res = evaluate(ids)
    if not ids:  # s01-s14 were used while fixing; s15 and later were written afterwards and measured separately
        dev = [x for x in res["sets"] if int(x["id"][1:3]) <= 14]
        hold = [x for x in res["sets"] if int(x["id"][1:3]) > 14]
        res = {"date": res["date"], "sets": dev, **summarise(dev), "holdout": ({"sets": hold, **summarise(hold)} if hold else None)}
    f, p, fa = res["fields"], res["planted_errors"], res["false_alarms"]
    print(f"fields {f['correct']}/{f['total']} ({f['accuracy_pct']}%)  planted errors caught {p['caught']}/{p['planted']}  "
          f"false alarms: clean sets {fa['alarms_in_clean_sets']}, error sets {fa['alarms_in_error_sets']}")
    for k, v in res["by_format"].items():
        print(f"  {k:8s} {v['correct']}/{v['total']} ({v['accuracy_pct']}%)")
    if res.get("holdout"):
        h = res["holdout"]
        print(f"held-out sets: fields {h['fields']['correct']}/{h['fields']['total']} ({h['fields']['accuracy_pct']}%)  caught {h['planted_errors']['caught']}/{h['planted_errors']['planted']}  "
              f"false alarms {h['false_alarms']['alarms_in_clean_sets'] + h['false_alarms']['alarms_in_error_sets']}")
    if "--save" in argv:
        (HERE / argv[argv.index("--save") + 1]).write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    if ids:
        return 0
    base_path = HERE / "baseline.json"
    if "--baseline" in argv and (not base_path.exists() or "--force" in argv):
        base_path.write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    base = json.loads(base_path.read_text(encoding="utf-8")) if base_path.exists() else None
    (HERE / "results.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    (HERE / "RESULTS.md").write_text(markdown(res, base if base and base["date"] and base is not res else None), encoding="utf-8")
    print("wrote eval/results.json and eval/RESULTS.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
