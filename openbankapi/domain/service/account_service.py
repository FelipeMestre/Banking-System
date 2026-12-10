"""Account creation orchestration (spec §3.5, §8.2).

Plain domain object: no FastAPI, no Depends, no import from `api` or `infra`
beyond the ports it needs. Per the architecture doc, the domain layer must
never depend on any other layer — its Dep wiring lives in
`config/dependencies.py`, not here.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional, Sequence
from uuid import UUID

from ...config import Settings
from ...infra.database.interfaces import IAccountRepository, ICustomerRepository, IOutboxRepository
from ...infra.kafka.interfaces.event_publisher import IEventPublisher
from ..events import LifecycleEventType, account_event, customer_event
from ..exceptions import CustomerAlreadyHasAccountError
from ..model import Account, Customer


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class AccountService:
    def __init__(
        self,
        settings: Settings,
        repository: IAccountRepository,
        publisher: IEventPublisher,
        customer_repository: Optional[ICustomerRepository] = None,
        outbox: Optional[IOutboxRepository] = None,
    ):
        self._settings = settings
        self._repository = repository
        self._publisher = publisher
        self._customer_repository = customer_repository
        self._outbox = outbox

    async def open_first_account(self, customer: Customer) -> Account:
        """Self-service creation for a customer with zero existing accounts.

        Lock-then-check-then-insert, all inside the request's single shared
        transaction (spec: concurrent duplicate requests must not both
        succeed). The lock is acquired first so the guard check below can
        never race with another request for the same customer.
        """
        return (await self.open_first_accounts(customer, ("USD",)))[0]

    async def open_first_accounts(self, customer: Customer, currencies: Sequence[str]) -> List[Account]:
        """Open a customer's first accounts, one per currency, in order.

        Lock-then-check-then-insert, all inside the request's single shared
        transaction: two concurrent requests for the same customer cannot
        both pass the zero-accounts guard.
        """
        await self._repository.lock_customer_for_account_creation(customer.id)
        if await self._repository.has_any_account_for_customer(customer.id):
            raise CustomerAlreadyHasAccountError(customer.id)
        return [await self.open_account(currency=currency, customer_id=customer.id) for currency in currencies]

    async def open_first_account_for_identity(
        self,
        sub: str,
        *,
        identification_number: str,
        first_name: str,
        last_name: str,
        date_of_birth: date,
        gender: Optional[str] = None,
    ) -> Account:
        """Auto-link a never-before-seen Auth0 identity and open its first account.

        The caller (the router) has already validated the KYC fields against
        the strict `FirstAccountKycDTO` — this method stays a plain domain
        object with no knowledge of Pydantic or the API layer, per this
        codebase's layering rule (the domain never imports from `api`).

        Lock-then-recheck-then-insert, mirroring `open_first_account`'s own
        ordering: the identity-keyed advisory lock is acquired before the
        post-lock re-check, so two concurrent requests for the same
        never-before-seen `sub` cannot both create a `Customer`. The
        `UNIQUE(auth0_sub)` constraint (translated to `DuplicateError` -> 409
        by `errors.py`) remains the final line of defense if the lock is ever
        bypassed or a genuine race lands between the re-check and the insert.
        """
        customer = await self.ensure_customer_for_identity(
            sub,
            identification_number=identification_number,
            first_name=first_name,
            last_name=last_name,
            date_of_birth=date_of_birth,
            gender=gender,
        )
        return await self.open_first_account(customer)

    async def ensure_customer_for_identity(
        self,
        sub: str,
        *,
        identification_number: str,
        first_name: str,
        last_name: str,
        date_of_birth: date,
        gender: Optional[str] = None,
    ) -> Customer:
        """The Customer linked to `sub`, created (with `customer_created` in
        the outbox) if this identity has never been seen.

        The identity-keyed advisory lock is taken before the re-check, so two
        concurrent requests for the same new `sub` cannot both create one;
        `UNIQUE(auth0_sub)` remains the last line of defense.
        """
        assert self._customer_repository is not None, (
            "AccountService needs a customer_repository to resolve an identity"
        )
        customer = await self._customer_repository.get_by_auth0_sub(sub)
        if customer is not None:
            return customer

        await self._repository.lock_identity_for_account_creation(sub)
        customer = await self._customer_repository.get_by_auth0_sub(sub)
        if customer is None:
            customer = await self._customer_repository.create(
                identification_number=identification_number,
                first_name=first_name,
                last_name=last_name,
                date_of_birth=date_of_birth,
                gender=gender,
                auth0_sub=sub,
            )
            await self._outbox_or_fail().append(
                customer_event(LifecycleEventType.CUSTOMER_CREATED, customer)
            )
        return customer

    async def open_account(self, *, currency: str, customer_id: UUID) -> Account:
        """Create the account row.

        No opening balance is written here, ever. A new account starts at 0 on
        both sides with no synchronisation needed: Postgres defaults `balance` to
        0, and Flink lazily initialises an account's keyed state to 0 the first
        time it sees any event for that key. They agree at t=0 for free.

        `account_opened` goes to the outbox in this same transaction, so the
        row and its event commit together or not at all.
        """
        account = await self._repository.create(currency=currency, customer_id=customer_id)
        await self._outbox_or_fail().append(account_event(LifecycleEventType.ACCOUNT_OPENED, account))
        return account

    def _outbox_or_fail(self) -> IOutboxRepository:
        # Fail fast: opening an account without its event would silently
        # break every downstream consumer.
        assert self._outbox is not None, "AccountService needs an outbox to write master data"
        return self._outbox

    def credit_opening_balance(
        self, account_number: str, amount: int, *, request_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Give an account a non-zero opening balance the event-sourced way.

        Never a direct UPDATE on `accounts.balance` (spec §3.5). The credit takes
        the same path as every other credit in the system: an `incoming_payment`
        on `account-events`, which Flink applies and then announces back through
        `account-balances`. The read model updates as a consequence, not as a
        separate write.

        `request_id` defaults to a fresh random one (the normal "first-ever
        opening balance" case). A caller reconciling Flink's keyed state back
        to an ALREADY-STORED Postgres balance — e.g. the seed script, after a
        restart that wiped Flink's state but not Postgres's, breaking the "they
        agree at t=0 for free" invariant `open_account` describes above — must
        pass a stable, deterministic one instead, so a harmless re-run recognises
        it as already-processed (`dedup_key`/`is_processed` in `domain.py`)
        instead of crediting the same amount twice.
        """
        event = {
            "type": "incoming_payment",
            "request_id": request_id or f"seed-{uuid.uuid4()}",
            "account_id": account_number,
            "amount": amount,
            "leg": "credit:seed",
            "ts": _now(),
        }
        self._publisher.publish(
            topic=self._settings.account_events_topic,
            key=account_number,
            value=event,
        )
        return event