"""Builds the real app with fake ports — no broker, no Postgres, no Redis."""
from __future__ import annotations

import asyncio
import uuid

import pytest
from fastapi.testclient import TestClient

from openbankapi.app import create_app
from openbankapi.config import Settings
from openbankapi.config.dependencies import (
    get_account_repository,
    get_admin_action_repository,
    get_applied_rate_repository,
    get_current_user,
    get_card_account_repository,
    get_card_movement_repository,
    get_card_repository,
    get_customer_repository,
    get_installment_repository,
    get_outbox_repository,
    get_statement_repository,
    get_transaction_repository,
)
from openbankapi.infra.status_registry.repositories.fake_status_registry import (
    FakeStatusRegistry,
)

def resolve_sync(registry, event: dict) -> None:
    """Drives `registry.resolve(event)` from an ordinary (non-async) test
    body. Every `IStatusRegistry.resolve` is async now (the Redis-backed
    implementation does real I/O) — this is the sync-test equivalent of
    `await registry.resolve(event)` for tests that pre-seed a verdict before
    calling the synchronous `TestClient`."""
    asyncio.run(registry.resolve(event))


_DEFAULT_ADMIN_CLAIMS = {
    "sub": "test-admin",
    "permissions": ["read:admin", "write:admin"],
    "scope": "read:admin write:admin",
    "aud": "https://openbank.api/com/auth",
}

from .fakes import (
    FakeCustomerRepository,
    FakeAccountRepository,
    FakeAppliedRateRepository,
    FakeCardAccountAdminActionRepository,
    FakeCardAccountRepository,
    FakeCardMovementRepository,
    FakeCardRepository,
    FakeInstallmentRepository,
    FakeOutboxRepository,
    FakePublisher,
    FakeCache,
    FakeStatementRepository,
    FakeTransactionRepository,
    FakeForeignExchangeRepository,
)
from .db_fixtures import TEST_DATABASE_DSN, migrate_to_head
from openbankapi.infra.status_registry.repositories import get_redis_request_access
from openbankapi.tests.unit.status_registry.fake_redis_client import FakeRedisStatusRegistryClient


class Harness:
    def __init__(
        self, client, publisher, cache, registry, repos, settings,
        fx_cache_service=None, fx_repo=None, card_accounts=None, cards=None,
        card_movements=None, installments=None, applied_rates=None, statements=None,
        admin_actions=None,
    ):
        self.client = client
        self.publisher = publisher
        self.cache = cache
        self.registry = registry
        self.customers, self.accounts, self.transactions = repos
        self.settings = settings
        self.fx_cache_service = fx_cache_service
        self.fx_repo = fx_repo
        self.card_accounts = card_accounts
        self.cards = cards
        self.card_movements = card_movements
        self.installments = installments
        self.applied_rates = applied_rates
        self.statements = statements
        self.admin_actions = admin_actions


