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
  confidence: number;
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

/** Set on the public site, where nobody should upload a real statement. */
export const DEMO_ONLY = process.env.NEXT_PUBLIC_DEMO_ONLY === "true";

export const loadDemo = () =>
  request<ToolResult<Portfolio>>(`/portfolios/${PORTFOLIO}/demo`, { method: "POST" });

export const loadSignals = () => request<ToolResult<SignalsReport>>("/signals");

export const uploadStatements = (form: FormData) =>
  request<ToolResult<Portfolio>>(`/portfolios/${PORTFOLIO}/ingest`, { method: "POST", body: form });

export type Method = "ra_hrl" | "mean_variance";
export type Profile = "conservative" | "moderate" | "aggressive";

type TargetWeight = { isin: string; name: string; weight: number };

export type Target = { decided_on: string; weights: TargetWeight[]; cash: number };

export type OptimiseReport = {
  sleeve: {
    value: number;
    share_of_portfolio: number;
    current: TargetWeight[];
    left_alone: string[];
  };
  comparison: {
    backtest: Backtest;
    seed_sharpes: number[];
    targets: Record<Method, Target>;
    universe_size: number;
  };
};

export type Questionnaire = {
  questions: { id: string; text: string; options: string[] }[];
  limits: Record<Profile, { equity: number; single_stock: number }>;
};

export type Assessment = { profile: Profile; score: number; reason: string };

export type Order = {
  owner: string;
  account: string;
  side: "buy" | "sell";
  isin: string;
  name: string;
  units: number;
  price: string;
  value: string;
};

export type RebalanceProposal = {
  method: Method;
  before: { equity: number };
  after: { equity: number };
  suitability: {
    profile: Profile;
    suitable: boolean;
    rules: { rule: string; passed: boolean; reason: string }[];
  };
  plan: { orders: Order[]; cash_left: string; estimated_cost: string } | null;
  audit_id: number;
};

export type AuditTrail = {
  entries: { id: number; at: string; event: string; details: { reasons?: string[] } }[];
  intact: boolean;
};

export type Turn = { role: "user" | "assistant"; text: string };

export type ToolCall = {
  citation: number;
  name: string;
  input: Record<string, unknown>;
  result: ToolResult<unknown>;
};

export type Answer = {
  text: string;
  status: "answered" | "withheld" | "declined";
  calls: ToolCall[];
  problems: string[];
};

const post = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const loadOptimiser = () =>
  request<ToolResult<OptimiseReport>>(`/portfolios/${PORTFOLIO}/optimise`);

export const loadQuestionnaire = () => request<Questionnaire>("/questionnaire");

export const assessProfile = (answers: Record<string, number>) =>
  request<Assessment>("/risk-profile", post(answers));

export const proposeRebalance = (method: Method, profile: Profile) =>
  request<ToolResult<RebalanceProposal>>(
    `/portfolios/${PORTFOLIO}/rebalance`,
    post({ method, profile }),
  );

export const loadAudit = () => request<ToolResult<AuditTrail>>(`/portfolios/${PORTFOLIO}/audit`);

export const askQuestion = (question: string, history: Turn[]) =>
  request<Answer>(`/portfolios/${PORTFOLIO}/chat`, post({ question, history }));
