"""Card charges against real Postgres: the outbox primary key is what stops two
overlapping batch runs from charging the same statement twice."""
from __future__ import annotations

import asyncio
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from openbankapi.batch.run_once import _build_service
from openbankapi.config import Settings
from openbankapi.infra.database.repositories import PostgresCardRepository
from openbankapi.tests.db_fixtures import rollback_session
from openbankapi.tests.test_postgres_statement_repository import _seed_card_account

DUE_DATE = date(2098, 10, 10)
NEXT_PERIOD_END = date(2098, 10, 20)


async def _charge_twice(dsn: str):
    async with rollback_session(dsn) as session:
        card_account = await _seed_card_account(session)
        await PostgresCardRepository(session).create(
            card_account_id=card_account.id, expiration_date=date(2099, 12, 31)
        )
        service, statements, _ = _build_service(session, Settings())
        unpaid = await statements.create(
            card_account.id, date(2098, 8, 21), date(2098, 9, 20), DUE_DATE,
            purchases_total=Decimal("1000.00"), interest_total=Decimal("0.00"),
            total_due=Decimal("1000.00"), credit_balance=Decimal("0.00"),
            late_fees_total=Decimal("0.00"), minimum_payment=Decimal("20.00"),
        )

        await service.run_due_date_check(DUE_DATE)
        closed = await service.close_statement(card_account.id, NEXT_PERIOD_END)
        rows = (await session.execute(
            text("SELECT event_type, payload->'amount_usd' FROM outbox_events WHERE aggregate_id = :id"),
            {"id": str(card_account.id)},
        )).all()

        with pytest.raises(IntegrityError, match="outbox_events_pkey"):
            async with session.begin_nested():
                await service._charge_late_fee(unpaid, Decimal("20.00"), DUE_DATE)
        return closed, dict(tuple(row) for row in rows)


def test_charges_are_stored_once_per_statement_and_the_fee_is_billed(fx_test_dsn):
    closed, events = asyncio.run(_charge_twice(fx_test_dsn))

    interest_cents = int(closed.interest_total * 100)
    assert events == {"late_fee_charged": 2000, "interest_charged": interest_cents}
    assert interest_cents > 0
    assert closed.late_fees_total == Decimal("20.00")
    assert closed.total_due == Decimal("1020.00") + closed.interest_total
