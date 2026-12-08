"""Worker process foundation. Event consumption is introduced in Sprint 4."""

import signal
import threading

stop = threading.Event()


def shutdown(signum, frame):
    stop.set()


def main() -> None:
    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    stop.wait()


if __name__ == "__main__":
    main()
