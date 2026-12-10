"""Status of in-flight requests (transfer, card payment, purchase): only the
request's owner — or a read:admin caller — can read it, over REST or over a
websocket opened with a one-time ticket from an allowed Origin."""
from __future__ import annotations

import asyncio
import uuid

import pytest
from starlette.websockets import WebSocketDisconnect

from openbankapi.tests.conftest import build, resolve_sync
from openbankapi.tests.test_customer_access import (
    _act_as,
    _card_account_for,
    _card_harness,
    _customer_with_account,
    _stranger_account,
)

ALLOWED_ORIGIN = {"origin": "http://localhost:3000"}
STRANGER = {"sub": "auth0|stranger", "permissions": []}
READ_ADMIN = {"sub": "auth0|support", "permissions": ["read:admin"]}


def _transfer(h):
    """The current caller (a linked customer) transfers; returns the request_id."""
    own = _customer_with_account(h)
    other = _stranger_account(h)
    response = h.client.post(
        "/transfer",
        json={"source_account": own.account_number, "destination_account": other.account_number, "amount": 500},
    )
    assert response.status_code == 202
    return response.json()["request_id"]


def _ticket(h, domain: str, request_id: str):
    return h.client.post("/ws-tickets", json={"domain": domain, "request_id": request_id})


# --- S1/S2: owner recorded on accept, REST status only for the owner -------------------


def test_the_owner_reads_their_transfer_status():
    h = build()
    with h.client:
        request_id = _transfer(h)
        response = h.client.get(f"/transfer/{request_id}/status")

    assert response.status_code == 200
    assert response.json()["status"] == "pending"


def test_another_signed_in_user_gets_404_for_someone_elses_transfer():
    h = build()
    with h.client:
        request_id = _transfer(h)
        _act_as(h, STRANGER)
        response = h.client.get(f"/transfer/{request_id}/status")

    assert response.status_code == 404


def test_an_unknown_request_is_404_exactly_like_someone_elses():
    h = build()
    with h.client:
        _customer_with_account(h)
        response = h.client.get(f"/transfer/{uuid.uuid4()}/status")

    assert response.status_code == 404


def test_a_read_admin_caller_reads_any_transfer_status():
    h = build()
    with h.client:
        request_id = _transfer(h)
        _act_as(h, READ_ADMIN)
        response = h.client.get(f"/transfer/{request_id}/status")

    assert response.status_code == 200


def test_the_owner_of_a_card_payment_reads_its_status_and_nobody_else_does():
    h = _card_harness()
    with h.client:
        own = _customer_with_account(h)
        card_account, _ = _card_account_for(h, own)
        request_id = h.client.post(
            f"/card-accounts/{card_account.id}/payments",
            json={"amount": 100, "source_account": own.account_number},
        ).json()["request_id"]
        mine = h.client.get(f"/payments/{request_id}/status")
        _act_as(h, STRANGER)
        theirs = h.client.get(f"/payments/{request_id}/status")

    assert mine.status_code == 200
    assert theirs.status_code == 404


def test_the_admin_who_simulated_a_purchase_reads_its_status_and_a_customer_does_not():
    h = _card_harness()
    with h.client:
        own = _customer_with_account(h)
        _, card = _card_account_for(h, own)
        _act_as(h, {"sub": "auth0|admin", "permissions": ["write:admin"]})
        request_id = h.client.post(
            f"/cards/{card.card_number}/purchases",
            json={"card_id": str(card.id), "amount": "10.00", "currency": "USD"},
        ).json()["request_id"]
        admins = h.client.get(f"/purchases/{request_id}/status")
        _act_as(h, STRANGER)
        customers = h.client.get(f"/purchases/{request_id}/status")

    assert admins.status_code == 200
    assert customers.status_code == 404


# --- S3: one-time websocket tickets ----------------------------------------------------


def test_only_the_owner_gets_a_ticket_for_their_request():
    h = build()
    with h.client:
        request_id = _transfer(h)
        mine = _ticket(h, "transfer", request_id)
        _act_as(h, STRANGER)
        theirs = _ticket(h, "transfer", request_id)

    assert mine.status_code == 200
    assert len(mine.json()["ticket"]) >= 32
    assert theirs.status_code == 404


def test_a_ticket_for_an_unknown_domain_is_rejected():
    h = build()
    with h.client:
        request_id = _transfer(h)
        response = _ticket(h, "loans", request_id)

    assert response.status_code == 422


