import { ApiError, authorizedFetch, describeFailure, gatewayOrigin } from "@/lib/api/client";
import type { CustomerDraft } from "../hooks/use-customer-draft";
import type { Customer } from "../types";

export interface CreateCustomerBody {
  identification_number: string;
  first_name: string;
  last_name: string;
  date_of_birth: string;
  gender: string | null;
}

/** A form draft as the create body: an unanswered gender is sent as null. */
export function toCreateCustomerBody(draft: CustomerDraft): CreateCustomerBody {
  return {
    identification_number: draft.identificationNumber,
    first_name: draft.firstName,
    last_name: draft.lastName,
    date_of_birth: draft.dateOfBirth,
    gender: draft.gender.trim().length === 0 ? null : draft.gender,
  };
}

export async function createCustomer(body: CreateCustomerBody): Promise<Customer> {
  const response = await authorizedFetch(`${gatewayOrigin()}/customers`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    throw new ApiError(await describeFailure(response), response.status);
  }
  return (await response.json()) as Customer;
}
