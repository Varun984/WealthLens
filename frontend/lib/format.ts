const CRORE = 10_000_000;
const LAKH = 100_000;

/** Format an INR amount the way Indian investors read it. The API sends exact decimals as text. */
export function formatInr(value: string): string {
  const amount = Number(value);
  if (!Number.isFinite(amount)) throw new Error(`Not a number: ${value}`);
  if (Math.abs(amount) >= CRORE) return `₹${(amount / CRORE).toFixed(2)} Cr`;
  if (Math.abs(amount) >= LAKH) return `₹${(amount / LAKH).toFixed(2)} L`;
  return `₹${amount.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}
