"use client";

import { useState, type FormEvent } from "react";
import { Card } from "@/components/Card";
import { METHOD_NAMES } from "@/components/OptimiserSection";
import {
  assessProfile,
  loadAudit,
  proposeRebalance,
  type Assessment,
  type AuditTrail,
  type Method,
  type Questionnaire,
  type RebalanceProposal,
  type ToolResult,
} from "@/lib/api";
import { formatInr, formatPercent } from "@/lib/format";

type Outcome = {
  assessment: Assessment;
  proposal: ToolResult<RebalanceProposal>;
  audit: ToolResult<AuditTrail>;
};

const METHODS = Object.entries(METHOD_NAMES) as [Method, string][];
const EVENTS: Record<string, string> = {
  rebalance_proposed: "Proposed",
  rebalance_blocked: "Blocked",
  switch_proposed: "Fund switch proposed",
  switch_blocked: "Fund switch blocked",
};

export function RebalanceSection({ questionnaire }: { questionnaire: Questionnaire }) {
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setProblem(null);
    try {
      const assessment = await assessProfile(
        Object.fromEntries(questionnaire.questions.map((q) => [q.id, Number(form.get(q.id))])),
      );
      const proposal = await proposeRebalance(form.get("method") as Method, assessment.profile);
      setOutcome({ assessment, proposal, audit: await loadAudit() });
    } catch (e) {
      setOutcome(null);
      setProblem((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="space-y-4">
      <h2 className="text-xl font-semibold">Rebalance</h2>
      <div className="grid items-start gap-4 lg:grid-cols-3">
        <Card title="Risk profile">
          <form onSubmit={submit} className="space-y-4 text-sm">
            {questionnaire.questions.map((q) => (
              <Choice
                key={q.id}
                name={q.id}
                legend={q.text}
                options={q.options.map((o, i) => [String(i), o])}
              />
            ))}
            <Choice name="method" legend="Which optimiser?" options={METHODS} />
            <button
              disabled={busy}
              className="rounded-md bg-accent px-4 py-2 text-on-accent disabled:opacity-50"
            >
              {busy ? "Working…" : "Propose a rebalance"}
            </button>
            {problem && <p role="alert">{problem}</p>}
          </form>
        </Card>
        {outcome && <Proposal {...outcome} />}
      </div>
    </section>
  );
}

function Choice(props: { name: string; legend: string; options: [string, string][] }) {
  return (
    <fieldset className="space-y-1">
      <legend className="mb-1 font-medium">{props.legend}</legend>
      {props.options.map(([value, label]) => (
        <label key={value} className="flex items-center gap-2">
          <input type="radio" name={props.name} value={value} required />
          {label}
        </label>
      ))}
    </fieldset>
  );
}

function Proposal({ assessment, proposal, audit }: Outcome) {
  const { plan, suitability, before, after, method } = proposal.data;
  return (
    <div className="min-w-0 space-y-4 lg:col-span-2" aria-live="polite">
      <Card
        title={
          plan
            ? `Simulated orders from ${METHOD_NAMES[method]}`
            : `Blocked: this doesn't suit a ${suitability.profile} profile`
        }
        subtitle={`Profile: ${assessment.profile}. ${assessment.reason}.`}
        sources={proposal.sources}
        warnings={proposal.warnings}
      >
        <ul className="space-y-1 text-sm">
          {suitability.rules.map((r) => (
            <li key={r.rule}>
              <strong className="font-medium">{r.passed ? "Passed" : "Failed"}:</strong> {r.reason}
            </li>
          ))}
          <li className="text-muted">
            Equity was {formatPercent(before.equity)} and would be {formatPercent(after.equity)}.
          </li>
        </ul>
        {plan && (
          <>
            <div className="max-h-112 overflow-auto pr-3">
              <table className="w-full text-right text-sm tabular-nums">
                <thead className="text-muted">
                  <tr>
                    <th className="py-1 text-left font-normal">Owner</th>
                    <th className="pl-3 text-left font-normal">Side</th>
                    <th className="pl-3 text-left font-normal">Share</th>
                    <th className="pl-3 font-normal">Units</th>
                    <th className="pl-3 font-normal">Price</th>
                    <th className="pl-3 font-normal">Value</th>
                  </tr>
                </thead>
                <tbody>
                  {plan.orders.map((o) => (
                    <tr key={`${o.owner} ${o.isin}`} className="border-t border-line">
                      <td className="py-1 text-left">{o.owner}</td>
                      <td className="pl-3 text-left">{o.side === "buy" ? "Buy" : "Sell"}</td>
                      <td className="pl-3 text-left">{o.name}</td>
                      <td className="pl-3">{o.units.toLocaleString("en-IN")}</td>
                      <td className="pl-3">{formatInr(o.price)}</td>
                      <td className="pl-3">{formatInr(o.value)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="text-sm text-muted">
              Estimated cost {formatInr(plan.estimated_cost)}, cash left {formatInr(plan.cash_left)}.
            </p>
          </>
        )}
      </Card>
      <Card
        title="Audit log"
        subtitle={
          audit.data.intact
            ? "Every proposal is recorded. No entry has been changed."
            : "Warning: an entry has been changed since it was written."
        }
        sources={audit.sources}
      >
        <ol className="max-h-56 space-y-2 overflow-auto text-sm">
          {audit.data.entries.toReversed().map((e) => (
            <li key={e.id}>
              #{e.id} {EVENTS[e.event] ?? e.event},{" "}
              {new Date(e.at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })}
              <span className="block text-muted">{e.details.reasons?.join(". ")}</span>
            </li>
          ))}
        </ol>
      </Card>
    </div>
  );
}
