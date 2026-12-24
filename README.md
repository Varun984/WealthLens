# WealthLens

A wealth-intelligence research demo for affluent Indian families. It reads a family's CAS statement and broker holdings into one portfolio, measures its risk and backtests three market signals. It will go on to propose a rebalance, check suitability and explain every number.

**Status:** week 2 of 4. Ingest, risk, signals and the dashboard work end to end. Optimisation, compliance, execution and the agent are not built yet.

This is not investment advice, and it never places orders. All data in the repo about people is synthetic.

## Run it

```bash
docker compose up --build
```

The dashboard is at http://localhost:3000 and the API docs are at http://localhost:8000/docs.

To load the demo family, upload `data/demo/sharma_cas.pdf` (password `AAAPS0000A`, an invented PAN) and `data/demo/sharma_broker.csv` on the dashboard.

## Develop

Needs [uv](https://docs.astral.sh/uv/) and Node 26.

```bash
cd backend && uv sync && uv run pytest
cd frontend && npm ci && npm test
```

## How it fits together

| Path | What it does |
| --- | --- |
| `backend/app/core` | Shared types, the `ToolResult` envelope and the SQLite store |
| `backend/app/market` | Read-only access to cached prices and NAVs, checked against a manifest of hashes |
| `backend/app/ingest` | CAS PDF and broker CSV to one holdings table |
| `backend/app/risk` | Allocation, concentration, sectors, volatility, VaR, CVaR, drawdown and fund overlap |
| `backend/app/backtest` | One harness for every strategy: trades a day after the signal, with costs |
| `backend/app/signals` | Momentum, a Nifty P/E valuation band and an HMM regime filter |
| `backend/scripts` | Refresh the market cache (uses the network) and rebuild the demo family (offline) |
| `data/cache`, `data/demo` | Committed snapshots, so the app and the tests run offline |
| `frontend` | Next.js dashboard |

Every tool returns JSON with `data`, `sources` and `warnings`, and a result with no source is rejected.

## Signal results

Out of sample, 1 January 2020 to 22 December 2026, after a cost of 0.2% of every rupee traded. No signal beats its benchmark on Sharpe ratio.

| Signal | Return a year | Sharpe | Max drawdown | Benchmark | Return a year | Sharpe | Max drawdown |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Momentum, top 10 | 25.0% | 0.86 | 42.9% | Same stocks, equal weights | 24.0% | 0.98 | 37.8% |
| Valuation band | 11.0% | 0.45 | 27.0% | Constant 75% equity | 11.2% | 0.48 | 27.7% |
| HMM regime | 4.2% | -0.12 | 20.0% | Nifty 50 ETF, held | 12.6% | 0.47 | 36.3% |

## Known limits

- Momentum uses today's Nifty 50 members for past dates (survivorship bias), so its returns and its benchmark's are both flattered.

- CAS support covers CAMS and KFintech statements. It has been tested on a synthetic statement in the CAMS detailed layout, not yet on a real one.
- Prices come from yfinance, which is unofficial. The refresh script drops days with no trades and prices that are plainly unit errors, and prints what it dropped.
- ETFs are valued at their market price, which can differ from NAV. On 22 December 2026 the Nasdaq 100 ETF traded about 15% above its NAV.
