"""The Redis-backed request access store: who owns a request, and one-time
websocket tickets bound to one request."""
from __future__ import annotations

import asyncio

from openbankapi.infra.status_registry.repositories import get_redis_request_access

from .fake_redis_client import FakeRedisStatusRegistryClient


def _access(client=None):
    return get_redis_request_access(client or FakeRedisStatusRegistryClient(), status_ttl_seconds=240)


def test_the_owner_is_recorded_with_the_status_ttl():
    client = FakeRedisStatusRegistryClient()
    access = _access(client)

    asyncio.run(access.record_owner("transfer", "r-1", "auth0|alice"))

    assert asyncio.run(access.owner_of("transfer", "r-1")) == "auth0|alice"
    assert asyncio.run(access.owner_of("payment", "r-1")) is None  # domains do not leak into each other
    key, _, ttl, _ = client.set_calls[0]
    assert key == "request-owner:transfer:r-1" and ttl == 240


def test_a_ticket_opens_its_own_request_exactly_once():
    access = _access()
    ticket = asyncio.run(access.issue_ticket("transfer", "r-1", "auth0|alice"))

    assert len(ticket) >= 32
    assert asyncio.run(access.redeem_ticket(ticket, "transfer", "r-1")) is True
    assert asyncio.run(access.redeem_ticket(ticket, "transfer", "r-1")) is False


def test_a_ticket_never_opens_another_request_or_domain():
    access = _access()
    ticket = asyncio.run(access.issue_ticket("transfer", "r-1", "auth0|alice"))

    assert asyncio.run(access.redeem_ticket(ticket, "transfer", "r-2")) is False
    assert asyncio.run(access.redeem_ticket(ticket, "payment", "r-1")) is False


def test_an_unknown_ticket_is_rejected():
    assert asyncio.run(_access().redeem_ticket("made-up", "transfer", "r-1")) is False


def test_tickets_expire_in_seconds_not_minutes():
    client = FakeRedisStatusRegistryClient()
    asyncio.run(_access(client).issue_ticket("transfer", "r-1", "auth0|alice"))

    _, _, ttl, _ = client.set_calls[0]
    assert ttl <= 30


def test_an_empty_owner_is_refused_rather_than_shared():
    access = _access()
    for call in (access.record_owner("transfer", "r-1", ""), access.issue_ticket("transfer", "r-1", "")):
        try:
            asyncio.run(call)
        except ValueError:
            continue
        raise AssertionError("an empty sub must never become an owner")
