import { afterEach, describe, expect, it, vi } from "vitest";
import { signUp } from "@/features/accounts/api/sign-up";
import { ApiError } from "@/lib/api/client";

const RESULT = {
  customer: { id: "c1" },
  accounts: [{ id: "a1", account_number: "1111111111111111", currency: "USD", customer_id: "c1", balance: 0, status: "active" }],
  card_account: { id: "ca1", customer_id: "c1", paying_account_id: "a1", credit_limit: "1000.00", status: "active", used_credit: 0 },
  card: { id: "k1", card_account_id: "ca1", card_number: "•••• •••• •••• 1234", expiration_date: "2031-12-31", status: "active" },
};

describe("signUp", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("posts the KYC to /onboarding/me and returns the sign-up result", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(new Response(JSON.stringify(RESULT), { status: 201 }));
    const kyc = { identification_number: "ID-1", first_name: "Jane", last_name: "Doe", date_of_birth: "1990-01-15" };

    expect(await signUp(kyc)).toEqual(RESULT);
    const [url, init] = fetchSpy.mock.calls[0]!;
    expect(String(url)).toMatch(/\/onboarding\/me$/);
    expect(init?.method).toBe("POST");
    expect(JSON.parse(String(init?.body))).toEqual(kyc);
  });

  it("sends an empty body for an already-linked identity", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(new Response(JSON.stringify(RESULT), { status: 201 }));

    await signUp();

    expect(fetchSpy.mock.calls[0]![1]?.body).toBeUndefined();
  });

  it("throws an ApiError with the status when sign-up is refused", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ error: { message: "customer already owns an account" } }), { status: 409 }),
    );

    await expect(signUp()).rejects.toEqual(new ApiError("customer already owns an account", 409));
  });

  it("explains a 422 in sign-up terms, not with the gateway's generic transfer message", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ detail: [{ loc: ["body", "date_of_birth"], msg: "too young" }] }), { status: 422 }),
    );

    await expect(signUp()).rejects.toEqual(
      new ApiError("Some of your details were not accepted. Check them and try again.", 422),
    );
  });
});
