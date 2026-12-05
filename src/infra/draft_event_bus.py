"""Postgres LISTEN/NOTIFY event bus for draft progress events.

A single global listener on a dedicated raw asyncpg connection subscribes
to channel ``draft_events`` and routes JSON payloads to per-draft asyncio
queues in an in-process router. Single-replica only (constraint C1).
"""

import asyncio
import json
import logging
from typing import Any

import asyncpg

logger = logging.getLogger(__name__)

CHANNEL = "draft_events"


class DraftEventBus:
    """In-process router backed by Postgres LISTEN/NOTIFY."""

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self._conn: asyncpg.Connection | None = None
        self._listener_task: asyncio.Task[None] | None = None
        self._router: dict[int, set[asyncio.Queue[dict[str, Any]]]] = {}
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        """Start the listener task with a reconnect loop."""
        if self._listener_task is not None:
            return
        self._listener_task = asyncio.create_task(self._listen_loop())

    async def stop(self) -> None:
        """Cancel the listener task and close the connection."""
        if self._listener_task is not None:
            self._listener_task.cancel()
            try:
                await self._listener_task
            except asyncio.CancelledError:
                pass
            self._listener_task = None
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    async def subscribe(self, draft_id: int) -> asyncio.Queue[dict[str, Any]]:
        """Register a queue for a draft and return it."""
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        async with self._lock:
            self._router.setdefault(draft_id, set()).add(queue)
        return queue

    async def unsubscribe(self, draft_id: int, queue: asyncio.Queue[dict[str, Any]]) -> None:
        """Remove a queue from a draft's subscriber set."""
        async with self._lock:
            subscribers = self._router.get(draft_id)
            if subscribers is not None:
                subscribers.discard(queue)
                if not subscribers:
                    del self._router[draft_id]

    async def _listen_loop(self) -> None:
        """Connect, subscribe to the channel, and dispatch notifications.

        Reconnects with exponential backoff on failure.
        """
        backoff = 1.0
        while True:
            try:
                self._conn = await asyncpg.connect(self._dsn)
                await self._conn.add_listener(CHANNEL, self._on_notify)
                backoff = 1.0
                logger.info("draft event bus listening on channel %s", CHANNEL)
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("draft event bus listener error; reconnecting in %.1fs", backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 30.0)
            finally:
                if self._conn is not None:
                    try:
                        await self._conn.close()
                    except Exception:
                        pass
                    self._conn = None

    def _on_notify(self, _conn: asyncpg.Connection, _pid: int, _channel: str, payload: str) -> None:
        """Sync callback from asyncpg; parse payload and schedule dispatch."""
        try:
            event = json.loads(payload)
        except json.JSONDecodeError:
            logger.warning("invalid NOTIFY payload: %s", payload[:200])
            return
        draft_id = event.get("draft_id")
        if draft_id is None:
            return
        asyncio.create_task(self._dispatch(draft_id, event))

    async def _dispatch(self, draft_id: int, event: dict[str, Any]) -> None:
        async with self._lock:
            subscribers = list(self._router.get(draft_id, set()))
        for queue in subscribers:
            await queue.put(event)


_bus: DraftEventBus | None = None


def get_event_bus(dsn: str) -> DraftEventBus:
    """Get or create the singleton event bus."""
    global _bus
    if _bus is None:
        _bus = DraftEventBus(dsn)
    return _bus
