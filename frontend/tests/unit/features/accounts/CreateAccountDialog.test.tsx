import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CreateAccountDialog } from "@/features/accounts/components/CreateAccountDialog";
import * as signUpModule from "@/features/accounts/api/sign-up";

const SIGN_UP_RESULT = {
  accounts: [
    { id: "a1", account_number: "1111111111111111", currency: "USD", customer_id: "c1", balance: 0, status: "active" as const },
  ],
  card_account: {
    id: "ca1", customer_id: "c1", paying_account_id: "a1", credit_limit: "1000.00", status: "active" as const, used_credit: 0,
  },
  card: { id: "k1", card_account_id: "ca1", card_number: "•••• •••• •••• 1234", expiration_date: "2031-12-31", status: "active" as const },
};

describe("CreateAccountDialog", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders the Terms and Conditions copy, naming every account and the credit card", () => {
    render(<CreateAccountDialog onClose={vi.fn()} onSuccess={vi.fn()} />);

    expect(screen.getByText(/USD, EUR and GBP/)).toBeInTheDocument();
    expect(screen.getByText(/credit card/i)).toBeInTheDocument();
    expect(screen.getByText(/deposit agreement/i)).toBeInTheDocument();
    expect(screen.getByText(/identity/i)).toBeInTheDocument();
    expect(screen.getByText(/zero balance/i)).toBeInTheDocument();
  });

  it("closes with no request when Decline is selected", () => {
    const onClose = vi.fn();
    const signUpSpy = vi.spyOn(signUpModule, "signUp");
    render(<CreateAccountDialog onClose={onClose} onSuccess={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: "Decline" }));

    expect(onClose).toHaveBeenCalledTimes(1);
    expect(signUpSpy).not.toHaveBeenCalled();
  });

  it("calls signUp and onSuccess when Accept is selected", async () => {
    vi.spyOn(signUpModule, "signUp").mockResolvedValue(SIGN_UP_RESULT);
    const onSuccess = vi.fn();
    render(<CreateAccountDialog onClose={vi.fn()} onSuccess={onSuccess} />);

    fireEvent.click(screen.getByRole("button", { name: "Accept and open accounts" }));

    await waitFor(() => expect(onSuccess).toHaveBeenCalledTimes(1));
  });

  it("shows an inline error and does not crash when creation fails with a 409", async () => {
    vi.spyOn(signUpModule, "signUp").mockRejectedValue(
      new Error("customer already owns an account"),
    );
    render(<CreateAccountDialog onClose={vi.fn()} onSuccess={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: "Accept and open accounts" }));

    expect(await screen.findByText("customer already owns an account")).toBeInTheDocument();
  });

  it("never shows the credit limit, with or without the KYC fields", () => {
    for (const requiresKyc of [false, true]) {
      const { unmount } = render(
        <CreateAccountDialog onClose={vi.fn()} onSuccess={vi.fn()} requiresKyc={requiresKyc} />,
      );
      expect(screen.queryByText(/limit/i)).not.toBeInTheDocument();
      expect(screen.queryByText(/\d[\d,]*(\.\d+)?\s*(USD|\$)|\$\s*\d/)).not.toBeInTheDocument();
      unmount();
    }
  });

  it("renders no KYC fields when requiresKyc is false (regression)", () => {
    render(<CreateAccountDialog onClose={vi.fn()} onSuccess={vi.fn()} />);

    expect(screen.queryByLabelText(/identification number/i)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/first name/i)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/date of birth/i)).not.toBeInTheDocument();
  });

  it("renders KYC fields, blocks Accept until required fields are filled, and includes them in signUp when requiresKyc is true", async () => {
    const signUpSpy = vi.spyOn(signUpModule, "signUp").mockResolvedValue(SIGN_UP_RESULT);
    const onSuccess = vi.fn();
    render(<CreateAccountDialog onClose={vi.fn()} onSuccess={onSuccess} requiresKyc />);

    expect(screen.getByLabelText(/identification number/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Accept and open accounts" })).toBeDisabled();

    fireEvent.change(screen.getByLabelText(/identification number/i), { target: { value: "ID-1" } });
    fireEvent.change(screen.getByLabelText(/first name/i), { target: { value: "Jane" } });
    fireEvent.change(screen.getByLabelText(/last name/i), { target: { value: "Doe" } });
    fireEvent.change(screen.getByLabelText(/date of birth/i), { target: { value: "1990-01-15" } });

    const acceptButton = screen.getByRole("button", { name: "Accept and open accounts" });
    expect(acceptButton).not.toBeDisabled();
    fireEvent.click(acceptButton);

    await waitFor(() => expect(onSuccess).toHaveBeenCalledTimes(1));
    expect(signUpSpy).toHaveBeenCalledWith({
      identification_number: "ID-1",
      first_name: "Jane",
      last_name: "Doe",
      date_of_birth: "1990-01-15",
    });
  });

  describe("KYC validation (same rules as the backend, before any request)", () => {
    function renderKyc() {
      const spy = vi.spyOn(signUpModule, "signUp").mockResolvedValue(SIGN_UP_RESULT);
      render(<CreateAccountDialog onClose={vi.fn()} onSuccess={vi.fn()} requiresKyc />);
      return spy;
    }

    function fillValid() {
      fireEvent.change(screen.getByLabelText(/identification number/i), { target: { value: "ID-1" } });
      fireEvent.change(screen.getByLabelText(/first name/i), { target: { value: "Jane" } });
      fireEvent.change(screen.getByLabelText(/last name/i), { target: { value: "Doe" } });
      fireEvent.change(screen.getByLabelText(/date of birth/i), { target: { value: "1990-01-15" } });
    }

    const accept = () => screen.getByRole("button", { name: "Accept and open accounts" });

    it("explains an invalid name once the field is left, and keeps Accept disabled", () => {
      renderKyc();
      fillValid();
      fireEvent.change(screen.getByLabelText(/first name/i), { target: { value: "jane" } });
      fireEvent.blur(screen.getByLabelText(/first name/i));

      expect(screen.getByText("First name must start with an uppercase letter.")).toBeInTheDocument();
      expect(accept()).toBeDisabled();
    });

    it("rejects someone under 18 before sending anything", () => {
      const spy = renderKyc();
      fillValid();
      const tenYearsAgo = `${new Date().getFullYear() - 10}-06-01`;
      fireEvent.change(screen.getByLabelText(/date of birth/i), { target: { value: tenYearsAgo } });
      fireEvent.blur(screen.getByLabelText(/date of birth/i));

      expect(screen.getByText("You must be at least 18 years old to open an account.")).toBeInTheDocument();
      expect(accept()).toBeDisabled();
      fireEvent.click(accept());
      expect(spy).not.toHaveBeenCalled();
    });

    it("rejects a name longer than the 100 characters the backend accepts", () => {
      renderKyc();
      fillValid();
      fireEvent.change(screen.getByLabelText(/last name/i), { target: { value: `D${"o".repeat(100)}` } });
      fireEvent.blur(screen.getByLabelText(/last name/i));

      expect(screen.getByText("Last name cannot be longer than 100 characters.")).toBeInTheDocument();
      expect(accept()).toBeDisabled();
    });

    it("sends trimmed values and the optional gender when one is chosen", async () => {
      const spy = renderKyc();
      fillValid();
      fireEvent.change(screen.getByLabelText(/first name/i), { target: { value: "  Jane " } });
      fireEvent.click(screen.getByRole("combobox", { name: /gender/i }));
      fireEvent.click(await screen.findByRole("option", { name: "Female" }));
      fireEvent.click(accept());

      await waitFor(() =>
        expect(spy).toHaveBeenCalledWith({
          identification_number: "ID-1",
          first_name: "Jane",
          last_name: "Doe",
          date_of_birth: "1990-01-15",
          gender: "Female",
        }),
      );
    });
  });
});
