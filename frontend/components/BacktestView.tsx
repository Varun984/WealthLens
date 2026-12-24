"use client";

import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { Backtest } from "@/lib/api";
import { formatDate, formatPercent } from "@/lib/format";

const COLOURS = ["var(--series-1)", "var(--series-2)", "var(--series-3)"];

type Props = { backtest: Backtest; name?: string };

export function BacktestView({ backtest, name = "Strategy" }: Props) {
  const rows = [
    { name, ...backtest.strategy },
    ...Object.entries(backtest.benchmarks).map(([key, p]) => ({ name: key, ...p })),
  ];
  const points = backtest.curve.map((p) => ({ date: p.date, ...p.values, [name]: p.values.Strategy }));
  return (
    <>
      <p className="text-sm text-muted">
        Growth of ₹1, {formatDate(backtest.start)} to {formatDate(backtest.end)}, after{" "}
        {formatPercent(backtest.cost_per_trade)} cost per trade
      </p>
      <div className="h-56">
        <ResponsiveContainer>
          <LineChart data={points} margin={{ top: 4, right: 8, bottom: 0, left: -16 }}>
            <CartesianGrid stroke="var(--line)" vertical={false} />
            <XAxis
              dataKey="date"
              tickFormatter={(d: string) => d.slice(0, 4)}
              ticks={points.filter((p) => p.date.slice(5, 7) === "01").map((p) => p.date)}
              tick={{ fill: "var(--muted)", fontSize: 12 }}
              stroke="var(--line)"
            />
            <YAxis
              domain={["auto", "auto"]}
              tick={{ fill: "var(--muted)", fontSize: 12 }}
              stroke="var(--line)"
            />
            <Tooltip
              labelFormatter={(d) => formatDate(String(d))}
              formatter={(v) => `₹${Number(v).toFixed(2)}`}
              contentStyle={{ background: "var(--surface)", borderColor: "var(--line)" }}
              itemStyle={{ color: "var(--ink)" }}
            />
            <Legend
              iconType="plainline"
              formatter={(name) => <span className="text-xs text-ink">{name}</span>}
            />
            {rows.map(({ name }, i) => (
              <Line
                key={name}
                // A function, because these names contain characters a path would split on.
                dataKey={(p: Record<string, number>) => p[name]}
                name={name}
                stroke={COLOURS[i]}
                strokeWidth={2}
                dot={false}
                isAnimationActive={false}
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-right text-xs tabular-nums">
          <thead className="text-muted">
            <tr>
              <th className="py-1 text-left font-normal">Out of sample</th>
              <th className="pl-3 font-normal">Return a year</th>
              <th className="pl-3 font-normal">Sharpe</th>
              <th className="pl-3 font-normal">Max drawdown</th>
              <th className="pl-3 font-normal">Turnover a year</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.name} className="border-t border-line">
                <th className="py-1 text-left font-normal">{r.name}</th>
                <td>{formatPercent(r.cagr)}</td>
                <td>{r.sharpe.toFixed(2)}</td>
                <td>{formatPercent(r.max_drawdown)}</td>
                <td>{formatPercent(r.annual_turnover, 0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
