import type { Run, Specialist } from "@/lib/api";

export const SPECIALISTS: Record<Specialist, string> = {
  costs: "Cost analyst",
  risk: "Risk analyst",
  switching: "Tax and switching analyst",
  suitability: "Suitability analyst",
};

export type TaskState = "waiting" | "working" | "reported" | "sent_back" | "accepted";

export type Board = {
  planned: boolean;
  tasks: { id: number; state: TaskState; attempts: number }[];
  rounds: number;
  reported: boolean;
  stopped: boolean;
};

const reports = (action: string) => action === "reported" || action.startsWith("had an answer");

/** What was known after the first `steps` events, so a saved run can be stepped through. */
export function boardAt(run: Run, steps: number): Board {
  const events = run.events.slice(0, steps);
  const rounds = events.filter((e) => e.actor === "Reviewer").length;
  const added = new Set(run.rounds.slice(rounds).flatMap((r) => r.added));
  const planned = events.some((e) => e.actor === "Planner");
  const tasks = run.tasks
    .filter((t) => planned && !added.has(t.id))
    .map((t) => {
      let state: TaskState = "waiting";
      let attempts = 0;
      let round = 0;
      for (const e of events) {
        if (e.actor === "Reviewer") {
          const { sent_back, challenges } = run.rounds[round++];
          const challenged = challenges.some((c) => c.task_id === t.id);
          if (challenged && sent_back) state = "sent_back";
          else if (state === "reported" && !challenged) state = "accepted";
        } else if (e.actor === SPECIALISTS[t.specialist]) {
          if (e.action.startsWith("started")) state = "working";
          if (reports(e.action)) {
            state = "reported";
            attempts += 1;
          }
        }
      }
      return { id: t.id, state, attempts };
    });
  return {
    planned,
    tasks,
    rounds,
    reported: events.some((e) => e.actor === "Writer"),
    stopped: steps >= run.events.length && run.status !== "running",
  };
}

export const totals = (run: Run) => ({
  calls: run.events.reduce((sum, e) => sum + e.model_calls, 0),
  tokens: run.events.reduce((sum, e) => sum + e.output_tokens, 0),
});

export type StageState = "waiting" | "working" | "sent_back" | "done";

export type Flow = {
  planner: StageState;
  specialists: Record<Specialist, TaskState | "not_needed">;
  reviewer: StageState;
  writer: StageState;
  person: "waiting" | "asked" | "decided" | "not_needed";
};

/** Who holds the work after the first `steps` events. Null means no run has started. */
export function flowAt(run: Run | null, steps: number): Flow {
  const specialists: Flow["specialists"] = {
    costs: "waiting",
    risk: "waiting",
    switching: "waiting",
    suitability: "waiting",
  };
  if (!run) {
    return {
      planner: "waiting",
      specialists,
      reviewer: "waiting",
      writer: "waiting",
      person: "waiting",
    };
  }
  const board = boardAt(run, steps);
  if (board.planned) {
    for (const name of Object.keys(specialists) as Specialist[]) {
      const task = run.tasks.find((t) => t.specialist === name);
      specialists[name] = board.tasks.find((t) => t.id === task?.id)?.state ?? "not_needed";
    }
  }
  const review = run.rounds[board.rounds - 1];
  const settled = review !== undefined && !review.sent_back;
  const handedIn =
    board.planned && board.tasks.every((t) => t.state === "reported" || t.state === "accepted");
  const last = run.events.slice(0, steps).findLast((e) => e.actor !== "WealthLens");
  let reviewer: StageState = "waiting";
  if (settled) reviewer = "done";
  else if (handedIn) reviewer = "working";
  else if (last?.actor === "Reviewer") reviewer = "sent_back";
  let person: Flow["person"] = "waiting";
  if (board.reported) {
    person = run.proposals.length > 0 ? "asked" : "not_needed";
    if (run.decision && steps >= run.events.length) person = "decided";
  }
  return {
    planner: board.planned ? "done" : "working",
    specialists,
    reviewer,
    writer: board.reported ? "done" : settled ? "working" : "waiting",
    person,
  };
}

const TOOLS: Record<string, string> = {
  get_portfolio: "reading the portfolio",
  get_allocation: "measuring how the money is spread",
  get_market_risk: "measuring risk and past falls",
  get_fund_overlap: "comparing what the funds hold",
  get_fund_costs: "adding up commission",
  propose_fund_switch: "working out a switch after tax",
  propose_sip_redirect: "working out where new instalments should go",
  check_limits: "checking the risk limits",
  get_signals: "reading market signals",
  compare_optimisers: "comparing optimisers",
  propose_rebalance: "testing a rebalance",
};

/** One plain sentence for an event. */
export function describe(event: Run["events"][number]): string {
  const tool = event.action.match(/^used (\w+)$/)?.[1];
  if (tool && TOOLS[tool]) return `${event.actor}: ${TOOLS[tool]}`;
  return `${event.actor} ${event.action}`;
}
