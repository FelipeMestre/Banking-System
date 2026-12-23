"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { ErrorMessage } from "@/components/ui/ErrorMessage";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import type { Account } from "@/features/accounts";
import { issueCardAccount, isValidCreditLimit, type IssueCardAccountResponse } from "@/features/card-account-admin";
import type { Customer } from "@/features/customers";
import { formatAccountNumber } from "@/lib/money";
import { useStepSubmission } from "../hooks/use-step-submission";

/** Step 3 — issues the card account and its first card, paid from the
 * account opened in step 2 (no picker: there is exactly one). */
export function CreditCardStep({
  customer,
  account,
  onIssued,
}: {
  customer: Customer;
  account: Account;
  onIssued: (issued: IssueCardAccountResponse) => void;
}) {
  const [creditLimit, setCreditLimit] = useState("");
  const { pending, error, run } = useStepSubmission("Could not issue the credit card.");
  const canSubmit = isValidCreditLimit(creditLimit) && !pending;

  function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!canSubmit) return;
    void run(async () =>
      onIssued(
        await issueCardAccount({
          customer_id: customer.id,
          paying_account_id: account.id,
          credit_limit: creditLimit.trim(),
        }),
      ),
    );
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-ds-4">
      <p className="m-0">
        Account <strong>{formatAccountNumber(account.account_number)}</strong> ({account.currency}) opened. It will
        pay this card&apos;s statements.
      </p>
      <div className="field max-w-60">
        <Label htmlFor="onboarding-credit-limit">Credit limit</Label>
        <Input
          id="onboarding-credit-limit"
          value={creditLimit}
          onChange={(event) => setCreditLimit(event.target.value)}
          placeholder="e.g. 5000.00"
          inputMode="decimal"
          autoFocus
        />
      </div>
      {error ? <ErrorMessage message={error} /> : null}
      <Button type="submit" className="w-fit" disabled={!canSubmit}>
        {pending ? "Issuing card…" : "Issue credit card"}
      </Button>
    </form>
  );
}
