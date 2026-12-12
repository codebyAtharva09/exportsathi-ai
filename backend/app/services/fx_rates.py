"""Customs exchange rates published on ICEGATE.

ICEGATE lists every exchange rate notification on a public page. This module reads that list and the newest table in
force, so rupee figures use the official export rate. The last good table is kept, and a copy ships with the app, so
everything works offline. A table that looks wrong is not used: a person has to look at it.

ICEGATE's single-currency lookup asks for a CAPTCHA. It is not used here.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, timezone
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..models import Shipment

log = logging.getLogger(__name__)
PAGE = "https://foservices.icegate.gov.in/#/services/notifyPublishScreen"
API = "https://foservices.icegate.gov.in/cbu/icegateapi/"
SHIPPED = Path(__file__).resolve().parents[1] / "knowledge" / "icegate_rates.json"
MAX_BYTES = 1_000_000
MAX_JUMP = 0.15  # a bigger move than this against the stored rate is not believed without a person
_memo: dict = {}


class FxError(RuntimeError):
    """The rates could not be read or trusted; the message is shown to the user."""


def _cache() -> Path:
    return Path(get_settings().storage_dir) / "icegate_rates.json"


def _key(number: str) -> tuple[int, int]:
    m = re.fullmatch(r"(\d{1,3})/(\d{4})", number or "")
    return (int(m.group(2)), int(m.group(1))) if m else (0, 0)


def _load(p: Path) -> dict | None:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if d.get("rates") and d.get("number") else None
    except (OSError, ValueError, AttributeError):
        return None


def table() -> dict:
    """The newest table held on this computer: the last live one, or the copy shipped with the app if that is newer."""
    p = _cache()
    stamp = (str(p), p.stat().st_mtime_ns if p.exists() else 0)
    if _memo.get("stamp") != stamp:
        found = [x for x in (_load(p), _load(SHIPPED)) if x]
        _memo.update(stamp=stamp, table=max(found, key=lambda x: _key(x["number"])))
    return _memo["table"]


def rate(currency: str | None) -> float | None:
    """Rupees for one unit of the currency, at the customs rate for export goods. None when the table does not list it."""
    cur = (currency or "INR").upper()
    if cur == "INR":
        return 1.0
    return (table()["rates"].get(cur) or {}).get("export")


def label() -> str:
    t = table()
    return f"ICEGATE exchange rate notification {t['number']}, effective {t['effective']}"


def note() -> str:
    return f"Customs rate for export goods, {label()}. The Shipping Bill uses the rate in force on the day it is filed."


def _post(path: str, body: dict | None = None):
    try:
        with httpx.stream("POST", API + path, json=body, timeout=15, follow_redirects=False, headers={"User-Agent": "Mozilla/5.0"}) as r:
            if r.status_code != 200:
                raise FxError("ICEGATE did not return the exchange rates.")
            data = b""
            for chunk in r.iter_bytes():
                data += chunk
                if len(data) > MAX_BYTES:
                    raise FxError("The ICEGATE answer was larger than expected, so nothing was read.")
        return json.loads(data)
    except httpx.HTTPError as exc:
        raise FxError("ICEGATE could not be reached.") from exc
    except ValueError as exc:
        raise FxError("ICEGATE answered, but the rates could not be read.") from exc


def _day(v: str) -> date:
    return datetime.strptime(v, "%d-%m-%Y").date()


def parse(raw: dict, number: str) -> dict:
    """One notification as {number, effective, rates}, per single unit of currency. Raises FxError when anything looks wrong."""
    try:
        if raw["notificationNumber"] != number:
            raise FxError("ICEGATE returned a different notification from the one asked for.")
        rates = {}
        for c in raw["currencyDetail"]:
            units, exp, imp = float(c["units"]), float(c["cbicExport"]), float(c["cbicImport"])
            if not (re.fullmatch(r"[A-Z]{3}", c["currencyCode"]) and units >= 1 and 0 < exp <= imp):
                raise FxError(f"The {c['currencyCode']} rate in notification {number} looks wrong, so the table was not used.")
            rates[c["currencyCode"]] = {"export": round(exp / units, 6), "import": round(imp / units, 6)}
        out = {"number": number, "effective": _day(raw["notPublishDate"]).isoformat(), "rates": rates}
    except (KeyError, TypeError, ValueError) as exc:
        raise FxError("ICEGATE answered, but the rates could not be read.") from exc
    if "USD" not in rates:
        raise FxError(f"Notification {number} has no US dollar rate, so the table was not used.")
    return out


def _believable(new: dict, old: dict) -> None:
    for cur, r in new["rates"].items():
        was = (old["rates"].get(cur) or {}).get("export")
        if was and abs(r["export"] / was - 1) > MAX_JUMP:
            raise FxError(f"Notification {new['number']} moves {cur} from {was:g} to {r['export']:g}. That is unusually large, so it was not applied. Check it on ICEGATE.")


def last(error: str | None = None) -> dict:
    t = table()
    return {"source": PAGE, "number": t["number"], "effective": t["effective"], "checked_at": t.get("checked_at"), "error": error, "changed": None, "shipments_updated": 0,
            "rates": [{"currency": k, **v} for k, v in sorted(t["rates"].items(), key=lambda x: ({"USD": 0, "EUR": 1, "GBP": 2, "AED": 3}.get(x[0], 9), x[0]))]}


def check(db: Session) -> dict:
    """Read ICEGATE now and use the newest table already in force. If that fails, the stored table stays in use."""
    old = table()
    try:
        rows = _post("getnotdetails")
        if not isinstance(rows, list):
            raise FxError("ICEGATE answered, but the list of notifications could not be read.")
        numbers = sorted({str(x.get("notificationNumber")) for x in rows if isinstance(x, dict) and _key(str(x.get("notificationNumber"))) > (0, 0)}, key=_key, reverse=True)
        if not numbers:
            raise FxError("ICEGATE answered, but the list of notifications could not be read.")
        new = old
        for n in numbers[:4]:
            if _key(n) <= _key(old["number"]):
                break
            t = parse(_post("igexratepublishnot", {"notNum": n}), n)
            if t["effective"] <= date.today().isoformat():  # one published today for tomorrow waits until tomorrow
                _believable(t, old)
                new = t
                break
    except FxError as exc:
        return last(str(exc))
    p = _cache()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({**new, "checked_at": datetime.now(timezone.utc).isoformat()}), encoding="utf-8")
    tmp.replace(p)
    n = refresh(db)
    return {**last(), "changed": {"from": old["number"], "to": new["number"]} if new["number"] != old["number"] else None, "shipments_updated": n}


def refresh(db: Session) -> int:
    """Work out the rupee figures of shipments that are not approved again. An approved shipment keeps the rate it was approved with."""
    from . import approval, pipeline

    n = 0
    for s in db.scalars(select(Shipment)).all():
        inc = (s.analysis or {}).get("incentives") or {}
        now = rate(inc.get("currency"))
        if not inc or inc.get("fx_entered") or (s.approval and approval.is_approved(s)) or (inc.get("fx_rate") == now and inc.get("fx_note") == note()):
            continue
        before = inc.get("fx_rate")
        s.analysis = {**s.analysis, "incentives": pipeline.incentive_estimate(s, s.golden_record or {})}
        if before != now:
            pipeline.audit(db, s.id, "exchange_rate_updated", currency=inc.get("currency"), old=before, new=now, source=label())
            n += 1
    db.commit()
    return n
