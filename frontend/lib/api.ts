/** Types mirror the backend's Pydantic models. Money and units arrive as strings and stay exact. */
export type Source = { id: string; ref: string; as_of: string };

export type ToolResult<T> = { tool: string; data: T; sources: Source[]; warnings: string[] };

export type Holding = {
  isin: string;
  name: string;
  asset_class: string;
  units: string;
  value: string;
  owner: string;
  account: string;
  as_of: string;
};

export type Portfolio = { id: string; holdings: Holding[]; total_value: string; as_of: string };

export type AllocationReport = {
  allocation: { by_asset_class: Record<string, number>; by_owner: Record<string, number> };
  concentration: {
    top5: { isin: string; name: string; weight: number }[];
    top5_weight: number;
    hhi: number;
    effective_holdings: number;
  };
  sectors: { weights: Record<string, number> };
};

export type MarketRisk = {
  volatility: number;
  var_95: number;
  var_95_inr: number;
  cvar_95: number;
  cvar_95_inr: number;
  drawdown: { depth: number; peak: string; trough: string };
  start: string;
  end: string;
  observations: number;
};

export type OverlapReport = {
  pairs: {
    fund_a: string;
    fund_b: string;
    overlap: number;
    common_companies: number;
    largest_common: { isin: string; weight_a: number; weight_b: number }[];
  }[];
  company_names: Record<string, string>;
};

export type Performance = {
  cagr: number;
  volatility: number;
  sharpe: number;
  max_drawdown: number;
  annual_turnover: number;
};

export type Backtest = {
  start: string;
  end: string;
  cost_per_trade: number;
  strategy: Performance;
  benchmarks: Record<string, Performance>;
  curve: { date: string; values: Record<string, number> }[];
};

export type SignalsReport = {
  momentum: { as_of: string; leaders: Record<string, number>; backtest: Backtest };
  valuation: {
    as_of: string;
    pe: number;
    percentile: number;
    equity_weight: number;
    backtest: Backtest;
  };
  regime: { as_of: string; regime: string; turbulent_probability: number; backtest: Backtest };
};

export type Dashboard = {
  portfolio: ToolResult<Portfolio>;
  allocation: ToolResult<AllocationReport>;
  risk: ToolResult<MarketRisk>;
  overlap: ToolResult<OverlapReport>;
};

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const PORTFOLIO = "demo";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly details: string[] = [],
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, init);
  } catch {
    throw new ApiError(`Can't reach the API at ${API_URL}. Is the backend running?`, 0);
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new ApiError(body.message ?? body.detail ?? "Request failed", response.status, body.details);
  }
  return response.json();
}

export async function loadDashboard(): Promise<Dashboard> {
  const base = `/portfolios/${PORTFOLIO}`;
  const [portfolio, allocation, risk, overlap] = await Promise.all([
    request<Dashboard["portfolio"]>(base),
    request<Dashboard["allocation"]>(`${base}/risk/allocation`),
    request<Dashboard["risk"]>(`${base}/risk/market`),
    request<Dashboard["overlap"]>(`${base}/risk/overlap`),
  ]);
  return { portfolio, allocation, risk, overlap };
}

export const loadSignals = () => request<ToolResult<SignalsReport>>("/signals");

export const uploadStatements = (form: FormData) =>
  request<ToolResult<Portfolio>>(`/portfolios/${PORTFOLIO}/ingest`, { method: "POST", body: form });
