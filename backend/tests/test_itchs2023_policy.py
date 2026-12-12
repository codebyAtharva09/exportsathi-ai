"""Export policy read from the official ITC(HS) 2023 Schedule 2 (chapters 01-39), with a page citation checked on that page."""
import os
import tempfile

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/pol.db")

from app.services import evidence, knowledge  # noqa: E402

DOC = "itchs2023_schedule2_ch01_39_notification60_2023"


def _policy_of(hs):
    """The export-policy entry for the line itself (the first one the plan lists)."""
    return next(p for p in knowledge.compliance_plan([hs], None)["policies"] if p["hs_code"] == hs)


def test_cumin_policy_verified_with_page_citation():
    p = _policy_of("09093111")
    assert p["verified"] and p["verification"] == "verified_on_page" and p["policy"] == "Free"
    c = p["citations"][0]
    assert c["doc_id"] == DOC
    assert c["page"] == 76 and "p.76" in p["source"] and "2023" in p["source"]
    assert "Policy Condition 1" in p["note"]
    assert "Later DGFT notifications may have amended" in p["caveat"]
    row = knowledge.hs_lookup("09093111")
    assert row["policy_verified"] == "yes" and row["policy"] == "Free"


def test_rice_stays_with_rice_notifications():
    assert evidence._itc2023_policy("10063010") is None  # never read from the 2023 schedule
    assert not any(k.startswith("1006") for k in evidence._itc2023())
    row = knowledge.hs_lookup("10063012")
    assert row["policy_verified"] == "no" and "policy_source" not in row  # curated basmati row unchanged here
    p = _policy_of("10063012")
    assert all(c["doc_id"] != DOC for c in p["citations"])
    assert "APEDA" in p["note"] and "2023" not in p["source"]


def test_chapter_61_stays_unverified():
    assert evidence.policy("61091000") is None
    row = knowledge.hs_lookup("61091000")
    if row:
        assert row["policy_verified"] == "no"
    p = _policy_of("61091000")
    assert not p["verified"] and p["verification"] == "no_source"


def test_unreadable_or_wrong_page_is_not_verified(monkeypatch):
    evidence._itc2023_policy.cache_clear()
    rows = evidence._itc2023()
    monkeypatch.setitem(rows, "09093111", dict(rows["09093111"], page="3"))
    assert evidence._itc2023_policy("09093111")["verified"] is False
    assert evidence.policy("09093111") is None
    evidence._itc2023_policy.cache_clear()
