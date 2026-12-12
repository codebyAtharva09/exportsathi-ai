"""Build app/knowledge/tariff_lines.csv and tariff_changes.csv from the official PDFs in app/knowledge/sources.

Lines:    RoDTEP Appendix 4R (w.e.f. 10.10.2024), then the Schedule 4R part of the 01.05.2025 change list, then a check against the
          consolidated Appendix 4R as on 01.05.2025 (which adds and removes a few lines the change list does not mention), then the
          Schedule 4R part of the 01.05.2026 change list. Appendix 4RE is not used for any line.
Headings: 4-digit heading text from the Duty Drawback Schedule (Notification 77/2023), whose Note 1 says it is aligned with
          the Customs Tariff at the four-digit level. Needed because many 8-digit lines just say "Other".
Subheadings: 6-digit sub-heading text for chapters 01-39 from DGFT Notification 60/2023 (ITC(HS) 2023 Schedule-2 Export Policy), whose
          table prints each 6-digit sub-heading with its parent text ("Seeds of cumin : --Neither crushed nor ground"). The 2023 schedule for
          chapters 40-98 is not available from DGFT as a notified text, so those lines have no subheading text.
Every row keeps the document and page it came from. Run: python scripts/build_tariff.py
"""
import csv
import re
from decimal import Decimal
from pathlib import Path

import pymupdf

K = Path(__file__).resolve().parents[1] / "app" / "knowledge"
S = K / "sources"
UNIT = re.compile(r"^(kg|mt|pieces?|pairs?|pa|sqm|m2|m3|m|nil|no\.?|nos\.?|u|tu|l|litre|sets?|gms?|gm|cm|c/k|mtr|kwh|1000kwh|gi f/s|[₹\d.,% /-]+)$", re.I)


def clean(s):
    return re.sub(r"\s+", " ", s or "").strip()


def headings():
    out = {}
    with pymupdf.open(S / "CBIC_Drawback_Notification77_2023_Customs_NT.pdf") as d:
        for pno in range(154, len(d)):
            lines = d[pno].get_text().split("\n")
            for i, ln in enumerate(lines):
                code = ln.strip()
                if not re.fullmatch(r"(0[1-9]|[1-9]\d)\d\d", code) or code in out:
                    continue
                desc = []
                for nxt in lines[i + 1:i + 14]:
                    n = nxt.strip()
                    if not n or UNIT.match(n) or re.fullmatch(r"\d{4,8}", n):
                        break
                    desc.append(n)
                text = clean(" ".join(desc))
                if len(text) >= 3:
                    out[code] = (text, pno + 1)
    return out


SUBHEAD_DOC = "ITCHS2023_Schedule2_ExportPolicy_Ch01-39_Notification60-2023.pdf"


def subheadings():
    """{6-digit code: (text, page)} read from the table rows of DGFT Notification 60/2023. A row is [S.No., '', code, '', text, ...]; the
    text cell holds the parent text, a line break, then the dashed sub-heading line ("Seeds of cumin :/--Neither crushed nor ground").
    A sub-heading that has no row of its own is printed on its first 8-digit line ending in 00; that line is used then."""
    out, by00 = {}, {}
    with pymupdf.open(S / SUBHEAD_DOC) as d:
        for pno in range(len(d)):
            for t in d[pno].find_tables().tables:
                for r in t.extract():
                    cells = [clean(c) for c in r]
                    code = next((c for c in cells if re.fullmatch(r"\d{6}|\d{8}", c)), None)
                    if not code:
                        continue
                    raw = next((c for c in (r[cells.index(code) + 1:] or []) if c and c.strip()), "") or ""
                    text = clean(re.sub(r"\s*-{1,4}\s*(?=[A-Za-z(])", " ", raw.replace("\n", " ")))
                    text = re.sub(r"\s+:", ":", text).strip(" :-")
                    if len(code) == 6:
                        out.setdefault(code, (text, pno + 1))
                    elif code.endswith("00") and code[:6] not in by00:
                        by00[code[:6]] = (text, pno + 1, "\n" in raw or raw.lstrip().startswith("-"))
    for c, (text, page, dashed) in by00.items():
        if c not in out and dashed:
            out[c] = (text, page)
    return {c: v for c, v in out.items() if v[0].lower() not in ("", "other", "others")}


