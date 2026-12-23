import { Button } from "@/components/ui/button";
import type { Account } from "@/features/accounts";
import type { IssueCardAccountResponse } from "@/features/card-account-admin";
import type { Customer } from "@/features/customers";
import { formatAccountNumber, maskAccountNumber } from "@/lib/money";

/** What was created. The card number stays masked: the full number is only
 * for the cardholder, and this screen may be on a shared admin display. */
export function OnboardingSummary({
  customer,
  account,
  issued,
  onRestart,
}: {
  customer: Customer;
  account: Account;
  issued: IssueCardAccountResponse;
  onRestart: () => void;
}) {
  return (
    <section aria-labelledby="onboarding-complete-title" className="flex flex-col gap-ds-4">
      <h3 id="onboarding-complete-title" className="m-0 text-base font-semibold">
        Onboarding complete
      </h3>
      <dl className="m-0 grid grid-cols-[max-content_1fr] gap-x-ds-6 gap-y-ds-2">
        <dt className="text-muted-foreground">Customer</dt>
        <dd className="m-0">{`${customer.first_name} ${customer.last_name}`}</dd>
        <dt className="text-muted-foreground">Account</dt>
        <dd className="m-0">
          <span>{formatAccountNumber(account.account_number)}</span> · {account.currency}
        </dd>
        <dt className="text-muted-foreground">Credit card</dt>
        <dd className="m-0">
          <span>{maskAccountNumber(issued.card.card_number)}</span> · limit {issued.card_account.credit_limit} · expires{" "}
          {issued.card.expiration_date}
        </dd>
      </dl>
      <Button type="button" variant="outline" className="w-fit" onClick={onRestart}>
        Onboard another customer
      </Button>
    </section>
  );
}
