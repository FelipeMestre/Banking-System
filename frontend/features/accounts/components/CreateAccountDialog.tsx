"use client";

import { useState } from "react";
import { Dialog } from "@/components/ui/Dialog";
import { ErrorMessage } from "@/components/ui/ErrorMessage";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { signUp } from "../api/sign-up";
import type { FirstAccountKyc, SignUpResult } from "../types";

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

type KycForm = {
  identification_number: string;
  first_name: string;
  last_name: string;
  date_of_birth: string;
};

const EMPTY_KYC_FORM: KycForm = {
  identification_number: "",
  first_name: "",
  last_name: "",
  date_of_birth: "",
};

function isKycFormComplete(form: KycForm): boolean {
  return Object.values(form).every((value) => value.trim().length > 0);
}

/**
 * Terms & Conditions gate in front of the sign-up (`POST /onboarding/me`):
 * one atomic request opens an account per currency and issues a credit card.
 * The card's limit is the bank's standard one and is deliberately not shown
 * here. Decline closes with no request at all (spec — Decline has no side
 * effects); Accept is the only path that calls `signUp`. A failure (e.g. a concurrent-request
 * 409) shows inline and never retries automatically or throws past this
 * component (spec — creation fails with 409 due to a race).
 *
 * When `requiresKyc` is true, the required identity fields render above the
 * T&C copy and Accept stays disabled until every one of them is filled
 * client-side (a final 422 is still possible — the backend is the source of
 * truth — this is only a fast, local check).
 */
export function CreateAccountDialog({ onClose, onSuccess, requiresKyc = false }: Props) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [kycForm, setKycForm] = useState<KycForm>(EMPTY_KYC_FORM);

  function handleAccept() {
    setError(null);
    setPending(true);
    const kyc: FirstAccountKyc | undefined = requiresKyc ? { ...kycForm } : undefined;
    signUp(kyc)
      .then((result) => {
        onSuccess(result);
      })
      .catch((caught: unknown) => {
        setPending(false);
        setError(caught instanceof Error ? caught.message : "Could not open your accounts.");
      });
  }

  function updateField(field: keyof KycForm) {
    return (event: React.ChangeEvent<HTMLInputElement>) => {
      setKycForm((current) => ({ ...current, [field]: event.target.value }));
    };
  }

  const acceptDisabled = pending || (requiresKyc && !isKycFormComplete(kycForm));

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
        {requiresKyc ? (
          <div className="flex flex-col gap-ds-3">
            <div className="field">
              <Label htmlFor="kyc-identification-number">Identification number</Label>
              <Input
                id="kyc-identification-number"
                value={kycForm.identification_number}
                onChange={updateField("identification_number")}
                autoComplete="off"
                autoFocus
              />
            </div>
            <div className="field">
              <Label htmlFor="kyc-first-name">First name</Label>
              <Input id="kyc-first-name" value={kycForm.first_name} onChange={updateField("first_name")} />
            </div>
            <div className="field">
              <Label htmlFor="kyc-last-name">Last name</Label>
              <Input id="kyc-last-name" value={kycForm.last_name} onChange={updateField("last_name")} />
            </div>
            <div className="field">
              <Label htmlFor="kyc-date-of-birth">Date of birth</Label>
              <Input
                id="kyc-date-of-birth"
                type="date"
                value={kycForm.date_of_birth}
                onChange={updateField("date_of_birth")}
              />
            </div>
          </div>
        ) : null}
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
