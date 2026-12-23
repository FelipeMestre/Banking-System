import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CreditCardsPageScreen } from "@/features/credit-cards/components/CreditCardsPageScreen";
import * as customerModule from "@/features/credit-cards/api/get-current-customer";
import * as cardAccountsModule from "@/features/credit-cards/api/get-card-accounts";
import * as currentCycleModule from "@/features/credit-cards/api/get-current-cycle";
import * as movementsModule from "@/features/credit-cards/api/get-movements";
import * as statementsModule from "@/features/credit-cards/api/get-statements";
import * as payoffModule from "@/features/credit-cards/api/get-installment-payoff";
import * as requestPaymentModule from "@/features/credit-cards/api/request-payment";
import * as watchModule from "@/features/credit-cards/api/watch-payment-status";
import * as accountsModule from "@/features/accounts/api/get-accounts";
import type { CardAccountListItem } from "@/features/credit-cards/types";
import type { Page } from "@/lib/api/types";

const CARD_ACCOUNTS_PAGE: Page<CardAccountListItem> = {
  items: [
    {
      card_account: { id: "ca-1", customer_id: "cust-1", paying_account_id: "a1", credit_limit: "1500.00", status: "active", used_credit: 15000 },
      card: { id: "card-1", card_account_id: "ca-1", card_number: "•••• •••• •••• 1234", expiration_date: "2029-01-01", status: "active" },
    },
    {
      card_account: { id: "ca-2", customer_id: "cust-1", paying_account_id: "a1", credit_limit: "500.00", status: "active", used_credit: 0 },
      card: { id: "card-2", card_account_id: "ca-2", card_number: "•••• •••• •••• 5678", expiration_date: "2027-06-01", status: "active" },
    },
  ],
  total: 2, limit: 50, offset: 0,
};

