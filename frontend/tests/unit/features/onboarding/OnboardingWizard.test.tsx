import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/auth/usePermissions", () => ({
  usePermissions: vi.fn(),
}));

import { usePermissions } from "@/lib/auth/usePermissions";
import { OnboardingWizard } from "@/features/onboarding";
import * as customerApi from "@/features/customers/api/create-customer";
import * as accountApi from "@/features/accounts/api/create-account-for-customer";
import * as cardApi from "@/features/card-account-admin/api/issue-card-account";

const CUSTOMER = {
  id: "cust-1",
  identification_number: "ID-1",
  first_name: "Ada",
  last_name: "Lovelace",
  date_of_birth: "1990-01-01",
  gender: null,
  age: 36,
  active: true,
};

const ACCOUNT = {
  id: "acc-1",
  account_number: "1111222233334444",
  currency: "USD",
  customer_id: "cust-1",
  balance: 0,
  status: "active" as const,
};

const ISSUED = {
  card_account: {
    id: "ca-1",
    customer_id: "cust-1",
    paying_account_id: "acc-1",
    credit_limit: "2500.00",
    used_credit: 0,
    status: "active" as const,
  },
  card: {
    id: "card-1",
    card_account_id: "ca-1",
    card_number: "4000123412349876",
    expiration_date: "2031-12-31",
    status: "active" as const,
  },
};

function grant(hasWriteAdmin: boolean) {
  vi.mocked(usePermissions).mockReturnValue({
    hasReadAdmin: true,
    hasWriteAdmin,
    hasPermission: vi.fn(),
    permissions: [],
    claims: {},
    isLoading: false,
    isAuthenticated: true,
  } as unknown as ReturnType<typeof usePermissions>);
}

function fillCustomer() {
  fireEvent.change(screen.getByLabelText("Identification Number"), { target: { value: "ID-1" } });
  fireEvent.change(screen.getByLabelText("First Name"), { target: { value: "Ada" } });
  fireEvent.change(screen.getByLabelText("Last Name"), { target: { value: "Lovelace" } });
  fireEvent.change(screen.getByLabelText("Date of Birth"), { target: { value: "1990-01-01" } });
}

async function completeCustomerStep() {
  fillCustomer();
  fireEvent.click(screen.getByRole("button", { name: "Create customer" }));
  await screen.findByRole("button", { name: "Open account" });
}

async function completeAccountStep() {
  fireEvent.click(screen.getByRole("button", { name: "Open account" }));
  await screen.findByRole("button", { name: "Issue credit card" });
}

describe("OnboardingWizard", () => {
  beforeEach(() => {
    grant(true);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("creates the customer, opens their account and issues a card paid from it", async () => {
    const createCustomer = vi.spyOn(customerApi, "createCustomer").mockResolvedValue(CUSTOMER);
    const openAccount = vi.spyOn(accountApi, "createAccountForCustomer").mockResolvedValue(ACCOUNT);
    const issueCard = vi.spyOn(cardApi, "issueCardAccount").mockResolvedValue(ISSUED);
    render(<OnboardingWizard />);

    await completeCustomerStep();
    expect(createCustomer).toHaveBeenCalledWith({
      identification_number: "ID-1",
      first_name: "Ada",
      last_name: "Lovelace",
      date_of_birth: "1990-01-01",
      gender: null,
    });
    expect(screen.getByText(/Ada Lovelace/)).toBeInTheDocument();

    await completeAccountStep();
    expect(openAccount).toHaveBeenCalledWith({ customerId: "cust-1", currency: "USD" });

    fireEvent.change(screen.getByLabelText("Credit limit"), { target: { value: "2500.00" } });
    fireEvent.click(screen.getByRole("button", { name: "Issue credit card" }));

    const summary = await screen.findByRole("region", { name: "Onboarding complete" });
    expect(issueCard).toHaveBeenCalledWith({
      customer_id: "cust-1",
      paying_account_id: "acc-1",
      credit_limit: "2500.00",
    });
    expect(within(summary).getByText("Ada Lovelace")).toBeInTheDocument();
    expect(within(summary).getByText("1111-2222-3333-4444")).toBeInTheDocument();
    expect(within(summary).getByText("•••• 9876")).toBeInTheDocument();
    expect(within(summary).queryByText(/4000123412349876/)).not.toBeInTheDocument();
  });

  it("keeps Create customer disabled until the customer fields are valid", () => {
    render(<OnboardingWizard />);

    expect(screen.getByRole("button", { name: "Create customer" })).toBeDisabled();
    fillCustomer();
    expect(screen.getByRole("button", { name: "Create customer" })).toBeEnabled();
  });

  it("keeps Issue credit card disabled until the credit limit is a positive number", async () => {
    vi.spyOn(customerApi, "createCustomer").mockResolvedValue(CUSTOMER);
    vi.spyOn(accountApi, "createAccountForCustomer").mockResolvedValue(ACCOUNT);
    render(<OnboardingWizard />);
    await completeCustomerStep();
    await completeAccountStep();

    const issue = screen.getByRole("button", { name: "Issue credit card" });
    expect(issue).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Credit limit"), { target: { value: "-5" } });
    expect(issue).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Credit limit"), { target: { value: "1000" } });
    expect(issue).toBeEnabled();
  });

  it("retries only the failed step: a failed account never creates the customer twice", async () => {
    const createCustomer = vi.spyOn(customerApi, "createCustomer").mockResolvedValue(CUSTOMER);
    vi.spyOn(accountApi, "createAccountForCustomer")
      .mockRejectedValueOnce(new Error("Gateway unavailable"))
      .mockResolvedValueOnce(ACCOUNT);
    render(<OnboardingWizard />);
    await completeCustomerStep();

    fireEvent.click(screen.getByRole("button", { name: "Open account" }));
    expect(await screen.findByText("Gateway unavailable")).toBeInTheDocument();

    await completeAccountStep();
    expect(createCustomer).toHaveBeenCalledTimes(1);
  });

  it("starts over from an empty customer step after finishing", async () => {
    vi.spyOn(customerApi, "createCustomer").mockResolvedValue(CUSTOMER);
    vi.spyOn(accountApi, "createAccountForCustomer").mockResolvedValue(ACCOUNT);
    vi.spyOn(cardApi, "issueCardAccount").mockResolvedValue(ISSUED);
    render(<OnboardingWizard />);
    await completeCustomerStep();
    await completeAccountStep();
    fireEvent.change(screen.getByLabelText("Credit limit"), { target: { value: "2500.00" } });
    fireEvent.click(screen.getByRole("button", { name: "Issue credit card" }));
    await screen.findByRole("region", { name: "Onboarding complete" });

    fireEvent.click(screen.getByRole("button", { name: "Onboard another customer" }));

    await waitFor(() => expect(screen.getByLabelText("First Name")).toHaveValue(""));
    expect(screen.getByRole("button", { name: "Create customer" })).toBeDisabled();
  });

  it("explains that write:admin is required instead of showing the form", () => {
    grant(false);
    render(<OnboardingWizard />);

    expect(screen.getByText(/write:admin/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Create customer" })).not.toBeInTheDocument();
  });
});
