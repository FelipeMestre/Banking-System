"use client";

import { useState } from "react";

/** Pending + error state for one step's request. A failure keeps the step on
 * screen with its error so the admin can retry just that step. */
export function useStepSubmission(fallbackError: string) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(request: () => Promise<void>) {
    if (pending) return;
    setPending(true);
    setError(null);
    try {
      await request();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : fallbackError);
      setPending(false);
    }
  }

  return { pending, error, run };
}
