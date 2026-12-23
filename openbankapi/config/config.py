"""OpenBankAPI configuration (spec §8, §10)."""
from __future__ import annotations

import logging
import os
import warnings
from dataclasses import dataclass
from decimal import Decimal
from typing import Tuple

LOG = logging.getLogger("openbankapi.config")


def _tuple_from_env(name: str, default: Tuple[str, ...]) -> Tuple[str, ...]:
    raw = os.getenv(name)
    if not raw:
        return default
    return tuple(item.strip() for item in raw.split(",") if item.strip())


@dataclass(frozen=True)
class Settings:
    # --- Kafka ---
    bootstrap_servers: str = "kafka:19092"
    account_events_topic: str = "account-events"
    transfer_status_topic: str = "transfer-status"
    account_balances_topic: str = "account-balances"
    # Fixed, shared group.id: with the status registries now backed by Redis
    # (horizontal scalability), any worker instance can resolve any waiter,
    # so these no longer need "every instance sees every partition" fan-out —
    # a shared group.id lets Kafka split partitions across worker replicas
    # instead of handing each replica a full duplicate copy of the topic.
    status_consumer_group: str = "openbankapi-transfer-status"
    balance_consumer_group: str = "openbankapi-balances"
    transaction_consumer_group: str = "openbankapi-transactions"
    card_events_topic: str = "card-events"
    purchase_status_topic: str = "purchase-status"
    card_movement_consumer_group: str = "openbankapi-card-movements"
    purchase_status_consumer_group: str = "openbankapi-purchase-status"
    card_payment_status_topic: str = "card-payment-status"
    card_payment_status_consumer_group: str = "openbankapi-card-payment-status"
    card_balances_topic: str = "card-balances"
    card_balance_consumer_group: str = "openbankapi-card-balances"
    deposit_status_topic: str = "deposit-status"
    deposit_status_consumer_group: str = "openbankapi-deposit-status"
    withdrawal_status_topic: str = "withdrawal-status"
    withdrawal_status_consumer_group: str = "openbankapi-withdrawal-status"

    # --- Postgres / Redis ---
    database_dsn: str = "postgresql+asyncpg://openbank:openbank@postgres:5432/openbank"
    redis_url: str = "redis://redis:6379/0"
    cache_ttl_seconds: int = 300
    # Horizontal scalability: bounded pool for the Redis-backed status
    # registry's connections (separate from the cache's own client). Fails
    # fast once exhausted rather than queueing forever.
    redis_pool_size: int = 50
    status_ttl_seconds: int = 240

    # --- Payments ---
    # The fees account is now a real 16-digit number: 'acc-fees' would fail the
    # accounts CHECK constraint, and this value is a Kafka partition key.
    fees_account: str = "0000000000000001"
    fee_flat_cents: int = 25

    # --- Credit Cards Phase 4 (monthly batch) ---
    # Runtime-tunable ops knobs, same category as `fee_flat_cents` — not
    # structural business constants like `CARD_VALIDITY_YEARS`.
    credit_card_apr: Decimal = Decimal("0.24")
    late_fee_amount: Decimal = Decimal("35.00")
    close_day: int = 20
    due_date_offset_days: int = 20
    minimum_payment_rate: Decimal = Decimal("0.02")
    # Credit limit of the card every self-service sign-up gets (POST /onboarding/me).
    # A real bank would score the applicant here; this is the demo's flat policy.
    standard_credit_limit: Decimal = Decimal("1000.00")

    # --- HTTP ---
    cors_allow_origins: Tuple[str, ...] = ("http://localhost:3000",)
    websocket_timeout_seconds: float = 30.0
    status_cache_size: int = 10_000

    # --- Auth0 ---
    # No client secret here on purpose: verifying an Access Token is a JWKS
    # (public-key) check, not a token exchange — this API is a resource
    # server, not an OAuth client of its own.
    auth0_domain: str = ""
    auth0_audience: str = "https://openbank.api/com/auth"

    @staticmethod
    def from_env() -> "Settings":
        audience = os.getenv("AUTH0_AUDIENCE", "https://openbank.api/com/auth")
        if "api/v2/" in audience:
            warnings.warn(
                "AUTH0_AUDIENCE contains api/v2/ — expected https://openbank.api/com/auth; "
                "tokens with Management API audience will be rejected with 401.",
                UserWarning,
                stacklevel=2,
            )
            LOG.warning("AUTH0_AUDIENCE looks like Management API audience: %s", audience)
        return Settings(
            bootstrap_servers=os.getenv("KAFKA_BOOTSTRAP_SERVERS", "kafka:19092"),
            account_events_topic=os.getenv("ACCOUNT_EVENTS_TOPIC", "account-events"),
            transfer_status_topic=os.getenv("TRANSFER_STATUS_TOPIC", "transfer-status"),
            account_balances_topic=os.getenv("ACCOUNT_BALANCES_TOPIC", "account-balances"),
            status_consumer_group=os.getenv("STATUS_CONSUMER_GROUP", "openbankapi-transfer-status"),
            balance_consumer_group=os.getenv("BALANCE_CONSUMER_GROUP", "openbankapi-balances"),
            transaction_consumer_group=os.getenv(
                "TRANSACTION_CONSUMER_GROUP", "openbankapi-transactions"
            ),
            card_events_topic=os.getenv("CARD_EVENTS_TOPIC", "card-events"),
            purchase_status_topic=os.getenv("PURCHASE_STATUS_TOPIC", "purchase-status"),
            card_movement_consumer_group=os.getenv(
                "CARD_MOVEMENT_CONSUMER_GROUP", "openbankapi-card-movements"
            ),
            purchase_status_consumer_group=os.getenv(
                "PURCHASE_STATUS_CONSUMER_GROUP", "openbankapi-purchase-status"
            ),
            card_payment_status_topic=os.getenv("CARD_PAYMENT_STATUS_TOPIC", "card-payment-status"),
            card_payment_status_consumer_group=os.getenv(
                "CARD_PAYMENT_STATUS_CONSUMER_GROUP", "openbankapi-card-payment-status"
            ),
            card_balances_topic=os.getenv("CARD_BALANCES_TOPIC", "card-balances"),
            card_balance_consumer_group=os.getenv("CARD_BALANCE_CONSUMER_GROUP", "openbankapi-card-balances"),
            deposit_status_topic=os.getenv("DEPOSIT_STATUS_TOPIC", "deposit-status"),
            deposit_status_consumer_group=os.getenv(
                "DEPOSIT_STATUS_CONSUMER_GROUP", "openbankapi-deposit-status"
            ),
            withdrawal_status_topic=os.getenv("WITHDRAWAL_STATUS_TOPIC", "withdrawal-status"),
            withdrawal_status_consumer_group=os.getenv(
                "WITHDRAWAL_STATUS_CONSUMER_GROUP", "openbankapi-withdrawal-status"
            ),
            database_dsn=os.getenv(
                "DATABASE_DSN", "postgresql+asyncpg://openbank:openbank@postgres:5432/openbank"
            ),
            redis_url=os.getenv("REDIS_URL", "redis://redis:6379/0"),
            cache_ttl_seconds=int(os.getenv("CACHE_TTL_SECONDS", "300")),
            redis_pool_size=int(os.getenv("REDIS_POOL_SIZE", "50")),
            status_ttl_seconds=int(os.getenv("STATUS_TTL_SECONDS", "240")),
            fees_account=os.getenv("FEES_ACCOUNT", "0000000000000001"),
            fee_flat_cents=int(os.getenv("FEE_FLAT_CENTS", "25")),
            credit_card_apr=Decimal(os.getenv("CREDIT_CARD_APR", "0.24")),
            late_fee_amount=Decimal(os.getenv("LATE_FEE_AMOUNT", "35.00")),
            close_day=int(os.getenv("CLOSE_DAY", "20")),
            due_date_offset_days=int(os.getenv("DUE_DATE_OFFSET_DAYS", "20")),
            minimum_payment_rate=Decimal(os.getenv("MINIMUM_PAYMENT_RATE", "0.02")),
            standard_credit_limit=Decimal(os.getenv("STANDARD_CREDIT_LIMIT", "1000.00")),
            cors_allow_origins=_tuple_from_env("CORS_ALLOW_ORIGINS", ("http://localhost:3000",)),
            websocket_timeout_seconds=float(os.getenv("WEBSOCKET_TIMEOUT_SECONDS", "30")),
            status_cache_size=int(os.getenv("STATUS_CACHE_SIZE", "10000")),
            auth0_domain=os.getenv("AUTH0_DOMAIN", ""),
            auth0_audience=audience,
        )
