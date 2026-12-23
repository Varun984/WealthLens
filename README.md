# WealthLens

A wealth-intelligence research demo for affluent Indian families. It reads a family's CAS statement and broker holdings into one portfolio, and will go on to measure risk, read signals, propose a rebalance, check suitability and explain every number.

**Status:** week 1 of 4. Ingest works end to end. Risk, signals, optimisation, compliance, execution and the agent are not built yet.

This is not investment advice, and it never places orders. All data in the repo about people is synthetic.

## Run it

```bash
docker compose up --build
```

The dashboard is at http://localhost:3000 and the API docs are at http://localhost:8000/docs.

To load the demo family, upload `data/demo/sharma_cas.pdf` (password `AAAPS0000A`, an invented PAN) and `data/demo/sharma_broker.csv` to `POST /portfolios/demo/ingest`.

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
| `backend/scripts` | Refresh the market cache (uses the network) and rebuild the demo family (offline) |
| `data/cache`, `data/demo` | Committed snapshots, so the app and the tests run offline |
| `frontend` | Next.js dashboard |

Every tool returns JSON with `data`, `sources` and `warnings`, and a result with no source is rejected.

## Known limits

- CAS support covers CAMS and KFintech statements. It has been tested on a synthetic statement in the CAMS detailed layout, not yet on a real one.
- Prices come from yfinance, which is unofficial. The refresh script drops days with no trades and prices that are plainly unit errors, and prints what it dropped.
- ETFs are valued at their market price, which can differ from NAV. On 22 December 2026 the Nasdaq 100 ETF traded about 15% above its NAV.
