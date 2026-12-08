/** A credit limit as typed by an admin: a positive decimal. The gateway stays
 * the source of truth; this only keeps the submit button honest. */
export function isValidCreditLimit(value: string): boolean {
  const trimmed = value.trim();
  const amount = Number(trimmed);
  return trimmed.length > 0 && Number.isFinite(amount) && amount > 0;
}
