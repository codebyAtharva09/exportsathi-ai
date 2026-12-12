"""Live check of DGFT's public notification list.

The rules in this app come from stored official documents, so they can go out of date. This module reads the list DGFT
publishes, says which notifications are not in our stored sources yet, and which shipments they may touch. It only
warns: no rate or rule is ever changed from here. A person reads the notification and updates the sources.
"""
from __future__ import annotations

import html
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..models import Shipment
from . import radar, rag

LIST_URL = "https://www.dgft.gov.in/CP/?opt=notification"
HOSTS = {"www.dgft.gov.in", "dgft.gov.in", "content.dgft.gov.in"}
MAX_BYTES = 5_000_000
KEEP_DAYS = 365


class WatchError(RuntimeError):
    """The list could not be read; the message is shown to the user."""


def _cache() -> Path:
    return Path(get_settings().storage_dir) / "dgft_watch.json"


def _text(cell: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", cell)).replace("\ufffd", "-").split())


def _number(raw: str, year: str, day: date) -> str | None:
    """'47' listed under year 2026-27 becomes '47/2026-27'. Some rows give only '2026'; the date settles the financial year."""
    m = re.match(r"\s*0*(\d{1,3})\b(?:\s*/\s*(\d{4}-\d{2}))?", raw)
    if not m:
        return None
    fy = m.group(2) or (year if re.fullmatch(r"\d{4}-\d{2}", year) else None)
    if not fy:
        start = day.year if day.month >= 4 else day.year - 1
        fy = f"{start}-{(start + 1) % 100:02d}"
    return f"{m.group(1)}/{fy}"


def _link(row: str) -> str | None:
    m = re.search(r'href="([^"]+\.pdf[^"]*)"', row, re.I)
    if not m:
        return None
    url = html.unescape(m.group(1)).strip()
    parts = urlsplit(url)
    return quote(url, safe=":/%?=&+().,-_~") if parts.scheme == "https" and parts.hostname in HOSTS else None


def parse(page: str) -> list[dict]:
    out = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S | re.I):
        c = [_text(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S | re.I)]
        if len(c) < 5:
            continue
        try:
            day = datetime.strptime(c[4], "%d/%m/%Y").date()
        except ValueError:
            continue
        num = _number(c[1], c[2], day)
        if num:
            out.append({"number": num, "title": c[3][:400], "date": day.isoformat(), "url": _link(row)})
    return out


def _fetch() -> str:
    try:
        with httpx.stream("GET", LIST_URL, timeout=15, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"}) as r:
            r.raise_for_status()
            if r.url.host not in HOSTS:
                raise WatchError("The DGFT address redirected to another site, so nothing was read.")
            data = b""
            for chunk in r.iter_bytes():
                data += chunk
                if len(data) > MAX_BYTES:
                    raise WatchError("The DGFT page was larger than expected, so nothing was read.")
    except httpx.HTTPError as exc:
        raise WatchError("The DGFT website could not be reached.") from exc
    return data.decode("utf-8", errors="replace")


def topic(title: str) -> str:
    t = title.lower()
    if re.search(r"rodtep|rosctl|remission of duties", t):
        return "Incentive scheme"
    if re.search(r"schedule\s*-?\s*(i|1)\b|import policy|minimum import price|\bmip\b|import of", t) and not re.search(r"export", t):
        return "Import only"
    if re.search(r"export", t):
        return "Export policy"
    return "Other"


def named_codes(title: str) -> tuple[set[str], set[str]]:
    """(HS codes or headings, chapters) that the subject line itself names. Years such as 2022 are not codes."""
    codes = set(re.findall(r"(?<!\d)\d{8}(?!\d)", title))
    for m in re.finditer(r"\b(?:HSN?|ITC\s*\(?HS\)?|Exim)\s*(?:codes?|headings?)?\s*[:\-]?\s*(\d{4}(?:\d{2}){0,2})(?!\d)", title, re.I):
        if not re.fullmatch(r"20[12]\d", m.group(1)):
            codes.add(m.group(1))
    return codes, {f"{int(x):02d}" for x in re.findall(r"\bChapter\s*-?\s*(\d{1,2})\b", title, re.I)}


def _reviewed() -> tuple[set[str], set[str]]:
    nums, urls = set(), set()
    for d in rag.manifest()["documents"]:
        nums |= {f"{int(a)}/{b}" for a, b in re.findall(r"\b(\d{1,3})/(\d{4}-\d{2})\b", d["title"])} if "dgft" in (d.get("authority") or "").lower() else set()
        m = re.search(r"dgftprod/([0-9a-f-]{36})/", d.get("url") or "")
        if m:
            urls.add(m.group(1))
    return nums, urls


def _touches(s: Shipment, kind: str, codes: set[str], chapters: set[str]) -> str | None:
    own = radar._codes(s)
    hit = sorted(c for c in own if any(c.startswith(x) for x in codes))
    if hit:
        return f"Uses {', '.join(hit)}, named in the subject"
    if codes or kind == "Import only":
        return None
    near = sorted(c for c in own if c[:2] in chapters)
    if near:
        return f"Uses {', '.join(near)}, in the chapter named in the subject"
    if kind == "Incentive scheme" and ((s.analysis or {}).get("incentives") or {}).get("total_benefit_inr"):
        return "Has an incentive estimate that depends on this scheme"
    return None


def _view(db: Session, saved: dict | None, error: str | None = None) -> dict:
    base = {"source": LIST_URL, "checked_at": None, "error": error, "total": 0, "not_reviewed": 0, "notifications": []}
    if not saved:
        return base
    nums, ids = _reviewed()
    ships = db.scalars(select(Shipment)).all()
    cutoff = (date.today() - timedelta(days=KEEP_DAYS)).isoformat()
    out = []
    for n in saved["rows"]:
        if n["date"] < cutoff:
            continue
        kind, (codes, chapters) = topic(n["title"]), named_codes(n["title"])
        uid = re.search(r"dgftprod/([0-9a-f-]{36})/", n.get("url") or "")
        done = n["number"] in nums or bool(uid and uid.group(1) in ids)
        hits = [] if done else [{"id": s.id, "reference": s.reference, "title": s.title, "reason": why} for s in ships if (why := _touches(s, kind, codes, chapters))]
        out.append({**n, "topic": kind, "codes": sorted(codes), "reviewed": done, "shipments": hits})
    out.sort(key=lambda x: (x["date"], int(x["number"].split("/")[0])), reverse=True)
    return {**base, "checked_at": saved["checked_at"], "total": len(saved["rows"]), "notifications": out,
            "not_reviewed": sum(1 for x in out if not x["reviewed"] and x["topic"] != "Import only")}


def last(db: Session, error: str | None = None) -> dict:
    """The last successful check, matched against the sources and shipments as they are now."""
    try:
        saved = json.loads(_cache().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = None
    return _view(db, saved, error)


def check(db: Session) -> dict:
    """Read the list now. If that fails, keep and show the last good result instead."""
    try:
        rows = parse(_fetch())
        if not rows:
            raise WatchError("The DGFT page opened, but its notification list could not be read.")
    except WatchError as exc:
        return last(db, str(exc))
    saved = {"checked_at": datetime.now(timezone.utc).isoformat(), "rows": rows}
    path = _cache()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
    return _view(db, saved)
