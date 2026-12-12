"""Hard cases a reviewer would try: versions, several invoices, small differences, look-alike names, combined and broken files, bad input."""
import io
import os
import tempfile
from pathlib import Path

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/hard.db")

import openpyxl  # noqa: E402
import pymupdf  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

BUYER = "Al Noor Foodstuff Trading LLC"
HEAD = {"PURCHASE ORDER": ("PO No", "Supplier"), "COMMERCIAL INVOICE": ("Invoice No", "Exporter"), "PROFORMA INVOICE": ("Proforma No", "Exporter")}


def sheet(ws, kind, no, date="05-11-2026", buyer=BUYER, qty=10000, price=1.25, amount=None, extra=()):
    num, seller = HEAD[kind]
    for r in [[kind], [num, no], ["Date", date], ["Buyer", buyer], [seller, "Shree Annapurna Agro Exports Pvt Ltd"], ["Currency", "USD"], ["Incoterm", "FOB"],
              ["Port of Loading", "Nhava Sheva"], ["Port of Discharge", "Jebel Ali"], ["Destination Country", "UAE"], *extra,
              ["Description", "HS Code", "Qty", "Unit", "Unit Price", "Amount"]]:
        ws.append(list(r))
    amount = amount if amount is not None else round(qty * price, 2)
    ws.append(["1121 Basmati Rice", "10063012", qty, "KG", price, amount])
    ws.append(["Total", "", qty, "", "", amount])


def packing(ws, qty=10000, packs=400):
    for r in [["PACKING LIST"], ["Packing List No", "PL-1"], ["Exporter", "Shree Annapurna Agro Exports Pvt Ltd"], ["Consignee", BUYER],
              ["Description", "HS Code", "Qty", "Unit", "Packages", "Net Weight (kg)", "Gross Weight (kg)"],
              ["1121 Basmati Rice", "10063012", qty, "KG", packs, qty, qty + 200], ["Total", "", qty, "", packs, qty, qty + 200]]:
        ws.append(r)


def book(*sheets):
    wb = openpyxl.Workbook()
    for i, (fill, args, kw) in enumerate(sheets):
        fill(wb.active if i == 0 else wb.create_sheet(), *args, **kw)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def doc(kind, no, **kw):
    return book((sheet, (kind, no), kw))


PO = ("po.xlsx", doc("PURCHASE ORDER", "PO-1", date="01-11-2026"))
PL = ("pl.xlsx", book((packing, (), {})))


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def ship(client):
    made = []

    def run(*files):
        sid = client.post("/api/shipments", json={"title": "hard case"}).json()["id"]
        made.append(sid)
        r = client.post(f"/api/shipments/{sid}/documents", files=[("files", f) for f in files])
        assert r.status_code == 200, r.text
        return client.get(f"/api/shipments/{sid}").json()
    yield run
    for sid in made:
        client.delete(f"/api/shipments/{sid}")


def codes(s):
    return {d["code"] for d in s["discrepancies"]}


def test_matching_documents_raise_nothing(ship):
    s = ship(PO, ("ci.xlsx", doc("COMMERCIAL INVOICE", "INV-1")), PL)
    assert [d["message"] for d in s["discrepancies"] if d["severity"] != "info"] == []


@pytest.mark.parametrize("flip", [False, True])
def test_amended_order_is_used_whatever_the_upload_order(ship, flip):
    new = ("po2.xlsx", doc("PURCHASE ORDER", "PO-1", date="10-11-2026", price=1.30, extra=[["Amendment No", "1"]]))
    s = ship(*([new, PO] if flip else [PO, new]), ("ci.xlsx", doc("COMMERCIAL INVOICE", "INV-1", date="15-11-2026", price=1.30)), PL)
    assert codes(s) == {"older_version"} and "'po2.xlsx' is used" in s["discrepancies"][0]["message"]


