"""Customer-facing endpoints: an authenticated caller with NO permissions (a
fresh Auth0 sign-up) can use their own data, never anyone else's."""
from __future__ import annotations

import asyncio
import uuid
from datetime import date
from decimal import Decimal

from fastapi import HTTPException

from openbankapi.config.dependencies import get_current_user
from openbankapi.tests.conftest import build
from openbankapi.tests.fakes import FakeCardAccountRepository, FakeCardRepository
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


def test_a_customer_without_permissions_reads_their_own_transfer_status():
    h = build()
    with h.client:
        own = _customer_with_account(h)
        other = _stranger_account(h)
        request_id = h.client.post(
            "/transfer",
            json={"source_account": own.account_number, "destination_account": other.account_number, "amount": 500},
        ).json()["request_id"]
        response = h.client.get(f"/transfer/{request_id}/status")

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


# --- S5: card endpoints that had no auth at all --------------------------------------

_ADMIN = {"sub": "auth0|admin", "permissions": ["read:admin", "write:admin"]}


class _AnyIdIsKnown:
    def __contains__(self, _item) -> bool:
        return True


def _card_harness():
    return build(
        card_accounts=FakeCardAccountRepository(known_customers=_AnyIdIsKnown(), known_accounts=_AnyIdIsKnown()),
        cards=FakeCardRepository(),
    )


def _card_account_for(h, account):
    card_account = asyncio.run(
        h.card_accounts.create(customer_id=account.customer_id, paying_account_id=account.id, credit_limit=Decimal("1000.00"))
    )
    card = asyncio.run(h.cards.create(card_account_id=card_account.id, expiration_date=date(2031, 12, 31)))
    return card_account, card


def _act_as(h, claims):
    async def _claims():
        return claims

    h.client.app.dependency_overrides[get_current_user] = _claims


def test_a_customer_lists_their_own_card_accounts_but_not_someone_elses():
    h = _card_harness()
    with h.client:
        own = _customer_with_account(h)
        other = _stranger_account(h)
        _card_account_for(h, own)
        _card_account_for(h, other)
        mine = h.client.get("/card-accounts", params={"customer_id": str(own.customer_id)})
        theirs = h.client.get("/card-accounts", params={"customer_id": str(other.customer_id)})

    assert mine.status_code == 200
    assert mine.json()["total"] == 1
    assert theirs.status_code == 403


def test_a_customer_reads_their_own_card_account_but_not_someone_elses():
    h = _card_harness()
    with h.client:
        own = _customer_with_account(h)
        other = _stranger_account(h)
        own_card_account, _ = _card_account_for(h, own)
        other_card_account, _ = _card_account_for(h, other)
        mine = h.client.get(f"/card-accounts/{own_card_account.id}")
        theirs = h.client.get(f"/card-accounts/{other_card_account.id}")

    assert mine.status_code == 200
    assert theirs.status_code == 403


def test_an_admin_with_read_admin_reads_any_customers_card_accounts():
    h = _card_harness()
    with h.client:
        other = _stranger_account(h)
        card_account, _ = _card_account_for(h, other)
        _act_as(h, _ADMIN)
        listed = h.client.get("/card-accounts", params={"customer_id": str(other.customer_id)})
        single = h.client.get(f"/card-accounts/{card_account.id}")

    assert listed.status_code == 200
    assert single.status_code == 200


def test_a_customer_pays_their_own_card_but_not_someone_elses():
    h = _card_harness()
    with h.client:
        own = _customer_with_account(h)
        other = _stranger_account(h)
        own_card_account, _ = _card_account_for(h, own)
        other_card_account, _ = _card_account_for(h, other)
        mine = h.client.post(
            f"/card-accounts/{own_card_account.id}/payments",
            json={"amount": 100, "source_account": own.account_number},
        )
        published_after_mine = len(h.publisher.published)
        theirs = h.client.post(
            f"/card-accounts/{other_card_account.id}/payments",
            json={"amount": 100, "source_account": other.account_number},
        )

    assert mine.status_code == 202
    assert theirs.status_code == 403
    assert len(h.publisher.published) == published_after_mine


def test_the_card_list_and_purchase_simulator_are_admin_only():
    h = _card_harness()
    with h.client:
        own = _customer_with_account(h)
        _, card = _card_account_for(h, own)
        cards = h.client.get("/cards")
        purchase = h.client.post(
            f"/cards/{card.card_number}/purchases",
            json={"card_id": str(card.id), "amount": "10.00", "currency": "USD"},
        )
        _act_as(h, _ADMIN)
        admin_cards = h.client.get("/cards")

    assert cards.status_code == 403
    assert purchase.status_code == 403
    assert admin_cards.status_code == 200


def test_payment_and_purchase_status_need_a_signed_in_caller():
    h = build()

    async def _no_token():
        raise HTTPException(status_code=401, detail={"error": "invalid_token"})

    h.client.app.dependency_overrides[get_current_user] = _no_token
    with h.client:
        payment = h.client.get("/payments/r-1/status")
        purchase = h.client.get("/purchases/r-1/status")

    assert payment.status_code == 401
    assert purchase.status_code == 401


def test_an_identity_with_no_customer_cannot_look_up_recipients():
    """Only someone who can transfer (a linked customer) may resolve names, so
    the lookup is not an open directory of account holders."""
    h = build()
    with h.client:
        recipient = _named_stranger_account(h)
        _act_as(h, {"sub": "auth0|no-customer-yet", "permissions": []})
        response = h.client.get(f"/accounts/{recipient.account_number}/recipient")

    assert response.status_code == 404
