"""Postgres implementation of `IOutboxRepository`. Flush only, same Unit of
Work as every other repository here (see `_base.py`)."""
from __future__ import annotations

from ....domain.events import LifecycleEvent
from ..schemas.models import OutboxEventORM
from ._base import PostgresRepository


class PostgresOutboxRepository(PostgresRepository):
    async def append(self, event: LifecycleEvent) -> None:
        self._session.add(
            OutboxEventORM(
                id=event.event_id,
                aggregate_type=event.aggregate_type.value,
                aggregate_id=event.aggregate_id,
                event_type=event.event_type.value,
                payload=event.payload(),
            )
        )
        await self._session.flush()
