"use client";

import { useState, type FormEvent } from "react";
import { Card } from "@/components/Card";
import {
  proposeSwitch,
  type CostReport,
  type Profile,
  type SwitchProposal,
  type ToolResult,
} from "@/lib/api";
import { formatDate, formatPercent, formatRupees } from "@/lib/format";

const PROFILES: Profile[] = ["conservative", "moderate", "aggressive"];
const HORIZONS = [1, 3, 5, 10, 15];
const PLANS = { regular: "Regular", direct: "Direct", unknown: "Not known" };
const FIELD = "rounded-md border border-line bg-surface px-2 py-2";

export function CostSection({ result }: { result: ToolResult<CostReport> }) {
  const costs = result.data;
  const twice = costs.duplicates[0];
  return (
    <section className="space-y-4">
      <header>
        <h2 className="text-xl font-semibold">Portfolio audit</h2>
        <p className="text-sm text-muted">
          What the family pays distributors, and what it would take to stop.
        </p>
      </header>
      <div className="grid gap-4 sm:grid-cols-3">
        <Figure
          value={formatRupees(costs.commission_inr)}
          label={`commission a year, ${formatPercent(costs.commission_rate, 2)} of the money in funds`}
        />
        {twice && (
          <Figure
            value={formatRupees(twice.value)}
            label={`in the same shares through both ${twice.fund_a} and ${twice.fund_b}`}
          />
        )}
        <Figure
          value={formatRupees(costs.monthly_sip_in_regular_plans)}
          label="still going into regular plans every month. Sending new SIPs to direct plans instead triggers no tax."
        />
      </div>
      <div className="grid items-start gap-4 lg:grid-cols-2">
        <Card title="Commission by fund" sources={result.sources} warnings={result.warnings}>
          <div className="overflow-x-auto">
            <table className="w-full text-right text-sm tabular-nums">
              <thead className="text-muted">
                <tr>
                  <th className="py-1 text-left font-normal">Fund</th>
                  <th className="pl-3 text-left font-normal">Plan</th>
                  <th className="pl-3 font-normal">Value</th>
                  <th className="pl-3 font-normal">Rate</th>
                  <th className="pl-3 font-normal">A year</th>
                </tr>
              </thead>
              <tbody>
                {costs.funds.map((f) => (
                  <tr key={`${f.owner} ${f.isin}`} className="border-t border-line">
                    <th className="py-1 text-left font-normal">{f.name.replace(" (Regular)", "")}</th>
                    <td className="pl-3 text-left">{PLANS[f.plan]}</td>
                    <td className="pl-3 whitespace-nowrap">{formatRupees(f.value)}</td>
                    <td className="pl-3 whitespace-nowrap">
                      {f.commission_rate === null ? "Not known" : formatPercent(f.commission_rate, 2)}
                    </td>
                    <td className="pl-3 whitespace-nowrap">
                      {f.commission_inr === null ? "Not known" : formatRupees(f.commission_inr)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
        <SwitchCard />
      </div>
    </section>
  );
}

function Figure({ value, label }: { value: string; label: string }) {
  return (
    <div className="rounded-lg border border-line bg-surface p-5">
      <p className="text-3xl font-semibold tabular-nums">{value}</p>
      <p className="mt-1 text-sm text-muted">{label}</p>
    </div>
  );
}

function SwitchCard() {
  const [result, setResult] = useState<ToolResult<SwitchProposal> | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setProblem(null);
    try {
      setResult(await proposeSwitch(form.get("profile") as Profile, Number(form.get("years"))));
    } catch (e) {
      setResult(null);
      setProblem((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card
      title="Is it worth switching to direct plans?"
      subtitle="Compares every choice after exit load and capital gains tax."
      sources={result?.sources}
      warnings={result?.warnings}
    >
      <form onSubmit={submit} className="flex flex-wrap items-end gap-3 text-sm">
        <label className="space-y-1">
          <span className="block">Risk profile</span>
          <select name="profile" defaultValue="moderate" className={FIELD}>
            {PROFILES.map((p) => (
              <option key={p}>{p}</option>
            ))}
          </select>
        </label>
        <label className="space-y-1">
          <span className="block">Money stays invested for</span>
          <select name="years" defaultValue={10} className={FIELD}>
            {HORIZONS.map((y) => (
              <option key={y} value={y}>
                {y === 1 ? "1 year" : `${y} years`}
              </option>
            ))}
          </select>
        </label>
        <button
          disabled={busy}
          className="rounded-md bg-ink px-4 py-2 text-surface disabled:opacity-50"
        >
          {busy ? "Working…" : "Compare"}
        </button>
      </form>
      {problem && (
        <p role="alert" className="text-sm">
          {problem}
        </p>
      )}
      <div aria-live="polite" className="space-y-4 text-sm">
        {result && <Comparison proposal={result.data} />}
      </div>
    </Card>
  );
}

function Comparison({ proposal: { plan, suitability, audit_id } }: { proposal: SwitchProposal }) {
  if (!plan) return <p>Blocked: this would take the family further outside its risk limits.</p>;
  if (plan.options.every((o) => o.funds.length === 0)) {
    return <p>There is no regular plan here that can be switched.</p>;
  }
  const best = plan.options.find((o) => o.strategy === plan.best)!;
  const today = plan.steps[0];
  return (
    <>
      <p className="text-base">
        <strong className="font-semibold">{best.label}.</strong>{" "}
        {plan.best === "keep"
          ? "No switch pays for its own tax in this time."
          : `It leaves the family ${formatRupees(best.gain_over_keeping)} better off after ${plan.years} ${plan.years === 1 ? "year" : "years"}, with all tax paid.`}
        {plan.break_even_years !== null &&
          ` It is ahead from year ${plan.break_even_years} onwards.`}
      </p>
      <div className="overflow-x-auto">
        <table className="w-full text-right tabular-nums">
          <thead className="text-muted">
            <tr>
              <th className="py-1 text-left font-normal">Choice</th>
              <th className="pl-3 font-normal">Tax and charges on the way</th>
              <th className="pl-3 font-normal">Better than keeping</th>
            </tr>
          </thead>
          <tbody>
            {plan.options.map((o) => (
              <tr
                key={o.strategy}
                className={`border-t border-line ${o.strategy === plan.best ? "font-semibold" : ""}`}
              >
                <th className={`py-1 text-left ${o.strategy === plan.best ? "" : "font-normal"}`}>
                  {o.label}
                </th>
                <td className="pl-3 whitespace-nowrap">{formatRupees(o.tax + o.exit_load + o.levies)}</td>
                <td className="pl-3 whitespace-nowrap">{formatRupees(o.gain_over_keeping)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {today && (
        <div>
          <h3 className="font-medium">First step, {formatDate(today.day)} (simulated)</h3>
          <ul className="mt-1 space-y-1">
            {today.moves.map((m) => (
              <li key={`${m.owner} ${m.from_fund}`}>
                Move {formatRupees(m.sold)} ({formatPercent(m.share, 0)}) of {m.from_fund} to{" "}
                {m.to_fund}. {formatRupees(m.reinvested)} is reinvested.
              </li>
            ))}
          </ul>
          <p className="mt-1 text-muted">
            Tax {formatRupees(today.tax)}, exit load {formatRupees(today.exit_load)}, transaction tax
            and stamp duty {formatRupees(today.levies)}.
          </p>
        </div>
      )}
      <p className="text-muted">
        If equity grows{" "}
        {plan.sensitivity
          .map((s) => `${formatPercent(s.equity_growth, 0)} a year: ${formatRupees(s.gain_over_keeping)}`)
          .join("; ")}
        .
      </p>
      <ul className="space-y-1">
        {suitability.rules.map((r) => (
          <li key={r.rule}>
            <strong className="font-medium">{r.passed ? "Within limits" : "Outside limits"}:</strong>{" "}
            {r.reason}
          </li>
        ))}
        <li className="text-muted">Recorded as audit log entry {audit_id}.</li>
      </ul>
    </>
  );
}
