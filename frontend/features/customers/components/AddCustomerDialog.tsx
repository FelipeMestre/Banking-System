"use client";

import { createCustomer, toCreateCustomerBody } from "../api/create-customer";
import { CustomerSaveDialog } from "./CustomerSaveDialog";
import type { Customer } from "../types";

interface Props {
  onClose: () => void;
  onCreated: (customer: Customer) => void;
}

export function AddCustomerDialog({ onClose, onCreated }: Props) {
  return (
    <CustomerSaveDialog
      title="Add customer"
      onClose={onClose}
      onSaved={onCreated}
      onSave={(draft) => createCustomer(toCreateCustomerBody(draft))}
    />
  );
}
