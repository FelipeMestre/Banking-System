"""Outbox persistence against real Postgres: the table Debezium reads, and the
repository that writes to it in the caller's own transaction."""
from __future__ import annotations

import asyncio
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import text

from openbankapi.domain.events import LifecycleEventType, card_event
from openbankapi.domain.model import Card, CardStatus
from openbankapi.infra.database.repositories import PostgresOutboxRepository
from openbankapi.tests.db_fixtures import downgrade_to, migrate_to_head, rollback_session


def _card() -> Card:
    now = datetime.now(timezone.utc)
    return Card(
        id=uuid.uuid4(),
        card_account_id=uuid.uuid4(),
        card_number="4000123412341234",
        expiration_date=date(2031, 12, 31),
        status=CardStatus.ACTIVE,
        created_at=now,
        updated_at=now,
    )


async def _append_and_read(dsn: str):
    event = card_event(LifecycleEventType.CARD_RENEWED, _card())
    async with rollback_session(dsn) as session:
        await PostgresOutboxRepository(session).append(event)
        row = (
            await session.execute(
                text(
                    "SELECT id, aggregate_type, aggregate_id, event_type, payload, created_at "
                    "FROM outbox_events WHERE id = :id"
                ),
                {"id": event.event_id},
            )
        ).one()
    return event, row


async def _rows_after_rollback(dsn: str, event_id: uuid.UUID) -> int:
    async with rollback_session(dsn) as session:
        return await session.scalar(
            text("SELECT count(*) FROM outbox_events WHERE id = :id"), {"id": event_id}
        )


def test_append_writes_one_row_shaped_for_the_debezium_outbox_router(fx_test_dsn):
    event, row = asyncio.run(_append_and_read(fx_test_dsn))

    assert row.id == event.event_id
    assert row.aggregate_type == "card-account"
    assert row.aggregate_id == str(event.data["card_account_id"])
    assert row.event_type == "card_renewed"
    assert row.payload == event.payload()
    assert row.payload["card_last4"] == "1234"
    assert "card_number" not in row.payload
    assert row.created_at is not None


def test_append_rolls_back_with_the_callers_transaction(fx_test_dsn):
    event, _ = asyncio.run(_append_and_read(fx_test_dsn))

    assert asyncio.run(_rows_after_rollback(fx_test_dsn, event.event_id)) == 0


async def _insert_raw(dsn: str, aggregate_type: str) -> None:
    async with rollback_session(dsn) as session:
        await session.execute(
            text(
                "INSERT INTO outbox_events (id, aggregate_type, aggregate_id, event_type, payload) "
                "VALUES (:id, :t, 'x', 'customer_created', '{}'::jsonb)"
            ),
            {"id": uuid.uuid4(), "t": aggregate_type},
        )


def test_unknown_aggregate_type_is_rejected_because_it_would_route_to_a_missing_topic(fx_test_dsn):
    try:
        asyncio.run(_insert_raw(fx_test_dsn, "loan"))
    except Exception as error:  # IntegrityError wrapped by the driver
        assert "outbox_events_aggregate_type_check" in str(error)
    else:
        raise AssertionError("an unroutable aggregate_type must be rejected by the table")


async def _table_exists(dsn: str) -> bool:
    async with rollback_session(dsn) as session:
        return await session.scalar(text("SELECT to_regclass('public.outbox_events')")) is not None


def test_migration_downgrade_drops_the_table_and_upgrade_restores_it(fx_test_dsn):
    try:
        downgrade_to("afbd19e21814", fx_test_dsn)
        assert asyncio.run(_table_exists(fx_test_dsn)) is False
    finally:
        migrate_to_head(fx_test_dsn)
    assert asyncio.run(_table_exists(fx_test_dsn)) is True
