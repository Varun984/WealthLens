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

/** Whole rupees, for figures where paise would only be noise. */
export function formatRupees(value: number): string {
  if (Math.abs(value) >= LAKH) return formatInr(String(value)).replace("₹-", "-₹");
  const whole = Math.round(value);
  return `${whole < 0 ? "-" : ""}₹${Math.abs(whole).toLocaleString("en-IN")}`;
}

/** 0.1213 becomes 12.1%. */
export const formatPercent = (value: number, digits = 1): string =>
  `${(value * 100).toFixed(digits)}%`;

/** 2026-12-22 becomes 22 Dec 2026. */
export const formatDate = (iso: string): string =>
  new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });

/** Dates inside a sentence from the API, in the same style. */
export const datesInText = (text: string): string =>
  text.replace(/\b\d{4}-\d{2}-\d{2}\b/g, formatDate);

const ASSET_CLASSES: Record<string, string> = {
  equity: "Indian equity",
  us_equity: "US equity",
  debt: "Debt",
  gold: "Gold",
  cash: "Cash and liquid funds",
  other: "Other",
};

export const assetClassName = (key: string): string => ASSET_CLASSES[key] ?? key;
