import { describe, expect, it } from "vitest";
import { validateMinimumAge, validatePersonName } from "@/features/customers/schemas/customer-fields";

const TODAY = new Date(2026, 11, 10); // 10 Dec 2026, local time

describe("validateMinimumAge", () => {
  it("accepts someone turning 18 today", () => {
    expect(validateMinimumAge("2008-12-10", 18, TODAY)).toBeNull();
  });

  it("rejects someone turning 18 tomorrow", () => {
    expect(validateMinimumAge("2008-12-11", 18, TODAY)).toBe("You must be at least 18 years old to open an account.");
  });

  it("leaves an unparseable date to validateDateOfBirth", () => {
    expect(validateMinimumAge("", 18, TODAY)).toBeNull();
  });
});

describe("validatePersonName", () => {
  it("accepts exactly 100 characters, the backend's limit", () => {
    expect(validatePersonName(`A${"a".repeat(99)}`, "Last name")).toBeNull();
  });
});
