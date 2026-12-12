"""Synthetic export-document sets for the accuracy check (every document is invented; companies use example.com).

Each set is written the way different exporters write: other labels ("Consignee", "Bill To", "Sold to"), other date formats,
units (KGS, MT, PCS, CTN), freight and insurance lines, totals in words, multi-page tables, European number formats.
Nothing here looks at the extractor. Run once; the files in eval/sets/ are then frozen and only measured.
    python eval/gen.py            (writes eval/sets/<set>/<files> and eval/sets/<set>/EXPECTED.json)
"""
from __future__ import annotations

import csv
import io
import json
import sys
from dataclasses import dataclass, field
from datetime import date
from email.message import EmailMessage
from pathlib import Path
from xml.sax.saxutils import escape

OUT = Path(__file__).resolve().parent / "sets"
FONT = "C:/Windows/Fonts/arial.ttf"
TITLES = {"purchase_order": "PURCHASE ORDER", "commercial_invoice": "COMMERCIAL INVOICE", "packing_list": "PACKING LIST",
          "shipping_instructions": "SHIPPING INSTRUCTIONS"}
FIXED_IEC, FIXED_GST = "0000000001", "99AAAAA0000A1Z5"  # obviously not real identifiers
ORD = {1: "st", 2: "nd", 3: "rd", 21: "st", 22: "nd", 23: "rd", 31: "st"}


# ------------------------------------------------------------------ formatting
def dstr(d: date, f: str) -> str:
    if f == "long": return f"{d.day}{ORD.get(d.day, 'th')} {d:%B %Y}"
    if f == "us": return f"{d:%B} {d.day}, {d.year}"
    return d.strftime(f)


def nfmt(v: float, nf: str, dec: int = 0) -> str:
    s = f"{v:,.{dec}f}"
    return s.translate(str.maketrans(",.", ".,")) if nf == "eu" else s


ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "x x twenty thirty forty fifty sixty seventy eighty ninety".split()