describe("CreditCardsPageScreen", () => {
  beforeEach(() => {
    vi.spyOn(accountsModule, "getAccounts").mockResolvedValue({
      items: [
        { id: "a1", account_number: "1111222233334444", currency: "USD", customer_id: "cust-1", balance: 500000, status: "active" },
      ],
      total: 1, limit: 50, offset: 0,
    });
    vi.spyOn(currentCycleModule, "getCurrentCycle").mockResolvedValue({
      period_start: "2026-08-21",
      projected_period_end: "2026-09-20",
      overdue_from_previous_cycle: null,
      interest_on_overdue: null,
      new_purchases_this_cycle: "0.00",
      late_fees_this_cycle: "0.00",
      total_to_pay: "0.00",
      payable: true,
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows both of the customer's cards once loaded", async () => {
    vi.spyOn(customerModule, "getCurrentCustomer").mockResolvedValue({ id: "cust-1" });
    vi.spyOn(cardAccountsModule, "getCardAccounts").mockResolvedValue(CARD_ACCOUNTS_PAGE);
    vi.spyOn(movementsModule, "getMovements").mockResolvedValue({ items: [], total: 0, limit: 20, offset: 0 });
    vi.spyOn(statementsModule, "getStatements").mockResolvedValue([]);
    vi.spyOn(payoffModule, "getInstallmentPayoff").mockResolvedValue({
      card_account_id: "ca-1", payoff_amount: "0.00", currency: "USD",
    });

    render(<CreditCardsPageScreen />);

    expect(await screen.findByText("•••• •••• •••• 1234")).toBeInTheDocument();
    expect(screen.getByText("•••• •••• •••• 5678")).toBeInTheDocument();
    expect(await screen.findByText("$150.00")).toBeInTheDocument();
  });

  it("shows the overdue-from-previous-cycle balance and its interest as their own rows in the current cycle's movements list", async () => {
    vi.spyOn(customerModule, "getCurrentCustomer").mockResolvedValue({ id: "cust-1" });
    vi.spyOn(cardAccountsModule, "getCardAccounts").mockResolvedValue(CARD_ACCOUNTS_PAGE);
    vi.spyOn(currentCycleModule, "getCurrentCycle").mockResolvedValue({
      period_start: "2026-08-18",
      projected_period_end: "2026-09-17",
      overdue_from_previous_cycle: "48.21",
      interest_on_overdue: "0.96",
      new_purchases_this_cycle: "12.00",
      late_fees_this_cycle: "0.00",
      total_to_pay: "61.17",
      payable: true,
    });
    vi.spyOn(movementsModule, "getMovements").mockResolvedValue({
      items: [
        { id: "m1", movement_type: "purchase", amount: "12.00", currency: "USD", occurred_at: "2026-08-20T00:00:00Z", description: "Coffee" },
      ],
      total: 1, limit: 100, offset: 0,
    });
    vi.spyOn(statementsModule, "getStatements").mockResolvedValue([]);
    vi.spyOn(payoffModule, "getInstallmentPayoff").mockResolvedValue({
      card_account_id: "ca-1", payoff_amount: "0.00", currency: "USD",
    });

    render(<CreditCardsPageScreen />);

    // "Overdue from previous cycle" legitimately appears twice: once as the
    // summary card's field label, once as the movements row's own title —
    // scope to the movements container to assert the row specifically.
    const movementsContainer = await screen.findByTestId("movements-scroll-container");
    // The synthetic carried-forward rows come from the projection (resolves
    // first); the real "Coffee" purchase comes from a separate `getMovements`
    // fetch that only fires once the projection has loaded — so both need an
    // async query, not a synchronous one, or this flakes on timing.
    expect(await within(movementsContainer).findByText("Overdue from previous cycle")).toBeInTheDocument();
    expect(within(movementsContainer).getByText("Interest on overdue balance")).toBeInTheDocument();
    expect(within(movementsContainer).getByText("$48.21")).toBeInTheDocument();
    expect(within(movementsContainer).getByText("$0.96")).toBeInTheDocument();
    expect(await within(movementsContainer).findByText("Coffee")).toBeInTheDocument();
  });

  /**
   * `credit-card-monthly-batch-statements` deliberately supersedes the prior
   * phase's "Explicit Exclusion of Phase-4 Billing UI" decision — statement
   * data now belongs on this page. What remains permanently out of scope is
   * admin-only card *management* (issue/renew/block), which stays a
   * Phase-1 CRUD concern this customer-facing page never exposes.
   */
  it("still renders none of the admin-only card management actions", async () => {
    vi.spyOn(customerModule, "getCurrentCustomer").mockResolvedValue({ id: "cust-1" });
    vi.spyOn(cardAccountsModule, "getCardAccounts").mockResolvedValue(CARD_ACCOUNTS_PAGE);
    vi.spyOn(movementsModule, "getMovements").mockResolvedValue({ items: [], total: 0, limit: 20, offset: 0 });
    vi.spyOn(statementsModule, "getStatements").mockResolvedValue([]);
    vi.spyOn(payoffModule, "getInstallmentPayoff").mockResolvedValue({
      card_account_id: "ca-1", payoff_amount: "0.00", currency: "USD",
    });

    render(<CreditCardsPageScreen />);
    await screen.findByText("•••• •••• •••• 1234");

    for (const forbidden of [/renew card/i, /block card/i, /issue card/i, /coming soon/i]) {
      expect(screen.queryByText(forbidden)).not.toBeInTheDocument();
    }
  });

  it("refreshes the movements list once a payment settles, not on the intermediate approved verdict", async () => {
    vi.spyOn(customerModule, "getCurrentCustomer").mockResolvedValue({ id: "cust-1" });
    vi.spyOn(cardAccountsModule, "getCardAccounts").mockResolvedValue(CARD_ACCOUNTS_PAGE);
    vi.spyOn(movementsModule, "getMovements").mockResolvedValue({ items: [], total: 0, limit: 20, offset: 0 });
    vi.spyOn(statementsModule, "getStatements").mockResolvedValue([]);
    vi.spyOn(payoffModule, "getInstallmentPayoff").mockResolvedValue({
      card_account_id: "ca-1", payoff_amount: "0.00", currency: "USD",
    });
    vi.spyOn(requestPaymentModule, "requestPayment").mockResolvedValue({ request_id: "r1", status: "pending" });
    let deliverApproved: (() => void) | undefined;
    let deliverSettled: (() => void) | undefined;
    vi.spyOn(watchModule, "watchPaymentStatus").mockImplementation((_requestId, watcher) => {
      deliverApproved = () => watcher.onStatus({ request_id: "r1", status: "approved" });
      deliverSettled = () => watcher.onStatus({ request_id: "r1", status: "settled" });
      return () => {};
    });

    render(<CreditCardsPageScreen />);
    await screen.findByText("•••• •••• •••• 1234");
    await waitFor(() => expect(movementsModule.getMovements).toHaveBeenCalledTimes(1));

    fireEvent.click(screen.getByRole("button", { name: "Pay" }));
    await screen.findByLabelText("Pay from");
    fireEvent.change(screen.getByLabelText("Amount"), { target: { value: "100.00" } });
    fireEvent.click(screen.getByRole("button", { name: "Submit payment" }));
    await screen.findByText("pending");

    act(() => deliverApproved?.());
    await screen.findByText("approved");
    expect(movementsModule.getMovements).toHaveBeenCalledTimes(1);

    act(() => deliverSettled?.());

    await waitFor(() => expect(movementsModule.getMovements).toHaveBeenCalledTimes(2));
  });

  it("refreshes movements exactly once on settlement, with no artificial retry afterward", async () => {
    vi.useFakeTimers();
    try {
      vi.spyOn(customerModule, "getCurrentCustomer").mockResolvedValue({ id: "cust-1" });
      vi.spyOn(cardAccountsModule, "getCardAccounts").mockResolvedValue(CARD_ACCOUNTS_PAGE);
      vi.spyOn(movementsModule, "getMovements").mockResolvedValue({ items: [], total: 0, limit: 20, offset: 0 });
      vi.spyOn(statementsModule, "getStatements").mockResolvedValue([]);
      vi.spyOn(payoffModule, "getInstallmentPayoff").mockResolvedValue({
        card_account_id: "ca-1", payoff_amount: "0.00", currency: "USD",
      });
      vi.spyOn(requestPaymentModule, "requestPayment").mockResolvedValue({ request_id: "r1", status: "pending" });
      let deliverSettled: (() => void) | undefined;
      vi.spyOn(watchModule, "watchPaymentStatus").mockImplementation((_requestId, watcher) => {
        deliverSettled = () => watcher.onStatus({ request_id: "r1", status: "settled" });
        return () => {};
      });

      render(<CreditCardsPageScreen />);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      await vi.waitFor(() => expect(screen.getByText("•••• •••• •••• 1234")).toBeInTheDocument());
      await vi.waitFor(() => expect(movementsModule.getMovements).toHaveBeenCalledTimes(1));

      fireEvent.click(screen.getByRole("button", { name: "Pay" }));
      await vi.waitFor(() => expect(screen.getByLabelText("Pay from")).toBeInTheDocument());
      fireEvent.change(screen.getByLabelText("Amount"), { target: { value: "100.00" } });
      fireEvent.click(screen.getByRole("button", { name: "Submit payment" }));
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });

      act(() => deliverSettled?.());
      await vi.waitFor(() => expect(movementsModule.getMovements).toHaveBeenCalledTimes(2));

      await act(async () => {
        await vi.advanceTimersByTimeAsync(1500);
      });

      expect(movementsModule.getMovements).toHaveBeenCalledTimes(2);
    } finally {
      vi.useRealTimers();
    }
  });

  it("dual-refetches card-accounts on PayDialog settled: 2x immediate, 3x after 1500ms", async () => {
    vi.useFakeTimers();
    try {
      vi.spyOn(customerModule, "getCurrentCustomer").mockResolvedValue({ id: "cust-1" });
      const getCardAccountsSpy = vi.spyOn(cardAccountsModule, "getCardAccounts").mockResolvedValue(CARD_ACCOUNTS_PAGE);
      vi.spyOn(movementsModule, "getMovements").mockResolvedValue({ items: [], total: 0, limit: 20, offset: 0 });
      vi.spyOn(statementsModule, "getStatements").mockResolvedValue([]);
      vi.spyOn(payoffModule, "getInstallmentPayoff").mockResolvedValue({
        card_account_id: "ca-1", payoff_amount: "0.00", currency: "USD",
      });
      vi.spyOn(requestPaymentModule, "requestPayment").mockResolvedValue({ request_id: "r1", status: "pending" });
      let deliverSettled: (() => void) | undefined;
      vi.spyOn(watchModule, "watchPaymentStatus").mockImplementation((_requestId, watcher) => {
        deliverSettled = () => watcher.onStatus({ request_id: "r1", status: "settled" });
        return () => {};
      });

      render(<CreditCardsPageScreen />);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      await vi.waitFor(() => expect(screen.getByText("•••• •••• •••• 1234")).toBeInTheDocument());
      expect(getCardAccountsSpy).toHaveBeenCalledTimes(1);

      fireEvent.click(screen.getByRole("button", { name: "Pay" }));
      await vi.waitFor(() => expect(screen.getByLabelText("Pay from")).toBeInTheDocument());
      fireEvent.change(screen.getByLabelText("Amount"), { target: { value: "100.00" } });
      fireEvent.click(screen.getByRole("button", { name: "Submit payment" }));
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      act(() => deliverSettled?.());
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });

      expect(getCardAccountsSpy).toHaveBeenCalledTimes(2);

      await act(async () => {
        await vi.advanceTimersByTimeAsync(1500);
      });

      expect(getCardAccountsSpy).toHaveBeenCalledTimes(3);
    } finally {
      vi.useRealTimers();
    }
  });

  it("refreshes the current-cycle projection and statements exactly once on settlement", async () => {
    vi.useFakeTimers();
    try {
      vi.spyOn(customerModule, "getCurrentCustomer").mockResolvedValue({ id: "cust-1" });
      vi.spyOn(cardAccountsModule, "getCardAccounts").mockResolvedValue(CARD_ACCOUNTS_PAGE);
      vi.spyOn(movementsModule, "getMovements").mockResolvedValue({ items: [], total: 0, limit: 20, offset: 0 });
      const getStatementsSpy = vi.spyOn(statementsModule, "getStatements").mockResolvedValue([]);
      vi.spyOn(payoffModule, "getInstallmentPayoff").mockResolvedValue({
        card_account_id: "ca-1", payoff_amount: "0.00", currency: "USD",
      });
      const getCurrentCycleSpy = vi.spyOn(currentCycleModule, "getCurrentCycle").mockResolvedValue({
        period_start: "2026-08-21",
        projected_period_end: "2026-09-20",
        overdue_from_previous_cycle: null,
        interest_on_overdue: null,
        new_purchases_this_cycle: "0.00",
        late_fees_this_cycle: "0.00",
        total_to_pay: "0.00",
        payable: true,
      });
      vi.spyOn(requestPaymentModule, "requestPayment").mockResolvedValue({ request_id: "r1", status: "pending" });
      let deliverSettled: (() => void) | undefined;
      vi.spyOn(watchModule, "watchPaymentStatus").mockImplementation((_requestId, watcher) => {
        deliverSettled = () => watcher.onStatus({ request_id: "r1", status: "settled" });
        return () => {};
      });

      render(<CreditCardsPageScreen />);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      await vi.waitFor(() => expect(screen.getByText("•••• •••• •••• 1234")).toBeInTheDocument());
      const callsBeforePayment = getCurrentCycleSpy.mock.calls.length;
      expect(getStatementsSpy.mock.calls.length).toBe(callsBeforePayment);

      fireEvent.click(screen.getByRole("button", { name: "Pay" }));
      await vi.waitFor(() => expect(screen.getByLabelText("Pay from")).toBeInTheDocument());
      fireEvent.change(screen.getByLabelText("Amount"), { target: { value: "100.00" } });
      fireEvent.click(screen.getByRole("button", { name: "Submit payment" }));
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      act(() => deliverSettled?.());
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });

      const callsAfterSettlement = callsBeforePayment + 1;
      expect(getCurrentCycleSpy.mock.calls.length).toBe(callsAfterSettlement);
      expect(getStatementsSpy.mock.calls.length).toBe(callsAfterSettlement);

      await act(async () => {
        await vi.advanceTimersByTimeAsync(1500);
      });

      // No artificial retry: settlement is a durable-write confirmation, not a guess.
      expect(getCurrentCycleSpy.mock.calls.length).toBe(callsAfterSettlement);
      expect(getStatementsSpy.mock.calls.length).toBe(callsAfterSettlement);
    } finally {
      vi.useRealTimers();
    }
  });

  it("prevents card-accounts timer stacking on rapid second settled", async () => {
    vi.useFakeTimers();
    try {
      vi.spyOn(customerModule, "getCurrentCustomer").mockResolvedValue({ id: "cust-1" });
      const getCardAccountsSpy = vi.spyOn(cardAccountsModule, "getCardAccounts").mockResolvedValue(CARD_ACCOUNTS_PAGE);
      vi.spyOn(movementsModule, "getMovements").mockResolvedValue({ items: [], total: 0, limit: 20, offset: 0 });
      vi.spyOn(statementsModule, "getStatements").mockResolvedValue([]);
      vi.spyOn(payoffModule, "getInstallmentPayoff").mockResolvedValue({
        card_account_id: "ca-1", payoff_amount: "0.00", currency: "USD",
      });
      vi.spyOn(requestPaymentModule, "requestPayment").mockResolvedValue({ request_id: "r1", status: "pending" });
      let deliverSettled: (() => void) | undefined;
      vi.spyOn(watchModule, "watchPaymentStatus").mockImplementation((_requestId, watcher) => {
        deliverSettled = () => watcher.onStatus({ request_id: "r1", status: "settled" });
        return () => {};
      });

      render(<CreditCardsPageScreen />);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      await vi.waitFor(() => expect(screen.getByText("•••• •••• •••• 1234")).toBeInTheDocument());

      fireEvent.click(screen.getByRole("button", { name: "Pay" }));
      await vi.waitFor(() => expect(screen.getByLabelText("Pay from")).toBeInTheDocument());
      fireEvent.change(screen.getByLabelText("Amount"), { target: { value: "100.00" } });
      fireEvent.click(screen.getByRole("button", { name: "Submit payment" }));
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      act(() => deliverSettled?.());
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      expect(getCardAccountsSpy).toHaveBeenCalledTimes(2);

      await act(async () => {
        await vi.advanceTimersByTimeAsync(700);
      });
      expect(getCardAccountsSpy).toHaveBeenCalledTimes(2);
      act(() => deliverSettled?.());
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      expect(getCardAccountsSpy).toHaveBeenCalledTimes(3);

      await act(async () => {
        await vi.advanceTimersByTimeAsync(1500);
      });
      expect(getCardAccountsSpy).toHaveBeenCalledTimes(4);
    } finally {
      vi.useRealTimers();
    }
  });

  it("clears pending card-accounts timer on unmount", async () => {
    vi.useFakeTimers();
    try {
      vi.spyOn(customerModule, "getCurrentCustomer").mockResolvedValue({ id: "cust-1" });
      const getCardAccountsSpy = vi.spyOn(cardAccountsModule, "getCardAccounts").mockResolvedValue(CARD_ACCOUNTS_PAGE);
      vi.spyOn(movementsModule, "getMovements").mockResolvedValue({ items: [], total: 0, limit: 20, offset: 0 });
      vi.spyOn(statementsModule, "getStatements").mockResolvedValue([]);
      vi.spyOn(payoffModule, "getInstallmentPayoff").mockResolvedValue({
        card_account_id: "ca-1", payoff_amount: "0.00", currency: "USD",
      });
      vi.spyOn(requestPaymentModule, "requestPayment").mockResolvedValue({ request_id: "r1", status: "pending" });
      let deliverSettled: (() => void) | undefined;
      vi.spyOn(watchModule, "watchPaymentStatus").mockImplementation((_requestId, watcher) => {
        deliverSettled = () => watcher.onStatus({ request_id: "r1", status: "settled" });
        return () => {};
      });

      const { unmount } = render(<CreditCardsPageScreen />);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      await vi.waitFor(() => expect(screen.getByText("•••• •••• •••• 1234")).toBeInTheDocument());

      fireEvent.click(screen.getByRole("button", { name: "Pay" }));
      await vi.waitFor(() => expect(screen.getByLabelText("Pay from")).toBeInTheDocument());
      fireEvent.change(screen.getByLabelText("Amount"), { target: { value: "100.00" } });
      fireEvent.click(screen.getByRole("button", { name: "Submit payment" }));
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      act(() => deliverSettled?.());
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      expect(getCardAccountsSpy).toHaveBeenCalledTimes(2);

      unmount();
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1500);
      });
      expect(getCardAccountsSpy).toHaveBeenCalledTimes(2);
    } finally {
      vi.useRealTimers();
    }
  });

  it("keeps display at last used_credit until refetch and never does optimistic subtraction", async () => {
    vi.useFakeTimers();
    try {
      vi.spyOn(customerModule, "getCurrentCustomer").mockResolvedValue({ id: "cust-1" });
      vi.spyOn(cardAccountsModule, "getCardAccounts").mockResolvedValue(CARD_ACCOUNTS_PAGE);
      vi.spyOn(movementsModule, "getMovements").mockResolvedValue({ items: [], total: 0, limit: 20, offset: 0 });
      vi.spyOn(statementsModule, "getStatements").mockResolvedValue([]);
      vi.spyOn(payoffModule, "getInstallmentPayoff").mockResolvedValue({
        card_account_id: "ca-1", payoff_amount: "0.00", currency: "USD",
      });
      vi.spyOn(requestPaymentModule, "requestPayment").mockResolvedValue({ request_id: "r1", status: "pending" });
      let deliverApproved: (() => void) | undefined;
      vi.spyOn(watchModule, "watchPaymentStatus").mockImplementation((_requestId, watcher) => {
        deliverApproved = () => watcher.onStatus({ request_id: "r1", status: "approved" });
        return () => {};
      });

      render(<CreditCardsPageScreen />);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      await vi.waitFor(() => expect(screen.getByText("$150.00")).toBeInTheDocument());

      fireEvent.click(screen.getByRole("button", { name: "Pay" }));
      await vi.waitFor(() => expect(screen.getByLabelText("Pay from")).toBeInTheDocument());
      fireEvent.change(screen.getByLabelText("Amount"), { target: { value: "50.00" } });
      fireEvent.click(screen.getByRole("button", { name: "Submit payment" }));
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      act(() => deliverApproved?.());
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });

      expect(screen.getByText("$150.00")).toBeInTheDocument();
      expect(screen.queryByText("$100.00")).not.toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("renders the movements list inside a fixed-height scroll container, not an unbounded page-growing list", async () => {
    vi.spyOn(customerModule, "getCurrentCustomer").mockResolvedValue({ id: "cust-1" });
    vi.spyOn(cardAccountsModule, "getCardAccounts").mockResolvedValue(CARD_ACCOUNTS_PAGE);
    vi.spyOn(movementsModule, "getMovements").mockResolvedValue({ items: [], total: 0, limit: 20, offset: 0 });
    vi.spyOn(statementsModule, "getStatements").mockResolvedValue([]);
    vi.spyOn(payoffModule, "getInstallmentPayoff").mockResolvedValue({
      card_account_id: "ca-1", payoff_amount: "0.00", currency: "USD",
    });

    render(<CreditCardsPageScreen />);
    await screen.findByText("•••• •••• •••• 1234");

    const container = screen.getByTestId("movements-scroll-container");
    expect(container.className).toContain("overflow-y-auto");
    expect(container.className).toContain("max-h-[160px]");
    expect(container.className).toContain("sm:max-h-[190px]");
    expect(container.className).toContain("lg:max-h-[220px]");
  });
});
