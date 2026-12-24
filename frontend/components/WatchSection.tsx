"use client";

import { useEffect, useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceDot,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Card } from "@/components/Card";
import { AgentFlow } from "@/components/AgentFlow";
import { RunBoard } from "@/components/RunBoard";
import { StepControl, useSteps } from "@/components/Steps";
import type { Run, ToolResult, Wake, WatchYear } from "@/lib/api";
import { datesInText, formatDate, formatRupees } from "@/lib/format";

const TICK_MS = 350;
const WAKE_MS = 2600; // long enough to read why it woke
const LAKH = 100_000;
const FIRST_OF_QUARTER = ["01", "04", "07", "10"];

export function WatchSection({ result }: { result: ToolResult<WatchYear> }) {
  const year = result.data;
  const end = year.points.length;
  const [shown, setShown] = useState(end);
  const [playing, setPlaying] = useState(false);

  const running = playing && shown < end;
  const today = year.points[shown - 1].day;
  const awake = year.wakes.some((w) => w.day === today);

  useEffect(() => {
    if (!running) return;
    const timer = setTimeout(() => setShown(shown + 1), awake ? WAKE_MS : TICK_MS);
    return () => clearTimeout(timer);
  }, [running, shown, awake]);

  const wakes = year.wakes.filter((w) => w.day <= today);
  const latest = wakes[wakes.length - 1];
  const all = year.points.map((p) => p.watched - p.untouched);
  // Days still to come keep their place on both axes, so the scale doesn't move while playing.
  const points = year.points.map((p, i) => ({
    day: p.day,
    difference: i < shown ? all[i] : null,
  }));
  const scale = [
    Math.floor(Math.min(0, ...all) / LAKH) * LAKH,
    Math.ceil(Math.max(0, ...all) / LAKH) * LAKH,
  ];

  function play() {
    setShown(1);
    setPlaying(true);
  }

  return (
    <Card
      title="The watcher: an agent that works when nobody asks"
      subtitle={`A replay of ${formatDate(year.start)} to ${formatDate(year.end)}. Rules in code notice changes. The agent then decides whether one matters, and either stays quiet and says why, or sends in the review team. On each day it saw only data up to that day.`}
      sources={result.sources}
      warnings={result.warnings}
    >
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <button
          onClick={running ? () => setPlaying(false) : play}
          className="rounded bg-accent px-4 py-2 text-on-accent"
        >
          {running ? "Stop" : "Play the year"}
        </button>
        <span className="text-lg font-semibold tabular-nums">{formatDate(today)}</span>
      </div>
      <Timeline
        year={year}
        today={today}
        onChoose={(day) => {
          setPlaying(false);
          setShown(year.points.findIndex((p) => p.day >= day) + 1);
        }}
      />
      <p className="min-h-18 max-w-[75ch] text-base" aria-live={running ? "polite" : "off"}>
        {awake ? (
          <>
            <strong className="font-semibold">
              {latest.action === "investigate" ? "Sent in the team." : "Woke, and stayed quiet."}
            </strong>{" "}
            {datesInText(latest.reason)}
          </>
        ) : (
          `Quiet since ${formatDate(latest.day)}.`
        )}
      </p>
      <Summary year={year} />
      <figure className="space-y-1">
        <figcaption className="text-sm text-muted">
          Value of the portfolio compared with doing nothing, before any tax still to come
        </figcaption>
        <div className="h-52">
          <ResponsiveContainer>
            <LineChart data={points} margin={{ top: 8, right: 12, bottom: 0, left: 4 }}>
              <CartesianGrid stroke="var(--line)" vertical={false} />
              <XAxis
                dataKey="day"
                ticks={firstOfQuarters(points.map((p) => p.day))}
                tickFormatter={(d: string) => formatDate(d).slice(-8)}
                tick={{ fill: "var(--muted)", fontSize: 12 }}
                stroke="var(--line)"
              />
              <YAxis
                width={72}
                domain={scale}
                tickFormatter={(v: number) => formatRupees(v)}
                tick={{ fill: "var(--muted)", fontSize: 12 }}
                stroke="var(--line)"
              />
              <ReferenceLine y={0} stroke="var(--muted)" />
              <Tooltip
                labelFormatter={(d) => formatDate(String(d))}
                formatter={(v) => [formatRupees(Number(v)), "Against doing nothing"]}
                contentStyle={{ background: "var(--surface)", borderColor: "var(--line)" }}
                itemStyle={{ color: "var(--ink)" }}
              />
              <Line
                dataKey="difference"
                stroke="var(--series-1)"
                strokeWidth={2}
                dot={false}
                isAnimationActive={false}
              />
              {wakes.map((w) => (
                <ReferenceDot
                  key={w.day}
                  x={w.day}
                  y={points.find((p) => p.day === w.day)?.difference ?? 0}
                  r={5}
                  fill={w.action === "investigate" ? "var(--turmeric)" : "var(--surface)"}
                  stroke="var(--turmeric)"
                  strokeWidth={2}
                />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </div>
      </figure>
      <ol>
        {[...wakes].reverse().map((w) => (
          <WakeView key={w.day} wake={w} />
        ))}
      </ol>
    </Card>
  );
}

const share = (year: WatchYear, day: string) => {
  const from = Date.parse(year.start);
  return ((Date.parse(day) - from) / (Date.parse(year.end) - from)) * 100;
};

function monthStarts(year: WatchYear): string[] {
  const [y, m] = year.start.split("-").map(Number);
  return Array.from({ length: 12 }, (_, i) =>
    new Date(Date.UTC(y, m + i, 1)).toISOString().slice(0, 10),
  ).filter((day) => day <= year.end);
}

type TimelineProps = { year: WatchYear; today: string; onChoose: (day: string) => void };

/** The whole year at a glance: long quiet stretches, and the few days it woke. */
function Timeline({ year, today, onChoose }: TimelineProps) {
  const now = share(year, today);
  return (
    <div className="space-y-2">
      <div className="relative mx-3 h-16">
        <div className="absolute inset-x-0 top-1/2 h-1 -translate-y-1/2 rounded bg-line" />
        <div
          className="absolute left-0 top-1/2 h-1 -translate-y-1/2 rounded bg-accent transition-[width] duration-300 ease-linear"
          style={{ width: `${now}%` }}
        />
        {year.wakes.map((w) => {
          const past = w.day <= today;
          const investigated = w.action === "investigate";
          const size = investigated ? "size-6" : "size-4";
          const look = !past
            ? "border-line bg-surface"
            : investigated
              ? "border-turmeric bg-turmeric"
              : "border-turmeric bg-surface";
          return (
            <button
              key={w.day}
              type="button"
              onClick={() => onChoose(w.day)}
              title={`${formatDate(w.day)}: ${investigated ? "investigated" : "stayed quiet"}`}
              aria-label={`Go to ${formatDate(w.day)}, when it ${investigated ? "investigated" : "woke and stayed quiet"}`}
              className="absolute top-1/2 grid size-8 -translate-x-1/2 -translate-y-1/2 place-items-center"
              style={{ left: `${share(year, w.day)}%` }}
            >
              <span
                className={`${size} rounded-full border-[3px] transition-colors duration-300 ${look} ${w.day === today ? "asking" : ""}`}
              />
            </button>
          );
        })}
      </div>
      <div aria-hidden className="relative mx-3 h-5 text-xs text-muted">
        {monthStarts(year).map((day, i) => (
          <span
            key={day}
            className={`absolute -translate-x-1/2 ${i % 3 ? "hidden sm:inline" : ""}`}
            style={{ left: `${share(year, day)}%` }}
          >
            {new Date(day).toLocaleDateString("en-GB", { month: "short", timeZone: "UTC" })}
          </span>
        ))}
      </div>
      <p className="text-xs text-muted">
        Filled marks are investigations. Open marks are days it woke and stayed quiet.
      </p>
    </div>
  );
}

function firstOfQuarters(days: string[]): string[] {
  const seen = new Set<string>();
  return days.filter((d) => {
    const month = d.slice(0, 7);
    if (!FIRST_OF_QUARTER.includes(d.slice(5, 7)) || seen.has(month)) return false;
    seen.add(month);
    return true;
  });
}

function Summary({ year }: { year: WatchYear }) {
  const investigated = year.wakes.filter((w) => w.action === "investigate");
  const useful = investigated.filter((w) => w.approved.length > 0);
  const empty = investigated.length - useful.length;
  return (
    <div className="space-y-4">
      <dl className="grid gap-4 sm:grid-cols-3">
        <Figure
          value={`${year.wakes.length} of ${year.days} days`}
          label={`it woke up. It stayed quiet on ${year.wakes.length - investigated.length} of them, with a logged reason.`}
        />
        <Figure
          value={`${useful.length} of ${investigated.length}`}
          label={`${investigated.length === 1 ? "investigation" : "investigations"} led to a proposal.${empty > 0 ? ` The other ${empty} found nothing to change, which was work for no gain.` : ""}`}
        />
        <Figure
          value={`${formatRupees(Math.abs(year.after_tax_effect))} ${year.after_tax_effect < 0 ? "worse" : "better"}`}
          label="than doing nothing, if every fund were sold and taxed on the last day"
        />
      </dl>
      <div className="overflow-x-auto">
        <table className="w-full text-right text-sm tabular-nums">
          <thead className="text-muted">
            <tr>
              <th className="py-1 text-left font-normal">Change</th>
              <th className="pl-3 font-normal">Expected after {year.years} years</th>
              <th className="pl-3 font-normal">Portfolio value so far</th>
              <th className="pl-3 font-normal">After all tax so far</th>
            </tr>
          </thead>
          <tbody>
            {year.effects.map((e) => (
              <tr key={e.day + e.title} className="border-t border-line">
                <th className="py-1 text-left font-normal">
                  {e.title}, {formatDate(e.day)}
                </th>
                <td className="pl-3 whitespace-nowrap">
                  {e.expected === null ? "Not stated" : formatRupees(e.expected)}
                </td>
                <td className="pl-3 whitespace-nowrap">{formatRupees(e.value)}</td>
                <td className="pl-3 whitespace-nowrap">{formatRupees(e.after_tax)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {year.value_effect < 0 && (
        <p className="max-w-prose text-sm">
          The portfolio itself is worth {formatRupees(-year.value_effect)} less than if nothing had
          been done, mostly because switching pays capital gains tax now instead of later. The gain
          depends on staying invested for years.
        </p>
      )}
    </div>
  );
}

function Figure({ value, label }: { value: string; label: string }) {
  return (
    <div className="flex flex-col-reverse justify-end">
      <dt className="text-sm text-muted">{label}</dt>
      <dd className="text-2xl font-semibold tabular-nums">{value}</dd>
    </div>
  );
}

function TeamRun({ run }: { run: Run }) {
  const steps = useSteps(run, false);
  return (
    <div className="space-y-6">
      <AgentFlow run={run} step={steps.step} />
      <StepControl run={run} steps={steps} />
      <RunBoard run={run} step={steps.step} live={steps.moving} />
    </div>
  );
}

function WakeView({ wake }: { wake: Wake }) {
  const verdict = wake.failed
    ? "No decision, left for a person"
    : wake.action === "investigate"
      ? "Investigated"
      : "Stayed quiet";
  return (
    <li className="grid gap-x-8 gap-y-2 border-t border-line py-4 text-sm lg:grid-cols-[9rem_minmax(0,1fr)_minmax(0,1.2fr)]">
      <p>
        <strong className="block text-base font-semibold">{formatDate(wake.day)}</strong>
        <span className={wake.action === "investigate" ? "font-medium" : "text-muted"}>{verdict}</span>
      </p>
      <ul className="max-w-prose text-muted">
        {wake.events.map((e) => (
          <li key={e.text}>{datesInText(e.text)}</li>
        ))}
      </ul>
      <div className="max-w-prose space-y-2">
        <p>{datesInText(wake.reason)}</p>
        {wake.run && (
          <p className="max-w-prose">
            {wake.run.proposals.length > 0
              ? `Proposed: ${wake.run.proposals.map((p) => p.title).join("; ")}.`
              : "The team found nothing to propose."}
          </p>
        )}
      </div>
      {wake.run && (
          <details className="lg:col-span-3">
            <summary className="cursor-pointer">Step through the team&apos;s work</summary>
            <div className="mt-3 space-y-3">
              <p className="max-w-prose font-medium">{wake.goal}</p>
              <TeamRun run={wake.run} />
            </div>
          </details>
      )}
    </li>
  );
}
