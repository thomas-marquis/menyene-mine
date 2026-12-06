"""Port interface for the draft progress event bus."""

import asyncio
from abc import ABC, abstractmethod
from typing import Any


class DraftEventBusPort(ABC):
    """In-process router for draft progress events (e.g. backed by LISTEN/NOTIFY)."""

    @abstractmethod
    async def start(self) -> None:
        """Start the listener."""
        ...

    @abstractmethod
    async def stop(self) -> None:
        """Stop the listener and release resources."""
        ...

    @abstractmethod
    async def subscribe(self, draft_id: int) -> asyncio.Queue[dict[str, Any]]:
        """Register a queue for a draft and return it."""
        ...

    @abstractmethod
    async def unsubscribe(self, draft_id: int, queue: asyncio.Queue[dict[str, Any]]) -> None:
        """Remove a queue from a draft's subscriber set."""
        ...
