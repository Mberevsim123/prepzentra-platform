"""A fake Redis that tests may use from several event loops at once.

redis-py's asyncio client belongs to one event loop: its connection pool holds an `asyncio.Lock`. The concurrency
tests run ten requests on ten loops, and sharing one client between them now and then lost a wake-up and hung the run
for good. Here every loop gets its own client on one shared in-memory server. (In production a process has one loop.)
"""

from __future__ import annotations

import asyncio
import threading
from typing import Any
from weakref import WeakKeyDictionary

import fakeredis


class LoopSafeRedis:
    def __init__(self) -> None:
        self._server = fakeredis.FakeServer()
        self._clients: WeakKeyDictionary[asyncio.AbstractEventLoop, Any] = WeakKeyDictionary()
        self._guard = threading.Lock()

    def __getattr__(self, name: str) -> Any:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:  # `run(redis.delete(key))`: the call is written before its loop starts
            async def later(*args: Any, **kwargs: Any) -> Any:
                return await getattr(self, name)(*args, **kwargs)

            return later
        with self._guard:
            client = self._clients.get(loop)
            if client is None:
                client = self._clients[loop] = fakeredis.FakeAsyncRedis(server=self._server)
        return getattr(client, name)
