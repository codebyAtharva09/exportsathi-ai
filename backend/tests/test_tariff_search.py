"""Tariff data and HS search: catalogue rates, data reconciliation, and ranking quality on two product sets."""
import csv
import os
import tempfile
import time
from pathlib import Path

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/search.db")

from app.services import knowledge, tariff  # noqa: E402

DATA = Path(__file__).parent / "data"


def _rows(name):
    with open(DATA / name, encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _strip(desc):  # catalogue text is "sector / description"
    return desc.split(" / ", 1)[-1]


def _score(rows, prep):
    n = {"top1": 0, "top3": 0, "top5": 0, "head4": 0}
    for r in rows:
        codes = [x["hs_code"] for x in knowledge.hs_search(prep(r["description"]), 5)]
        n["top1"] += codes[:1] == [r["hs_code"]]
        n["top3"] += r["hs_code"] in codes[:3]
        n["top5"] += r["hs_code"] in codes
        n["head4"] += bool(codes) and codes[0][:4] == r["hs_code"][:4]
    return n


def test_catalogue_rates_and_caps_match_tariff():
    for r in _rows("catalogue30.csv"):
        ln = tariff.get(r["hs_code"])
        assert ln and ln["status"] == "current", r["hs_code"]
        assert ln["rodtep_4r"].replace(" ", "") == r["rate"].replace("1.0%", "1%"), r["hs_code"]
        assert float(ln["cap"] or 0) == float(r["cap"] or 0), r["hs_code"]
        if r["hs_code"] not in ("39249010", "39249020"):  # catalogue says 'unit', both official lists say kg
            assert ln["uqc"].lower()[:1] == {"unit": "u", "pair": "p"}.get(r["uqc"], r["uqc"][:1]).lower() or r["uqc"].startswith("m"), r["hs_code"]


def test_lines_added_by_consolidated_list_and_dropped_lines():
    for code in ("19059051", "87116080", "93059990", "29061110"):
        assert tariff.get(code)["status"] == "current"
    for code in ("29061100", "93059900", "19053219"):
        assert tariff.get(code)["status"] == "omitted:2025-05-01"
    assert tariff.get("87116080")["rodtep_4r"] == ""  # printed rate is implausible and appears in no other list: not invented
    assert tariff.get("10063010")["status"].startswith("omitted") and tariff.get("10063010")["page"] == "1"


def test_catalogue_search_quality():
    n = _score(_rows("catalogue30.csv"), _strip)
    assert n["top1"] >= 20 and n["top3"] >= 22 and n["top5"] >= 22 and n["head4"] >= 24, n


def test_heldout_search_quality():
    n = _score(_rows("hs_heldout.csv"), lambda d: d)
    assert n["top1"] >= 14 and n["top5"] >= 18 and n["head4"] >= 18, n


def test_search_behaviour():
    assert knowledge.hs_search("unobtainium flux capacitor") == []
    assert knowledge.hs_search("cumin seeds")[0]["hs_code"][:4] == "0909"
    assert knowledge.hs_search("cumin seeds")[0]["hs_code"][:6] == "090931"  # sub-heading text separates cumin from coriander (090921)
    assert "Seeds of cumin" in knowledge.hs_search("cumin seeds")[0]["description"]
    assert knowledge.hs_search("Fresh apples, whole fruit")[0]["hs_code"] == "08081000"
    assert knowledge.hs_search("hand-bag of cotton")[0]["hs_code"][:4] == "4202"
    assert max(r["score"] for q in ("basmati rice", "apples") for r in knowledge.hs_search(q)) <= tariff.MAX_SCORE + 25
    assert len(knowledge.hs_search("rice", 5)) <= 5


def test_search_is_fast():
    knowledge.hs_search("warm up")
    t = time.perf_counter()
    for r in _rows("hs_heldout.csv")[:20]:
        knowledge.hs_search(r["description"])
    assert (time.perf_counter() - t) / 20 < 0.05


def test_hindi_and_marathi_product_words():
    from app.services import knowledge
    assert knowledge.hs_search("बासमती चावल", 3)[0]["hs_code"].startswith("100630")
    assert knowledge.hs_search("काली मिर्च", 3)[0]["hs_code"].startswith("0904")
    assert knowledge.hs_search("हळद पावडर", 3)[0]["hs_code"].startswith("0910")
    assert knowledge.hs_search("ताजे सफरचंद", 3)[0]["hs_code"] == "08081000"
