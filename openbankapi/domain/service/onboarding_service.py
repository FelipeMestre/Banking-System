"""Self-service sign-up (`POST /onboarding/me`).

Plain domain object, composed in `config/dependencies.py`. It only
orchestrates services that already exist; every write they make goes through
the request's single `DbSession`, so the whole sign-up — customer, accounts,
card account, card and their outbox events — commits once or not at all.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Optional, Tuple

from ...infra.database.interfaces import IOutboxRepository
from ..events import card_account_issued
from ..model import Account, Card, CardAccount, Customer
from .account_service import AccountService
from .card_account_service import CardAccountService

# Every currency the app formats and converts; the card is paid in USD.
STARTER_CURRENCIES: Tuple[str, ...] = ("USD", "EUR", "GBP")
CARD_PAYING_CURRENCY = "USD"


@dataclass(frozen=True)
class SignUpKyc:
    identification_number: str
    first_name: str
    last_name: str
    date_of_birth: date
    gender: Optional[str] = None


@dataclass(frozen=True)
class OnboardingResult:
    customer: Customer
    accounts: Tuple[Account, ...]
    card_account: CardAccount
    card: Card


class OnboardingService:
    def __init__(
        self,
        account_service: AccountService,
        card_account_service: CardAccountService,
        outbox: IOutboxRepository,
        standard_credit_limit: Decimal,
    ):
        self._accounts = account_service
        self._card_accounts = card_account_service
        self._outbox = outbox
        self._standard_credit_limit = standard_credit_limit

    async def sign_up_new_identity(self, sub: str, kyc: SignUpKyc) -> OnboardingResult:
        customer = await self._accounts.ensure_customer_for_identity(
            sub,
            identification_number=kyc.identification_number,
            first_name=kyc.first_name,
            last_name=kyc.last_name,
            date_of_birth=kyc.date_of_birth,
            gender=kyc.gender,
        )
        return await self.onboard(customer)

    async def onboard(self, customer: Customer) -> OnboardingResult:
        """One account per starter currency plus a credit card with the
        standard limit. Raises `CustomerAlreadyHasAccountError` (409) before
        writing anything if the customer already has an account."""
        accounts = await self._accounts.open_first_accounts(customer, STARTER_CURRENCIES)
        paying_account = next(a for a in accounts if a.currency == CARD_PAYING_CURRENCY)
        card_account, card = await self._card_accounts.issue_card_account(
            customer_id=customer.id,
            paying_account_id=paying_account.id,
            credit_limit=self._standard_credit_limit,
        )
        await self._outbox.append(card_account_issued(card_account, card))
        return OnboardingResult(customer, tuple(accounts), card_account, card)
