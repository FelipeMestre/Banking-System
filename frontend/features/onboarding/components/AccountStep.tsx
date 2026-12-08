"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { ErrorMessage } from "@/components/ui/ErrorMessage";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import {
  ACCOUNT_CURRENCIES,
  createAccountForCustomer,
  type Account,
  type AccountCurrency,
} from "@/features/accounts";
import type { Customer } from "@/features/customers";
import { useStepSubmission } from "../hooks/use-step-submission";

/** Step 2 — opens the customer's first account; it will pay for the card. */
export function AccountStep({ customer, onOpened }: { customer: Customer; onOpened: (account: Account) => void }) {
  const [currency, setCurrency] = useState<AccountCurrency>("USD");
  const { pending, error, run } = useStepSubmission("Could not open the account.");

  function submit(event: React.FormEvent) {
    event.preventDefault();
    void run(async () => onOpened(await createAccountForCustomer({ customerId: customer.id, currency })));
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-ds-4">
      <p className="m-0">
        Customer <strong>{`${customer.first_name} ${customer.last_name}`}</strong> created.
      </p>
      <div className="field max-w-60">
        <Label htmlFor="onboarding-currency">Currency</Label>
        <Select value={currency} onValueChange={(value) => setCurrency(value as AccountCurrency)}>
          <SelectTrigger id="onboarding-currency" className="w-full">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {ACCOUNT_CURRENCIES.map((code) => (
              <SelectItem key={code} value={code}>
                {code}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      {error ? <ErrorMessage message={error} /> : null}
      <Button type="submit" className="w-fit" disabled={pending}>
        {pending ? "Opening account…" : "Open account"}
      </Button>
    </form>
  );
}
