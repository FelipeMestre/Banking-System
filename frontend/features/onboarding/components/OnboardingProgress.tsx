import { cn } from "@/lib/utils";
import type { OnboardingStep } from "../hooks/use-onboarding";

const STEPS: { step: OnboardingStep; label: string }[] = [
  { step: "customer", label: "Customer" },
  { step: "account", label: "Account" },
  { step: "card", label: "Credit card" },
];

/** The three steps, with the current one marked for assistive tech too. */
export function OnboardingProgress({ current }: { current: OnboardingStep }) {
  const currentIndex = current === "done" ? STEPS.length : STEPS.findIndex((s) => s.step === current);

  return (
    <ol aria-label="Onboarding steps" className="flex flex-wrap gap-ds-4 text-sm">
      {STEPS.map(({ step, label }, index) => {
        const isCurrent = index === currentIndex;
        const isDone = index < currentIndex;
        return (
          <li
            key={step}
            aria-current={isCurrent ? "step" : undefined}
            className={cn(
              "flex items-center gap-ds-2",
              isCurrent ? "font-semibold text-foreground" : "text-muted-foreground",
            )}
          >
            <span
              aria-hidden="true"
              className={cn(
                "flex size-6 items-center justify-center rounded-full border text-xs",
                isDone && "border-primary bg-primary text-primary-foreground",
                isCurrent && "border-primary text-primary",
              )}
            >
              {isDone ? "✓" : index + 1}
            </span>
            {label}
            {isDone ? <span className="sr-only">(completed)</span> : null}
          </li>
        );
      })}
    </ol>
  );
}
