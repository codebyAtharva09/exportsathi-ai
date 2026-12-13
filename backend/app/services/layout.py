"""Read a boxed export form from the position of its words, for PDFs whose boxes are not drawn as table cells.

Real export papers are often scans with a text layer, or forms printed without ruling lines. Their text then comes out in reading
order, with the label of one box and the value of the next box on the same line ("BY SEA  NHAVA SHEVA  Nature of Payment:"), so
label-and-value rules on the joined text pick up the wrong words. Here the page is read the way a person reads the form:

* A label is a known form phrase (extractor.FORM_LABELS) that starts a group of words on its line. Small scan errors are allowed in
  labels of two or more words ("Buyer (if other then consigree)", "Exporter's Rer").
* The value of a box is what stands to the right of its label on the same line, plus the lines under it, until the next label
  below that overlaps it, or the end of the box. The box ends at the next label to its right.
* The goods table is read by column: the column titles give the positions, each priced line starts a goods line, and the
  wrapped lines under it are added to its description.

The result is returned as ordinary tables, so the existing readers (boxform, parse_tables) handle it. A layout table starts with
the row [MARK], so the extractor can tell it from a table drawn in the PDF.
"""
from __future__ import annotations

import re

from rapidfuzz import fuzz

from . import boxform
from . import extractor as x

MARK = "⁣layout"
_FUZZY = sorted((p for p in x.FORM_LABELS if len(p) >= 10), key=len, reverse=True)  # longer labels only: short ones are too easy to hit by chance
_WORDS = [p for p in ("consignee", "exporter", "shipper", "importer", "supplier", "manufacturer") if p in x.FORM_LABELS]


def _lines(words: list[dict]) -> list[list[dict]]:
    """Words grouped into printed lines (a scan's words on one line differ by a few points in height)."""
    out: list[list[dict]] = []
    for w in sorted(words, key=lambda w: ((w["top"] + w["bottom"]) / 2, w["x0"])):
        mid, h = (w["top"] + w["bottom"]) / 2, w["bottom"] - w["top"]
        if out:
            last = out[-1]
            lmid = sum((v["top"] + v["bottom"]) / 2 for v in last) / len(last)
            if abs(mid - lmid) <= 0.55 * max(h, 6):
                last.append(w)
                continue
        out.append([w])
    return [sorted(ln, key=lambda w: w["x0"]) for ln in out]


def _gap(a: dict, b: dict) -> float:
    return b["x0"] - a["x1"]


def _label_at(line: list[dict], i: int) -> tuple[int, str] | None:
    """(number of words, label phrase) when a label starts at word i of the line."""
    inside = bool(i) and _gap(line[i - 1], line[i]) < 1.6 * (line[i]["bottom"] - line[i]["top"])  # "Advance Payment" is a value, not the label "Payment"
    for n in range(min(8, len(line) - i), 1 if inside else 0, -1):  # right after other words, only a whole label of two words or more counts
        if any(_gap(line[k], line[k + 1]) > 2.5 * (line[k]["bottom"] - line[k]["top"]) for k in range(i, i + n - 1)):
            continue  # a label is one group of words
        phrase = " ".join(w["text"] for w in line[i:i + n])
        s = x._squash(phrase)
        if not s:
            continue
        if s in x.FORM_LABELS:
            if n == 1 and len(s) <= 4 and not phrase.endswith(":") and s not in {"date", "pan", "iec", "cin"}:
                continue  # "Rate", "Unit" or "Qty" alone in a line are column titles or values
            return n, phrase
        if n == 1 and phrase.endswith(":") and len(s) >= 7 and not inside:  # one misread word with its colon: "GONSIGNEE:"
            best = max(_WORDS, key=lambda p: fuzz.ratio(s, p))
            if fuzz.ratio(s, best) >= 80:
                return n, best
        if n >= 2 and len(s) >= 10 and not inside:
            best = max(_FUZZY, key=lambda p: fuzz.ratio(s, p))
            if fuzz.ratio(s, best) >= 88:
                return n, best
    return None