def build(
    *,
    cache=None,
    accounts=None,
    transactions=None,
    fx_repo=None,
    fx_cache_service=None,
    with_admin: bool = True,
    admin_claims: dict | None = None,
    card_accounts=None,
    cards=None,
    card_movements=None,
    installments=None,
    applied_rates=None,
    statements=None,
    admin_actions=None,
    outbox=None,
) -> Harness:
    # lazy imports to avoid circular deps during app wiring
    from openbankapi.infra.cache.services.foreign_exchange_cache_service import (
        ForeignExchangeCacheService,
    )

    settings = Settings(fee_flat_cents=25, websocket_timeout_seconds=0.2, cache_ttl_seconds=300)
    publisher = FakePublisher()
    cache = cache or FakeCache()
    registry = FakeStatusRegistry()
    purchase_status_registry = FakeStatusRegistry()
    card_payment_status_registry = FakeStatusRegistry()
    card_payment_settlement_registry = FakeStatusRegistry()
    deposit_status_registry = FakeStatusRegistry()
    withdrawal_status_registry = FakeStatusRegistry()

    customers = FakeCustomerRepository()
    accounts = accounts or FakeAccountRepository()
    transactions = transactions or FakeTransactionRepository()

    fx_repo = fx_repo or FakeForeignExchangeRepository()
    fx_cache_service = fx_cache_service or ForeignExchangeCacheService(cache, fx_repo)

    card_accounts = card_accounts or FakeCardAccountRepository()
    cards = cards or FakeCardRepository()
    card_movements = card_movements or FakeCardMovementRepository(cards=cards)
    installments = installments or FakeInstallmentRepository()
    applied_rates = applied_rates or FakeAppliedRateRepository()
    statements = statements or FakeStatementRepository()
    admin_actions = admin_actions or FakeCardAccountAdminActionRepository()
    outbox = outbox if outbox is not None else FakeOutboxRepository()
    request_access = get_redis_request_access(FakeRedisStatusRegistryClient(), status_ttl_seconds=240)

    app = create_app(
        settings=settings,
        cache=cache,
        publisher=publisher,
        sessionmaker=None,  # unused: every repository dependency is overridden below
        status_registry=registry,
        purchase_status_registry=purchase_status_registry,
        card_payment_status_registry=card_payment_status_registry,
        card_payment_settlement_registry=card_payment_settlement_registry,
        deposit_status_registry=deposit_status_registry,
        withdrawal_status_registry=withdrawal_status_registry,
        request_access=request_access,
        foreign_exchange_cache_service=fx_cache_service,  # type: ignore[call-arg]
    )
    app.dependency_overrides[get_customer_repository] = lambda: customers
    app.dependency_overrides[get_account_repository] = lambda: accounts
    app.dependency_overrides[get_transaction_repository] = lambda: transactions
    if with_admin:
        claims = admin_claims if admin_claims is not None else _DEFAULT_ADMIN_CLAIMS
        # Use async lambda for get_current_user (it is async def)
        async def _default_admin():
            return claims

        app.dependency_overrides[get_current_user] = _default_admin
        
    app.dependency_overrides[get_card_account_repository] = lambda: card_accounts
    app.dependency_overrides[get_card_repository] = lambda: cards
    app.dependency_overrides[get_card_movement_repository] = lambda: card_movements
    app.dependency_overrides[get_installment_repository] = lambda: installments
    app.dependency_overrides[get_applied_rate_repository] = lambda: applied_rates
    app.dependency_overrides[get_statement_repository] = lambda: statements
    app.dependency_overrides[get_admin_action_repository] = lambda: admin_actions
    app.dependency_overrides[get_outbox_repository] = lambda: outbox
    client = TestClient(app)
    # also attach for router tests that use app.state directly
    app.state.fx_repo = fx_repo  # type: ignore[attr-defined]
    harness = Harness(client, publisher, cache, registry,
                   (customers, accounts, transactions), settings, fx_cache_service, fx_repo,
                   card_accounts, cards, card_movements, installments, applied_rates, statements, admin_actions)
    harness.outbox = outbox
    harness.request_access = request_access
    return harness


def status_ticket(h, domain: str, request_id: str) -> str:
    """The one-time websocket ticket `POST /ws-tickets` would hand the request's owner."""
    return asyncio.run(h.request_access.issue_ticket(domain, request_id, "test-owner"))


def own_request(h, domain: str, request_id: str, sub: str) -> None:
    """Record `sub` as the request's owner, as accepting the request does."""
    asyncio.run(h.request_access.record_owner(domain, request_id, sub))


@pytest.fixture
def harness():
    h = build()
    with h.client:
        yield h


@pytest.fixture(scope="session")
def fx_test_dsn() -> str:
    """Dedicated real-Postgres test database, migrated to `head` once per
    session — see `db_fixtures.py` for why this is a separate database from
    the shared dev one (FX-14, "Known Gap" in the tasks artifact)."""
    migrate_to_head(TEST_DATABASE_DSN)
    return TEST_DATABASE_DSN


@pytest.fixture
def wired():
    """A harness whose reference data already exists, ready for account work."""
    customer_id = uuid.uuid4()
    accounts = FakeAccountRepository(known_customers={customer_id})
    h = build(accounts=accounts)
    h.customer_id = customer_id
    with h.client:
        yield h
