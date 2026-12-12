"""Build app/knowledge/tariff_lines.csv and tariff_changes.csv from the official PDFs in app/knowledge/sources.

Lines:    RoDTEP Appendix 4R (w.e.f. 10.10.2024), then the Schedule 4R parts of the 01.05.2025 and 01.05.2026 change lists.
Headings: 4-digit heading text from the Duty Drawback Schedule (Notification 77/2023), whose Note 1 says it is aligned with
          the Customs Tariff at the four-digit level. Needed because many 8-digit lines just say "Other".
Every row keeps the document and page it came from. Run: python scripts/build_tariff.py
"""
import csv
import re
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


def tables(doc, pages):
    with pymupdf.open(S / doc) as d:
        for pno in pages:
            for t in d[pno].find_tables().tables:
                for r in t.extract():
                    yield pno + 1, [clean(c) for c in r]


def main():
    hd, lines, changes = headings(), {}, []

    def put(code, desc, uqc, rate, cap, doc, page):
        lines[code] = dict(hs_code=code, description=desc, uqc=uqc, rodtep_4r=rate, cap=cap, source_doc=doc, page=page, status="current")

    def change(doc, eff, code, kind, page, desc=""):
        changes.append(dict(doc=doc, effective=eff, hs_code=code, change=kind, page=page, description=desc))

    entries = 0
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
    for name, recs in (("tariff_lines.csv", out), ("tariff_changes.csv", changes)):
        with open(K / name, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(recs[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(recs)
    print("entries", entries, "headings", len(hd), "total", len(out), "current", sum(x["status"] == "current" for x in out),
          "no heading", sum(not x["heading"] for x in out), "no rate", sum(not x["rodtep_4r"] for x in out), "no desc", sum(not x["description"] for x in out), n26,
          "2025:", sum(c["doc"].endswith("2025") for c in changes))


if __name__ == "__main__":
    main()
