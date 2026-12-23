"""Card charges against real Postgres: the unique keys on `statements` and
`outbox_events` are what stop two overlapping batch runs from closing a period
or charging a statement twice."""
from __future__ import annotations

import asyncio
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import delete, text
from sqlalchemy.exc import IntegrityError

from openbankapi.batch.run_once import _build_service
from openbankapi.config import Settings
from openbankapi.infra.database.config.session import create_engine, create_sessionmaker
from openbankapi.infra.database.repositories import PostgresCardRepository
from openbankapi.infra.database.schemas.models import AccountORM, CardAccountORM, CustomerORM, StatementORM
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


async def _close_in_two_overlapping_transactions(dsn: str) -> list[Exception | None]:
    engine = create_engine(dsn)
    sessionmaker = create_sessionmaker(engine)
    async with sessionmaker.begin() as session:
        card_account = await _seed_card_account(session)

    first_has_closed, second_is_closing = asyncio.Event(), asyncio.Event()

    async def first_run():
        async with sessionmaker.begin() as session:
            await _build_service(session, Settings())[0].close_statement(card_account.id, NEXT_PERIOD_END)
            first_has_closed.set()
            await second_is_closing.wait()
            await asyncio.sleep(0.3)  # the second run is now past its "already closed?" check

    async def second_run():
        await first_has_closed.wait()
        async with sessionmaker.begin() as session:
            second_is_closing.set()
            await _build_service(session, Settings())[0].close_statement(card_account.id, NEXT_PERIOD_END)

    try:
        return await asyncio.gather(first_run(), second_run(), return_exceptions=True)
    finally:
        async with sessionmaker.begin() as session:
            await session.execute(delete(StatementORM).where(StatementORM.card_account_id == card_account.id))
            await session.execute(delete(CardAccountORM).where(CardAccountORM.id == card_account.id))
            await session.execute(delete(AccountORM).where(AccountORM.id == card_account.paying_account_id))
            await session.execute(delete(CustomerORM).where(CustomerORM.id == card_account.customer_id))
        await engine.dispose()


def test_overlapping_runs_cannot_close_the_same_period_twice(fx_test_dsn):
    """A duplicate statement would share its late fee's event id with the
    original, and that error would roll back the due-date check of every account."""
    first, second = asyncio.run(_close_in_two_overlapping_transactions(fx_test_dsn))

    assert first is None
    assert isinstance(second, IntegrityError)
    assert "statements_card_account_id_period_end_key" in str(second)
