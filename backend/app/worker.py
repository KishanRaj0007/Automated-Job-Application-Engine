"""Standalone worker: `python -m app.worker`.

Use it to run hunting / applying on another machine that shares the same
database (e.g. a home PC with a residential IP, or a free VM), while the web
app runs on a free host with RUN_WORKER=false."""
from __future__ import annotations

import logging
import signal
import time

from .db import SessionLocal, init_db
from .services.discovery.runner import ensure_sources, seed_companies
from .services.scheduler.worker import start_background, stop_background

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def main() -> None:
    init_db()
    with SessionLocal() as db:
        ensure_sources(db)
        seed_companies(db)
    start_background()
    running = {"on": True}

    def _stop(*_):
        running["on"] = False

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    logging.getLogger("venator").info("Venator worker running – Ctrl+C to stop")
    while running["on"]:
        time.sleep(1)
    stop_background()


if __name__ == "__main__":
    main()