def test_a_websocket_with_a_valid_ticket_receives_the_verdict():
    h = build()
    with h.client:
        request_id = _transfer(h)
        resolve_sync(h.registry, {"request_id": request_id, "status": "approved"})
        ticket = _ticket(h, "transfer", request_id).json()["ticket"]
        with h.client.websocket_connect(f"/ws/transfer/{request_id}?ticket={ticket}", headers=ALLOWED_ORIGIN) as ws:
            verdict = ws.receive_json()

    assert verdict["status"] == "approved"


def _rejected(h, path: str, headers=None) -> int:
    with pytest.raises(WebSocketDisconnect) as refused:
        with h.client.websocket_connect(path, headers=headers or ALLOWED_ORIGIN) as ws:
            ws.receive_json()
    return refused.value.code


def test_a_websocket_without_a_ticket_is_refused():
    h = build()
    with h.client:
        request_id = _transfer(h)
        assert _rejected(h, f"/ws/transfer/{request_id}") == 1008


def test_a_ticket_works_only_once():
    h = build()
    with h.client:
        request_id = _transfer(h)
        resolve_sync(h.registry, {"request_id": request_id, "status": "approved"})
        ticket = _ticket(h, "transfer", request_id).json()["ticket"]
        with h.client.websocket_connect(f"/ws/transfer/{request_id}?ticket={ticket}", headers=ALLOWED_ORIGIN) as ws:
            ws.receive_json()
        assert _rejected(h, f"/ws/transfer/{request_id}?ticket={ticket}") == 1008


def test_a_ticket_does_not_open_another_request():
    h = build()
    with h.client:
        request_id = _transfer(h)
        ticket = _ticket(h, "transfer", request_id).json()["ticket"]
        assert _rejected(h, f"/ws/transfer/{uuid.uuid4()}?ticket={ticket}") == 1008


def test_a_websocket_from_a_foreign_origin_is_refused_even_with_a_ticket():
    h = build()
    with h.client:
        request_id = _transfer(h)
        ticket = _ticket(h, "transfer", request_id).json()["ticket"]
        code = _rejected(h, f"/ws/transfer/{request_id}?ticket={ticket}", headers={"origin": "https://evil.example"})

    assert code == 1008


@pytest.mark.parametrize("path", ["/ws/payments/{id}", "/ws/purchases/{id}"])
def test_payment_and_purchase_websockets_also_require_a_ticket(path):
    h = build()
    with h.client:
        _customer_with_account(h)
        assert _rejected(h, path.format(id=uuid.uuid4())) == 1008


# --- the owner is recorded before anything is published ---------------------------------


class _OwnerStoreDown:
    """Redis is unreachable when the owner is recorded."""

    def __init__(self, real):
        self._real = real

    async def record_owner(self, *args, **kwargs):
        raise ConnectionError("redis down")

    def __getattr__(self, name):
        return getattr(self._real, name)


def _redis_down(h):
    h.client.app.state.request_access = _OwnerStoreDown(h.request_access)


def test_a_transfer_is_not_published_when_its_owner_cannot_be_recorded():
    h = build()
    with h.client:
        own = _customer_with_account(h)
        other = _stranger_account(h)
        _redis_down(h)
        with pytest.raises(ConnectionError):
            h.client.post(
                "/transfer",
                json={"source_account": own.account_number, "destination_account": other.account_number, "amount": 500},
            )

    assert h.publisher.published == []  # a retry cannot duplicate a transfer that was never sent


def test_a_card_payment_is_not_published_when_its_owner_cannot_be_recorded():
    h = _card_harness()
    with h.client:
        own = _customer_with_account(h)
        card_account, _ = _card_account_for(h, own)
        _redis_down(h)
        with pytest.raises(ConnectionError):
            h.client.post(
                f"/card-accounts/{card_account.id}/payments",
                json={"amount": 100, "source_account": own.account_number},
            )

    assert h.publisher.published == []


def test_a_purchase_is_not_published_when_its_owner_cannot_be_recorded():
    h = _card_harness()
    with h.client:
        own = _customer_with_account(h)
        _, card = _card_account_for(h, own)
        _act_as(h, {"sub": "auth0|admin", "permissions": ["write:admin"]})
        _redis_down(h)
        with pytest.raises(ConnectionError):
            h.client.post(
                f"/cards/{card.card_number}/purchases",
                json={"card_id": str(card.id), "amount": "10.00", "currency": "USD"},
            )

    assert h.publisher.published == []
