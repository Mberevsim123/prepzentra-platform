"""Development worker for scheduled jobs and quarantined PDF processing."""

import logging
import signal
import threading

from app.core.database import SessionLocal
from app.modules.catalogue.files.service import process_next_pending
from app.modules.content.service import publish_due_jobs

stop = threading.Event()
logger = logging.getLogger(__name__)


def shutdown(signum, frame):
    stop.set()


def main() -> None:
    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    while not stop.is_set():
        try:
            with SessionLocal() as db:
                publish_due_jobs(db)
            with SessionLocal() as db:
                processed = process_next_pending(db)
        except Exception:
            # Keep the worker alive without logging file content or credentials.
            logger.error("Background processing failed")
            processed = False
        if not processed:
            stop.wait(5)


if __name__ == "__main__":
    main()
