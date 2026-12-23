"use client";

import { useCallback, useEffect, useState } from "react";
import { AccountsAndTransactions } from "@/components/home/AccountsAndTransactions";
import { CreditCardPanel } from "@/components/home/CreditCardPanel";
import { QuickActions } from "@/components/home/QuickActions";
import { TotalPosition } from "@/components/home/TotalPosition";
import { LoadingScreen } from "@/components/ui/loading-screen";
import {
  CreateAccountDialog,
  NoAccountsEmptyState,
  getAccounts,
  totalPositionByCurrency,
  type Account,
} from "@/features/accounts";
import { useAccountVisibility } from "@/features/accounts/hooks/useAccountVisibility";
import { ApiError } from "@/lib/api/client";

const ACCOUNTS_PAGE_SIZE = 50;

type State =
  | { kind: "loading" }
  | { kind: "error"; message: string }
  | { kind: "ready"; accounts: Account[] }
  // 404 from getAccounts means this Auth0 identity has no linked Customer yet
  // (amendment): shown with the SAME empty-state UI as a genuinely empty
  // list, but the dialog also needs to collect KYC fields to auto-link it.
  | { kind: "no-customer-linked" };

/**
 * Fetches the caller's own accounts (spec §2.1) and, for whichever one is
 * selected, its latest transactions (spec §3.3) — both scoped by
 * `CurrentCustomerDep` server-side, so there is no client-side filtering here.
 */
export function HomeDashboard() {
  const [state, setState] = useState<State>({ kind: "loading" });
  const [selectedAccountNumber, setSelectedAccountNumber] = useState<string | null>(null);
  const [showCreateAccountDialog, setShowCreateAccountDialog] = useState(false);
  // Bumped after a bill payment so `CreditCardPanel` remounts and refetches
  // — it has no refresh prop of its own, this forces a fresh fetch the same
  // way any other "reset this subtree" `key` change does.
  const [creditCardRefreshKey, setCreditCardRefreshKey] = useState(0);
  // Shared here, not inside AccountsAndTransactions, so the same toggle also
  // masks CreditCardPanel in the aside — two independent hook instances would
  // each own their own React state and drift out of sync on every click.
  const { visible: showDetails, toggle: toggleShowDetails } = useAccountVisibility();

  const refetchAccounts = useCallback(() => {
    let cancelled = false;
    setState({ kind: "loading" });

    getAccounts({ limit: ACCOUNTS_PAGE_SIZE, offset: 0 })
      .then((page) => {
        if (cancelled) return;
        setState({ kind: "ready", accounts: page.items });
        setSelectedAccountNumber((current) => current ?? page.items[0]?.account_number ?? null);
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        if (error instanceof ApiError && error.status === 404) {
          setState({ kind: "no-customer-linked" });
          // A never-linked identity has just signed up through Auth0: offer the
          // sign-up straight away. It still needs their KYC and their Accept.
          setShowCreateAccountDialog(true);
          return;
        }
        setState({
          kind: "error",
          message: error instanceof Error ? error.message : "Could not load accounts.",
        });
      });

    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => refetchAccounts(), [refetchAccounts]);

  if (state.kind === "loading") {
    return <LoadingScreen message="Loading your accounts securely" fullScreen={false} showBranding={false} />;
  }

  if (state.kind === "error") {
    return <p className="m-0 text-[0.9rem] text-neutral-600">{state.message}</p>;
  }

  const accounts = state.kind === "ready" ? state.accounts : [];

  if (state.kind === "no-customer-linked" || accounts.length === 0) {
    // Same empty-state UI for both cases; only the dialog's KYC requirement
    // differs (amendment — spec: "No customer linked" routes here too).
    const requiresKyc = state.kind === "no-customer-linked";
    return (
      <div className="grid grid-cols-[minmax(0,1fr)_300px] items-start gap-ds-8">
        <NoAccountsEmptyState onCreateClick={() => setShowCreateAccountDialog(true)} />
        <aside className="flex flex-col gap-[28px]">
          <TotalPosition totals={[]} />
        </aside>
        {showCreateAccountDialog ? (
          <CreateAccountDialog
            requiresKyc={requiresKyc}
            onClose={() => setShowCreateAccountDialog(false)}
            onSuccess={() => {
              setShowCreateAccountDialog(false);
              refetchAccounts();
            }}
          />
        ) : null}
      </div>
    );
  }

  const accountSummaries = accounts.map((account) => ({
    ...account,
    label: `${account.currency} account`,
  }));

  return (
    <AccountsAndTransactions
      accounts={accountSummaries}
      asOf="just now"
      selectedAccountNumber={selectedAccountNumber ?? accounts[0]?.account_number ?? ""}
      onSelectAccount={setSelectedAccountNumber}
      showDetails={showDetails}
      onToggleShowDetails={toggleShowDetails}
      aside={
        <aside className="flex flex-col gap-[28px]">
          <CreditCardPanel key={creditCardRefreshKey} showDetails={showDetails} />
          <QuickActions onBillPaid={() => setCreditCardRefreshKey((n) => n + 1)} />
          <TotalPosition totals={totalPositionByCurrency(accounts)} />
        </aside>
      }
    />
  );
}
