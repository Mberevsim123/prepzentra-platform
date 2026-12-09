"""Run untrusted-file processing in a separate, resource-limited process (plan §14.1, §14.5).

The child process gets CPU-time and address-space limits and a wall-clock timeout, so a malicious or
malformed PDF cannot exhaust the worker. `PDF_ISOLATION=inline` (tests) runs in-process.

`run_isolated` is a coroutine: the CPU-bound work (inline mode) and the blocking wait on the child process both
run in a worker thread, so the event loop stays free while a PDF is processed.
"""

from __future__ import annotations

import multiprocessing as mp
import os
from collections.abc import Callable
from typing import Any

from anyio import to_thread

from app.core.config import settings


class IsolationError(Exception):
    pass


def _child(conn: Any, fn: Callable[..., Any], args: tuple, mem_mb: int, cpu_seconds: int) -> None:  # pragma: no cover
    try:
        import resource

        limit = mem_mb * 1024 * 1024
        try:
            resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
        except (ValueError, OSError):
            # macOS refuses memory rlimits below the interpreter's existing size. Deployed environments run on
            # Linux, where this succeeds; there a failure is a misconfiguration, so fail closed rather than parse
            # untrusted PDFs without a memory ceiling. Dev/test keep the CPU limit and the wall-clock timeout.
            if settings.APP_ENV in ("staging", "production"):
                raise
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
        os.nice(5)
        conn.send(("ok", fn(*args)))
    except BaseException as exc:  # noqa: BLE001 - report everything to the parent
        conn.send(("error", f"{type(exc).__name__}: {str(exc)[:300]}"))
    finally:
        conn.close()


async def run_isolated(fn: Callable[..., Any], *args: Any, timeout: int = 120, mem_mb: int = 768,
                       cpu_seconds: int = 90) -> Any:
    if getattr(settings, "PDF_ISOLATION", "process") == "inline":
        return await to_thread.run_sync(fn, *args)
    return await to_thread.run_sync(_run_in_child, fn, args, timeout, mem_mb, cpu_seconds)


def _run_in_child(fn: Callable[..., Any], args: tuple, timeout: int, mem_mb: int, cpu_seconds: int) -> Any:
    """Blocking: spawn the limited child and wait for its answer (called from a worker thread)."""
    ctx = mp.get_context("spawn")
    parent, child = ctx.Pipe(duplex=False)
    proc = ctx.Process(target=_child, args=(child, fn, args, mem_mb, cpu_seconds), daemon=True)
    proc.start()
    child.close()
    try:
        if not parent.poll(timeout):
            raise IsolationError("processing timed out")
        status, value = parent.recv()
    except EOFError as exc:
        raise IsolationError("processing crashed") from exc
    finally:
        proc.join(5)
        if proc.is_alive():
            proc.kill()
    if status != "ok":
        raise IsolationError(value)
    return value
