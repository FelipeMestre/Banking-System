import { ApiError, authorizedFetch, describeFailure, gatewayOrigin } from "@/lib/api/client";
import type { RecipientPreview } from "../types";

/** Mirrors `RecipientDTO`: only what the form shows about someone else's account. */
interface RecipientResponse {
  account_number: string;
  currency: string;
  first_name: string;
  last_name: string;
}

function initialsOf(firstName: string, lastName: string): string {
  return `${firstName[0] ?? ""}${lastName[0] ?? ""}`.toUpperCase();
}

/**
 * Looks up a transfer recipient by account number (GET
 * /accounts/{n}/recipient): the currency, for the cross-currency warning, and
 * the holder's name to preview. Any signed-in customer may call it; the full
 * account and customer records stay admin-only. Returns null only for a real
 * 404 — "this account doesn't exist" — never for a network failure or any
 * other status, so the caller can't confuse "not found" with "something broke".
 */
export async function findRecipient(accountNumber: string): Promise<RecipientPreview | null> {
  const response = await authorizedFetch(
    `${gatewayOrigin()}/accounts/${encodeURIComponent(accountNumber)}/recipient`,
  );
  if (response.status === 404) return null;
  if (!response.ok) {
    throw new ApiError(await describeFailure(response), response.status);
  }
  const recipient = (await response.json()) as RecipientResponse;

  return {
    account_number: recipient.account_number,
    currency: recipient.currency,
    name: `${recipient.first_name} ${recipient.last_name}`,
    initials: initialsOf(recipient.first_name, recipient.last_name),
  };
}
