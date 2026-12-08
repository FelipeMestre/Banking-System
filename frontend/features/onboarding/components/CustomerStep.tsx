"use client";

import { Button } from "@/components/ui/button";
import { ErrorMessage } from "@/components/ui/ErrorMessage";
import {
  CustomerForm,
  createCustomer,
  toCreateCustomerBody,
  useCustomerDraft,
  type Customer,
} from "@/features/customers";
import { useStepSubmission } from "../hooks/use-step-submission";

/** Step 1 — the same fields and validation as the Customers tab's dialog. */
export function CustomerStep({ onCreated }: { onCreated: (customer: Customer) => void }) {
  const { formProps, isValid, touchAll, trimmedDraft } = useCustomerDraft();
  const { pending, error, run } = useStepSubmission("Could not create the customer.");

  function submit(event: React.FormEvent) {
    event.preventDefault();
    touchAll();
    if (!isValid) return;
    void run(async () => onCreated(await createCustomer(toCreateCustomerBody(trimmedDraft()))));
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-ds-4" noValidate>
      <CustomerForm {...formProps} />
      {error ? <ErrorMessage message={error} /> : null}
      <Button type="submit" className="w-fit" disabled={!isValid || pending}>
        {pending ? "Creating customer…" : "Create customer"}
      </Button>
    </form>
  );
}
