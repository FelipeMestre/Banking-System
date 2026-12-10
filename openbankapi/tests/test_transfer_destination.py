"""A transfer is refused before anything is published when its destination does
not exist or cannot receive money. Otherwise Flink would debit the source and
credit a ledger no real account owns: the money would be lost."""
from __future__ import annotations

import asyncio

from openbankapi.domain.model import AccountStatus
from openbankapi.tests.conftest import build
from openbankapi.tests.test_customer_access import _customer_with_account, _stranger_account


def _transfer(h, source: str, destination: str):
    return h.client.post(
        "/transfer", json={"source_account": source, "destination_account": destination, "amount": 500}
    )


def _set_status(h, account, status: AccountStatus) -> None:
    asyncio.run(h.accounts.update(account.account_number, status=status.value))


def test_a_transfer_to_an_account_that_does_not_exist_is_404_and_publishes_nothing():
    h = build()
    with h.client:
        own = _customer_with_account(h)
        response = _transfer(h, own.account_number, "9999999999999999")

    assert response.status_code == 404
    assert "9999999999999999" in response.text
    assert h.publisher.published == []


def test_a_transfer_to_a_closed_account_is_409_and_publishes_nothing():
    h = build()
    with h.client:
        own = _customer_with_account(h)
        other = _stranger_account(h)
        _set_status(h, other, AccountStatus.CLOSED)
        response = _transfer(h, own.account_number, other.account_number)

    assert response.status_code == 409
    assert h.publisher.published == []


def test_a_transfer_to_a_blocked_account_is_409_and_publishes_nothing():
    h = build()
    with h.client:
        own = _customer_with_account(h)
        other = _stranger_account(h)
        _set_status(h, other, AccountStatus.BLOCKED)
        response = _transfer(h, own.account_number, other.account_number)

    assert response.status_code == 409
    assert h.publisher.published == []


def test_a_transfer_from_the_callers_closed_account_is_409_and_publishes_nothing():
    h = build()
    with h.client:
        own = _customer_with_account(h)
        other = _stranger_account(h)
        _set_status(h, own, AccountStatus.CLOSED)
        response = _transfer(h, own.account_number, other.account_number)

    assert response.status_code == 409
    assert h.publisher.published == []


def test_a_transfer_between_active_accounts_is_still_accepted():
    h = build()
    with h.client:
        own = _customer_with_account(h)
        other = _stranger_account(h)
        response = _transfer(h, own.account_number, other.account_number)

    assert response.status_code == 202
    assert len(h.publisher.published) == 1
