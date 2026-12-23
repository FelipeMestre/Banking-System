import { afterEach, describe, expect, it, vi } from "vitest";
import { createAccountForCustomer } from "@/features/accounts/api/create-account-for-customer";
import { ApiError } from "@/lib/api/client";

const ACCOUNT = {
  id: "acc-1",
  account_number: "1234567890123456",
  currency: "EUR",
  customer_id: "cust-1",
  balance: 0,
  status: "active",
};

describe("createAccountForCustomer", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("POSTs the admin /accounts endpoint with the customer and currency", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(new Response(JSON.stringify(ACCOUNT), { status: 201 }));

    const account = await createAccountForCustomer({ customerId: "cust-1", currency: "EUR" });

    expect(account).toEqual(ACCOUNT);
    const [url, init] = fetchSpy.mock.calls[0]!;
    expect(String(url)).toMatch(/\/accounts$/);
    expect(init?.method).toBe("POST");
    expect(JSON.parse(String(init?.body))).toEqual({ customer_id: "cust-1", currency: "EUR" });
  });

  it("throws an ApiError carrying the status when the gateway refuses", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ error: { message: "customer not found" } }), { status: 404 }),
    );

    await expect(createAccountForCustomer({ customerId: "missing", currency: "USD" })).rejects.toEqual(
      new ApiError("customer not found", 404),
    );
  });
});
