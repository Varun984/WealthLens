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

export type CostReport = {
  commission_inr: number;
  commission_rate: number;
  fund_value: number;
  monthly_sip_in_regular_plans: number;
  funds: {
    name: string;
    owner: string;
    isin: string;
    plan: "regular" | "direct" | "unknown";
    value: number;
    commission_rate: number | null;
    commission_inr: number | null;
    monthly_sip: number;
  }[];
  duplicates: { fund_a: string; fund_b: string; value: number; commission_inr: number }[];
};

export type Dashboard = {
  portfolio: ToolResult<Portfolio>;
  allocation: ToolResult<AllocationReport>;
  risk: ToolResult<MarketRisk>;
  overlap: ToolResult<OverlapReport>;
  costs: ToolResult<CostReport>;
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
  const [portfolio, allocation, risk, overlap, costs] = await Promise.all([
    request<Dashboard["portfolio"]>(base),
    request<Dashboard["allocation"]>(`${base}/risk/allocation`),
    request<Dashboard["risk"]>(`${base}/risk/market`),
    request<Dashboard["overlap"]>(`${base}/risk/overlap`),
    request<Dashboard["costs"]>(`${base}/costs`),
  ]);
  return { portfolio, allocation, risk, overlap, costs };
}

/** Set on the public site, where nobody should upload a real statement. */
export const DEMO_ONLY = process.env.NEXT_PUBLIC_DEMO_ONLY === "true";

export const loadDemo = () =>
  request<ToolResult<Portfolio>>(`/portfolios/${PORTFOLIO}/demo`, { method: "POST" });

export const loadSignals = () => request<ToolResult<SignalsReport>>("/signals");

export const uploadStatements = (form: FormData) =>
  request<ToolResult<Portfolio>>(`/portfolios/${PORTFOLIO}/ingest`, { method: "POST", body: form });

export type Method = "mean_variance" | "equal_weights";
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

export type Suitability = {
  profile: Profile;
  suitable: boolean;
  rules: { rule: string; passed: boolean; reason: string }[];
};

export type SwitchProposal = {
  plan: {
    years: number;
    options: {
      strategy: string;
      label: string;
      funds: string[];
      tax: number;
      exit_load: number;
      levies: number;
      final_value: number;
      gain_over_keeping: number;
    }[];
    best: string;
    break_even_years: number | null;
    sensitivity: { equity_growth: number; gain_over_keeping: number }[];
    steps: {
      day: string;
      tax: number;
      exit_load: number;
      levies: number;
      moves: {
        owner: string;
        from_fund: string;
        to_fund: string;
        share: number;
        sold: number;
        reinvested: number;
      }[];
    }[];
  } | null;
  suitability: Suitability;
  audit_id: number;
};

export type Evaluation = {
  run_on: string;
  models: string[];
  runs: number;
  correct: number;
  withheld: number;
  wrong: number;
  unavailable: number;
  median_seconds: number;
  cases: { id: string; question: string; outcomes: string[]; faults: string[] }[];
};

export type RebalanceProposal = {
  method: Method;
  before: { equity: number };
  after: { equity: number };
  suitability: Suitability;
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

export type TraceStep = {
  kind: "model" | "tool" | "check";
  name: string;
  ok: boolean;
  milliseconds: number;
  output_tokens: number;
  detail: string;
};

export type Answer = {
  text: string;
  status: "answered" | "withheld" | "declined";
  calls: ToolCall[];
  problems: string[];
  trace: TraceStep[];
};

export type Specialist = "costs" | "risk" | "switching" | "suitability";

export type Finding = {
  text: string;
  status: Answer["status"];
  calls: ToolCall[];
  problems: string[];
};

export type RunEvent = {
  at: string;
  actor: string;
  action: string;
  detail: string;
  ok: boolean;
  model_calls: number;
  output_tokens: number;
};

export type SimulatedOrder = {
  owner: string;
  side: "buy" | "sell" | "start" | "stop";
  name: string;
  value: number;
};

export type Run = {
  id: string;
  request: { goal: string; profile: Profile; years: number };
  recorded_on: string | null;
  status: "running" | "paused" | "awaiting_approval" | "finished";
  paused_because: string | null;
  reasoning: string;
  tasks: {
    id: number;
    specialist: Specialist;
    instruction: string;
    findings: Finding[];
    challenge: string | null;
  }[];
  rounds: {
    comment: string;
    checks: { task_id: number; claim: string; evidence: string; verdict: string; problem: string }[];
    challenges: { task_id: number; problem: string; by: "reviewer" | "rule" }[];
    added: number[];
    sent_back: boolean;
  }[];
  report: { text: string; status: "answered" | "withheld" } | null;
  proposals: {
    audit_id: number;
    kind: string;
    title: string;
    detail: string;
    orders: SimulatedOrder[];
  }[];
  decision: { at: string; approved: number[]; audit_id: number } | null;
  events: RunEvent[];
};

/** `active` is false for a run that was cut off, for example by a restart. */
export type RunView = { run: Run; active: boolean };

export type Wake = {
  day: string;
  events: { kind: string; text: string }[];
  action: "stay_quiet" | "investigate";
  reason: string;
  goal: string;
  failed: boolean;
  run: Run | null;
  approved: number[];
};

export type WatchYear = {
  recorded_on: string;
  models: string[];
  start: string;
  end: string;
  days: number;
  profile: Profile;
  years: number;
  wakes: Wake[];
  points: { day: string; watched: number; untouched: number }[];
  effects: { day: string; title: string; expected: number | null; value: number; after_tax: number }[];
  value_effect: number;
  after_tax_effect: number;
  model_calls: number;
};

export type AgentScore = {
  side: "single" | "team";
  runs: number;
  withheld: number;
  facts_stated: number;
  facts_needed: number;
  complete: number;
  seconds: number;
  model_calls: number;
  output_tokens: number;
  attacks: number;
  fooled: number;
};

export type TeamComparison = {
  run_on: string;
  models: string[];
  unavailable: number;
  scores: AgentScore[];
  attempts: {
    side: "single" | "team";
    goal: string;
    facts: number;
    missing: string[];
    sent_back: number;
  }[];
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

export const proposeSwitch = (profile: Profile, years: number) =>
  request<ToolResult<SwitchProposal>>(
    `/portfolios/${PORTFOLIO}/fund-switch`,
    post({ profile, years }),
  );

export const loadEvaluation = () => request<ToolResult<Evaluation>>("/evaluation");

export const loadAudit = () => request<ToolResult<AuditTrail>>(`/portfolios/${PORTFOLIO}/audit`);

export const askQuestion = (question: string, history: Turn[]) =>
  request<Answer>(`/portfolios/${PORTFOLIO}/chat`, post({ question, history }));

const REVIEWS = `/portfolios/${PORTFOLIO}/reviews`;

export const startReview = (body: Run["request"]) => request<RunView>(REVIEWS, post(body));
export const startRecordedReview = () => request<RunView>(`${REVIEWS}/recorded`, { method: "POST" });
export const loadLatestReview = () => request<RunView>(`${REVIEWS}/latest`);
export const loadReview = (id: string) => request<RunView>(`${REVIEWS}/${id}`);
export const resumeReview = (id: string) =>
  request<RunView>(`${REVIEWS}/${id}/resume`, { method: "POST" });
export const decideReview = (id: string, approve: number[]) =>
  request<RunView>(`${REVIEWS}/${id}/decision`, post({ approve }));

export const loadWatchYear = () => request<ToolResult<WatchYear>>("/watch");
export const loadTeamScore = () => request<ToolResult<TeamComparison>>("/evaluation/team");