def _find_labels(lines: list[list[dict]]) -> list[dict]:
    labels = []
    for li, line in enumerate(lines):
        i = 0
        while i < len(line):
            hit = _label_at(line, i)
            if hit:
                n, phrase = hit
                ws = line[i:i + n]
                labels.append({"line": li, "i": i, "n": n, "phrase": phrase, "squash": x._squash(phrase),
                               "x0": ws[0]["x0"], "x1": ws[-1]["x1"], "top": min(w["top"] for w in ws), "bottom": max(w["bottom"] for w in ws)})
                i += n
            else:
                i += 1
    return labels


def _canonical(squash: str, phrase: str) -> str:
    """The label as the form readers know it (a scan error in a long label is replaced by the label it matched)."""
    return phrase if x._squash(phrase) == squash else squash


def boxes(page_words: list[dict], page_width: float) -> list[tuple[str, list[str]]]:
    """[(label, value lines)] of the boxes of one page, in reading order. Empty when the page is not a boxed form."""
    lines = _lines(page_words)
    labels = _find_labels(lines)
    kinds = [lab for lab in labels if boxform._KIND.get(lab["squash"])]
    if len(kinds) < 4:
        return []
    used = {(lab["line"], k) for lab in labels for k in range(lab["i"], lab["i"] + lab["n"])}
    table_top = min((lab["top"] - 10 for lab in labels if lab["squash"] in {x._squash("description of goods"), x._squash("description")}), default=1e9)  # titles wrap a few points above
    out: list[tuple[str, list[str]]] = []
    for lab in labels:
        line = lines[lab["line"]]
        h = lab["bottom"] - lab["top"]
        right_labels = [o for o in labels if o is not lab and o["x0"] > lab["x1"] and lab["top"] - 10 <= o["top"] <= lab["top"] + 40]
        right = min((o["x0"] for o in right_labels), default=page_width)
        left = lab["x0"] - 12
        below = [o for o in labels if o["top"] > lab["bottom"] + 1 and o["x0"] < right - 2 and o["x1"] > left + 2]
        bottom = min([o["top"] for o in below] + [table_top if lab["top"] < table_top else 1e9])
        value: list[str] = []
        inline = [w for k, w in enumerate(line) if k >= lab["i"] + lab["n"] and (lab["line"], k) not in used and w["x0"] < right - 1]
        inline = inline[:next((k for k in range(1, len(inline)) if _gap(inline[k - 1], inline[k]) > 6 * h), len(inline))]
        if inline and inline[0]["x0"] - lab["x1"] > 5 * max(h, 8):
            inline = []  # far to the right, level with the label: a line of the next box
        if inline:
            value.append(" ".join(w["text"] for w in inline))
        last_bottom = lab["bottom"]
        for li in range(lab["line"] + 1, len(lines)):
            ws = [w for k, w in enumerate(lines[li]) if (li, k) not in used and w["x0"] >= left and w["x1"] <= right + 4 and w["top"] < bottom - 1
                  and (w["top"] + w["bottom"]) / 2 > lab["bottom"] - 1]  # under the label, not a line of the box above that runs level with it
            if not ws:
                if lines[li][0]["top"] >= bottom - 1:
                    break
                continue
            if ws[0]["top"] - last_bottom > 3.2 * h:
                break  # the box ended
            value.append(" ".join(w["text"] for w in ws))
            last_bottom = max(w["bottom"] for w in ws)
        out.append((_canonical(lab["squash"], lab["phrase"]), [v.strip(" :") for v in value if v.strip(" :")], lab))
        lab["under"] = not inline and len(value) > 0
    if sum(1 for lab in kinds if lab.get("under")) < 3:
        return []  # values beside their labels ("Port of Loading: Nhava Sheva"): the text rules read those already
    # "Date:" printed under "Invoice No.:" in the same box column belongs to that number
    merged: list[tuple[str, list[str]]] = []
    for k, (label, value, lab) in enumerate(out):
        if lab["squash"] in {"date", "dated"} and merged:
            prev_label, prev_value, prev = merged[-1]
            if boxform._KIND.get(x._squash(prev_label)) in {"invoice", "order", "packing"} and abs(prev["x0"] - lab["x0"]) < 15 and 0 < lab["top"] - prev["top"] < 4 * (lab["bottom"] - lab["top"]) + 20:
                merged[-1] = (prev_label, prev_value + value, prev)
                continue
        merged.append((label, value, lab))
    return [(label, value) for label, value, _ in merged if boxform._KIND.get(x._squash(label)) and value]


