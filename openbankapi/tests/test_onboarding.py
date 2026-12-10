"""`POST /onboarding/me` — self-service sign-up: one request creates the
customer (if the identity is new), an account per starter currency and a
credit card with the standard limit, all in the request's single transaction."""
from __future__ import annotations

import asyncio
import dataclasses
from datetime import date
from decimal import Decimal

from openbankapi.config.dependencies import get_current_user
from openbankapi.tests.conftest import build
from openbankapi.tests.fakes import (
    FakeAccountRepository,
    FakeCardAccountRepository,
    FakeCardRepository,
)
from openbankapi.tests.test_first_account_creation import _AnyCustomerIsKnown

SUB = "auth0|new-signup"
KYC = {
    "identification_number": "ID-SIGNUP-1",
    "first_name": "Grace",
    "last_name": "Hopper",
    "date_of_birth": "1990-05-04",
}


def _harness(sub: str = SUB):
    h = build(
        accounts=FakeAccountRepository(known_customers=_AnyCustomerIsKnown()),
        card_accounts=FakeCardAccountRepository(
            known_customers=_AnyCustomerIsKnown(), known_accounts=_AnyCustomerIsKnown()
        ),
        cards=FakeCardRepository(),
    )

    async def _claims():
        return {"sub": sub, "permissions": []}  # a plain signed-up user, no admin rights

    h.client.app.dependency_overrides[get_current_user] = _claims
    return h


def _link_customer(h, sub: str = SUB):
    return asyncio.run(
        h.customers.create(
            identification_number="ID-LINKED-1",
            first_name="Linked",
            last_name="User",
            date_of_birth=date(1985, 1, 1),
            gender=None,
            auth0_sub=sub,
        )
    )


def test_new_identity_gets_a_customer_three_accounts_and_a_standard_credit_card():
    h = _harness()
    with h.client:
        response = h.client.post("/onboarding/me", json=KYC)

    assert response.status_code == 201
    body = response.json()
    assert body["customer"]["first_name"] == "Grace"
    assert sorted(a["currency"] for a in body["accounts"]) == ["EUR", "GBP", "USD"]
    usd = next(a for a in body["accounts"] if a["currency"] == "USD")
    assert body["card_account"]["paying_account_id"] == usd["id"]
    assert Decimal(body["card_account"]["credit_limit"]) == h.settings.standard_credit_limit
    issued_number = next(iter(h.cards.rows.values())).card_number
    assert body["card"]["card_number"] == f"•••• •••• •••• {issued_number[-4:]}"  # never the full number
    assert len(h.customers.rows) == 1
    assert len(h.accounts.rows) == 3
    assert len(h.card_accounts.rows) == 1


def test_signup_appends_every_lifecycle_event_in_order():
    h = _harness()
    with h.client:
        h.client.post("/onboarding/me", json=KYC)

    assert h.outbox.types() == [
        "customer_created",
        "account_opened",
        "account_opened",
        "account_opened",
        "card_account_issued",
    ]


def test_standard_credit_limit_comes_from_settings_not_from_the_client():
    h = _harness()
    h.settings = dataclasses.replace(h.settings, standard_credit_limit=Decimal("2500.00"))
    h.client.app.state.settings = h.settings
    with h.client:
        response = h.client.post("/onboarding/me", json={**KYC, "credit_limit": "999999"})

    assert response.status_code == 201
    assert Decimal(response.json()["card_account"]["credit_limit"]) == Decimal("2500.00")


def test_linked_customer_without_accounts_is_onboarded_without_kyc_and_without_a_new_customer():
    h = _harness()
    customer = _link_customer(h)
    with h.client:
        response = h.client.post("/onboarding/me", json={})

    assert response.status_code == 201
    assert response.json()["customer"]["id"] == str(customer.id)
    assert len(h.customers.rows) == 1
    assert "customer_created" not in h.outbox.types()


def test_customer_who_already_has_an_account_gets_409_and_nothing_is_created():
    h = _harness()
    customer = _link_customer(h)
    asyncio.run(h.accounts.create(currency="USD", customer_id=customer.id))
    with h.client:
        response = h.client.post("/onboarding/me", json={})

    assert response.status_code == 409
    assert len(h.accounts.rows) == 1
    assert h.card_accounts.rows == {}
    assert h.outbox.events == []


def test_signing_up_twice_is_rejected_the_second_time():
    h = _harness()
    with h.client:
        first = h.client.post("/onboarding/me", json=KYC)
        second = h.client.post("/onboarding/me", json=KYC)

    assert first.status_code == 201
    assert second.status_code == 409
    assert len(h.accounts.rows) == 3
    assert len(h.card_accounts.rows) == 1


def test_new_identity_without_kyc_is_rejected_with_422_and_nothing_is_created():
    h = _harness()
    with h.client:
        response = h.client.post("/onboarding/me", json={})

    assert response.status_code == 422
    assert h.customers.rows == {}
    assert h.outbox.events == []


def test_new_identity_under_18_is_rejected_with_422():
    h = _harness()
    with h.client:
        response = h.client.post("/onboarding/me", json={**KYC, "date_of_birth": f"{date.today().year - 10}-01-01"})

    assert response.status_code == 422
    assert h.customers.rows == {}
