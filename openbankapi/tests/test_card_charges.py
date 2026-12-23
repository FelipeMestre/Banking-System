"""Late fees and interest are decided by the billing batch, in Postgres. Each
one must reach the card ledger (Flink) through the outbox, or purchases are
authorized against credit the customer no longer has."""
from __future__ import annotations

import asyncio
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from openbankapi.domain.events import AggregateType
from openbankapi.domain.model import CardMovement, CardMovementType
from openbankapi.domain.service.statement_service import StatementService
from openbankapi.tests.fakes import (
    FakeCardAccountRepository,
    FakeCardMovementRepository,
    FakeCardRepository,
    FakeInstallmentRepository,
    FakeOutboxRepository,
    FakeStatementRepository,
)

PERIOD_END = date(2026, 9, 20)
DUE_DATE = date(2026, 10, 10)
NEXT_PERIOD_END = date(2026, 10, 20)


class _Billing:
    def __init__(self):
        self.cards = FakeCardRepository()
        self.card_accounts = FakeCardAccountRepository()
        installments = FakeInstallmentRepository()
        self.movements = FakeCardMovementRepository(cards=self.cards, installments=installments)
        self.statements = FakeStatementRepository()
        self.outbox = FakeOutboxRepository()
        self.service = StatementService(
            self.statements, self.movements, installments, self.cards, self.outbox,
            credit_card_apr=Decimal("0.24"), late_fee_amount=Decimal("35.00"),
            minimum_payment_rate=Decimal("0.02"), due_date_offset_days=20,
        )

    async def new_card(self):
        customer_id, paying_account_id = uuid.uuid4(), uuid.uuid4()
        self.card_accounts.known_customers.add(customer_id)
        self.card_accounts.known_accounts.add(paying_account_id)
        account = await self.card_accounts.create(
            customer_id=customer_id, paying_account_id=paying_account_id, credit_limit=5000
        )
        return await self.cards.create(
            card_account_id=account.id, expiration_date=date.today() + timedelta(days=365)
        )

    async def move(self, card, movement_type: CardMovementType, amount: str, on: date):
        occurred = datetime.combine(on, datetime.min.time(), tzinfo=timezone.utc)
        await self.movements.insert(CardMovement(
            id=uuid.uuid4(), card_id=card.id, request_id=uuid.uuid4(), movement_type=movement_type,
            amount=Decimal(amount), currency="USD", created_at=occurred, occurred_at=occurred,
        ))


async def _unpaid_cycle(billing: _Billing):
    card = await billing.new_card()
    await billing.move(card, CardMovementType.PURCHASE, "1000.00", date(2026, 9, 10))
    await billing.service.close_statement(card.card_account_id, PERIOD_END)
    return card


def test_an_unpaid_minimum_appends_the_late_fee_in_cents_keyed_by_card_account():
    async def scenario():
        billing = _Billing()
        card = await _unpaid_cycle(billing)
        await billing.service.run_due_date_check(DUE_DATE)
        return card, billing

    card, billing = asyncio.run(scenario())

    (event,) = billing.outbox.events
    assert event.aggregate_type is AggregateType.CARD_ACCOUNT
    assert event.aggregate_id == str(card.card_account_id)
    payload = event.payload()
    assert payload["type"] == "late_fee_charged"
    assert payload["card_account_id"] == str(card.card_account_id)
    assert payload["amount_usd"] == 2000  # 2% minimum of 1000.00, below the 35.00 cap
    (fee,) = [m for m in billing.movements.rows if m.movement_type is CardMovementType.LATE_FEE]
    assert fee.amount == Decimal("20.00")


def test_a_paid_minimum_appends_nothing():
    async def scenario():
        billing = _Billing()
        card = await _unpaid_cycle(billing)
        await billing.move(card, CardMovementType.PAYMENT, "20.00", DUE_DATE)
        await billing.service.run_due_date_check(DUE_DATE)
        return billing

    assert asyncio.run(scenario()).outbox.events == []


def test_a_carried_balance_appends_interest_once_and_bills_the_late_fee():
    async def scenario():
        billing = _Billing()
        card = await _unpaid_cycle(billing)
        await billing.service.run_due_date_check(DUE_DATE)
        statement = await billing.service.close_statement(card.card_account_id, NEXT_PERIOD_END)
        await billing.service.close_statement(card.card_account_id, NEXT_PERIOD_END)
        return billing, statement

    billing, statement = asyncio.run(scenario())

    assert billing.outbox.types() == ["late_fee_charged", "interest_charged"]
    assert billing.outbox.events[1].payload()["amount_usd"] == 2000  # 1000.00 * 24% / 12
    assert statement.late_fees_total == Decimal("20.00")
    assert statement.total_due == Decimal("1040.00")  # balance + interest + late fee


def test_overlapping_runs_build_the_same_event_id():
    """The outbox primary key then rejects the second run's charge."""

    async def scenario():
        billing = _Billing()
        card = await _unpaid_cycle(billing)
        await billing.service.run_due_date_check(DUE_DATE)
        # A second run that read the statement before the first one committed.
        (statement,) = billing.statements.rows.values()
        await billing.service._charge_late_fee(statement, Decimal("20.00"), DUE_DATE)
        return billing

    billing = asyncio.run(scenario())

    first, second = billing.outbox.events
    assert first.event_id == second.event_id
    assert len([m for m in billing.movements.rows if m.movement_type is CardMovementType.LATE_FEE]) == 1