# ---------------------------------------------------------------- goods table by column
_COLUMN = [("description", r"d[ie]s?cr\w*|goods|particulars"), ("qty", r"qty|quantity"), ("unit_price", r"rate|price"),
           ("amount", r"amount|value"), ("net_wt", r"net(?:wt|weight)?"), ("gross_wt", r"gross(?:wt|weight)?")]
_STOP = re.compile(r"(?i)^\W*(?:amount chargeable|declaration|for\b|total net|total gross|signature|authori[sz]ed)")
_WT = re.compile(rf"(?i)\b(n(?:e)?t|gr(?:oss)?)\.?\s*w(?:eigh)?t\.?\s*[:\-]?\s*({x._NUM})\s*(kgs?|mt)?")


def goods_table(page_words: list[dict]) -> list[list[str]]:
    """The goods lines of one page as a table [header, rows...], from the column titles' positions. Empty when none is found."""
    lines = _lines(page_words)
    head = None
    for li, line in enumerate(lines):
        if any(re.fullmatch(r"(?i)" + _COLUMN[0][1], re.sub(r"\W", "", w["text"])) for w in line):
            band = [w for ln in lines[max(0, li - 2):li + 3] for w in ln if -8 <= ln[0]["top"] - line[0]["top"] <= 16]  # titles may wrap onto the next line
            cols = {}
            for key, rx in _COLUMN:
                hits = [w for w in band if re.fullmatch(rf"(?i){rx}", re.sub(r"[^\w]", "", w["text"]))]
                if hits:
                    cols[key] = min(hits, key=lambda w: w["x0"])
            if "description" in cols and ("amount" in cols or "qty" in cols) and len(cols) >= 3:
                head = (li, cols, max(w["bottom"] for w in band))
                break
    if not head:
        return []
    li0, cols, head_bottom = head
    span = {}
    for key, w in cols.items():  # a column title runs over the words printed right next to it: "Description of Goods", "Amount (C&F)"
        line = next(ln for ln in lines if w in ln)
        k, x1 = line.index(w), w["x1"]
        while k + 1 < len(line) and _gap(line[k], line[k + 1]) < 8 and not any(line[k + 1] is v for v in cols.values()):
            k, x1 = k + 1, line[k + 1]["x1"]
        span[key] = (w["x0"], x1)
    order = sorted(span.items(), key=lambda kv: kv[1][0])
    cuts = [(order[i][1][1] + order[i + 1][1][0]) / 2 for i in range(len(order) - 1)]  # a column ends half-way to the next title
    band = [w for ln in lines[max(0, li0 - 2):li0 + 3] for w in ln if -8 <= ln[0]["top"] - lines[li0][0]["top"] <= 16]
    left_titles = [w["x1"] - 15 for w in band if w["x1"] < cols["description"]["x0"] - 2]
    desc_x0 = max([cols["description"]["x0"] - 80] + left_titles)  # the goods start after the marks and packages columns
    numeric = [key for key, _ in order if key != "description"]

    def column(w: dict) -> str | None:
        cx = (w["x0"] + w["x1"]) / 2
        if cx < desc_x0:
            return None  # marks and package columns left of the goods
        key = order[sum(1 for c in cuts if cx > c)][0]
        if key == "description":
            return key
        return min(numeric, key=lambda k: abs(w["x1"] - span[k][1]))  # numbers stand right-aligned under their column title

    rows: list[dict] = []
    last_bottom = None
    for line in lines[li0 + 1:]:
        if line[0]["top"] <= head_bottom + 1:
            continue
        text = " ".join(w["text"] for w in line)
        cells: dict[str, list[str]] = {}
        for w in line:
            k = column(w)
            if k:
                cells.setdefault(k, []).append(w["text"])
        nums = {k: " ".join(v) for k, v in cells.items() if k in numeric and x.to_number(" ".join(v)) is not None}
        lead = cells.get("description", [])
        while lead and re.fullmatch(rf"(?i)[\d.,\-/]+|{x.UNIT_WORDS}|CTN|PKGS?|PACKAGES", lead[0]):
            lead = lead[1:]  # "1200 CTNS" of the packages column printed close to the goods
        desc = " ".join(lead)
        h = line[0]["bottom"] - line[0]["top"]
        near = rows and last_bottom is not None and line[0]["top"] - last_bottom <= 1.8 * max(h, 6)
        wt = _WT.search(desc) if near else None
        if wt and "amount" not in nums:  # "Total Nt. Wt. 100.000 KGS" under a goods line is that line's weight, not the table total
            key = "net_wt" if wt.group(1).lower().startswith("n") else "gross_wt"
            rows[-1].setdefault(key, f"{wt.group(2)} {wt.group(3) or 'KGS'}")
            last_bottom = max(w["bottom"] for w in line)
            continue
        if re.match(r"(?i)^\W*total\b", desc) or re.match(r"(?i)^\W*(?:amount chargeable\W*)?total\b", text) and nums:
            if nums:
                rows.append({"description": "TOTAL", **nums})
            break
        if _STOP.match(desc or text):
            if rows:
                break
            continue
        if "amount" in nums or ("qty" in nums and ("unit_price" in nums or "amount" not in cols)):
            rows.append({"description": desc, **nums})
            last_bottom = max(w["bottom"] for w in line)
        elif near:
            if desc and (x._HS_INSIDE.search(desc) or not re.match(r"(?i)^\W*[A-Za-z][A-Za-z .]{1,24}:", desc)):  # "PAN No.: ..." under the goods is not part of them
                rows[-1]["description"] = f"{rows[-1]['description']} {desc}".strip()
            last_bottom = max(w["bottom"] for w in line)
    goods = [r for r in rows if r["description"] != "TOTAL"]
    named = lambda d: len(re.findall(r"[A-Za-z]{3,}", d)) >= 2  # noqa: E731  goods have a name, not only "70%" or a code
    code_like = lambda r: any(re.fullmatch(r"\d{6,}", (r.get(k) or "").strip()) for k in ("qty", "unit_price", "amount"))  # noqa: E731
    one_number = lambda r: all(re.fullmatch(rf"(?i)[\d.,]+\s*(?:{x.UNIT_WORDS}|SET|SETS)?\.?", (r.get(k) or "0").strip()) for k in numeric)  # noqa: E731
    if not goods or not all(named(r["description"]) and not code_like(r) and one_number(r) for r in goods):
        return []  # not a goods table this reader understands (a customs checklist, for one): leave it to the other readers
    keys = ["description"] + [k for k in ("qty", "unit_price", "amount", "net_wt", "gross_wt") if any(k in r for r in rows)]
    titles = {"description": "Description of Goods", "qty": "Quantity", "unit_price": "Rate", "amount": "Amount", "net_wt": "Net Wt (KGS)", "gross_wt": "Gross Wt (KGS)"}
    return [[MARK], [titles[k] for k in keys]] + [[r.get(k, "") for k in keys] for r in rows]


