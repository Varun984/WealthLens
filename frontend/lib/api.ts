/** Types mirror backend/app/core/models.py. Decimals arrive as strings and stay exact. */
export type Source = { id: string; ref: string; as_of: string };

export type ToolResult<T> = {
  tool: string;
  data: T;
  sources: Source[];
  warnings: string[];
};

export type Holding = {
  isin: string;
  name: string;
  asset_class: "equity" | "debt" | "gold" | "us_equity" | "cash" | "other";
  units: string;
  value: string;
  owner: string;
  account: string;
  as_of: string;
};

export type Portfolio = {
  id: string;
  holdings: Holding[];
  total_value: string;
  as_of: string;
};

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