def test_second_invoice_is_never_silent_and_never_overwritten(client, ship):
    s = ship(PO, ("a.xlsx", doc("COMMERCIAL INVOICE", "INV-1", qty=6000)), ("b.xlsx", doc("COMMERCIAL INVOICE", "INV-2", qty=4000)), PL)
    d = next(x for x in s["discrepancies"] if x["code"] == "several_documents")
    assert d["severity"] == "critical" and "INV-1" in d["message"] and "INV-2" in d["message"] and "10,000" in d["message"]
    assert all("value" not in x["suggestion"] for x in s["discrepancies"] if x["field"].split(".")[-1] in ("qty", "amount"))
    # removing one settles it, and the history keeps a trace
    b = next(x for x in s["documents"] if x["filename"] == "b.xlsx")
    assert client.delete(f"/api/documents/{b['id']}").status_code == 200
    assert "several_documents" not in codes(client.get(f"/api/shipments/{s['id']}").json())
    assert any(a["action"] == "document_removed" and a["detail"]["sha256"] for a in client.get(f"/api/shipments/{s['id']}/audit").json())


def test_small_money_and_package_differences_are_reported(ship):
    s = ship(PO, ("ci.xlsx", doc("COMMERCIAL INVOICE", "INV-1", amount=12550)), PL)
    assert "total_amount_mismatch" in codes(s)  # USD 50 on 12,500 used to pass as rounding
    s = ship(PO, ("ci.xlsx", doc("COMMERCIAL INVOICE", "INV-1", qty=10040)), PL)
    assert {"item_qty_mismatch", "total_qty_mismatch"} <= codes(s)


def test_look_alike_company_is_a_difference_but_an_address_is_not(ship):
    assert "buyer_mismatch" in codes(ship(PO, ("ci.xlsx", doc("COMMERCIAL INVOICE", "INV-1", buyer="Al Noor Trading LLC")), PL))
    assert "buyer_mismatch" not in codes(ship(PO, ("ci.xlsx", doc("COMMERCIAL INVOICE", "INV-1", buyer="AL NOOR FOODSTUFFS TRADING L.L.C., Dubai, UAE")), PL))


def test_changed_bank_account_and_dates(ship):
    s = ship(PO, ("pi.xlsx", doc("PROFORMA INVOICE", "PI-1", extra=[["Bank Account No", "1234 5678 90"]])),
             ("ci.xlsx", doc("COMMERCIAL INVOICE", "INV-1", date="05-10-2026", extra=[["Bank Account No", "9999999999"]])), PL)
    bank = next(d for d in s["discrepancies"] if d["code"] == "bank_details_mismatch")
    assert bank["severity"] == "critical" and "value" not in bank["suggestion"]
    assert "invoice_before_order" in codes(s)


def test_invoice_and_packing_list_in_one_workbook_are_compared(ship):
    s = ship(PO, ("set.xlsx", book((sheet, ("COMMERCIAL INVOICE", "INV-1"), {}), (packing, (9000, 360), {}))))
    assert {d["doc_type"] for d in s["documents"]} == {"purchase_order", "commercial_invoice", "packing_list"}
    assert "item_qty_mismatch" in codes(s)


def test_one_pdf_with_two_documents_is_split_but_a_combined_title_is_not(ship):
    def pdf(*pages):
        d = pymupdf.open()
        for t in pages:
            d.new_page().insert_text((50, 60), t, fontsize=10)
        return d.tobytes()
    inv = f"COMMERCIAL INVOICE\nInvoice No: INV-1\nPurchase Order No: PO-1\nBuyer: {BUYER}\nCurrency: USD\nIncoterm: FOB"
    s = ship(("both.pdf", pdf(inv, f"PACKING LIST\nConsignee: {BUYER}\nTotal Net Weight: 9000 kg")))
    assert [(d["filename"], d["doc_type"]) for d in s["documents"]] == [("both (page 1).pdf", "commercial_invoice"), ("both (page 2).pdf", "packing_list")]
    s = ship(("cum.pdf", pdf(inv.replace("COMMERCIAL INVOICE", "COMMERCIAL INVOICE CUM PACKING LIST"))))
    assert len(s["documents"]) == 1 and not any("packing list" in b for b in s["approval"]["blockers"])


