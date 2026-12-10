"""Redis-backed `IRequestAccess`, on the status registry's own client.

Keys: `request-owner:{domain}:{request_id}` (TTL = the status TTL),
`ws-ticket:{ticket}` and `ws-ticket-used:{ticket}` (TTL = TICKET_TTL_SECONDS).
Redemption is single-use without a GETDEL: `SET ws-ticket-used:{ticket} NX`
succeeds for exactly one caller, even across API replicas.
"""
from __future__ import annotations

import json
import secrets
from typing import Optional

from ..interfaces.request_access import IRequestAccess, StatusDomain
from ..interfaces.status_registry_client import IStatusRegistryClient

TICKET_TTL_SECONDS = 30


def _require_owner(owner_sub: str) -> None:
    # Fail fast: an empty sub would make every sub-less caller the same owner.
    if not owner_sub:
        raise ValueError("a request owner needs a non-empty Auth0 sub")


class _RedisRequestAccess:
    def __init__(self, client: IStatusRegistryClient, status_ttl_seconds: int):
        self._client = client
        self._status_ttl_seconds = status_ttl_seconds

    async def record_owner(self, domain: StatusDomain, request_id: str, owner_sub: str) -> None:
        _require_owner(owner_sub)
        await self._client.set(self._owner_key(domain, request_id), owner_sub, ex=self._status_ttl_seconds)

    async def owner_of(self, domain: StatusDomain, request_id: str) -> Optional[str]:
        return await self._client.get(self._owner_key(domain, request_id))

    async def issue_ticket(self, domain: StatusDomain, request_id: str, owner_sub: str) -> str:
        _require_owner(owner_sub)
        ticket = secrets.token_urlsafe(32)
        payload = json.dumps({"domain": domain, "request_id": request_id, "sub": owner_sub})
        await self._client.set(f"ws-ticket:{ticket}", payload, ex=TICKET_TTL_SECONDS)
        return ticket

    async def redeem_ticket(self, ticket: str, domain: StatusDomain, request_id: str) -> bool:
        raw = await self._client.get(f"ws-ticket:{ticket}")
        if raw is None:
            return False
        issued = json.loads(raw)
        if issued.get("domain") != domain or issued.get("request_id") != request_id:
            return False
        return await self._client.set(f"ws-ticket-used:{ticket}", "1", ex=TICKET_TTL_SECONDS, nx=True)

    @staticmethod
    def _owner_key(domain: str, request_id: str) -> str:
        return f"request-owner:{domain}:{request_id}"


def get_redis_request_access(client: IStatusRegistryClient, status_ttl_seconds: int) -> IRequestAccess:
    return _RedisRequestAccess(client, status_ttl_seconds)
