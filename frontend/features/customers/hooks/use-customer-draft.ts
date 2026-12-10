"use client";

import { useState } from "react";
import {
  validateDateOfBirth,
  validateIdentificationNumber,
  validateMinimumAge,
  validatePersonName,
} from "../schemas/customer-fields";
import type { CustomerFormProps } from "../components/CustomerForm";

export interface CustomerDraft {
  identificationNumber: string;
  firstName: string;
  lastName: string;
  dateOfBirth: string;
  gender: string;
}

type Field = "identificationNumber" | "firstName" | "lastName" | "dateOfBirth";

export const EMPTY_CUSTOMER_DRAFT: CustomerDraft = {
  identificationNumber: "",
  firstName: "",
  lastName: "",
  dateOfBirth: "",
  gender: "",
};

const UNTOUCHED: Record<Field, boolean> = {
  identificationNumber: false,
  firstName: false,
  lastName: false,
  dateOfBirth: false,
};

/**
 * Customer field state, validation and touched tracking, shared by every
 * place that edits a customer (the create/edit dialogs and onboarding).
 * `formProps` spreads straight into `CustomerForm`; errors only show once a
 * field has been touched, so an empty form doesn't open already complaining.
 */
export function useCustomerDraft(
  initialDraft: CustomerDraft = EMPTY_CUSTOMER_DRAFT,
  /** Set for flows with an age requirement, e.g. self-service sign-up (18). */
  { minimumAge }: { minimumAge?: number } = {},
) {
  const [draft, setDraft] = useState<CustomerDraft>(initialDraft);
  const [touched, setTouched] = useState<Record<Field, boolean>>(UNTOUCHED);

  const errors = {
    identificationNumber: validateIdentificationNumber(draft.identificationNumber),
    firstName: validatePersonName(draft.firstName, "First name"),
    lastName: validatePersonName(draft.lastName, "Last name"),
    dateOfBirth:
      validateDateOfBirth(draft.dateOfBirth) ??
      (minimumAge === undefined ? null : validateMinimumAge(draft.dateOfBirth, minimumAge)),
  };
  const isValid = Object.values(errors).every((error) => error === null);

  function update(field: keyof CustomerDraft) {
    return (value: string) => setDraft((prev) => ({ ...prev, [field]: value }));
  }

  const formProps: CustomerFormProps = {
    ...draft,
    onIdentificationNumberChange: update("identificationNumber"),
    onFirstNameChange: update("firstName"),
    onLastNameChange: update("lastName"),
    onDateOfBirthChange: update("dateOfBirth"),
    onGenderChange: update("gender"),
    onFieldBlur: (field) => setTouched((prev) => ({ ...prev, [field]: true })),
    errors: {
      identificationNumber: touched.identificationNumber ? errors.identificationNumber : null,
      firstName: touched.firstName ? errors.firstName : null,
      lastName: touched.lastName ? errors.lastName : null,
      dateOfBirth: touched.dateOfBirth ? errors.dateOfBirth : null,
    },
  };

  return {
    formProps,
    isValid,
    /** Reveal every field's error, e.g. when the user tries to submit. */
    touchAll: () =>
      setTouched({ identificationNumber: true, firstName: true, lastName: true, dateOfBirth: true }),
    /** The draft with free-text fields trimmed, ready to send. */
    trimmedDraft: (): CustomerDraft => ({
      ...draft,
      identificationNumber: draft.identificationNumber.trim(),
      firstName: draft.firstName.trim(),
      lastName: draft.lastName.trim(),
    }),
  };
}
