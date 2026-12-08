"""Against real Postgres: a sign-up that fails at its last step leaves nothing
behind — no customer, no accounts, no outbox events. Same rollback the API's
`get_db_session` performs when a request raises."""
from __future__ import annotations

import asyncio
import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text

from openbankapi.config import Settings
from openbankapi.domain.service import AccountService
from openbankapi.domain.service.card_account_service import CardAccountService
from openbankapi.domain.service.onboarding_service import OnboardingService, SignUpKyc
from openbankapi.infra.database.config.session import create_engine, create_sessionmaker
from openbankapi.infra.database.repositories import (
    PostgresAccountRepository,
    PostgresCardAccountRepository,
    PostgresCardRepository,
    PostgresCustomerRepository,
    PostgresOutboxRepository,
)


class _CardIssuingFails(CardAccountService):
    async def issue_card_account(self, **kwargs):
        raise RuntimeError("card issuing is down")


def _service(session) -> OnboardingService:
    outbox = PostgresOutboxRepository(session)
    accounts = AccountService(
        Settings(),
        PostgresAccountRepository(session),
        publisher=None,
        customer_repository=PostgresCustomerRepository(session),
        outbox=outbox,
    )
    cards = _CardIssuingFails(PostgresCardAccountRepository(session), PostgresCardRepository(session))
    return OnboardingService(accounts, cards, outbox, Decimal("1000.00"))


async def _failed_sign_up_then_count(dsn: str, sub: str) -> dict:
    engine = create_engine(dsn)
    sessionmaker = create_sessionmaker(engine)
    try:
        async with sessionmaker() as session:
            kyc = SignUpKyc(f"ATOM{uuid.uuid4().hex[:8].upper()}", "Atomic", "Test", date(1990, 1, 1))
            with pytest.raises(RuntimeError, match="card issuing is down"):
                await _service(session).sign_up_new_identity(sub, kyc)
            await session.rollback()

        async with sessionmaker() as session:
            customer_id = await session.scalar(text("SELECT id FROM customers WHERE auth0_sub = :sub"), {"sub": sub})
            return {
                "customer": customer_id,
                "outbox_for_sub": await session.scalar(
                    text("SELECT count(*) FROM outbox_events WHERE payload->>'first_name' = 'Atomic' "
                         "AND created_at > now() - interval '1 minute'")
                ),
            }
    finally:
        await engine.dispose()


def test_a_sign_up_failing_at_the_card_leaves_no_customer_accounts_or_events(fx_test_dsn):
    sub = f"atomicity|{uuid.uuid4()}"

    result = asyncio.run(_failed_sign_up_then_count(fx_test_dsn, sub))

    assert result["customer"] is None  # accounts hang off the customer: none exist either
    assert result["outbox_for_sub"] == 0
