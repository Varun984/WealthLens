import { BacktestView } from "@/components/BacktestView";
import { Card } from "@/components/Card";
import type { SignalsReport, ToolResult } from "@/lib/api";
import { formatDate, formatPercent } from "@/lib/format";

export function SignalsSection({ result }: { result: ToolResult<SignalsReport> }) {
  const { momentum, valuation, regime } = result.data;
  return (
    <section className="space-y-4">
      <header>
        <h2 className="text-xl font-semibold">Market signals</h2>
        {result.warnings.map((w) => (
          <p key={w} className="text-sm text-muted">
            {w}
          </p>
        ))}
      </header>
      <div className="grid gap-4 lg:grid-cols-3">
        <Card
          title={`Regime: ${regime.regime}`}
          subtitle={`${formatPercent(regime.turbulent_probability)} chance the market is turbulent, ${formatDate(regime.as_of)}`}
          sources={result.sources}
        >
          <BacktestView backtest={regime.backtest} />
        </Card>
        <Card
          title={`Valuation: Nifty 50 P/E ${valuation.pe.toFixed(1)}`}
          subtitle={`Higher than or equal to ${formatPercent(valuation.percentile, 0)} of the past five years, ${formatDate(valuation.as_of)}`}
          sources={result.sources}
        >
          <BacktestView backtest={valuation.backtest} />
        </Card>
        <Card
          title="Momentum: 12 months, skipping the last"
          subtitle={`Strongest in the Nifty 50: ${Object.keys(momentum.leaders).slice(0, 5).join(", ")}`}
          sources={result.sources}
        >
          <BacktestView backtest={momentum.backtest} />
        </Card>
      </div>
    </section>
  );
}
