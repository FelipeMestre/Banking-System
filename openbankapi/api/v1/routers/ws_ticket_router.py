"""`POST /ws-tickets`: the request's owner (or a read:admin caller) trades
their bearer token for a ticket valid ~30s, once, for one status websocket."""
from __future__ import annotations

from fastapi import APIRouter

from openbankapi.api.v1.dtos.ws_ticket_dto import WsTicketDTO, WsTicketRequestDTO
from openbankapi.api.v1.services.status_access import ensure_may_follow
from openbankapi.config.dependencies import CurrentUserDep, RequestAccessDep

router = APIRouter(tags=["status"])


@router.post("/ws-tickets", response_model=WsTicketDTO, summary="One-time ticket for a status websocket")
async def issue_ws_ticket(body: WsTicketRequestDTO, claims: CurrentUserDep, access: RequestAccessDep) -> WsTicketDTO:
    await ensure_may_follow(access, body.domain, body.request_id, claims)
    return WsTicketDTO(ticket=await access.issue_ticket(body.domain, body.request_id, claims.get("sub", "")))
