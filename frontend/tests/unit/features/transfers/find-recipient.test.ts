import { afterEach, describe, expect, it, vi } from "vitest";
import { findRecipient } from "@/features/transfers/api/find-recipient";
import { ApiError } from "@/lib/api/client";

describe("findRecipient", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("asks only the customer-facing recipient endpoint, never the admin records", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({ account_number: "1111222233334444", currency: "EUR", first_name: "Grace", last_name: "Hopper" }),
        { status: 200 },
      ),
    );

    expect(await findRecipient("1111222233334444")).toEqual({
      account_number: "1111222233334444",
      currency: "EUR",
      name: "Grace Hopper",
      initials: "GH",
    });
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    expect(String(fetchSpy.mock.calls[0]![0])).toMatch(/\/accounts\/1111222233334444\/recipient$/);
  });

  it("returns null for an account that does not exist", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("{}", { status: 404 }));

    expect(await findRecipient("9999999999999999")).toBeNull();
  });

  it("throws for any other failure, so 'not found' is never confused with 'broken'", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ error: { message: "boom" } }), { status: 500 }),
    );

    await expect(findRecipient("1111222233334444")).rejects.toBeInstanceOf(ApiError);
  });
});
