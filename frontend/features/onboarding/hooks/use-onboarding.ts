"use client";

import { useReducer } from "react";
import type { Account } from "@/features/accounts";
import type { IssueCardAccountResponse } from "@/features/card-account-admin";
import type { Customer } from "@/features/customers";

/**
 * Where an onboarding stands. Each step's result is a real, committed record
 * (the backend has no cross-request transaction), so a step only advances
 * once its own request succeeded and a failed step is retried on its own:
 * the customer created in step 1 is never created twice.
 */
export type OnboardingState =
  | { step: "customer" }
  | { step: "account"; customer: Customer }
  | { step: "card"; customer: Customer; account: Account }
  | { step: "done"; customer: Customer; account: Account; issued: IssueCardAccountResponse };

export type OnboardingStep = OnboardingState["step"];

type Action =
  | { type: "customerCreated"; customer: Customer }
  | { type: "accountOpened"; account: Account }
  | { type: "cardIssued"; issued: IssueCardAccountResponse }
  | { type: "restart" };

function reduce(state: OnboardingState, action: Action): OnboardingState {
  switch (action.type) {
    case "customerCreated":
      return state.step === "customer" ? { step: "account", customer: action.customer } : state;
    case "accountOpened":
      return state.step === "account" ? { ...state, step: "card", account: action.account } : state;
    case "cardIssued":
      return state.step === "card" ? { ...state, step: "done", issued: action.issued } : state;
    case "restart":
      return { step: "customer" };
  }
}

export function useOnboarding() {
  const [state, dispatch] = useReducer(reduce, { step: "customer" });
  return {
    state,
    customerCreated: (customer: Customer) => dispatch({ type: "customerCreated", customer }),
    accountOpened: (account: Account) => dispatch({ type: "accountOpened", account }),
    cardIssued: (issued: IssueCardAccountResponse) => dispatch({ type: "cardIssued", issued }),
    restart: () => dispatch({ type: "restart" }),
  };
}
