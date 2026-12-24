import { BarList } from "@/components/BarList";
import { Card } from "@/components/Card";
import type { Dashboard } from "@/lib/api";
import { assetClassName, formatDate, formatInr, formatPercent } from "@/lib/format";

function Tile({ label, value, note }: { label: string; value: string; note: string }) {
  return (
    <div>
      <p className="text-sm text-muted">{label}</p>
      <p className="text-2xl font-semibold">{value}</p>
      <p className="text-xs text-muted">{note}</p>
    </div>
  );
}

const bars = (weights: Record<string, number>, name = (key: string) => key) =>
  Object.entries(weights).map(([key, value]) => ({ label: name(key), value }));

export function RiskSection({ dashboard }: { dashboard: Dashboard }) {
  const { portfolio, allocation, risk, overlap } = dashboard;
  const { concentration, sectors } = allocation.data;
  const r = risk.data;
  return (
    <>
      <Card
        title={`${formatInr(portfolio.data.total_value)} across ${portfolio.data.holdings.length} holdings`}
        subtitle={`Valued on ${formatDate(portfolio.data.as_of)}`}
        sources={risk.sources}
        warnings={[...portfolio.warnings, ...risk.warnings]}
      >
        <div className="grid grid-cols-2 gap-5 lg:grid-cols-4">
          <Tile
            label="Volatility"
            value={formatPercent(r.volatility)}
            note="a year, from daily returns"
          />
          <Tile
            label="One-day VaR, 95%"
            value={formatInr(String(r.var_95_inr))}
            note={`${formatPercent(r.var_95, 2)}: lost or exceeded on 1 day in 20`}
          />
          <Tile
            label="One-day CVaR, 95%"
            value={formatInr(String(r.cvar_95_inr))}
            note={`${formatPercent(r.cvar_95, 2)}: average loss on those days`}
          />
          <Tile
            label="Max drawdown"
            value={formatPercent(r.drawdown.depth)}
            note={`${formatDate(r.drawdown.peak)} to ${formatDate(r.drawdown.trough)}`}
          />
        </div>
        <p className="text-xs text-muted">
          {r.observations.toLocaleString("en-IN")} days, {formatDate(r.start)} to{" "}
          {formatDate(r.end)}
        </p>
      </Card>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Asset allocation" sources={portfolio.sources}>
          <BarList items={bars(allocation.data.allocation.by_asset_class, assetClassName)} />
          <h3 className="text-sm font-semibold">By owner</h3>
          <BarList items={bars(allocation.data.allocation.by_owner)} />
        </Card>
        <Card
          title="Concentration"
          subtitle={`Top 5 are ${formatPercent(concentration.top5_weight)} of the portfolio`}
          sources={portfolio.sources}
        >
          <BarList items={concentration.top5.map((t) => ({ label: t.name, value: t.weight }))} />
          <p className="text-sm text-muted">
            HHI {concentration.hhi.toFixed(3)}, as concentrated as{" "}
            {concentration.effective_holdings.toFixed(1)} equal holdings
          </p>
        </Card>
        <Card
          title="Sectors inside Indian equity"
          subtitle="Funds split into the companies they hold"
          sources={allocation.sources}
        >
          <BarList items={bars(sectors.weights).slice(0, 8)} />
          {Object.keys(sectors.weights).length > 8 && (
            <details className="text-sm">
              <summary className="cursor-pointer text-muted">Smaller sectors</summary>
              <div className="mt-2">
                <BarList items={bars(sectors.weights).slice(8)} />
              </div>
            </details>
          )}
        </Card>
      </div>

      <Card
        title="Fund overlap"
        subtitle="Share of two funds invested in the same companies"
        sources={overlap.sources}
        warnings={overlap.warnings}
      >
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-muted">
              <tr>
                <th className="py-1 font-normal">Funds</th>
                <th className="px-3 text-right font-normal">Overlap</th>
                <th className="px-3 text-right font-normal">Shared companies</th>
                <th className="font-normal">Largest shared</th>
              </tr>
            </thead>
            <tbody>
              {overlap.data.pairs.map((p) => (
                <tr key={p.fund_a + p.fund_b} className="border-t border-line align-top">
                  <td className="py-2">
                    {p.fund_a} and {p.fund_b}
                  </td>
                  <td className="px-3 py-2 text-right tabular-nums">{formatPercent(p.overlap)}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{p.common_companies}</td>
                  <td className="py-2 text-muted">
                    {p.largest_common
                      .slice(0, 3)
                      .map((c) => overlap.data.company_names[c.isin])
                      .join(", ")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card title="Holdings" sources={portfolio.sources}>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-muted">
              <tr>
                <th className="py-1 font-normal">Name</th>
                <th className="px-3 font-normal">Owner</th>
                <th className="px-3 font-normal">Asset class</th>
                <th className="px-3 text-right font-normal">Units</th>
                <th className="text-right font-normal">Value</th>
              </tr>
            </thead>
            <tbody>
              {portfolio.data.holdings.map((h) => (
                <tr key={h.owner + h.isin} className="border-t border-line">
                  <td className="py-1.5">{h.name}</td>
                  <td className="px-3">{h.owner}</td>
                  <td className="px-3">{assetClassName(h.asset_class)}</td>
                  <td className="px-3 text-right tabular-nums">
                    {Number(h.units).toLocaleString("en-IN", { maximumFractionDigits: 3 })}
                  </td>
                  <td className="text-right tabular-nums">{formatInr(h.value)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  );
}
