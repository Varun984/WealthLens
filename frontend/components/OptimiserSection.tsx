import { BacktestView } from "@/components/BacktestView";
import { Card } from "@/components/Card";
import type { OptimiseReport, ToolResult } from "@/lib/api";
import { formatDate, formatInr, formatPercent } from "@/lib/format";

export const METHOD_NAMES = { ra_hrl: "RA-HRL", mean_variance: "Mean-variance" } as const;

export function OptimiserSection({ result }: { result: ToolResult<OptimiseReport> }) {
  const { sleeve, comparison } = result.data;
  const { ra_hrl: learned, mean_variance: classic } = comparison.targets;
  const names = new Map(
    [...sleeve.current, ...learned.weights, ...classic.weights].map((w) => [w.isin, w.name]),
  );
  const weightIn = (weights: { isin: string; weight: number }[], isin: string) =>
    formatPercent(weights.find((w) => w.isin === isin)?.weight ?? 0);

  return (
    <section className="space-y-4">
      <header>
        <h2 className="text-xl font-semibold">Optimiser</h2>
        <p className="text-sm text-muted">
          Works on shares held directly: {formatInr(String(sleeve.value))},{" "}
          {formatPercent(sleeve.share_of_portfolio)} of the portfolio.
          {sleeve.left_alone.length > 0 && ` Left alone: ${sleeve.left_alone.join(", ")}.`}
        </p>
      </header>
      <div className="grid items-start gap-4 lg:grid-cols-2">
        <Card
          title="RA-HRL against mean-variance and equal weights"
          subtitle={`On the same ${comparison.universe_size} Nifty 50 stocks`}
          sources={result.sources}
          warnings={result.warnings}
        >
          <BacktestView backtest={comparison.backtest} name="RA-HRL" />
          <p className="text-xs text-muted">
            Sharpe of each training seed on its own:{" "}
            {comparison.seed_sharpes.map((s) => s.toFixed(2)).join(", ")}
          </p>
        </Card>
        <Card
          title="Weights in the direct shares"
          subtitle={`Targets decided on ${formatDate(learned.decided_on)}`}
          sources={result.sources}
        >
          <div className="max-h-112 overflow-auto pr-3">
            <table className="w-full text-right text-sm tabular-nums">
              <thead className="text-muted">
                <tr>
                  <th className="py-1 text-left font-normal">Share</th>
                  <th className="pl-3 font-normal">Now</th>
                  <th className="pl-3 font-normal">RA-HRL</th>
                  <th className="pl-3 font-normal">Mean-variance</th>
                </tr>
              </thead>
              <tbody>
                {[...names].map(([isin, name]) => (
                  <tr key={isin} className="border-t border-line">
                    <th className="py-1 text-left font-normal">{name}</th>
                    <td>{weightIn(sleeve.current, isin)}</td>
                    <td>{weightIn(learned.weights, isin)}</td>
                    <td>{weightIn(classic.weights, isin)}</td>
                  </tr>
                ))}
                <tr className="border-t border-line">
                  <th className="py-1 text-left font-normal">Cash</th>
                  <td>{formatPercent(0)}</td>
                  <td>{formatPercent(learned.cash)}</td>
                  <td>{formatPercent(classic.cash)}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </Card>
      </div>
    </section>
  );
}
