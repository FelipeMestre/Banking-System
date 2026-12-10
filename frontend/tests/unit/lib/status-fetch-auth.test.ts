import { afterEach, describe, expect, it, vi } from "vitest";
import { getPurchaseStatus } from "@/features/cards/api/get-purchase-status";
import { getPaymentStatus } from "@/features/credit-cards/api/get-payment-status";
import { setAccessTokenGetter } from "@/lib/api/client";

// The gateway now requires a signed-in caller on both status endpoints.
describe.each([
  ["getPurchaseStatus", getPurchaseStatus, /\/purchases\/r-1\/status$/],
  ["getPaymentStatus", getPaymentStatus, /\/payments\/r-1\/status$/],
] as const)("%s", (_name, fetchStatus, urlPattern) => {
  afterEach(() => {
    setAccessTokenGetter(null);
    vi.restoreAllMocks();
  });

  it("sends the caller's bearer token", async () => {
    setAccessTokenGetter(async () => "token-123");
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(new Response(JSON.stringify({ request_id: "r-1", status: "pending" }), { status: 200 }));

    await fetchStatus("r-1");

    const [url, init] = fetchSpy.mock.calls[0]!;
    expect(String(url)).toMatch(urlPattern);
    expect(new Headers(init?.headers).get("Authorization")).toBe("Bearer token-123");
  });
});
