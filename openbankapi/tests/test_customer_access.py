"""Customer-facing endpoints: an authenticated caller with NO permissions (a
fresh Auth0 sign-up) can use their own data, never anyone else's."""
from __future__ import annotations

import asyncio
import uuid
from datetime import date

from openbankapi.tests.conftest import build
from openbankapi.tests.test_first_account_creation import _link_current_customer

OWNER_SUB = "auth0|owner"


def _customer_with_account(h, sub: str = OWNER_SUB, currency: str = "USD"):
    """Link `sub` to a new customer, give it one account, and act as that
    customer with no permissions at all. Returns the account."""
    customer_id = uuid.UUID(_link_current_customer(h, sub))
    h.accounts.known_customers.add(customer_id)
    return asyncio.run(h.accounts.create(currency=currency, customer_id=customer_id))


def _stranger_account(h):
    """An account owned by another customer, created behind the caller's back."""
    stranger_id = uuid.uuid4()
    h.accounts.known_customers.add(stranger_id)
    return asyncio.run(h.accounts.create(currency="USD", customer_id=stranger_id))


# --- S2: own accounts and transactions -------------------------------------------


def test_a_customer_without_permissions_lists_only_their_own_accounts():
    h = build()
    with h.client:
        own = _customer_with_account(h)
        _stranger_account(h)
        response = h.client.get("/accounts")

    assert response.status_code == 200
    assert [a["account_number"] for a in response.json()["items"]] == [own.account_number]


def test_a_customer_without_permissions_reads_their_own_transactions():
    h = build()
    with h.client:
        own = _customer_with_account(h)
        response = h.client.get(f"/accounts/{own.account_number}/transactions")

    assert response.status_code == 200


def test_a_customer_cannot_read_another_customers_transactions():
    h = build()
    with h.client:
        _customer_with_account(h)
        other = _stranger_account(h)
        response = h.client.get(f"/accounts/{other.account_number}/transactions")

    assert response.status_code == 403


# --- S3: transfers ---------------------------------------------------------------


def test_a_customer_transfers_from_their_own_account():
    h = build()
    with h.client:
        own = _customer_with_account(h)
        other = _stranger_account(h)
        response = h.client.post(
            "/transfer",
            json={"source_account": own.account_number, "destination_account": other.account_number, "amount": 500},
        )

    assert response.status_code == 202
    assert len(h.publisher.published) == 1


def test_a_customer_cannot_debit_another_customers_account():
    h = build()
    with h.client:
        own = _customer_with_account(h)
        other = _stranger_account(h)
        response = h.client.post(
            "/transfer",
            json={"source_account": other.account_number, "destination_account": own.account_number, "amount": 500},
        )

    assert response.status_code == 403
    assert h.publisher.published == []


def test_a_transfer_from_an_unknown_account_is_404_and_publishes_nothing():
    h = build()
    with h.client:
        own = _customer_with_account(h)
        response = h.client.post(
            "/transfer",
            json={"source_account": "9999999999999999", "destination_account": own.account_number, "amount": 500},
        )

    assert response.status_code == 404
    assert h.publisher.published == []


def test_a_customer_without_permissions_reads_a_transfer_status():
    h = build()
    with h.client:
        _customer_with_account(h)
        response = h.client.get("/transfer/r-unknown/status")

    assert response.status_code == 200
    assert response.json()["status"] == "pending"


# --- S4: recipient lookup for the transfer form ------------------------------------


def _named_stranger_account(h):
    customer = asyncio.run(
        h.customers.create(
            identification_number="ID-RECIPIENT",
            first_name="Grace",
            last_name="Hopper",
            date_of_birth=date(1980, 1, 1),
            gender=None,
        )
    )
    h.accounts.known_customers.add(customer.id)
    return asyncio.run(h.accounts.create(currency="EUR", customer_id=customer.id))


def test_a_customer_previews_a_recipient_with_only_what_the_transfer_form_shows():
    h = build()
    with h.client:
        _customer_with_account(h)
        recipient = _named_stranger_account(h)
        response = h.client.get(f"/accounts/{recipient.account_number}/recipient")

    assert response.status_code == 200
    assert response.json() == {
        "account_number": recipient.account_number,
        "currency": "EUR",
        "first_name": "Grace",
        "last_name": "Hopper",
    }


def test_previewing_an_unknown_recipient_is_404():
    h = build()
    with h.client:
        _customer_with_account(h)
        response = h.client.get("/accounts/9999999999999999/recipient")

    assert response.status_code == 404


def test_the_full_account_and_customer_records_stay_admin_only():
    h = build()
    with h.client:
        _customer_with_account(h)
        recipient = _named_stranger_account(h)
        account = h.client.get(f"/accounts/{recipient.account_number}")
        customer = h.client.get(f"/customers/{recipient.customer_id}")

    assert account.status_code == 403
    assert customer.status_code == 403
