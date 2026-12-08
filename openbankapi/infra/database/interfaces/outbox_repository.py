"""Contract for the transactional outbox (`outbox_events`)."""
from __future__ import annotations

from typing import Protocol, runtime_checkable

from ....domain.events import LifecycleEvent


@runtime_checkable
class IOutboxRepository(Protocol):
    async def append(self, event: LifecycleEvent) -> None:
        """Insert the event in the caller's own `DbSession` and `flush()` it —
        never commit, never Kafka. It becomes durable, and visible to
        Debezium, only when the request's Unit of Work commits; if anything
        later in the request fails, it rolls back with the data it describes."""
        ...
