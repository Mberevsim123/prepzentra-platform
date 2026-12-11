"""The single-process job runner keeps every job on its own interval and survives failing jobs."""

from __future__ import annotations

import asyncio

from app.workers.runner import run


def test_runner_runs_jobs_repeatedly_and_isolates_failures():
    calls = {"ok": 0, "boom": 0}

    async def ok():
        calls["ok"] += 1
        return 0

    async def boom():
        calls["boom"] += 1
        raise RuntimeError("provider down")

    async def main():
        stop = asyncio.Event()
        task = asyncio.create_task(run({"ok": (0.01, ok), "boom": (0.01, boom)}, stop))
        await asyncio.sleep(0.15)
        stop.set()
        await asyncio.wait_for(task, timeout=2)

    asyncio.run(main())
    assert calls["ok"] >= 3
    assert calls["boom"] >= 3  # kept retrying; never took the other job down