def appendix_4r():
    """Text order on every page is: entry no., 8-digit item, description line(s), UQC, rate, [cap]."""
    with pymupdf.open(S / "RoDTEP_Appendix4R_wef_10Oct2024.pdf") as d:
        for pno, page in enumerate(d):
            parts = re.split(r"\n(\d{1,5})\s*\n(\d{8})\s*\n", "\n" + page.get_text())
            for k in range(1, len(parts), 3):
                body = [x.strip() for x in parts[k + 2].split("\n") if x.strip()]
                r = next((i for i, x in enumerate(body) if i >= 1 and re.fullmatch(r"nil|(rs\.?\s*)?\d+(\.\d+)?\s*%?( per .*)?", x, re.I)
                          and len(body[i - 1]) <= 12 and (i >= 2 or "%" in x or x.lower() == "nil")), None)
                if r is None:
                    yield pno + 1, parts[k + 1], clean(" ".join(body)), "", "", ""
                    continue
                cap = body[r + 1] if len(body) > r + 1 and re.fullmatch(r"\d+(\.\d+)?", body[r + 1]) else ""
                yield pno + 1, parts[k + 1], clean(" ".join(body[:r - 1])), body[r - 1], body[r], cap

CONSOLIDATED = "RoDTEP_Appendix4R_consolidated_wef_01May2025.pdf"
FOOTER = "Appendix 4R - RoDTEP Schedule"
RATE = re.compile(r"0|0\.\d+|nil|rs\.?\s*\d+(\.\d+)?", re.I)
# The consolidated list prints "0.7" where the rate is 0.7% (29072940, confirmed by the 2025 change list). It also prints 0.5 for
# 87116080, a line no other official list shows; that one is stored without a rate rather than guessed.
UNREADABLE_RATE = {"87116080"}


def percent(frac):
    """'0.009' -> '0.9%'; specific rates ('Rs. 400') and 'Nil' stay as printed."""
    if frac.lower() == "nil" or frac.lower().startswith("rs"):
        return "Nil" if frac.lower() == "nil" else frac
    return f"{(Decimal(frac) * 100).normalize():f}%"


def same_rate(a, b):
    """Rates from two lists compared as numbers: '1.30%' == '1.3%', 'NIL' == 'Nil', '2.2 %' == '2.2%'."""
    num = lambda x: re.sub(r"\s+|%", "", x.lower())
    try:
        return Decimal(num(a)) == Decimal(num(b))
    except Exception:
        return num(a) == num(b)


def consolidated_4r():
    """Appendix 4R as on 01.05.2025. Text order per entry: entry no. (1, 2, 3 ... in sequence), 7-8 digit code (the leading zero of
    chapters 01-09 is lost), description line(s), UQC, rate as a fraction or Rs amount, optional cap."""
    out, expect = {}, 1
    with pymupdf.open(S / CONSOLIDATED) as d:
        for pno, page in enumerate(d):
            ls = [x.strip() for x in page.get_text().split("\n") if x.strip() and not x.startswith(FOOTER)]
            cur, i = None, 0
            while i < len(ls):
                if re.fullmatch(r"\d{1,5}", ls[i]) and int(ls[i]) == expect and i + 1 < len(ls) and re.fullmatch(r"\d{7,8}", ls[i + 1]):
                    cur = out[ls[i + 1].zfill(8)] = dict(n=expect, code=ls[i + 1].zfill(8), body=[], page=pno + 1)
                    expect += 1
                    i += 2
                    continue
                if cur is not None:
                    cur["body"].append(ls[i])
                i += 1
    for c, e in out.items():
        b = e["body"]
        for r in range(1, len(b)):
            rest = b[r + 1:]
            if RATE.fullmatch(b[r]) and len(b[r - 1]) <= 12 and not RATE.fullmatch(b[r - 1]) and len(rest) <= 1 \
                    and all(re.fullmatch(r"\d+(\.\d+)?", y) for y in rest):
                e.update(desc=clean(" ".join(b[:r - 1])), uqc=b[r - 1], rate=b[r], cap=rest[0] if rest else "")
                break
        else:
            raise AssertionError(f"consolidated Appendix 4R: cannot read entry {e['n']} {c}: {b}")
    assert expect - 1 == len(out) == 10780, f"consolidated Appendix 4R should have 10,780 entries, read {len(out)}"
    return out


def tables(doc, pages):
    with pymupdf.open(S / doc) as d:
        for pno in pages:
            for t in d[pno].find_tables().tables:
                for r in t.extract():
                    yield pno + 1, [clean(c) for c in r]


