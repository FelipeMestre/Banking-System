"""`POST /onboarding/me` — self-service sign-up in one atomic request.

Same identity rules as `POST /accounts/me`: an already-linked identity is
onboarded and any KYC body is ignored; a never-seen identity must send KYC,
re-validated against the strict `FirstAccountKycDTO` (422, adults only). The
credit limit is never read from the client: it is the server's standard limit.
"""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError

from openbankapi.api.v1.dtos.account_dto import AccountResponseDTO
from openbankapi.api.v1.dtos.card_account_dto import CardAccountResponseDTO
from openbankapi.api.v1.dtos.card_dto import CardMaskedDTO
from openbankapi.api.v1.dtos.customer_dto import CustomerResponseDTO
from openbankapi.api.v1.dtos.first_account_dto import FirstAccountCreateDTO, FirstAccountKycDTO
from openbankapi.api.v1.dtos.onboarding_dto import OnboardingResponseDTO
from openbankapi.config.dependencies import CurrentUserDep, CustomerRepositoryDep, OnboardingServiceDep
from openbankapi.domain.service.onboarding_service import OnboardingResult, SignUpKyc

router = APIRouter(prefix="/onboarding", tags=["onboarding"])


def _response(result: OnboardingResult) -> OnboardingResponseDTO:
    return OnboardingResponseDTO(
        customer=CustomerResponseDTO.model_validate(result.customer),
        accounts=[AccountResponseDTO.model_validate(a) for a in result.accounts],
        card_account=CardAccountResponseDTO.model_validate(result.card_account),
        card=CardMaskedDTO.model_validate(result.card),
    )


@router.post(
    "/me",
    status_code=201,
    summary="Sign up: customer, an account per currency and a credit card",
    description=(
        "Creates the caller's customer (if their identity is new), one account in each "
        "starter currency and a credit card with the standard limit, paid from the USD "
        "account — all in one transaction. 409 if the customer already has an account."
    ),
)
async def sign_up(
    claims: CurrentUserDep,
    service: OnboardingServiceDep,
    customer_repository: CustomerRepositoryDep,
    body: FirstAccountCreateDTO = FirstAccountCreateDTO(),
) -> OnboardingResponseDTO:
    sub = claims.get("sub", "")
    customer = await customer_repository.get_by_auth0_sub(sub)
    if customer is not None:
        return _response(await service.onboard(customer))

    try:
        kyc = FirstAccountKycDTO.model_validate(body.model_dump())
    except ValidationError as error:
        # include_context=False: `ctx` can hold the raw validator exception,
        # which is not JSON-serializable (same as POST /accounts/me).
        raise RequestValidationError(error.errors(include_url=False, include_context=False)) from error

    return _response(
        await service.sign_up_new_identity(
            sub,
            SignUpKyc(
                identification_number=kyc.identification_number,
                first_name=kyc.first_name,
                last_name=kyc.last_name,
                date_of_birth=kyc.date_of_birth,
                gender=kyc.gender,
            ),
        )
    )
