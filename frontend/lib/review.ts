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
