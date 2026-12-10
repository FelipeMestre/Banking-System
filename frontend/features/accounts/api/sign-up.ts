import { ApiError, authorizedFetch, describeFailure, gatewayOrigin } from "@/lib/api/client";
import type { FirstAccountKyc, SignUpResult } from "../types";

/**
 * Self-service sign-up (`POST /onboarding/me`): one atomic request creates the
 * caller's customer (when their identity is new), an account in each starter
 * currency and a credit card. The credit limit is the server's standard one;
 * nothing here can request a different limit or currency.
 *
 * `kyc` is only needed for a never-before-seen identity; an already-linked
 * caller sends no body.
 */
export async function signUp(kyc?: FirstAccountKyc): Promise<SignUpResult> {
  const response = await authorizedFetch(`${gatewayOrigin()}/onboarding/me`, {
    method: "POST",
    headers: kyc ? { "Content-Type": "application/json" } : undefined,
    body: kyc ? JSON.stringify(kyc) : undefined,
  });
  if (response.status === 422) {
    // The gateway's generic 422 text talks about transfers; here it can only be the KYC fields.
    throw new ApiError("Some of your details were not accepted. Check them and try again.", 422);
  }
  if (!response.ok) {
    throw new ApiError(await describeFailure(response), response.status);
  }
  return (await response.json()) as SignUpResult;
}
