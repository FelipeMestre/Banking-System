"""Every payment settles debt exactly once: consecutive statements overlap in
time (one is due after the next period has started), so a payment must not
count towards both, and none may fall between them."""
from __future__ import annotations

import asyncio
import uuid
from datetime import date, datetime, time, timezone
from decimal import Decimal

from openbankapi.batch.run_once import _build_service
from openbankapi.config import Settings
from openbankapi.domain.model import CardMovement, CardMovementType, StatementStatus
from openbankapi.domain.service.current_cycle_projection_service import CurrentCycleProjectionService
from openbankapi.infra.database.repositories import PostgresCardMovementRepository, PostgresCardRepository
from openbankapi.tests.db_fixtures import rollback_session
from openbankapi.tests.test_card_charges import _Billing
from openbankapi.tests.test_postgres_statement_repository import _seed_card_account

FIRST_CLOSE, FIRST_DUE = date(2026, 9, 20), date(2026, 10, 10)
SECOND_CLOSE, SECOND_DUE = date(2026, 10, 20), date(2026, 11, 9)
THIRD_CLOSE = date(2026, 11, 20)


class _Card:
    """One card driven through its billing calendar."""

    def __init__(self):
        self.billing = _Billing()

    async def open(self) -> "_Card":
        self.card = await self.billing.new_card()
        self.account_id = self.card.card_account_id
        return self

    async def buy(self, amount: str, on: date):
        await self.billing.move(self.card, CardMovementType.PURCHASE, amount, on)

    async def pay(self, amount: str, on: date):
        await self.billing.move(self.card, CardMovementType.PAYMENT, amount, on)

    async def close(self, on: date):
        return await self.billing.service.close_statement(self.account_id, on)

    async def due(self, on: date):
        await self.billing.service.run_due_date_check(on)
        return await self.billing.statements.get_latest(self.account_id)

    async def balance(self) -> Decimal:
        return await self.billing.movements.compute_current_balance(self.account_id)


async def _first_statement_paid_in_the_second_period(paid_on: date) -> _Card:
    card = await _Card().open()
    await card.buy("1000.00", date(2026, 9, 10))
    await card.close(FIRST_CLOSE)
    await card.pay("1000.00", paid_on)
    first = await card.due(FIRST_DUE)
    assert first.status is StatementStatus.PAID
    await card.buy("1000.00", date(2026, 10, 15))
    await card.close(SECOND_CLOSE)
    return card


def test_a_payment_for_one_statement_does_not_pay_the_next():
    async def scenario():
        card = await _first_statement_paid_in_the_second_period(date(2026, 10, 5))
        return await card.due(SECOND_DUE), await card.close(THIRD_CLOSE)

    second, third = asyncio.run(scenario())

    assert second.paid_amount == Decimal("0")
    assert second.status is StatementStatus.OVERDUE
    assert third.late_fees_total == Decimal("20.00")
    assert third.total_due == Decimal("1040.00")  # unpaid 1000 + 2% interest + late fee


def test_a_payment_made_after_the_due_day_run_counts_for_the_next_statement():
    """The batch is hourly, so the due day is finalized by its first run."""

    async def scenario():
        card = await _Card().open()
        await card.buy("1000.00", date(2026, 9, 10))
        await card.close(FIRST_CLOSE)
        first = await card.due(FIRST_DUE)
        await card.pay("1000.00", FIRST_DUE)
        await card.close(SECOND_CLOSE)
        return first, await card.due(SECOND_DUE)

    first, second = asyncio.run(scenario())

    assert first.paid_amount == Decimal("0")
    assert second.paid_amount == Decimal("1000.00")


def test_an_overpayment_is_credited_until_it_is_used_up():
    async def scenario():
        card = await _Card().open()
        await card.buy("1000.00", date(2026, 9, 10))
        await card.close(FIRST_CLOSE)
        await card.pay("1500.00", date(2026, 10, 5))
        await card.due(FIRST_DUE)
        await card.buy("200.00", date(2026, 10, 15))
        second = await card.close(SECOND_CLOSE)
        await card.due(SECOND_DUE)
        await card.buy("400.00", date(2026, 11, 15))
        return second, await card.close(THIRD_CLOSE), await card.balance()

    second, third, balance = asyncio.run(scenario())

    assert second.total_due == Decimal("0")
    assert third.credit_balance == Decimal("300.00")
    assert third.total_due == Decimal("100.00") == balance


def test_the_open_cycle_shows_the_debt_an_earlier_payment_did_not_cover():
    """Between the due date and its finalization the projection sums live."""

    async def scenario():
        card = await _first_statement_paid_in_the_second_period(date(2026, 10, 5))
        projection = CurrentCycleProjectionService(
            card.billing.statements, card.billing.movements, card.billing.service._installments,
            card.billing.card_accounts, credit_card_apr=Decimal("0.24"), close_day=20,
        )
        return await projection.project(card.account_id, date(2026, 11, 10))

    projection = asyncio.run(scenario())

    assert projection.overdue_from_previous_cycle == Decimal("1000.00")
    assert projection.interest_on_overdue == Decimal("20.00")


async def _two_cycles_on_postgres(dsn: str):
    async with rollback_session(dsn) as session:
        card_account = await _seed_card_account(session)
        card = await PostgresCardRepository(session).create(
            card_account_id=card_account.id, expiration_date=date(2099, 12, 31)
        )
        service, statements, _ = _build_service(session, Settings())
        movements = PostgresCardMovementRepository(session)

        async def move(movement_type: CardMovementType, on: date):
            occurred = datetime.combine(on, time(12), tzinfo=timezone.utc)
            await movements.insert(CardMovement(
                id=uuid.uuid4(), card_id=card.id, request_id=uuid.uuid4(), movement_type=movement_type,
                amount=Decimal("500.00"), currency="USD", created_at=occurred, occurred_at=occurred,
            ))

        await move(CardMovementType.PURCHASE, date(2026, 9, 10))
        await service.close_statement(card_account.id, FIRST_CLOSE)
        await move(CardMovementType.PAYMENT, date(2026, 10, 5))
        await service.run_due_date_check(FIRST_DUE)
        first = await statements.get_latest(card_account.id)
        await move(CardMovementType.PURCHASE, date(2026, 10, 15))
        await service.close_statement(card_account.id, SECOND_CLOSE)
        await service.run_due_date_check(SECOND_DUE)
        return first, await statements.get_latest(card_account.id)


def test_postgres_counts_each_payment_once(fx_test_dsn):
    first, second = asyncio.run(_two_cycles_on_postgres(fx_test_dsn))

    assert (first.paid_amount, first.status) == (Decimal("500.00"), StatementStatus.PAID)
    assert (second.paid_amount, second.status) == (Decimal("0.00"), StatementStatus.OVERDUE)
