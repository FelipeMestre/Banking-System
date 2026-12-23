"""Shared guards for reading the status of an in-flight request.

REST status reads go through `ensure_may_follow`; websockets go through
`admit_status_socket` before accepting, since a browser cannot send an
Authorization header on a websocket: they present a one-time ticket from
`POST /ws-tickets` instead, and CORS does not apply to them, so the Origin is
checked here.
"""
from __future__ import annotations

from fastapi import WebSocket, status

from openbankapi.config import Settings
from openbankapi.config.dependencies import may_follow_request
from openbankapi.domain.exceptions import StatusRequestNotFoundError
from openbankapi.infra.status_registry.interfaces import IRequestAccess, StatusDomain


async def ensure_may_follow(access: IRequestAccess, domain: StatusDomain, request_id: str, claims: dict) -> None:
    """404 for someone else's request and for an unknown one alike."""
    if not await may_follow_request(access, domain, request_id, claims):
        raise StatusRequestNotFoundError(request_id)


async def admit_status_socket(
    websocket: WebSocket, domain: StatusDomain, request_id: str, access: IRequestAccess, settings: Settings
) -> bool:
    """Close the handshake with 1008 unless the Origin is allowed and the
    `?ticket=` was issued for exactly this request and not used before."""
    origin = websocket.headers.get("origin")
    ticket = websocket.query_params.get("ticket")
    admitted = (origin is None or origin in settings.cors_allow_origins) and bool(ticket)
    if admitted:
        admitted = await access.redeem_ticket(ticket, domain, request_id)
    if not admitted:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
    return admitted
