import { expect, it } from "vitest";
import type { Run } from "./api";
import { boardAt, describe, flowAt, totals } from "./review";

const event = (actor: string, action: string, model_calls = 0) => ({
  at: "2026-12-24T10:00:00Z",
  actor,
  action,
  detail: "",
  ok: true,
  model_calls,
  output_tokens: model_calls * 10,
});

const run = {
  status: "finished",
  tasks: [
    { id: 1, specialist: "costs" },
    { id: 2, specialist: "risk" },
  ],
  rounds: [
    { challenges: [{ task_id: 1 }], added: [2], sent_back: true },
    { challenges: [], added: [], sent_back: false },
  ],
  proposals: [{}],
  decision: null,
  events: [
    event("Planner", "planned 1 task", 1),
    event("Cost analyst", "started"),
    event("Cost analyst", "used get_fund_costs"),
    event("Cost analyst", "reported", 2),
    event("Reviewer", "sent back 1 and added 1", 1),
    event("Cost analyst", "started again"),
    event("Cost analyst", "reported", 2),
    event("Risk analyst", "started"),
    event("Risk analyst", "reported", 2),
    event("Reviewer", "accepted the work", 1),
    event("Writer", "wrote the report", 1),
  ],
} as unknown as Run;

const states = (steps: number) => boardAt(run, steps).tasks.map((t) => t.state);

it("shows nothing before the plan", () => {
  expect(boardAt(run, 0)).toMatchObject({ planned: false, tasks: [], reported: false });
});

it("follows a task that is sent back and done again", () => {
  expect(states(1)).toEqual(["waiting"]); // the second task did not exist yet
  expect(states(3)).toEqual(["working"]);
  expect(states(4)).toEqual(["reported"]);
  expect(states(5)).toEqual(["sent_back", "waiting"]);
  expect(states(10)).toEqual(["accepted", "accepted"]);
  expect(boardAt(run, 11).tasks.map((t) => t.attempts)).toEqual([2, 1]);
  expect(boardAt(run, 11)).toMatchObject({ rounds: 2, reported: true, stopped: true });
});

it("adds up the work", () => {
  expect(totals(run)).toEqual({ calls: 10, tokens: 100 });
});

it("shows who holds the work", () => {
  expect(flowAt(null, 0).planner).toBe("waiting");
  expect(flowAt(run, 0).planner).toBe("working");
  expect(flowAt(run, 1).specialists).toMatchObject({ costs: "waiting", risk: "not_needed" });
  expect(flowAt(run, 4).reviewer).toBe("working");
  expect(flowAt(run, 5)).toMatchObject({ reviewer: "sent_back", writer: "waiting" });
  expect(flowAt(run, 6).reviewer).toBe("waiting");
  expect(flowAt(run, 10)).toMatchObject({ reviewer: "done", writer: "working" });
  expect(flowAt(run, 11)).toMatchObject({ writer: "done", person: "asked" });
  expect(flowAt({ ...run, proposals: [] }, 11).person).toBe("not_needed");
});

it("describes a tool call in plain words", () => {
  expect(describe(run.events[2])).toBe("Cost analyst: adding up commission");
  expect(describe(run.events[3])).toBe("Cost analyst reported");
});