def words(n: int) -> str:
    if n < 20: return ONES[n].title()
    if n < 100: return (TENS[n // 10] + ("" if n % 10 == 0 else " " + ONES[n % 10])).title()
    for div, name in ((10**6, "Million"), (1000, "Thousand"), (100, "Hundred")):
        if n >= div:
            rest = n % div
            return f"{words(n // div)} {name}" + (f" {'and ' if div == 100 else ''}{words(rest)}" if rest else "")
    return ""


def in_words(amount: float, cur: str) -> str:
    name = {"USD": "US Dollars", "EUR": "Euro", "GBP": "Pounds Sterling", "AUD": "Australian Dollars", "SGD": "Singapore Dollars"}.get(cur, cur)
    whole, cents = int(amount), round((amount - int(amount)) * 100)
    return f"{name} {words(whole)}" + (f" and {words(cents)} Cents" if cents else "") + " Only"


# ------------------------------------------------------------------ data model
def I(d, hs, unit, qty, price, net, gross, pk, pku):
    return dict(d=d, hs=hs, unit=unit, qty=qty, price=price, net=net, gross=gross, pk=pk, pku=pku)


@dataclass
class Doc:
    type: str
    fmt: str
    stem: str
    title: str
    letter: list = field(default_factory=list)
    head: list = field(default_factory=list)      # (key, label, text | [name, address], expected)
    cols: list = field(default_factory=list)
    rows: list = field(default_factory=list)
    extra: list = field(default_factory=list)
    foot: list = field(default_factory=list)
    opts: dict = field(default_factory=dict)
    exp: dict = field(default_factory=dict)


PARTIES = {
    "kaveri": ("Kaveri Spice Exports Pvt Ltd", "12 Example Industrial Estate, Erode, Tamil Nadu, India"),
    "sundar": ("Sundar Tea Estates Private Limited", "4 Sample Road, Coonoor, Tamil Nadu, India"),
    "bhavani": ("Bhavani Agro Commodities Limited", "Plot 7, Demo Market Yard, Rajkot, Gujarat, India"),
    "aravali": ("Aravali Hand Tools Limited", "21 Test Nagar, Ludhiana, Punjab, India"),
    "unjha": ("Unjha Seeds and Spices LLP", "33 Fictional Bazaar, Unjha, Gujarat, India"),
    "narmada": ("Narmada Ceramics Pvt Ltd", "8 Sample GIDC, Morbi, Gujarat, India"),
    "guntur": ("Guntur Red Gold Traders Pvt Ltd", "5 Example Chilli Yard, Guntur, Andhra Pradesh, India"),
    "royal": ("Royal Sheesham Furniture Exports", "17 Demo Colony, Saharanpur, Uttar Pradesh, India"),
    "deccan": ("Deccan Friction Products Pvt Ltd", "9 Sample MIDC, Pune, Maharashtra, India"),
    "chakan": ("Chakan Auto Components Ltd", "14 Test Industrial Area, Chakan, Maharashtra, India"),
    "malabar": ("Malabar Masala Company Pvt Ltd", "2 Example Spice Lane, Kochi, Kerala, India"),
    "gujarat": ("Gujarat Fresh Produce Exports Ltd", "6 Sample Cold Chain Park, Ahmedabad, Gujarat, India"),
    "noor": ("Al Noor Foodstuff Trading LLC", "Office 12, Example Tower, Dubai, United Arab Emirates"),
    "lakeside": ("Lakeside Tea Merchants Ltd", "40 Sample Street, London, United Kingdom"),
    "vdberg": ("Van der Berg Agro BV", "Voorbeeldweg 5, Rotterdam, Netherlands"),
    "lion": ("Lion City Tools Pte Ltd", "10 Example Avenue, Singapore"),
    "hansa": ("Hansa Gewuerze GmbH", "Beispielstrasse 3, Hamburg, Germany"),
    "tegel": ("Tegelhuis Import BV", "Testkade 22, Rotterdam, Netherlands"),
    "riyadh": ("Riyadh Spice House Co", "Block 4, Example District, Riyadh, Saudi Arabia"),
    "koala": ("Koala Home Furnishings Pty Ltd", "88 Sample Road, Sydney, Australia"),
    "savanna": ("Savanna Auto Spares Ltd", "Plot 31, Example Estate, Mombasa, Kenya"),
    "pacific": ("Pacific Brake Distributors Inc", "700 Sample Blvd, Houston, USA"),
    "lanka": ("Ceylon Fresh Imports Pvt Ltd", "15 Example Mawatha, Colombo, Sri Lanka"),
    "jeddah": ("Red Sea Spice Trading Co", "Example Souk 9, Jeddah, Saudi Arabia"),
}
SPICES = [("09042110", n) for n in ["Teja chilli whole", "Byadgi chilli stemless", "Kashmiri chilli whole", "Wrinkled chilli 334", "Sannam S4 chilli", "Guntur chilli S10 whole"]] + \
         [("09093129", n) for n in ["Cumin seed Europe quality", "Cumin seed Singapore quality", "Cumin seed machine cleaned", "Cumin seed sortex 99", "Cumin seed bold", "Cumin seed premium"]] + \
         [("09101120", n) for n in ["Turmeric finger Salem", "Turmeric finger Erode polished", "Turmeric bulb dried", "Turmeric finger Nizam", "Turmeric finger Rajapuri", "Turmeric finger Alleppey"]] + \
         [("09101130", n) for n in ["Dry ginger split bleached", "Dry ginger whole bleached", "Dry ginger Cochin bleached", "Dry ginger Nadia bleached", "Dry ginger slices bleached", "Dry ginger bold bleached"]] + \
         [("09062000", n) for n in ["Cinnamon crushed standard", "Cinnamon crushed fine", "Cinnamon crushed coarse", "Cassia crushed bold", "Cinnamon quill crushed", "Cinnamon crushed premium"]] + \
         [("09101190", n) for n in ["Turmeric powder 3 percent", "Turmeric powder 5 percent", "Turmeric powder organic", "Turmeric powder lab tested", "Turmeric powder export grade", "Turmeric powder fine mesh"]]


def catalog(n: int, offset: int = 0) -> list:
    out = []
    for i in range(n):
        hs, name = SPICES[(i + offset) % len(SPICES)]
        qty = 500 + 150 * ((i * 7) % 11)
        price = round(0.9 + 0.35 * ((i * 5) % 9) + (i % 3) * 0.1, 2)
        pk = qty // 25
        out.append(I(f"{name} lot {i + 1:02d}", hs, "KGS", qty, price, qty, round(qty * 1.03), pk, "BAGS"))
    return out


# ------------------------------------------------------------------ document builders
def label_set(**kw) -> dict:
    d = dict(no="Invoice No.", date="Date", seller="Exporter", buyer="Consignee", currency=None, incoterm="Terms of Delivery", pol="Port of Loading",
             pod="Port of Discharge", dest="Country of Final Destination", pay="Payment Terms")
    d.update(kw)
    return d


def view_items(S: dict, o: dict) -> list:
    """Items as written on one document: unit conversion and planted changes applied."""
    items = []
    for i, it in enumerate(S["items"]):
        v = dict(it)
        v.update(o.get("mods", {}).get(i, {}))
        items.append(v)
    return items


def build(S: dict, o: dict) -> Doc:
    t, nf, cur = o["t"], o.get("nf", "us"), o.get("cur", S["cur"])
    lab = o.get("lab") or label_set()
    items = view_items(S, o)
    conv = o.get("unit")  # e.g. "MT": quantity shown in tonnes, price per tonne
    k = 1000 if conv == "MT" else 1
    d = Doc(t, o["fmt"], o["stem"], o.get("title", TITLES[t]), opts=dict(o))
    no = o["no"]
    sellers, buyers = PARTIES[S["seller"]], PARTIES[S["buyer"]]
    bname = o.get("buyer_name", buyers[0])
    letter_seller = o.get("letterhead")
    if letter_seller:
        d.letter = [sellers[0], sellers[1]]
    when = dstr(S["date"], o.get("df", "%d-%b-%Y"))
    head = [("doc_no", lab["no"], no), ("date", lab["date"], when)]
    if t == "purchase_order":
        head += [("buyer", "Buyer", [bname, buyers[1]]), ("seller", lab["seller"], list(sellers))]
    else:
        if not letter_seller:
            head.append(("seller", lab["seller"], list(sellers)))
        if o.get("ids", t == "commercial_invoice"):
            head += [("iec", "IEC", FIXED_IEC), ("gstin", "GSTIN", FIXED_GST)]
        head.append(("buyer", lab["buyer"], [bname, buyers[1]]))
    if lab.get("currency") or t == "purchase_order":
        head.append(("currency", lab.get("currency") or "Currency", cur))
    inc = o.get("incoterm", S["inc"])
    if t != "packing_list":
        head.append(("incoterm", lab["incoterm"], f"{inc} {S['pol'] if inc in ('FOB', 'FCA') else S['pod']}"))
    if t != "purchase_order":
        head += [("port_loading", lab["pol"], S["pol"] + o.get("pol_suffix", "")), ("port_discharge", lab["pod"], S["pod"] + o.get("pod_suffix", ""))]
        if t == "commercial_invoice":
            head.append(("destination_country", lab["dest"], o.get("dest_text", S["destc"])))
    else:
        head.append(("port_discharge", lab["pod"], S["pod"]))
    if o.get("pay", True) and t != "packing_list":
        head.append(("payment_terms", lab["pay"], S["pay"]))
    if o.get("pkg_line"):
        head.append(("pkg_total", "Total Packages", f"{sum(it['pk'] for it in S['items'])} {S['items'][0]['pku']}"))
    d.head = head
    # ---- table
    rows, extra, exp_items = [], [], []

    def hs_txt(h):
        return {"dots": f"{h[:4]}.{h[4:6]}.{h[6:]}", "space": f"{h[:4]} {h[4:6]} {h[6:]}"}.get(o.get("hsf"), h)

    cs = o.get("cs", "a")
    unit_of = lambda it: ("MT" if conv == "MT" and it["unit"] == "KGS" else it["unit"])  # noqa: E731
    total_amt = qty_total = 0.0
    for n, it in enumerate(items, 1):
        q = it["qty"] / k if it["unit"] == "KGS" else it["qty"]
        p = it["price"] * k if it["unit"] == "KGS" else it["price"]
        amt = round(it["qty"] * it["price"], 2) if "amount" not in it else it["amount"]
        u = unit_of(it)
        hs = it["hs"] if it.get("hs_mod") is None else it["hs_mod"]
        e = {"description": it["d"]}
        if t in ("purchase_order", "commercial_invoice"):
            e.update(qty=q, unit=u, unit_price=p, amount=amt)
            if cs != "d":
                e["hs_code"] = hs[:8]
            total_amt += amt
        qty_total += q
        ds = nfmt
        qs, ps, ams = ds(q, nf, 3 if k == 1000 else 0), ds(p, nf, 2), ds(amt, nf, 2)
        if t == "packing_list":
            kw = o.get("wt", "KGS")
            w = 0.001 if kw == "MT" else 1
            net, gross = it["net"] * w, it["gross"] * w
            e.update(qty=q, net_wt_kg=it["net"], gross_wt_kg=it["gross"], packages=it["pk"])
            if cs == "p2":
                e.update(hs_code=hs[:8], unit=u)
            wd = 3 if kw == "MT" else 0
            if cs == "p1":
                rows.append([f"{n}", it["d"], qs, ds(net, nf, wd), ds(gross, nf, wd), ds(it["pk"], nf)])
            else:
                rows.append([str(n), it["d"], hs_txt(hs), f"{qs} {u}", ds(it["pk"], nf), ds(net, nf, wd), ds(gross, nf, wd)])
        elif cs == "a":
            rows.append([str(n), it["d"], hs_txt(hs), qs, u, ps, ams])
        elif cs == "b":
            rows.append([f"NS/{n}", it["d"], hs_txt(hs), qs, ps, ams])
        elif cs == "c":
            rows.append([str(n), it["d"], hs_txt(hs), f"{qs} {u}", ps, ams])
        else:  # d: purchase order without HS
            rows.append([str(n), it["d"], qs, u, ps, ams])
        exp_items.append(e)
    # ---- header row per style
    wl = o.get("wt", "KGS")
    d.cols = {
        "a": ["Sr No", "Description of Goods", "HS Code", "Quantity", "Unit", f"Unit Price ({cur})", f"Amount ({cur})"],
        "b": ["Marks & Nos.", "Product", "HSN", f"Qty ({unit_of(items[0])})", f"Rate/{unit_of(items[0])}", "Total"],
        "c": ["Sl.", "Description", "ITC-HS", "Quantity", f"Rate ({cur})", f"Value ({cur})"],
        "d": ["Item No.", "Item Description", "Qty", "UOM", "Unit Cost", "Line Total"],
        "p1": ["Carton Nos", "Description", "Quantity", f"Net Weight ({wl})", f"Gross Weight ({wl})", "No. of Cartons"],
        "p2": ["S.No", "Description of Goods", "HS Code", "Qty", "Pkgs", f"Net Wt ({wl})", f"Gross Wt ({wl})"],
    }[cs]
    d.rows = rows
    width = len(d.cols)
    # ---- charges and totals
    charges = o.get("charges", [])
    exp_tot = {}
    if t != "packing_list":
        for name, v in charges:
            extra.append([""] * (width - 1 - (0)) + [ds(v, nf, 2)])
            extra[-1][1 if cs != "b" else 1] = name
            total_amt += v
        total_amt = o.get("total_amount", total_amt)
        lab_total = o.get("total_label", "TOTAL" if not charges else f"TOTAL {inc}")
        tr = [""] * width
        tr[1] = lab_total
        tr[-1] = ds(total_amt, nf, 2)
        qi = {"a": 3, "b": 3, "c": 3, "d": 2}[cs]
        if o.get("qty_total", True):
            tr[qi] = ds(qty_total, nf, 3 if k == 1000 else 0)
        extra.append(tr)
        exp_tot = {"amount": total_amt, "qty": qty_total} if o.get("qty_total", True) else {"amount": total_amt}
        if o.get("pkg_line"):
            exp_tot["packages"] = sum(it["pk"] for it in S["items"])
        d.foot = [f"Amount in words: {in_words(total_amt, cur)}"] if t == "commercial_invoice" and o.get("words", True) else []
        d.opts["charges_rows"] = [{"description": n, "amount": v} for n, v in charges]
    else:
        pk_total = sum(it["pk"] for it in items)
        net_t, gross_t = sum(it["net"] for it in items) * (0.001 if wl == "MT" else 1), sum(it["gross"] for it in items) * (0.001 if wl == "MT" else 1)
        wd = 3 if wl == "MT" else 0
        tr = [""] * width
        tr[1] = "TOTAL"
        if cs == "p1":
            tr[2:] = [ds(qty_total, nf), ds(net_t, nf, wd), ds(gross_t, nf, wd), ds(pk_total, nf)]
        else:
            tr[3:] = [ds(qty_total, nf), ds(pk_total, nf), ds(net_t, nf, wd), ds(gross_t, nf, wd)]
        extra.append(tr)
        exp_tot = {"qty": qty_total, "net_wt_kg": sum(it["net"] for it in items), "gross_wt_kg": sum(it["gross"] for it in items), "packages": pk_total}
        d.foot = [f"Shipped in {items[0]['pku'].lower()}, marks and numbers as per invoice {S['inv_no']}."] if o.get("pl_note", True) else []
    d.extra = extra
    if t == "commercial_invoice":
        d.foot += ["We declare that this invoice shows the actual price of the goods described and that all particulars are true and correct.",
                   "Country of origin of goods: India"]
    # ---- expected
    ex = {"doc_type": t, "doc_no": no, "date": S["date"].isoformat(), "currency": cur if (lab.get("currency") or t == "purchase_order" or (t == "commercial_invoice" and cs in ("a", "c"))) else None,
          "incoterm": inc if t != "packing_list" else None}
    for key, _, text, *_ in head:
        if key == "seller": ex["seller"] = sellers[0]
        if key == "buyer": ex["buyer"] = bname
        if key in ("port_loading", "port_discharge", "payment_terms"): ex[key] = text
        if key == "destination_country": ex[key] = S["dest"] if o.get("dest_text") is None else o["dest_country"]
        if key in ("iec", "gstin"): ex[f"seller_{key}"] = text
    if letter_seller:
        ex["seller"] = sellers[0]
    if t == "purchase_order":
        ex["port_discharge"] = S["pod"]
    ex["items"], ex["totals"] = exp_items, exp_tot
    if t == "purchase_order":
        ex.pop("destination_country", None)
    d.exp = {k: v for k, v in ex.items() if v is not None}
    return d


# ------------------------------------------------------------------ renderers
def plain_lines(d: Doc) -> list:
    out = list(d.letter)
    for key, label, val, *_ in d.head:
        if isinstance(val, list):
            out += [f"{label}: {val[0]}", val[1]]
        else:
            out.append(f"{label}: {val}")
    return out


def flat(val) -> str:
    return ", ".join(val) if isinstance(val, list) else val


def r_pdf(d: Doc, path: Path, grid: bool):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    ss = getSampleStyleSheet()
    sm = ParagraphStyle("sm", parent=ss["Normal"], fontSize=8, leading=10)
    story = [Paragraph(f"<b>{escape(d.letter[0])}</b>", ss["Normal"]), Paragraph(escape(d.letter[1]), sm)] if d.letter else []
    story.append(Paragraph(d.title, ss["Title"]))
    if grid:
        cells = []
        for key, label, val, *_ in d.head:
            v = "<br/>".join(escape(x) for x in val) if isinstance(val, list) else escape(val)
            cells.append((Paragraph(f"<b>{escape(label)}</b>", sm), Paragraph(v, sm)))
        rows = [list(a + b) for a, b in zip(cells[0::2], cells[1::2])]
        if len(cells) % 2:
            rows.append(list(cells[-1]) + ["", ""])
        h = Table(rows, colWidths=[85, 165, 85, 165])
        h.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        story += [h, Spacer(1, 10)]
    else:
        for line in plain_lines(d)[len(d.letter):]:
            if ": " in line:
                a, b = line.split(": ", 1)
                story.append(Paragraph(f"<b>{escape(a)}:</b> {escape(b)}", ss["Normal"]))
            else:
                story.append(Paragraph(escape(line), ss["Normal"]))
        story.append(Spacer(1, 10))
    body = [[Paragraph(escape(c), sm) if i == 1 else c for i, c in enumerate(r)] for r in d.rows + d.extra]
    widths = [None] * len(d.cols)
    t = Table([[Paragraph(f"<b>{escape(c)}</b>", sm) for c in d.cols]] + body, colWidths=[560 * w / sum(_w(d.cols)) for w in _w(d.cols)], repeatRows=1 if d.opts.get("repeat", True) else 0)
    st = [("FONTSIZE", (0, 0), (-1, -1), 8), ("VALIGN", (0, 0), (-1, -1), "TOP")]
    st += [("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8E8E8"))] if grid else \
          [("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.black), ("LINEBELOW", (0, -1), (-1, -1), 0.8, colors.black)]
    t.setStyle(TableStyle(st))
    story += [t, Spacer(1, 10)] + [Paragraph(escape(f), ss["Normal"]) for f in d.foot]
    SimpleDocTemplate(str(path), pagesize=A4, topMargin=36, bottomMargin=36, leftMargin=18, rightMargin=18, invariant=1).build(story)


def _w(cols):
    return [3.2 if c.lower().startswith(("desc", "product", "item desc", "description")) else 1.0 for c in cols]


def sheet_rows(d: Doc, two_col: bool = False) -> list:
    rows = [[x] for x in d.letter] + [[d.title], []]
    for key, label, val, *_ in d.head:
        rows.append([label, flat(val)])
    return rows + [[]] + [d.cols] + d.rows + d.extra + [[]] + [[f] for f in d.foot]


def r_xlsx(d: Doc, path: Path):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = d.opts.get("sheet", "Sheet1")
    for r in sheet_rows(d):
        ws.append([_num(c) for c in r])
    wb.save(path)


def _num(c):
    if isinstance(c, str):
        s = c.replace(",", "")
        try:
            return int(s) if s.lstrip("-").isdigit() else float(s)
        except ValueError:
            return c
    return c


def r_csv(d: Doc, path: Path):
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=d.opts.get("delim", ","), lineterminator="\n")
    for r in sheet_rows(d):
        w.writerow(r)
    path.write_text(buf.getvalue(), encoding="utf-8")


def r_docx(d: Doc, path: Path):
    import docx

    doc = docx.Document()
    for x in d.letter:
        doc.add_paragraph(x)
    doc.add_heading(d.title, 1)
    if d.opts.get("head_table"):
        tb = doc.add_table(rows=0, cols=2)
        tb.style = "Table Grid"
        for key, label, val, *_ in d.head:
            c = tb.add_row().cells
            c[0].text, c[1].text = label, "\n".join(val) if isinstance(val, list) else val
    else:
        for line in plain_lines(d)[len(d.letter):]:
            doc.add_paragraph(line)
    tb = doc.add_table(rows=1, cols=len(d.cols))
    tb.style = "Table Grid"
    for c, text in zip(tb.rows[0].cells, d.cols):
        c.text = text
    for r in d.rows + d.extra:
        for c, text in zip(tb.add_row().cells, r):
            c.text = text
    for f in d.foot:
        doc.add_paragraph(f)
    doc.save(path)


def r_png(d: Doc, path: Path):
    from PIL import Image, ImageDraw, ImageFont

    font, bold = ImageFont.truetype(FONT, 26), ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 32)
    lines = [(x, False) for x in plain_lines(d)]
    W, line_h = 2000, 40
    H = 80 + line_h * (len(lines) + len(d.rows) + len(d.extra) + len(d.foot) + 6) + 60
    im = Image.new("RGB", (W, H), "white")
    g = ImageDraw.Draw(im)
    y = 30
    g.text((60, y), d.title, fill="black", font=bold)
    y += 70
    for text, _ in lines:
        g.text((60, y), text, fill="black", font=font)
        y += line_h
    y += 20
    ws = _w(d.cols)
    xs = [60]
    for w in ws:
        xs.append(xs[-1] + (W - 120) * w / sum(ws))
    for r in [d.cols] + d.rows + d.extra:
        for x, cell in zip(xs, r):
            g.text((x + 6, y + 6), cell, fill="black", font=font)
        g.line([(60, y + line_h), (W - 60, y + line_h)], fill="#888888", width=1)
        y += line_h
    y += 20
    for f in d.foot:
        g.text((60, y), f[:110], fill="black", font=font)
        y += line_h
    if d.opts.get("noisy"):  # a photocopy: slightly skewed and soft
        from PIL import ImageFilter

        im = im.rotate(0.7, expand=True, fillcolor="white", resample=Image.BICUBIC).filter(ImageFilter.GaussianBlur(0.9))
    im.save(path)


def r_eml(d: Doc, path: Path):
    m = EmailMessage()
    m["From"], m["To"], m["Date"] = "orders@example.com", "exports@example.com", "Mon, 09 Mar 2026 10:15:00 +0530"
    m["Subject"] = {"purchase_order": f"Purchase order {d.exp['doc_no']}", "shipping_instructions": f"Shipping instructions {d.exp['doc_no']}"}.get(d.type, d.title)
    body = ["Dear Sir/Madam,", "", d.opts.get("intro", "Please find our requirement below."), ""] + plain_lines(d) + [""]
    if d.type != "shipping_instructions":
        cur = d.opts.get("cur", "USD")
        for n, e in enumerate(d.exp["items"], 1):
            body.append(f"{n}. {e['description']} - {e['qty']:,.0f} {e['unit']} at {cur} {e['unit_price']:,.2f} per {e['unit']} ({cur} {e['amount']:,.2f})")
        for name, v in [(c["description"], c["amount"]) for c in d.opts.get("charges_rows", [])]:
            body.append(f"{name}: {cur} {v:,.2f}")
        body += ["", f"Total quantity: {d.exp['totals']['qty']:,.0f} {d.exp['items'][0]['unit']}", f"Total order value: {cur} {d.exp['totals']['amount']:,.2f}", ""]
    body += ["Please confirm.", "", "Regards,", "Sample Procurement Team", "procurement@example.com"]
    m.set_content("\n".join(body))
    path.write_bytes(bytes(m))


RENDER = {"pdf_grid": lambda d, p: r_pdf(d, p, True), "pdf_plain": lambda d, p: r_pdf(d, p, False), "xlsx": r_xlsx, "csv": r_csv,
          "docx": r_docx, "png": r_png, "eml": r_eml}
EXT = {"pdf_grid": "pdf", "pdf_plain": "pdf", "xlsx": "xlsx", "csv": "csv", "docx": "docx", "png": "png", "eml": "eml"}


# ------------------------------------------------------------------ the sets
def S_(id, seller, buyer, cur, inc, pol, pod, dest, destc, pay, d, items, docs, errors=(), inv_no="", note=""):
    return dict(id=id, seller=seller, buyer=buyer, cur=cur, inc=inc, pol=pol, pod=pod, dest=dest, destc=destc, pay=pay, date=d, items=items,
                docs=docs, errors=list(errors), inv_no=inv_no, note=note)


def sets() -> list:
    L = label_set
    out = []
    # 01 clean: Excel PO, grid PDF invoice, plain PDF packing list
    out.append(S_("s01_spice_uae_clean", "kaveri", "noor", "USD", "FOB", "Tuticorin", "Jebel Ali", "UAE", "United Arab Emirates", "30 days from BL date", date(2026, 3, 14),
                  [I("Turmeric finger, dried polished", "09101120", "KGS", 12000, 1.45, 12000, 12480, 240, "BAGS"), I("Cumin seed, Europe quality", "09093129", "KGS", 8000, 2.60, 8000, 8320, 160, "BAGS")],
                  [dict(t="purchase_order", fmt="xlsx", stem="PO", no="AN/PO/2026/118", df="%d-%b-%Y", lab=L(no="Purchase Order No", date="PO Date", seller="Supplier", pod="Port of Discharge"), cs="d"),
                   dict(t="commercial_invoice", fmt="pdf_grid", stem="Invoice", no="KSE/26-27/0114", df="%d-%b-%Y", lab=L(buyer="Consignee"), cs="a", hsf="dots"),
                   dict(t="packing_list", fmt="pdf_plain", stem="PackingList", no="KSE/26-27/0114", df="%d-%b-%Y", lab=L(no="Packing List No", seller="Shipper"), cs="p1")], inv_no="KSE/26-27/0114"))
    # 02 CIF with freight + insurance, "Bill To", dates "March 14, 2026", Word PO, plain PDF invoice, Excel packing list
    ch = [("Ocean Freight, Chennai to Felixstowe", 1150.00), ("Marine Insurance (110% of CIF)", 142.50)]
    out.append(S_("s02_tea_uk_errors", "sundar", "lakeside", "USD", "CIF", "Chennai", "Felixstowe", "UK", "United Kingdom", "LC at sight", date(2026, 3, 17),
                  [I("Black tea CTC leaf, BOP grade", "09024020", "KGS", 9000, 2.20, 9000, 9900, 300, "CHESTS"), I("Black tea dust, PD grade", "09024030", "KGS", 6000, 1.75, 6000, 6600, 200, "BAGS")],
                  [dict(t="purchase_order", fmt="docx", stem="PO", no="LTM-4471", df="us", lab=L(no="Order No", date="Order Date", seller="Vendor"), cs="d", charges=ch),
                   dict(t="commercial_invoice", fmt="pdf_plain", stem="Invoice", no="STE/EXP/0219", df="us", lab=L(buyer="Bill To", seller="Seller", pol="Loading Port", pod="Destination Port", dest="Final Destination"), cs="c", charges=ch,
                        mods={1: dict(price=1.95)}),
                   dict(t="packing_list", fmt="xlsx", stem="PackingList", no="STE/EXP/0219", df="us", lab=L(no="P/L No", buyer="Consignee"), cs="p2", mods={0: dict(pk=330)})],
                  errors=[dict(id="price_invoice_line2", doc="commercial_invoice", fields=["unit_price", "amount", "totals.amount"], truth=1.75, what="unit price of line 2 is 1.95 on the invoice, 1.75 on the order"),
                          dict(id="packages_pl_line1", doc="packing_list", fields=["packages", "totals.packages"], truth=300, what="packing list shows 330 chests for line 1, the others imply 300")],
                  inv_no="STE/EXP/0219"))
    # 03 clean: PO in MT, invoice in KGS (unit conversion), Excel invoice with "Sold to"
    out.append(S_("s03_groundnut_nl_clean", "bhavani", "vdberg", "USD", "FOB", "Mundra", "Rotterdam", "Netherlands", "Netherlands", "TT 30% advance, balance against BL copy", date(2026, 3, 16),
                  [I("Groundnut kernels, bold 40/50", "12024190", "KGS", 25000, 1.12, 25000, 25750, 500, "BAGS"), I("Groundnut kernels, java 50/60", "12023090", "KGS", 15000, 1.30, 15000, 15450, 300, "BAGS")],
                  [dict(t="purchase_order", fmt="pdf_grid", stem="PO", no="VDB-26-0231", df="%d/%m/%Y", lab=L(no="PO No.", date="Date"), cs="d", unit="MT", nf="us"),
                   dict(t="commercial_invoice", fmt="xlsx", stem="Invoice", no="BAC/0316/26", df="%d/%m/%Y", lab=L(buyer="Sold to", seller="Exporter", incoterm="Delivery Terms"), cs="b"),
                   dict(t="packing_list", fmt="xlsx", stem="PackingList", no="BAC/0316/26", df="%d/%m/%Y", lab=L(no="Invoice No", buyer="Consignee"), cs="p2")], inv_no="BAC/0316/26"))
    # 04 errors: Excel invoice, 6-digit HS, gross < net, incoterm FCA vs FOB
    out.append(S_("s04_tools_sg_errors", "aravali", "lion", "USD", "FOB", "Nhava Sheva", "Singapore", "Singapore", "Singapore", "Advance payment", date(2026, 3, 18),
                  [I("Garden spade, round point, steel handle", "82011000", "PCS", 1200, 3.85, 1140, 1260, 60, "CTN"), I("Garden hoe, forged, 4 inch", "82013000", "PCS", 800, 2.95, 640, 720, 40, "CTN"),
                   I("Hand shovel, square mouth", "82011000", "PCS", 500, 4.10, 450, 500, 25, "CTN")],
                  [dict(t="purchase_order", fmt="pdf_grid", stem="PO", no="LCT/4492", df="%d-%m-%Y", lab=L(no="PO Number", date="Order Date", seller="Supplier"), cs="d"),
                   dict(t="commercial_invoice", fmt="xlsx", stem="Invoice", no="AHT/2627/0087", df="%d-%m-%Y", lab=L(buyer="Buyer", pol="POL", pod="POD"), cs="a", hs_short="x", incoterm="FCA",
                        mods={1: dict(hs_mod="820130")}),
                   dict(t="packing_list", fmt="pdf_grid", stem="PackingList", no="AHT/2627/0087", df="%d-%m-%Y", lab=L(no="Packing List No", buyer="Consignee"), cs="p1", mods={2: dict(gross=420)})],
                  errors=[dict(id="hs_short_invoice", doc="commercial_invoice", fields=["hs_code"], truth="82013000", what="invoice HS code for the hoe has 6 digits"),
                          dict(id="gross_below_net_pl", doc="packing_list", fields=["gross_wt_kg", "net_wt_kg", "totals.gross_wt_kg"], truth=500, what="gross weight 420 kg below net 450 kg for the hand shovel"),
                          dict(id="incoterm_invoice", doc="commercial_invoice", fields=["incoterm"], truth="FOB", what="invoice says FCA, order and packing details say FOB")],
                  inv_no="AHT/2627/0087"))
    # 05 clean CSV (comma, quoted), plain PDF PO, EUR
    out.append(S_("s05_seeds_de_clean", "unjha", "hansa", "EUR", "CIF", "Mundra", "Hamburg", "Germany", "Germany", "100% advance TT", date(2026, 3, 19),
                  [I("Cumin seed, 99% pure machine cleaned", "09093129", "KGS", 20000, 2.55, 20000, 20800, 400, "BAGS"), I("Turmeric powder 3% curcumin, 25 kg bags", "09101190", "KGS", 10000, 1.95, 10000, 10250, 400, "BAGS")],
                  [dict(t="purchase_order", fmt="pdf_plain", stem="PO", no="HG-2026-077", df="%Y-%m-%d", lab=L(no="Purchase Order No", date="Date", seller="Seller", incoterm="Incoterms 2020"), cs="d",
                        charges=[("Sea freight Mundra - Hamburg", 1800.00), ("Cargo insurance", 190.00)]),
                   dict(t="commercial_invoice", fmt="csv", stem="Invoice", no="USL/26-27/051", df="%Y-%m-%d", lab=L(buyer="Consignee", currency="Currency", incoterm="Incoterms 2020"), cs="a",
                        charges=[("Sea freight Mundra - Hamburg", 1800.00), ("Cargo insurance", 190.00)]),
                   dict(t="packing_list", fmt="csv", stem="PackingList", no="USL/26-27/051", df="%Y-%m-%d", lab=L(no="Invoice No", buyer="Consignee"), cs="p1")], inv_no="USL/26-27/051"))
    # 06 errors: European number formats, semicolon CSV, tiles in SQM
    out.append(S_("s06_tiles_nl_errors", "narmada", "tegel", "EUR", "FOB", "Mundra", "Rotterdam", "Netherlands", "Netherlands", "Net 45 days", date(2026, 3, 20),
                  [I("Glazed porcelain floor tile 600x600 mm, matt", "69072100", "SQM", 4800, 6.35, 93120, 97200, 3333, "CTN"), I("Glazed wall tile 300x600 mm, gloss", "69072300", "SQM", 2400, 5.10, 40800, 43200, 1334, "CTN")],
                  [dict(t="purchase_order", fmt="xlsx", stem="PO", no="TH-5521", df="%d.%m.%Y", lab=L(no="Order No", date="Order Date", seller="Vendor"), cs="d"),
                   dict(t="commercial_invoice", fmt="csv", stem="Invoice", no="NCP/EX/0320", df="%d.%m.%Y", lab=L(buyer="Consignee", currency="Currency"), cs="a", nf="eu", delim=";", total_amount=34440.00),
                   dict(t="packing_list", fmt="csv", stem="PackingList", no="NCP/EX/0320", df="%d.%m.%Y", lab=L(no="Invoice No", buyer="Consignee"), cs="p1", nf="eu", delim=";", mods={1: dict(pk=1344)})],
                  errors=[dict(id="total_typo_invoice", doc="commercial_invoice", fields=["totals.amount"], truth=42720.0, what="invoice total written 34.440,00 but lines add up to 42.720,00"),
                          dict(id="packages_pl_line2", doc="packing_list", fields=["packages", "totals.packages"], truth=1334, what="packing list shows 1.344 cartons for line 2, the order implies 1.334")],
                  inv_no="NCP/EX/0320"))
    # 07 clean Word documents, PO as e-mail
    out.append(S_("s07_chilli_sa_clean", "guntur", "jeddah", "USD", "CFR", "Chennai", "Jeddah", "Saudi Arabia", "Saudi Arabia", "LC at 60 days", date(2026, 3, 23),
                  [I("Dried red chilli whole, S4 teja", "09042110", "KGS", 18000, 1.85, 18000, 18540, 720, "BAGS"), I("Dried ginger split, bleached", "09101130", "KGS", 12000, 2.05, 12000, 12360, 480, "BAGS")],
                  [dict(t="purchase_order", fmt="eml", stem="PO", no="RSS-7790", df="%d.%m.%Y", lab=L(no="PO No", date="Date", seller="Supplier", incoterm="Terms"), cs="d", intro="Please supply the goods below on CFR Jeddah terms.",
                        charges=[("Freight", 1450.00)]),
                   dict(t="commercial_invoice", fmt="docx", stem="Invoice", no="GRG/INV/231", df="%d.%m.%Y", lab=L(buyer="Consignee", currency="Currency", incoterm="Terms of Delivery"), cs="c", head_table=True, hsf="space",
                        charges=[("Freight", 1450.00)]),
                   dict(t="packing_list", fmt="docx", stem="PackingList", no="GRG/INV/231", df="%d.%m.%Y", lab=L(no="Packing List No", buyer="Consignee"), cs="p2")], inv_no="GRG/INV/231"))
    # 08 errors: Word invoice and packing list; quantity on the packing list, wrong destination on the invoice
    out.append(S_("s08_furniture_au_errors", "royal", "koala", "AUD", "FOB", "Mundra", "Sydney", "Australia", "Australia", "30 days from BL date", date(2026, 3, 24),
                  [I("Sheesham wood dining table, 6 seater", "94036000", "PCS", 120, 185.00, 7200, 8400, 120, "CTN"), I("Sheesham wood bed, queen size", "94036000", "PCS", 80, 210.00, 4800, 5600, 80, "CTN")],
                  [dict(t="purchase_order", fmt="pdf_grid", stem="PO", no="KHF-1180", df="long", lab=L(no="Order Number", date="Order Date", seller="Vendor"), cs="d"),
                   dict(t="commercial_invoice", fmt="docx", stem="Invoice", no="RSF/0324/26", df="long", lab=L(buyer="Bill To", currency="Currency"), cs="a", dest_text="New Zealand", dest_country="New Zealand",
                        pod_suffix=""),
                   dict(t="packing_list", fmt="docx", stem="PackingList", no="RSF/0324/26", df="long", lab=L(no="Packing List No", buyer="Consignee"), cs="p1", head_table=True, mods={0: dict(qty=110)})],
                  errors=[dict(id="qty_pl_line1", doc="packing_list", fields=["qty", "totals.qty"], truth=120, what="packing list shows 110 tables, order and invoice show 120"),
                          dict(id="dest_invoice", doc="commercial_invoice", fields=["destination_country"], truth="Australia", what="invoice names New Zealand as final destination, the port of discharge is Sydney")],
                  inv_no="RSF/0324/26"))
    # 09 clean scans (OCR): PNG invoice and packing list, grid PDF order
    out.append(S_("s09_brakes_us_clean", "deccan", "pacific", "USD", "FOB", "Nhava Sheva", "Houston", "USA", "USA", "Net 30", date(2026, 3, 25),
                  [I("Brake pad set, ceramic, front axle", "68132010", "PCS", 5000, 3.20, 3250, 3900, 100, "CTN"), I("Brake lining, rear drum type", "68132010", "PCS", 3000, 2.40, 2400, 2850, 75, "CTN")],
                  [dict(t="purchase_order", fmt="pdf_grid", stem="PO", no="PBD-30871", df="%d-%b-%Y", lab=L(no="P.O. No.", date="Order Date", seller="Supplier"), cs="d"),
                   dict(t="commercial_invoice", fmt="png", stem="Invoice_scan", no="DFP/EXP/0325", df="%d-%b-%Y", lab=L(buyer="Consignee"), cs="a", ids=False),
                   dict(t="packing_list", fmt="png", stem="PackingList_scan", no="DFP/EXP/0325", df="%d-%b-%Y", lab=L(no="Packing List No", buyer="Consignee"), cs="p1")], inv_no="DFP/EXP/0325"))
    # 10 errors: scanned invoice with stale amount, plain-PDF packing list
    out.append(S_("s10_autoparts_ke_errors", "chakan", "savanna", "USD", "CIF", "Nhava Sheva", "Mombasa", "Kenya", "Kenya", "Net 60", date(2026, 3, 26),
                  [I("Clutch pressure plate assembly", "87089900", "PCS", 1500, 6.80, 4500, 5250, 150, "CTN"), I("Wheel hub bearing kit", "87089900", "PCS", 2000, 4.25, 3000, 3600, 100, "CTN")],
                  [dict(t="purchase_order", fmt="xlsx", stem="PO", no="SAS-2214", df="%d/%m/%Y", lab=L(no="Order No", date="Order Date", seller="Vendor"), cs="d", charges=[("Freight to Mombasa", 2100.00), ("Insurance", 95.00)]),
                   dict(t="commercial_invoice", fmt="png", stem="Invoice_scan", no="CAC/26-27/311", df="%d/%m/%Y", lab=L(buyer="Consignee"), cs="a", ids=False, charges=[("Freight to Mombasa", 2100.00), ("Insurance", 95.00)],
                        mods={1: dict(amount=8000.00)}),
                   dict(t="packing_list", fmt="pdf_plain", stem="PackingList", no="CAC/26-27/311", df="%d/%m/%Y", lab=L(no="Packing List No", buyer="Consignee"), cs="p1", mods={0: dict(qty=1400)})],
                  errors=[dict(id="amount_stale_invoice", doc="commercial_invoice", fields=["amount", "unit_price", "totals.amount"], truth=8500.0, what="line 2 amount written 8,000.00 but 2,000 x 4.25 = 8,500.00"),
                          dict(id="qty_pl_line1", doc="packing_list", fields=["qty", "totals.qty"], truth=1500, what="packing list shows 1,400 pressure plates, order and invoice show 1,500")],
                  inv_no="CAC/26-27/311"))
    # 11 errors: order by e-mail, shipping instructions by e-mail with another discharge port
    out.append(S_("s11_masala_sa_errors", "malabar", "riyadh", "USD", "FOB", "Cochin", "Dammam", "Saudi Arabia", "Saudi Arabia", "TT 50% advance", date(2026, 3, 27),
                  [I("Cumin seed, Singapore quality", "09093129", "KGS", 10000, 2.70, 10000, 10400, 200, "BAGS"), I("Cinnamon crushed, standard grade", "09062000", "KGS", 4000, 3.10, 4000, 4160, 80, "BAGS")],
                  [dict(t="purchase_order", fmt="eml", stem="PO", no="RSH-3305", df="%d %B %Y", lab=L(no="PO No", date="Date", seller="Supplier", incoterm="Terms"), cs="d", intro="Kindly supply as per the lines below."),
                   dict(t="commercial_invoice", fmt="pdf_grid", stem="Invoice", no="MMC/0327/26", df="%d %B %Y", lab=L(buyer="Consignee", pol="Port of Loading", pod="Port of Discharge"), cs="a"),
                   dict(t="packing_list", fmt="pdf_plain", stem="PackingList", no="MMC/0327/26", df="%d %B %Y", lab=L(no="Packing List No", buyer="Consignee"), cs="p1", pl_note=False),
                   dict(t="shipping_instructions", fmt="eml", stem="ShippingInstructions", no="BKG-8841", df="%d %B %Y", lab=L(no="Booking Ref", date="Date", buyer="Consignee", seller="Shipper", pod="Port of Discharge"),
                        cs="a", pod_suffix="", ids=False, si=True, pod_name="Jeddah")],
                  errors=[dict(id="pod_si", doc="shipping_instructions", fields=["port_discharge", "destination_country"], truth="Dammam", what="shipping instructions name Jeddah, the order and invoice say Dammam")],
                  inv_no="MMC/0327/26"))
    # 12 clean: 36 lines over several pages, header repeated, then continuation without header
    out.append(S_("s12_spices_multipage_clean", "kaveri", "hansa", "USD", "FOB", "Tuticorin", "Hamburg", "Germany", "Germany", "30 days from BL date", date(2026, 3, 27), catalog(36),
                  [dict(t="purchase_order", fmt="xlsx", stem="PO", no="HG-2026-102", df="%d-%b-%Y", lab=L(no="Order No", date="Date", seller="Supplier"), cs="d"),
                   dict(t="commercial_invoice", fmt="pdf_grid", stem="Invoice", no="KSE/26-27/0188", df="%d-%b-%Y", lab=L(buyer="Consignee"), cs="a", repeat=True),
                   dict(t="packing_list", fmt="pdf_grid", stem="PackingList", no="KSE/26-27/0188", df="%d-%b-%Y", lab=L(no="Packing List No", buyer="Consignee"), cs="p2", repeat=False)], inv_no="KSE/26-27/0188"))
    # 13 errors: multi-page, one price wrong on a later page, packages wrong on the packing list
    cat = catalog(30, 6)
    out.append(S_("s13_spices_multipage_errors", "malabar", "riyadh", "USD", "FOB", "Cochin", "Dammam", "Saudi Arabia", "Saudi Arabia", "LC at sight", date(2026, 3, 30), cat,
                  [dict(t="purchase_order", fmt="pdf_plain", stem="PO", no="RSH-3390", df="%d/%m/%Y", lab=L(no="Order No", date="Order Date", seller="Vendor"), cs="d"),
                   dict(t="commercial_invoice", fmt="pdf_grid", stem="Invoice", no="MMC/0330/26", df="%d/%m/%Y", lab=L(buyer="Consignee"), cs="a", repeat=True, mods={24: dict(price=round(cat[24]["price"] + 0.9, 2))}),
                   dict(t="packing_list", fmt="pdf_grid", stem="PackingList", no="MMC/0330/26", df="%d/%m/%Y", lab=L(no="Packing List No", buyer="Consignee"), cs="p1", repeat=True, mods={3: dict(pk=cat[3]["pk"] + 7)})],
                  errors=[dict(id="price_invoice_line25", doc="commercial_invoice", fields=["unit_price", "amount", "totals.amount"], truth=cat[24]["price"], what="unit price of line 25 is higher on the invoice than on the order"),
                          dict(id="packages_pl_line4", doc="packing_list", fields=["packages", "totals.packages"], truth=cat[3]["pk"], what="packing list shows 7 more bags for line 4")],
                  inv_no="MMC/0330/26"))
    # 14 clean: letterhead without an exporter label, plain PDF, tonnes, freight line, "12th March 2026" dates
    out.append(S_("s14_garlic_lk_clean", "gujarat", "lanka", "USD", "CFR", "Mundra", "Colombo", "Sri Lanka", "Sri Lanka", "Net 30", date(2026, 3, 28),
                  [I("Fresh garlic, 50 mm and above, mesh bags", "07032000", "KGS", 22000, 0.64, 22000, 22660, 1100, "BAGS"), I("Fresh red onion, 55 mm and above", "07031019", "KGS", 30000, 0.31, 30000, 30900, 1500, "BAGS")],
                  [dict(t="purchase_order", fmt="xlsx", stem="PO", no="CFI-0912", df="long", lab=L(no="PO No.", date="PO Date", seller="Supplier", incoterm="Delivery Terms"), cs="d", unit="MT", charges=[("Sea freight to Colombo", 1320.00)]),
                   dict(t="commercial_invoice", fmt="pdf_plain", stem="Invoice", no="GFP/0328", df="long", lab=L(buyer="Sold to", incoterm="Delivery Terms"), cs="a", unit="MT", letterhead=True, charges=[("Sea freight to Colombo", 1320.00)]),
                   dict(t="packing_list", fmt="pdf_plain", stem="PackingList", no="GFP/0328", df="long", lab=L(no="Packing List No", buyer="Consignee"), cs="p1", wt="MT", letterhead=True)], inv_no="GFP/0328"))
    return out


def holdout_sets() -> list:
    """Written after the extractor fixes, from layouts not used above, and measured once: the check that the fixes are not tuned to s01-s14."""
    L = label_set
    out = []
    ch = [("Freight and handling", 980.00), ("Insurance", 61.50)]
    out.append(S_("s15_cashew_ae_errors", "kaveri", "noor", "USD", "CIF", "Tuticorin", "Jebel Ali", "UAE", "United Arab Emirates", "60 days from BL date", date(2026, 4, 14),
                  [I("Cashew kernels W320, vacuum packed 11.34 kg tins", "08013220", "KGS", 5670, 7.80, 5670, 6350, 500, "TINS"), I("Cashew kernels broken, butts", "08013210", "KGS", 2268, 5.90, 2268, 2540, 200, "TINS")],
                  [dict(t="purchase_order", fmt="docx", stem="PO", no="ANF/PO/26/402", df="%d/%m/%y", lab=L(no="PO Ref", date="Dated", seller="From", pod="Port of Destination", incoterm="Delivery Terms"), cs="d", charges=ch),
                   dict(t="commercial_invoice", fmt="pdf_grid", stem="Invoice", no="KSE/26-27/0302", df="%d/%m/%y", lab=L(seller="Name of Exporter", buyer="Name of Consignee", currency="Currency", incoterm="Delivery Terms", pol="Port of Shipment",
                        pod="Port of Destination", dest="Country of Destination"), cs="b", hsf="space", charges=ch, pkg_line=True, mods={1: dict(price=6.10)}),
                   dict(t="packing_list", fmt="xlsx", stem="PackingList", no="KSE/26-27/0302", df="%d/%m/%y", lab=L(no="Packing List No", buyer="Consignee"), cs="p2", wt="MT", mods={0: dict(pk=520)})],
                  errors=[dict(id="price_invoice_line2", doc="commercial_invoice", fields=["unit_price", "amount", "totals.amount"], truth=5.90, what="invoice price of the broken kernels is 6.10, the order says 5.90"),
                          dict(id="packages_pl_line1", doc="packing_list", fields=["packages", "totals.packages"], truth=500, what="packing list shows 520 tins for line 1; the invoice states 700 packages in total")],
                  inv_no="KSE/26-27/0302"))
    out.append(S_("s16_tea_nl_word_errors", "sundar", "vdberg", "EUR", "FOB", "Chennai", "Rotterdam", "Netherlands", "Netherlands", "Net 30", date(2026, 4, 16),
                  [I("Green tea sencha style, loose leaf", "09022020", "KGS", 4000, 6.40, 4000, 4240, 160, "CTN"), I("Black tea, orthodox leaf, FOP", "09024020", "KGS", 6000, 5.20, 6000, 6300, 240, "CTN")],
                  [dict(t="purchase_order", fmt="docx", stem="PO", no="VDB/26/0507", df="%d %B, %Y", lab=L(no="Order No.", date="Date of Order", seller="Supplier", incoterm="Terms"), cs="d"),
                   dict(t="commercial_invoice", fmt="docx", stem="Invoice", no="STE/EXP/0416", df="%d %B, %Y", lab=L(buyer="Deliver To", currency="Currency", incoterm="Delivery Terms", pol="Port of Shipment", pod="Port of Destination", dest="Country of Destination"),
                        cs="a", head_table=True, incoterm="CIF", charges=[("Freight", 640.00)]),
                   dict(t="packing_list", fmt="docx", stem="PackingList", no="STE/EXP/0416", df="%d %B, %Y", lab=L(no="Packing List No", buyer="Consignee"), cs="p1", mods={1: dict(gross=5900)})],
                  errors=[dict(id="incoterm_invoice", doc="commercial_invoice", fields=["incoterm", "totals.amount"], truth="FOB", what="invoice says CIF with a freight line, the order says FOB without one"),
                          dict(id="gross_below_net_pl", doc="packing_list", fields=["gross_wt_kg", "net_wt_kg", "totals.gross_wt_kg"], truth=6300, what="gross weight 5,900 kg is below net weight 6,000 kg for the black tea")],
                  inv_no="STE/EXP/0416"))
    out.append(S_("s17_scan_noisy_clean", "aravali", "lion", "USD", "FOB", "Nhava Sheva", "Singapore", "Singapore", "Singapore", "Net 45 days", date(2026, 4, 20),
                  [I("Garden spade, round point, steel handle", "82011000", "PCS", 900, 3.85, 855, 945, 45, "CTN"), I("Garden hoe, forged, 4 inch", "82013000", "PCS", 600, 2.95, 480, 540, 30, "CTN")],
                  [dict(t="purchase_order", fmt="pdf_plain", stem="PO", no="LCT/5120", df="%d-%b-%Y", lab=L(no="PO Number", date="Order Date", seller="Supplier"), cs="d"),
                   dict(t="commercial_invoice", fmt="png", stem="Invoice_scan", no="AHT/2627/0140", df="%d-%b-%Y", lab=L(buyer="Consignee"), cs="a", ids=False, noisy=True),
                   dict(t="packing_list", fmt="png", stem="PackingList_scan", no="AHT/2627/0140", df="%d-%b-%Y", lab=L(no="Packing List No", buyer="Consignee"), cs="p1", noisy=True)], inv_no="AHT/2627/0140"))
    return out


def prepare(S: dict) -> list:
    docs = []
    for o in S["docs"]:
        o = {**o, "cur": S["cur"]}
        docs.append(si_doc(S, o) if o.get("si") else build(S, o))
    return docs


def si_doc(S: dict, o: dict) -> Doc:
    """Shipping instructions: parties, ports and booking details, no items."""
    d = Doc("shipping_instructions", "eml", o["stem"], "SHIPPING INSTRUCTIONS", opts={**o, "cur": S["cur"]})
    lab, (sn, sa), (bn, ba) = o["lab"], PARTIES[S["seller"]], PARTIES[S["buyer"]]
    d.head = [("doc_no", lab["no"], o["no"]), ("date", lab["date"], dstr(S["date"], o["df"])), ("seller", lab["seller"], [sn, sa]), ("buyer", lab["buyer"], [bn, ba]),
              ("port_loading", "Port of Loading", S["pol"]), ("port_discharge", lab["pod"], o["pod_name"]), ("incoterm", "Terms", f"{S['inc']} {S['pol']}")]
    d.exp = {"doc_type": "shipping_instructions", "doc_no": o["no"], "date": S["date"].isoformat(), "seller": sn, "buyer": bn, "port_loading": S["pol"], "port_discharge": o["pod_name"],
             "incoterm": S["inc"], "destination_country": S["dest"], "items": [], "totals": {}}
    d.exp.pop("destination_country")  # not written on the document; the extractor may derive it from the port, which is not scored
    d.opts["intro"] = "Please arrange the booking as per the details below."
    return d


def write_all(only=None):
    OUT.mkdir(exist_ok=True)
    for S in sets() + holdout_sets():
        if only and S["id"][:3] not in only:
            continue
        folder = OUT / S["id"]
        folder.mkdir(exist_ok=True)
        meta = {"id": S["id"], "note": S["note"], "errors": S["errors"], "documents": []}
        for d in prepare(S):
            name = f"{d.stem}.{EXT[d.fmt]}"
            RENDER[d.fmt](d, folder / name)
            meta["documents"].append({"file": name, "format": d.fmt, "expected": d.exp})
        (folder / "EXPECTED.json").write_text(json.dumps(meta, indent=1, default=str), encoding="utf-8")
        print("wrote", S["id"], len(meta["documents"]), "documents")


if __name__ == "__main__":
    only = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else None
    if (OUT / "s01_spice_uae_clean").exists() and "--force" not in sys.argv and not only:
        sys.exit("eval/sets already exists and is frozen; pass --force to regenerate it, or --only s15,s16 to add sets.")
    write_all(only)
