"""Lifecycle events (master data and card charges), published through the
transactional outbox.

A write to a customer, account, card account or card inserts one of these into
`outbox_events` in the SAME transaction as the row it describes; Debezium then
reads the WAL and publishes it to `<aggregate_type>-lifecycle`. The event and
the data it describes are therefore committed together or not at all.

The payload is a snapshot of the aggregate after the change (event-carried
state transfer), so a consumer never has to call back into the API. Delivery
is at-least-once: consumers deduplicate on `event_id`.

Payloads never carry a full card number, identification number, date of
birth or gender — Kafka retains and replicates them beyond this database.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Any, Dict
from uuid import UUID

from ..model import Account, Card, CardAccount, Customer, Statement


class AggregateType(str, Enum):
    """Routes the event to its topic (`<value>-lifecycle`) and names its key."""

    CUSTOMER = "customer"
    ACCOUNT = "account"
    CARD_ACCOUNT = "card-account"


class LifecycleEventType(str, Enum):
    CUSTOMER_CREATED = "customer_created"
    CUSTOMER_UPDATED = "customer_updated"
    CUSTOMER_DEACTIVATED = "customer_deactivated"
    ACCOUNT_OPENED = "account_opened"
    ACCOUNT_UPDATED = "account_updated"
    ACCOUNT_CLOSED = "account_closed"
    CARD_ACCOUNT_ISSUED = "card_account_issued"
    CARD_ACCOUNT_LIMIT_CHANGED = "card_account_limit_changed"
    CARD_ACCOUNT_STATUS_CHANGED = "card_account_status_changed"
    CARD_RENEWED = "card_renewed"
    CARD_STATUS_CHANGED = "card_status_changed"
    LATE_FEE_CHARGED = "late_fee_charged"
    INTEREST_CHARGED = "interest_charged"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class LifecycleEvent:
    aggregate_type: AggregateType
    aggregate_id: str  # the Kafka key: every event of one aggregate stays in order
    event_type: LifecycleEventType
    data: Dict[str, Any]
    event_id: UUID = field(default_factory=uuid.uuid4)
    occurred_at: datetime = field(default_factory=_utc_now)

    def payload(self) -> Dict[str, Any]:
        return {
            "event_id": str(self.event_id),
            "type": self.event_type.value,
            "occurred_at": self.occurred_at.isoformat(),
            **self.data,
        }


def customer_event(event_type: LifecycleEventType, customer: Customer) -> LifecycleEvent:
    return LifecycleEvent(
        aggregate_type=AggregateType.CUSTOMER,
        aggregate_id=str(customer.id),
        event_type=event_type,
        data={
            "customer_id": str(customer.id),
            "first_name": customer.first_name,
            "last_name": customer.last_name,
            "active": customer.active,
        },
    )


def account_event(event_type: LifecycleEventType, account: Account) -> LifecycleEvent:
    # Keyed by account_number, like `account-events`, so a consumer can
    # co-partition the two topics.
    return LifecycleEvent(
        aggregate_type=AggregateType.ACCOUNT,
        aggregate_id=account.account_number,
        event_type=event_type,
        data={
            "account_id": str(account.id),
            "account_number": account.account_number,
            "customer_id": str(account.customer_id),
            "currency": account.currency,
            "status": account.status.value,
        },
    )


def card_account_event(
    event_type: LifecycleEventType, card_account: CardAccount, **extra: Any
) -> LifecycleEvent:
    return LifecycleEvent(
        aggregate_type=AggregateType.CARD_ACCOUNT,
        aggregate_id=str(card_account.id),
        event_type=event_type,
        data={
            "card_account_id": str(card_account.id),
            "customer_id": str(card_account.customer_id),
            "paying_account_id": str(card_account.paying_account_id),
            "credit_limit": str(card_account.credit_limit),
            "status": card_account.status.value,
            **extra,
        },
    )


def card_account_issued(card_account: CardAccount, card: Card) -> LifecycleEvent:
    return card_account_event(
        LifecycleEventType.CARD_ACCOUNT_ISSUED,
        card_account,
        card_id=str(card.id),
        card_last4=card.card_number[-4:],
    )


def card_event(event_type: LifecycleEventType, card: Card, **extra: Any) -> LifecycleEvent:
    # A card belongs to its card account's stream: same key as `card-events`.
    return LifecycleEvent(
        aggregate_type=AggregateType.CARD_ACCOUNT,
        aggregate_id=str(card.card_account_id),
        event_type=event_type,
        data={
            "card_id": str(card.id),
            "card_account_id": str(card.card_account_id),
            "card_last4": card.card_number[-4:],
            "expiration_date": card.expiration_date.isoformat(),
            "status": card.status.value,
            **extra,
        },
    )


def card_charge(event_type: LifecycleEventType, statement: Statement, amount: Decimal) -> LifecycleEvent:
    """A late fee or interest charge: the card ledger adds it to `used_credit`.

    The id is derived, not random: a statement gets each charge at most once,
    so if two batch runs overlap the second hits the outbox primary key and
    rolls back instead of charging the customer twice.
    """
    card_account_id = str(statement.card_account_id)
    period_end = statement.period_end.isoformat()
    return LifecycleEvent(
        aggregate_type=AggregateType.CARD_ACCOUNT,
        aggregate_id=card_account_id,
        event_type=event_type,
        event_id=uuid.uuid5(uuid.NAMESPACE_OID, f"{event_type.value}:{card_account_id}:{period_end}"),
        data={
            "card_account_id": card_account_id,
            "period_end": period_end,
            "amount_usd": int(amount * 100),  # integer cents, like every `card-events` amount
        },
    )
