"use client";

import { useState } from "react";
import { Dialog } from "@/components/ui/Dialog";
import { ErrorMessage } from "@/components/ui/ErrorMessage";
import { useCustomerDraft, type CustomerDraft } from "../hooks/use-customer-draft";
import { CustomerForm } from "./CustomerForm";
import type { Customer } from "../types";

export type { CustomerDraft } from "../hooks/use-customer-draft";

interface Props {
  title: string;
  /** Prefilled for edit, empty for create. */
  initialDraft?: CustomerDraft;
  onClose: () => void;
  onSaved: (customer: Customer) => void;
  /** The one thing that actually differs between create and edit — everything
   * else (validation, touched state, the Dialog chrome) is shared. */
  onSave: (draft: CustomerDraft) => Promise<Customer>;
}

/**
 * The Dialog chrome every customer popup shares, whether it's creating or
 * editing. Field state and validation live in `useCustomerDraft`, so the
 * onboarding flow can reuse them outside a dialog. AddCustomerDialog is a thin
 * wrapper around this that only supplies what's actually different: the
 * title, the starting values, and which API call `onSave` makes.
 */
export function CustomerSaveDialog({ title, initialDraft, onClose, onSaved, onSave }: Props) {
  const { formProps, isValid, touchAll, trimmedDraft } = useCustomerDraft(initialDraft);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  async function handleAccept() {
    touchAll();
    if (!isValid || submitting) return;

    setSubmitting(true);
    setSubmitError(null);
    try {
      const customer = await onSave(trimmedDraft());
      onSaved(customer);
      onClose();
    } catch (error) {
      setSubmitError(error instanceof Error ? error.message : "Could not save the customer.");
      setSubmitting(false);
    }
  }

  return (
    <Dialog
      title={title}
      onClose={onClose}
      onAccept={handleAccept}
      acceptLabel={submitting ? "Saving…" : "Accept"}
      acceptDisabled={!isValid || submitting}
    >
      <CustomerForm {...formProps} />
      {submitError ? <ErrorMessage message={submitError} /> : null}
    </Dialog>
  );
}
