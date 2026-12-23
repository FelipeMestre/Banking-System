import { ApiError, authorizedFetch, describeFailure, gatewayOrigin } from "@/lib/api/client";
import type { Account, AccountCurrency } from "../types";

/** Admin `POST /accounts` (write:admin): opens an account for any customer.
 * The self-service counterpart is `createAccount` (`POST /accounts/me`). */
export async function createAccountForCustomer({
  customerId,
  currency,
}: {
  customerId: string;
  currency: AccountCurrency;
}): Promise<Account> {
  const response = await authorizedFetch(`${gatewayOrigin()}/accounts`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ customer_id: customerId, currency }),
  });
  if (!response.ok) {
    throw new ApiError(await describeFailure(response), response.status);
  }
  return (await response.json()) as Account;
}
