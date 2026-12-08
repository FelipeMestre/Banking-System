"""Response DTO for `POST /onboarding/me`. The request reuses the
`/accounts/me` DTOs (`first_account_dto.py`): same KYC rules, no client-set
currency or credit limit."""
from __future__ import annotations

from typing import List

from pydantic import BaseModel

from .account_dto import AccountResponseDTO
from .card_account_dto import CardAccountResponseDTO
from .card_dto import CardMaskedDTO
from .customer_dto import CustomerResponseDTO


class OnboardingResponseDTO(BaseModel):
    customer: CustomerResponseDTO
    accounts: List[AccountResponseDTO]
    card_account: CardAccountResponseDTO
    card: CardMaskedDTO
