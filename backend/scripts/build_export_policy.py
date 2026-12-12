"""Build app/knowledge/export_policy.csv: the export policy of each 8-digit line, read from the official DGFT ITC(HS) 2023 Schedule-2
Export Policy for chapters 01-39 (Notification 60/2023; the PDF listed in sources/manifest.json).

Each table row of the PDF reads: chapter, 8-digit code, description, dashes, Export Policy, Policy Condition, Notification No, Date.
The table layout shifts between pages (empty spacer cells come and go), so a row is read by order, not by column position:
the cells after the dashes are the policy, then the condition text, then the notification number and date.

Only rows that read cleanly are kept. A row is skipped (and its line stays "not verified") when:
  * the policy cell is not one of the plain policy words (Free, Restricted, Prohibited, STE ...), or
  * the same code is printed twice with different policy or condition, or
  * the line is in heading 1006 (rice): its policy is governed by later DGFT notifications and the existing rice evidence.
The page of the PDF is stored with each line; the app re-checks the code and policy on that page before it shows "verified".
"Subject to Policy Condition N of the Chapter" is also resolved to the chapter's own condition text where the chapter notes can be
read cleanly. Run: python scripts/build_export_policy.py
"""
import csv
import re
from pathlib import Path

import pymupdf

K = Path(__file__).resolve().parents[1] / "app" / "knowledge"
DOC = K / "sources" / "ITCHS2023_Schedule2_ExportPolicy_Ch01-39_Notification60-2023.pdf"
POLICIES = {"free", "restricted", "prohibited", "ste", "restricted or prohibited", "free / ste (state trading enterprises)",
            "free / ste (state trading enterprise)", "ste (state trading enterprises)", "ste (state trading enterprise)"}
NOTIF_NO = re.compile(r"^(notification no\.?.*|\d+(\(re-\d+\))?/\d{4}-\d{2,4}|\d+/\d{4})$", re.I)
NOTIF_DATE = re.compile(r"^\d{2}\.\d{2}\.\d{4}$")
EXCLUDED_HEADINGS = ("1006",)  # rice: governed by later notifications and the existing rice evidence


def clean(s):
    return re.sub(r"\s+", " ", s or "").strip()


def chapter_conditions(d):
    """{chapter: {n: text}} from the 'Policy Conditions' list printed before each chapter's table, only when numbered 1..k in order."""
    out = {}
    for pno in range(len(d)):
        t = d[pno].get_text()
        m = re.search(r"Policy Conditions\s*\n(.*?)\n\s*Chapter\s*\nNumber", t, re.S)
        ch = re.search(r"Notification Date\s*\n(\d{1,2})\n", t)
        if not m or not ch:
            continue
        items, cur, want = {}, None, 1
        for ln in m.group(1).split("\n"):
            if ln.strip() == str(want):
                cur, want = want, want + 1
                items[cur] = []
            elif cur is not None:
                items[cur].append(ln.strip())
        if items:
            out[int(ch.group(1))] = {n: clean(" ".join(v)) for n, v in items.items() if clean(" ".join(v))}
    return out


def resolve(cond, chapter, conds):
    """Text of the chapter policy conditions a cell like 'Subject to Policy Condition 1 &2 of the Chapter' points to ('' if unreadable)."""
    m = re.fullmatch(r"Subject to Policy Conditions?\s*([\d\s&,and]+?)\s*of the Chapter\.?", cond, re.I)
    if not m:
        return ""
    nums = [int(x) for x in re.findall(r"\d+", m.group(1))]
    have = conds.get(chapter, {})
    if not nums or any(n not in have for n in nums):
        return ""
    return " ".join(f"({n}) {have[n]}" for n in nums)


def main():
    d = pymupdf.open(DOC)
    conds = chapter_conditions(d)
    found = {}
    for pno in range(len(d)):
        for t in d[pno].find_tables().tables:
            for r in t.extract():
                cells = [clean(c) for c in r]
                ix = next((i for i, c in enumerate(cells) if re.fullmatch(r"\d{8}", c)), None)
                if ix is None:
                    continue
                code = cells[ix]
                after = [c for c in cells[ix + 1:] if c]
                di = next((i for i, c in enumerate(after) if re.fullmatch(r"-+", c)), None)
                if di is None or len(after) <= di + 1 or after[di + 1].lower() not in POLICIES:
                    found.setdefault(code, None)
                    continue
                rest = after[di + 2:]
                cond = " ".join(c for c in rest if not NOTIF_NO.match(c.replace(" ", "")) and not NOTIF_DATE.match(c))
                notif = " ".join(c for c in rest if NOTIF_NO.match(c.replace(" ", "")) or NOTIF_DATE.match(c))
                rec = dict(hs_code=code, policy=after[di + 1], condition=cond, chapter_condition=resolve(cond, int(code[:2]), conds),
                           notification=notif, page=pno + 1)
                if code in found and found[code] is not None and (found[code]["policy"], found[code]["condition"]) != (rec["policy"], rec["condition"]):
                    found[code] = None  # printed twice with different content: not trusted
                elif code not in found:
                    found[code] = rec
    out = [v for c, v in sorted(found.items()) if v and not c.startswith(EXCLUDED_HEADINGS)]
    with open(K / "export_policy.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(out[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(out)
    print("codes seen", len(found), "kept", len(out), "chapters with readable conditions", len(conds),
          "conditions resolved", sum(bool(x["chapter_condition"]) for x in out))


if __name__ == "__main__":
    main()
