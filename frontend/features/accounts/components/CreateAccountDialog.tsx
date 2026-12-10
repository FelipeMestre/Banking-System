"use client";

import { useState } from "react";
import { Dialog } from "@/components/ui/Dialog";
import { ErrorMessage } from "@/components/ui/ErrorMessage";
import { CustomerForm, useCustomerDraft, type CustomerDraft } from "@/features/customers";
import { signUp } from "../api/sign-up";
import type { FirstAccountKyc, SignUpResult } from "../types";

/** The backend's sign-up rule (`FirstAccountKycDTO`). */
const MINIMUM_SIGN_UP_AGE = 18;

interface Props {
  onClose: () => void;
  onSuccess: (result: SignUpResult) => void;
  /** True only when the caller's Auth0 identity has no linked Customer yet
   * (the "no customer linked" signal from `HomeDashboard`) — in that case the
   * dialog also collects the KYC fields `POST /onboarding/me` needs to auto-link
   * the identity. False (the default) covers the already-linked, zero-accounts
   * case, unchanged from the original shipped behavior. */
  requiresKyc?: boolean;
}

function toKyc(draft: CustomerDraft): FirstAccountKyc {
  return {
    identification_number: draft.identificationNumber,
    first_name: draft.firstName,
    last_name: draft.lastName,
    date_of_birth: draft.dateOfBirth,
    ...(draft.gender ? { gender: draft.gender } : {}),
  };
}

/**
 * Terms & Conditions gate in front of the sign-up (`POST /onboarding/me`):
 * one atomic request opens an account per currency and issues a credit card.
 * The card's limit is the bank's standard one and is deliberately not shown
 * here. Decline closes with no request at all (spec — Decline has no side
 * effects); Accept is the only path that calls `signUp`.
 *
 * When `requiresKyc` is true, the identity fields use the same form and
 * validation as the admin customer dialogs, plus the 18+ sign-up rule, so a
 * value the backend would reject is explained field by field before any
 * request. The backend stays the source of truth.
 */
export function CreateAccountDialog({ onClose, onSuccess, requiresKyc = false }: Props) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { formProps, isValid, touchAll, trimmedDraft } = useCustomerDraft(undefined, {
    minimumAge: MINIMUM_SIGN_UP_AGE,
  });

  function handleAccept() {
    if (requiresKyc) {
      touchAll();
      if (!isValid) return;
    }
    setError(null);
    setPending(true);
    signUp(requiresKyc ? toKyc(trimmedDraft()) : undefined)
      .then((result) => {
        onSuccess(result);
      })
      .catch((caught: unknown) => {
        setPending(false);
        setError(caught instanceof Error ? caught.message : "Could not open your accounts.");
      });
  }

  const acceptDisabled = pending || (requiresKyc && !isValid);

  return (
    <Dialog
      title="Terms and Conditions"
      onClose={onClose}
      onAccept={handleAccept}
      acceptLabel="Accept and open accounts"
      cancelLabel="Decline"
      acceptDisabled={acceptDisabled}
    >
      <div className="flex flex-col gap-ds-3">
        {requiresKyc ? <CustomerForm {...formProps} /> : null}
        <p className="m-0">
          You will get an account in each of USD, EUR and GBP, and a credit card paid from your
          USD account. By continuing, you agree to the deposit agreement, the card agreement and
          the fee schedule, and you confirm that your identity has already been verified with us.
        </p>
        <p className="m-0">
          An account left with a zero balance may be closed after a period of inactivity.
        </p>
        {error ? <ErrorMessage message={error} /> : null}
      </div>
    </Dialog>
  );
}
