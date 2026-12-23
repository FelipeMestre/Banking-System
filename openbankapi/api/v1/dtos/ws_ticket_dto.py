"""`POST /ws-tickets` — a one-time ticket to open one status websocket."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class WsTicketRequestDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    domain: Literal["transfer", "payment", "purchase"]
    request_id: str = Field(min_length=1, max_length=64)


class WsTicketDTO(BaseModel):
    ticket: str
