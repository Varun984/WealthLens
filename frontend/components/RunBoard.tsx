"use client";

import { useState } from "react";
import { CitedText } from "@/components/CitedText";
import type { Run } from "@/lib/api";
import { formatRupees } from "@/lib/format";
import { boardAt, SPECIALISTS, totals, type TaskState } from "@/lib/review";

const STATES: Record<TaskState, [mark: string, label: string]> = {
  waiting: ["○", "Waiting"],
  working: ["◐", "Working"],
  reported: ["●", "Reported"],
  sent_back: ["↺", "Sent back"],
  accepted: ["✓", "Accepted"],
};

const time = (iso: string) => new Date(iso).toLocaleTimeString("en-GB");

/** The plan, who did what, and what the reviewer said. Any finished run can be stepped through. */
export function RunBoard({ run, live = false }: { run: Run; live?: boolean }) {
  const last = run.events.length;
  const [chosen, setChosen] = useState<number | null>(null);
  const step = live || chosen === null ? last : Math.min(chosen, last);
  const board = boardAt(run, step);
  const calls = run.tasks.flatMap((t) => t.findings.flatMap((f) => f.calls));
  const { calls: modelCalls, tokens } = totals(run);
  const current = run.events[step - 1];
  return (
    <div className="space-y-5 text-sm">
      {!live && last > 1 && (
        <div className="space-y-1">
          <label className="flex flex-wrap items-center gap-3">
            <span>
              Step {step} of {last}
            </span>
            <input
              type="range"
              min={1}
              max={last}
              value={step}
              onChange={(e) => setChosen(Number(e.target.value))}
              aria-label="Step through this run"
              className="min-w-40 flex-1 accent-ink"
            />
          </label>
          {current && (
            <p className="text-muted">
              {time(current.at)} {current.actor} {current.action}
            </p>
          )}
        </div>
      )}
      {board.planned && (
        <div className="space-y-3">
          <h3 className="font-medium">The plan</h3>
          <p className="max-w-prose text-muted">{run.reasoning}</p>
          <ol className="grid gap-3 md:grid-cols-2">
            {board.tasks.map(({ id, state, attempts }) => {
              const task = run.tasks.find((t) => t.id === id)!;
              const finding = task.findings[attempts - 1];
              return (
                <li key={id} className="space-y-2 rounded-md border border-line p-3">
                  <p className="flex justify-between gap-3">
                    <strong className="font-medium">{SPECIALISTS[task.specialist]}</strong>
                    <span className={state === "sent_back" ? "font-medium" : "text-muted"}>
                      <span aria-hidden>{STATES[state][0]}</span> {STATES[state][1]}
                      {attempts > 1 && `, attempt ${attempts}`}
                    </span>
                  </p>
                  <p className="text-muted">{task.instruction}</p>
                  {finding && (
                    <details>
                      <summary className="cursor-pointer">
                        {finding.status === "answered" ? "Finding" : "Withheld by the checks"}
                      </summary>
                      <div className="mt-2 space-y-2">
                        <CitedText text={finding.text} calls={finding.calls} />
                      </div>
                    </details>
                  )}
                </li>
              );
            })}
          </ol>
        </div>
      )}
      {run.rounds.slice(0, board.rounds).map((round, i) => (
        <div key={i} className="space-y-2">
          <h3 className="font-medium">
            {i === 0 ? "The reviewer's check" : "The reviewer's second look"}
          </h3>
          <p className="max-w-prose">{round.comment}</p>
          {round.challenges.length > 0 && (
            <ul className="space-y-1">
              {round.challenges.map((c) => (
                <li key={c.task_id} className="max-w-prose border-l-2 border-series-1 pl-3">
                  <strong className="font-medium">
                    {round.sent_back ? "Sent back to the " : "Still open with the "}
                    {SPECIALISTS[run.tasks.find((t) => t.id === c.task_id)!.specialist].toLowerCase()}
                    {c.by === "rule" && " by an automatic rule"}:
                  </strong>{" "}
                  {c.problem}
                </li>
              ))}
            </ul>
          )}
          {round.checks.length > 0 && (
            <details className="text-muted">
              <summary className="cursor-pointer">What it checked</summary>
              <ul className="mt-2 list-disc space-y-1 pl-4">
                {round.checks.map((c) => (
                  <li key={c.task_id}>
                    Task {c.task_id}: {c.claim} Evidence: {c.evidence}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      ))}
      {board.reported && run.report && (
        <div className="space-y-2">
          <h3 className="font-medium">Report</h3>
          <div className="space-y-2 text-base">
            <CitedText text={run.report.text} calls={calls} />
          </div>
        </div>
      )}
      <details className="text-xs text-muted" open={live}>
        <summary className="cursor-pointer">
          Every step ({last} steps, {modelCalls} model calls, {tokens.toLocaleString("en-IN")} tokens
          written)
        </summary>
        <ol className="mt-2 max-h-72 space-y-1 overflow-auto">
          {run.events.slice(0, step).map((e, i) => (
            <li key={i}>
              <span className="tabular-nums">{time(e.at)}</span> {e.actor} {e.action}
              {!e.ok && `. ${e.detail}`}
            </li>
          ))}
        </ol>
      </details>
    </div>
  );
}

const SIDES = { buy: "Buy", sell: "Sell", start: "Start monthly", stop: "Stop monthly" };

export function OrderTable({ orders }: { orders: Run["proposals"][number]["orders"] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-right text-sm tabular-nums">
        <thead className="text-muted">
          <tr>
            <th className="py-1 text-left font-normal">Owner</th>
            <th className="pl-3 text-left font-normal">Order</th>
            <th className="pl-3 text-left font-normal">Fund or share</th>
            <th className="pl-3 font-normal">Amount</th>
          </tr>
        </thead>
        <tbody>
          {orders.map((o, i) => (
            <tr key={i} className="border-t border-line">
              <td className="py-1 text-left">{o.owner}</td>
              <td className="pl-3 text-left whitespace-nowrap">{SIDES[o.side]}</td>
              <td className="pl-3 text-left">{o.name}</td>
              <td className="pl-3 whitespace-nowrap">{formatRupees(o.value)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