def read_page(page) -> list[list[list[str]]]:
    """Layout tables of one pdfplumber page: the header boxes (one box per row) and the goods table."""
    return read_words(page.extract_words(x_tolerance=1.5), float(page.width))


def ocr_words(result, image_width: float) -> tuple[list[dict], float]:
    """Text recognition boxes as words in points of an A4-wide page, so the distances above mean the same as in a PDF.
    A box holds a phrase; its words are spread over the box by their length."""
    scale = 595.0 / max(image_width, 1)
    words = []
    for pts, txt, *_ in result or []:
        xs, ys = [p[0] * scale for p in pts], [p[1] * scale for p in pts]
        x0, x1, top, bottom = min(xs), max(xs), min(ys), max(ys)
        parts = str(txt).split()
        total = sum(len(t) for t in parts) + max(len(parts) - 1, 0)
        cur = 0
        for t in parts:
            a = x0 + (x1 - x0) * cur / max(total, 1)
            b = x0 + (x1 - x0) * (cur + len(t)) / max(total, 1)
            words.append({"text": t, "x0": a, "x1": b, "top": top, "bottom": bottom})
            cur += len(t) + 1
    return words, 595.0


def read_words(words: list[dict], width: float) -> list[list[list[str]]]:
    if len(words) < 20:
        return []
    out = []
    bx = boxes(words, width)
    if bx:
        out.append([[MARK]] + [["\n".join([label, *value])] for label, value in bx])
    gt = goods_table(words)
    if gt:
        out.append(gt)
    return out
