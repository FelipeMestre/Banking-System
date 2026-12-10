"""Payment endpoints (spec §8.1). Behaviour unchanged from v1.

Every decision in the v1 gateway is preserved deliberately, including the ones
that look odd:

- 202 immediately, never waiting on the ledger. This is the write path.
- An unresolved request is 200 `pending`, not 404: the request exists and is in
  flight, and 404 would read as "never heard of it".
- The WebSocket times out rather than being held open forever, so a request that
  never resolves cannot pin a connection.

The JSON stays byte-compatible with v1 so the existing frontend keeps working.
"""
from __future__ import annotations

import logging
import uuid
from contextlib import suppress

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from openbankapi.api.v1.dtos.transfer_dto import TransferAcceptedDTO, TransferRequestDTO, TransferStatusDTO
from openbankapi.api.v1.services.status_access import admit_status_socket, ensure_may_follow
from openbankapi.config.dependencies import (
    CurrentCustomerDep,
    CurrentUserDep,
    RequestAccessDep,
    SettingsDep,
    StatusRegistryDep,
    TransferServiceDep,
)


LOG = logging.getLogger("openbankapi.transfer")
router = APIRouter(tags=["transfer"])


@router.post("/transfer", status_code=202, response_model=TransferAcceptedDTO)
async def request_transfer(
    body: TransferRequestDTO,
    service: TransferServiceDep,
    customer: CurrentCustomerDep,
    claims: CurrentUserDep,
    access: RequestAccessDep,
):
    """Any linked customer, from an active account they own to an existing,
    active account (404/403/409 otherwise, nothing published). The
    caller is recorded as the request's owner before the 202."""
    await service.authorize_transfer(customer.id, body.source_account, body.destination_account)
    # Owner first: if Redis is down nothing is published, so a retry cannot duplicate the transfer.
    request_id = str(uuid.uuid4())
    await access.record_owner("transfer", request_id, claims.get("sub", ""))
    event = await service.request_transfer(
        source_account=body.source_account,
        destination_account=body.destination_account,
        amount=body.amount,
        description=body.description,
        request_id=request_id,
    )
    return TransferAcceptedDTO(
        request_id=event.request_id, status="pending", fee_amount=event.fee_amount
    )


@router.get(
    "/transfer/{request_id}/status",
    response_model=TransferStatusDTO,
    response_model_exclude_none=True,
)
async def transfer_status(
    request_id: str, registry: StatusRegistryDep, claims: CurrentUserDep, access: RequestAccessDep
):
    """The transfer's owner or a read:admin caller; 404 for anyone else."""
    await ensure_may_follow(access, "transfer", request_id, claims)
    resolved = await registry.get(request_id)
    if resolved is None:
        return TransferStatusDTO(request_id=request_id, status="pending")
    return TransferStatusDTO(**resolved)


@router.websocket("/ws/transfer/{request_id}")
async def transfer_status_socket(
    websocket: WebSocket,
    request_id: str,
    registry: StatusRegistryDep,
    settings: SettingsDep,
    access: RequestAccessDep,
):
    """Opened with `?ticket=` from `POST /ws-tickets`, from an allowed Origin."""
    if not await admit_status_socket(websocket, "transfer", request_id, access, settings):
        return
    await websocket.accept()
    try:
        resolved = await registry.wait_for(
            request_id, timeout=settings.websocket_timeout_seconds
        )
        await websocket.send_json(
            resolved or {"request_id": request_id, "status": "pending"}
        )
    except (WebSocketDisconnect, RuntimeError):
        # The client went away while we were waiting. Starlette signals that
        # as a RuntimeError on send, not only as a WebSocketDisconnect.
        return
    finally:
        with suppress(RuntimeError):
            await websocket.close()