def main():
    hd, sh, lines, changes = headings(), subheadings(), {}, []

    def put(code, desc, uqc, rate, cap, doc, page):
        lines[code] = dict(hs_code=code, description=desc, uqc=uqc, rodtep_4r=rate, cap=cap, source_doc=doc, page=page, status="current")

    def change(doc, eff, code, kind, page, desc=""):
        changes.append(dict(doc=doc, effective=eff, hs_code=code, change=kind, page=page, description=desc))

    entries, added_cons, omitted_cons = 0, [], []
    for page, code, desc, uqc, rate, cap in appendix_4r():
        entries += 1
        put(code, desc, uqc, rate, cap, "rodtep_appendix4r_2024", page)
    doc = "rodtep_tariff_changes_2025"
    for page, r in tables("RoDTEP_TariffItemChanges_May2025.pdf", range(8)):  # pages 1-8 = Schedule 4R (DTA)
        if len(r) != 5 or not re.fullmatch(r"\d{8}", r[0]):
            continue
        if r[1].lower().startswith("omitted"):
            change(doc, "2025-05-01", r[0], "omitted", page, lines.get(r[0], {}).get("description", ""))
            if r[0] in lines:
                lines[r[0]].update(status="omitted:2025-05-01", source_doc=doc, page=page)
        else:
            change(doc, "2025-05-01", r[0], "added", page, r[1])
            put(r[0], r[1], r[2], r[3].rstrip("/"), r[4], doc, page)
    # Check against the consolidated list as on 01.05.2025. It is the official base for that date: lines in it that we lack are added,
    # lines we hold that it lacks are marked omitted, and every rate and cap both lists print must agree.
    cons, doc = consolidated_4r(), "rodtep_appendix4r_2025_consolidated"
    held = {c for c, x in lines.items() if x["status"] == "current"}
    for c in sorted(set(cons) - held):
        e = cons[c]
        assert c not in lines, f"{c} is in the consolidated list but was dropped by an earlier list"
        rate = "" if c in UNREADABLE_RATE else percent(e["rate"])
        put(c, e["desc"], e["uqc"], rate, e["cap"], doc, e["page"])
        added_cons.append(c)
    for c in sorted(held - set(cons)):
        # The list cannot show an absent line, so the page cited is the one where the line would stand (its nearest listed neighbour).
        near = max((k for k in cons if k < c), key=lambda k: k)
        lines[c].update(status="omitted:2025-05-01", source_doc=doc, page=cons[near]["page"])
        omitted_cons.append(c)
    for c in set(cons) & held:
        e, x = cons[c], lines[c]
        want = "0.7%" if c == "29072940" else percent(e["rate"])
        assert same_rate(want, x["rodtep_4r"]) and same_rate(e["cap"] or "0", x["cap"] or "0"), (c, e["rate"], e["cap"], x["rodtep_4r"], x["cap"])
    assert len(added_cons) == 38 and len(omitted_cons) == 13, (len(added_cons), len(omitted_cons))
    doc = "rodtep_changes_2026"  # pages 1-5 added (4R), 11-12 omitted (4R and 4RE), 13 re-described (4R)
    for page, r in tables("RoDTEP_Changes_Appendix4R_2026.pdf", [0, 1, 2, 3, 4, 10, 11, 12]):
        if not re.fullmatch(r"\d{8}", r[1] if len(r) > 1 else ""):
            continue
        if page == 13:
            change(doc, "2026-05-01", r[1], "re-described", page, r[3])
            put(r[1], r[3], r[4], r[5], r[6], doc, page)
        elif r[2].lower().startswith("omitted"):
            change(doc, "2026-05-01", r[1], "omitted", page, lines.get(r[1], {}).get("description", ""))
            if r[1] in lines:
                lines[r[1]].update(status="omitted:2026-05-01", source_doc=doc, page=page)
        else:
            change(doc, "2026-05-01", r[1], "added", page, r[2])
            put(r[1], *r[2:6], doc, page)
    n26 = {k: sum(1 for c in changes if c["doc"] == doc and c["change"] == k) for k in ("added", "omitted", "re-described")}
    assert n26 == {"added": 142, "omitted": 50, "re-described": 2}, f"Notification 15/2026-27 states 142 / 50 / 2, parsed {n26}"
    out = sorted(lines.values(), key=lambda x: x["hs_code"])
    for x in out:
        x["heading"], x["heading_page"] = hd.get(x["hs_code"][:4], ("", ""))
        x["subheading"], x["subheading_page"] = sh.get(x["hs_code"][:6], ("", ""))
    for name, recs in (("tariff_lines.csv", out), ("tariff_changes.csv", changes)):
        with open(K / name, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(recs[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(recs)
    print("entries", entries, "headings", len(hd), "total", len(out), "current", sum(x["status"] == "current" for x in out),
          "no heading", sum(not x["heading"] for x in out), "subheadings", len(sh), "lines with subheading", sum(bool(x["subheading"]) for x in out), "no rate", sum(not x["rodtep_4r"] for x in out), "no desc", sum(not x["description"] for x in out), n26,
          "2025:", sum(c["doc"].endswith("2025") for c in changes))


if __name__ == "__main__":
    main()
