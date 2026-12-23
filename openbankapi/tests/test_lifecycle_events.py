"""Every master-data write appends its lifecycle event to the outbox, in the
same request (Unit of Work) as the write itself — never straight to Kafka."""
from __future__ import annotations

import uuid

import pytest

from openbankapi.config.dependencies import get_current_user
from openbankapi.tests.conftest import build
from openbankapi.tests.fakes import FakeAccountRepository, FakeCardAccountRepository, FakeCardRepository
from openbankapi.tests.test_first_account_creation import _AnyCustomerIsKnown

_CUSTOMER_BODY = {
    "identification_number": "ID-OUTBOX-1",
    "first_name": "Ada",
    "last_name": "Lovelace",
    "date_of_birth": "1990-01-01",
    "gender": "female",
}

# Kafka retains and replicates; these never leave the database.
_FORBIDDEN_FIELDS = {"identification_number", "date_of_birth", "gender", "card_number"}


def _only(h, event_type: str):
    matches = [e for e in h.outbox.events if e.event_type.value == event_type]
    assert len(matches) == 1, f"expected exactly one {event_type}, got {h.outbox.types()}"
    event = matches[0]
    assert not _FORBIDDEN_FIELDS & event.payload().keys()
    assert event.payload()["event_id"] == str(event.event_id)
    assert event.payload()["type"] == event_type
    return event


# --- customers ------------------------------------------------------------------


def test_creating_a_customer_appends_customer_created():
    h = build()
    with h.client:
        customer_id = h.client.post("/customers", json=_CUSTOMER_BODY).json()["id"]

    event = _only(h, "customer_created")
    assert event.aggregate_type.value == "customer"
    assert event.aggregate_id == customer_id
    assert event.payload()["first_name"] == "Ada"


def test_updating_a_customer_appends_customer_updated_with_the_new_state():
    h = build()
    with h.client:
        customer_id = h.client.post("/customers", json=_CUSTOMER_BODY).json()["id"]
        h.client.put(f"/customers/{customer_id}", json={"last_name": "King"})

    event = _only(h, "customer_updated")
    assert event.aggregate_id == customer_id
    assert event.payload()["last_name"] == "King"


def test_deactivating_a_customer_appends_customer_deactivated():
    h = build()
    with h.client:
        customer_id = h.client.post("/customers", json=_CUSTOMER_BODY).json()["id"]
        h.client.delete(f"/customers/{customer_id}")

    assert _only(h, "customer_deactivated").payload()["active"] is False


def test_a_failed_write_appends_nothing():
    h = build()
    with h.client:
        response = h.client.put(f"/customers/{uuid.uuid4()}", json={"last_name": "King"})

    assert response.status_code == 404
    assert h.outbox.events == []


# --- accounts -------------------------------------------------------------------


def test_opening_an_account_appends_account_opened_keyed_by_account_number():
    customer_id = uuid.uuid4()
    h = build(accounts=FakeAccountRepository(known_customers={customer_id}))
    with h.client:
        body = h.client.post("/accounts", json={"currency": "USD", "customer_id": str(customer_id)}).json()

    event = _only(h, "account_opened")
    assert event.aggregate_type.value == "account"
    assert event.aggregate_id == body["account_number"]
    assert event.payload()["customer_id"] == str(customer_id)
    assert "balance" not in event.payload()  # Flink owns the balance, not master data


def test_self_service_first_account_appends_customer_created_then_account_opened():
    h = build(accounts=FakeAccountRepository(known_customers=_AnyCustomerIsKnown()))
    with h.client:
        response = h.client.post("/accounts/me", json=_CUSTOMER_BODY)

    assert response.status_code == 201
    assert h.outbox.types() == ["customer_created", "account_opened"]


def test_updating_an_account_appends_account_updated():
    customer_id = uuid.uuid4()
    h = build(accounts=FakeAccountRepository(known_customers={customer_id}))
    with h.client:
        number = h.client.post("/accounts", json={"currency": "USD", "customer_id": str(customer_id)}).json()[
            "account_number"
        ]
        h.client.put(f"/accounts/{number}", json={"status": "blocked"})

    assert _only(h, "account_updated").payload()["status"] == "blocked"


def test_closing_an_account_appends_account_closed():
    customer_id = uuid.uuid4()
    h = build(accounts=FakeAccountRepository(known_customers={customer_id}))
    with h.client:
        number = h.client.post("/accounts", json={"currency": "USD", "customer_id": str(customer_id)}).json()[
            "account_number"
        ]
        h.client.delete(f"/accounts/{number}")

    assert _only(h, "account_closed").payload()["status"] == "closed"


# --- card accounts and cards ------------------------------------------------------


@pytest.fixture
def cards_harness():
    customer_id = uuid.uuid4()
    accounts = FakeAccountRepository(known_customers={customer_id})
    h = build(accounts=accounts)
    with h.client:
        number = h.client.post("/accounts", json={"currency": "USD", "customer_id": str(customer_id)}).json()[
            "account_number"
        ]
    paying_account_id = accounts.rows[number].id
    h2 = build(
        accounts=accounts,
        card_accounts=FakeCardAccountRepository(known_customers={customer_id}, known_accounts={paying_account_id}),
        cards=FakeCardRepository(),
    )

    async def _admin():
        return {"sub": "auth0|admin", "permissions": ["write:admin", "read:admin"]}

    h2.client.app.dependency_overrides[get_current_user] = _admin
    with h2.client:
        issued = h2.client.post(
            "/card-accounts",
            json={
                "customer_id": str(customer_id),
                "paying_account_id": str(paying_account_id),
                "credit_limit": "1500.00",
            },
        ).json()
        h2.card_account_id = issued["card_account"]["id"]
        h2.card_number = issued["card"]["card_number"]
        yield h2


def test_issuing_a_card_account_appends_card_account_issued(cards_harness):
    event = _only(cards_harness, "card_account_issued")
    assert event.aggregate_type.value == "card-account"
    assert event.aggregate_id == cards_harness.card_account_id
    assert event.payload()["credit_limit"] == "1500.00"
    assert event.payload()["card_last4"] == cards_harness.card_number[-4:]


def test_changing_a_credit_limit_appends_card_account_limit_changed(cards_harness):
    cards_harness.client.put(f"/card-accounts/{cards_harness.card_account_id}", json={"credit_limit": "3000.00"})

    assert _only(cards_harness, "card_account_limit_changed").payload()["credit_limit"] == "3000.00"


def test_blocking_a_card_account_appends_card_account_status_changed(cards_harness):
    cards_harness.client.post(f"/card-accounts/{cards_harness.card_account_id}/status", json={"status": "blocked"})

    assert _only(cards_harness, "card_account_status_changed").payload()["status"] == "blocked"


def test_renewing_a_card_appends_card_renewed_on_the_card_account_stream(cards_harness):
    new_card = cards_harness.client.post(f"/card-accounts/{cards_harness.card_account_id}/cards").json()

    event = _only(cards_harness, "card_renewed")
    assert event.aggregate_id == cards_harness.card_account_id
    assert event.payload()["card_id"] == new_card["id"]
    assert event.payload()["card_last4"] == new_card["card_number"][-4:]
    assert event.payload()["replaced_card_last4"] == cards_harness.card_number[-4:]


def test_blocking_a_card_appends_card_status_changed(cards_harness):
    cards_harness.client.post(f"/cards/{cards_harness.card_number}/status", json={"status": "blocked"})

    event = _only(cards_harness, "card_status_changed")
    assert event.aggregate_id == cards_harness.card_account_id
    assert event.payload()["status"] == "blocked"
