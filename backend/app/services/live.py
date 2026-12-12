"""Reads the official sites in the background: when the app starts and every few hours after that.

Exchange rates are a published number, so a new one is used at once. A DGFT notification is text that a person has to
read, so a new one only raises a warning.
"""
from __future__ import annotations

import logging
import threading
import time

log = logging.getLogger(__name__)
EVERY = 6 * 3600
_started = threading.Event()


def run_once() -> None:
    from ..core.db import SessionLocal
    from . import dgft_watch, fx_rates

    for name, job in (("ICEGATE rates", fx_rates.check), ("DGFT notifications", dgft_watch.check)):
        db = SessionLocal()
        try:
            err = job(db).get("error")
            log.info("Live check, %s: %s", name, err or "done")
        except Exception:  # a background check must never take the app down
            db.rollback()
            log.exception("Live check failed: %s", name)
        finally:
            db.close()


def start() -> None:
    if _started.is_set():
        return
    _started.set()

    def loop() -> None:
        while True:
            run_once()
            time.sleep(EVERY)

    threading.Thread(target=loop, name="live-checks", daemon=True).start()
