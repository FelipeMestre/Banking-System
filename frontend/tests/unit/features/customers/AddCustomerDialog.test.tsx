import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AddCustomerDialog } from "@/features/customers/components/AddCustomerDialog";
import * as createModule from "@/features/customers/api/create-customer";

const CREATED = {
  id: "cust-1",
  identification_number: "ID-1",
  first_name: "Ada",
  last_name: "Lovelace",
  date_of_birth: "1990-01-01",
  gender: null,
  age: 36,
  active: true,
};

function fill({ id = "  ID-1 ", first = " Ada ", last = "Lovelace", dob = "1990-01-01" } = {}) {
  fireEvent.change(screen.getByLabelText("Identification Number"), { target: { value: id } });
  fireEvent.change(screen.getByLabelText("First Name"), { target: { value: first } });
  fireEvent.change(screen.getByLabelText("Last Name"), { target: { value: last } });
  fireEvent.change(screen.getByLabelText("Date of Birth"), { target: { value: dob } });
}

describe("AddCustomerDialog", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("keeps Accept disabled until every required field is valid", () => {
    render(<AddCustomerDialog onClose={vi.fn()} onCreated={vi.fn()} />);

    expect(screen.getByRole("button", { name: "Accept" })).toBeDisabled();
    fill({ first: "ada" });
    expect(screen.getByRole("button", { name: "Accept" })).toBeDisabled();
    fill();
    expect(screen.getByRole("button", { name: "Accept" })).toBeEnabled();
  });

  it("shows a field error only after the field is touched", () => {
    render(<AddCustomerDialog onClose={vi.fn()} onCreated={vi.fn()} />);

    expect(screen.queryByText("First name is required.")).not.toBeInTheDocument();
    fireEvent.blur(screen.getByLabelText("First Name"));
    expect(screen.getByText("First name is required.")).toBeInTheDocument();
  });

  it("sends trimmed values with a null gender, then reports and closes", async () => {
    const create = vi.spyOn(createModule, "createCustomer").mockResolvedValue(CREATED);
    const onCreated = vi.fn();
    const onClose = vi.fn();
    render(<AddCustomerDialog onClose={onClose} onCreated={onCreated} />);

    fill();
    fireEvent.click(screen.getByRole("button", { name: "Accept" }));

    await waitFor(() => expect(onCreated).toHaveBeenCalledWith(CREATED));
    expect(create).toHaveBeenCalledWith({
      identification_number: "ID-1",
      first_name: "Ada",
      last_name: "Lovelace",
      date_of_birth: "1990-01-01",
      gender: null,
    });
    expect(onClose).toHaveBeenCalled();
  });

  it("shows the gateway error inline and stays open", async () => {
    vi.spyOn(createModule, "createCustomer").mockRejectedValue(new Error("Identification number already exists"));
    const onClose = vi.fn();
    render(<AddCustomerDialog onClose={onClose} onCreated={vi.fn()} />);

    fill();
    fireEvent.click(screen.getByRole("button", { name: "Accept" }));

    expect(await screen.findByText("Identification number already exists")).toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
  });
});