def test_locked_damaged_and_old_format_files(ship):
    d = pymupdf.open()
    d.new_page().insert_text((50, 60), "COMMERCIAL INVOICE")
    locked = d.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="a", user_pw="b")
    s = ship(("locked.pdf", locked), ("cut.pdf", d.tobytes()[:300]))
    notes = [x["fields"]["_warnings"][0] for x in s["documents"]]
    assert "password" in notes[0] and "damaged" in notes[1] and "unreadable_document" in codes(s)
    s = ship(("old.xls", (Path(__file__).parent / "data" / "old_format_invoice.xls").read_bytes()))
    x = s["documents"][0]
    assert x["doc_type"] == "commercial_invoice" and x["fields"]["doc_no"] == "INV-77" and x["fields"]["items"][0]["qty"] == 10000


def test_ignoring_a_critical_difference_needs_a_reason_and_ends_when_values_change(client, ship):
    s = ship(PO, ("ci.xlsx", doc("COMMERCIAL INVOICE", "INV-1", price=1.35)), PL)
    sid = s["id"]
    d = next(x for x in s["discrepancies"] if x["code"] == "item_unit_price_mismatch")
    url = f"/api/shipments/{sid}/discrepancies/{d['id']}"
    assert client.post(url, json={"action": "ignore"}).status_code == 422
    assert client.post(url, json={"action": "ignore", "reason": "Buyer agreed by e-mail"}).status_code == 200
    get = lambda: next(x for x in client.get(f"/api/shipments/{sid}").json()["discrepancies"] if x["code"] == "item_unit_price_mismatch")  # noqa: E731
    assert get()["status"] == "ignored"
    inv = next(x for x in s["documents"] if x["filename"] == "ci.xlsx")
    items = [{**inv["fields"]["items"][0], "unit_price": 1.45}]
    assert client.patch(f"/api/documents/{inv['id']}", json={"fields": {"items": items}}).status_code == 200
    assert get()["status"] == "open"


def test_bad_edits_and_searches_do_not_crash(client, ship):
    did = ship(PO)["documents"][0]["id"]
    for body in ({"fields": {"items": "x"}}, {"fields": {"totals": 5}}, {"fields": {"buyer": "x"}}, {"fields": {"items": [{"qty": "abc"}]}}, {"fields": {}, "doc_type": "banana"}):
        assert client.patch(f"/api/documents/{did}", json=body).status_code == 422
    for q in ('"', "*", "' OR 1=1", "rice AND ("):
        assert client.get("/api/search", params={"q": q}).status_code == 200
    r = client.get("/api/search", params={"q": "basmati from november"}).json()
    assert r and r[0]["partial"] is True


def test_other_sites_cannot_read_the_api(client):
    h = client.get("/api/health", headers={"Origin": "https://example.org"}).headers
    assert "access-control-allow-origin" not in h and h["x-content-type-options"] == "nosniff" and "frame-ancestors 'self'" in h["content-security-policy"]


def test_shipment_made_from_files_is_named_after_them(client):
    sid = client.post("/api/shipments", json={"title": "New export shipment"}).json()["id"]
    client.post(f"/api/shipments/{sid}/documents", files=[("files", PO)])
    assert client.get(f"/api/shipments/{sid}").json()["title"] == "1121 Basmati Rice · Nhava Sheva → Jebel Ali"
    client.delete(f"/api/shipments/{sid}")


@pytest.mark.parametrize("turn", [4, 90, 180])
def test_tilted_sideways_and_upside_down_scans_keep_their_lines(ship, turn):
    from PIL import Image
    img = Image.open(Path(__file__).parents[1] / "sample_docs" / "13_Packing_List_scan.png").convert("RGB").rotate(turn, expand=True, fillcolor="white")
    b = io.BytesIO()
    img.save(b, "PNG")
    s = ship(("scan.png", b.getvalue()))
    assert [(i["qty"], i["packages"]) for i in s["documents"][0]["fields"]["items"]] == [(3000, 250), (2500, 160)]
