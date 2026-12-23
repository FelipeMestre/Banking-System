"use client";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { usePermissions } from "@/lib/auth/usePermissions";
import { useOnboarding } from "../hooks/use-onboarding";
import { AccountStep } from "./AccountStep";
import { CreditCardStep } from "./CreditCardStep";
import { CustomerStep } from "./CustomerStep";
import { OnboardingProgress } from "./OnboardingProgress";
import { OnboardingSummary } from "./OnboardingSummary";

/**
 * Admin onboarding: customer → account → credit card, one request per step.
 * Each write also lands in the backend's transactional outbox, so the
 * `*-lifecycle` Kafka topics see the same three events in the same order.
 */
export function OnboardingWizard() {
  const { hasWriteAdmin } = usePermissions();
  const { state, customerCreated, accountOpened, cardIssued, restart } = useOnboarding();

  if (!hasWriteAdmin) {
    return (
      <Alert variant="destructive">
        <AlertTitle>Not authorized</AlertTitle>
        <AlertDescription>You need write:admin to onboard customers.</AlertDescription>
      </Alert>
    );
  }

  return (
    <Card className="max-w-2xl">
      <CardHeader>
        <CardTitle>Onboard a customer</CardTitle>
        <CardDescription>Create the customer, open their account and issue a credit card.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-ds-6">
        <OnboardingProgress current={state.step} />
        {state.step === "customer" ? <CustomerStep onCreated={customerCreated} /> : null}
        {state.step === "account" ? <AccountStep customer={state.customer} onOpened={accountOpened} /> : null}
        {state.step === "card" ? (
          <CreditCardStep customer={state.customer} account={state.account} onIssued={cardIssued} />
        ) : null}
        {state.step === "done" ? (
          <OnboardingSummary
            customer={state.customer}
            account={state.account}
            issued={state.issued}
            onRestart={restart}
          />
        ) : null}
      </CardContent>
    </Card>
  );
}
