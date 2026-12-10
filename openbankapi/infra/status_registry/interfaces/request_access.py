"""Who may follow an in-flight request (transfer, card payment, purchase).

The status registry holds verdicts; this holds who asked. Every status read,
REST or websocket, is checked against it, so knowing a `request_id` is not
enough to read someone else's verdict.
"""
from __future__ import annotations

from typing import Literal, Optional, Protocol

StatusDomain = Literal["transfer", "payment", "purchase"]


class IRequestAccess(Protocol):
    async def record_owner(self, domain: StatusDomain, request_id: str, owner_sub: str) -> None:
        """Remember who made the request, for as long as its status lives."""
        ...

    async def owner_of(self, domain: StatusDomain, request_id: str) -> Optional[str]: ...

    async def issue_ticket(self, domain: StatusDomain, request_id: str, owner_sub: str) -> str:
        """A short-lived, single-use secret that opens this request's websocket.
        Browsers cannot send an Authorization header on a websocket, and a
        long-lived JWT must never travel in a URL; this ticket may."""
        ...

    async def redeem_ticket(self, ticket: str, domain: StatusDomain, request_id: str) -> bool:
        """True exactly once, and only for the domain and request it was issued for."""
        ...
