# WealthLens

[![CI](https://github.com/Varun984/WealthLens/actions/workflows/ci.yml/badge.svg)](https://github.com/Varun984/WealthLens/actions/workflows/ci.yml)

A wealth-intelligence research demo for affluent Indian families. It reads a family's CAS statement and broker holdings into one portfolio, measures its risk, backtests three market signals, proposes a rebalance, checks that it suits the family, and explains every number in a chat.

**Status:** week 4 of 4. Everything works end to end, from upload to order list and chat. Deployment is next.

This is not investment advice, and it never places orders. All data in the repo about people is synthetic.

![The demo family: risk, a cited chat answer, the optimiser comparison, simulated orders, and a blocked rebalance](docs/demo.gif)

## Run it

```bash
docker compose up --build
```

The dashboard is at http://localhost:3000 and the API docs are at http://localhost:8000/docs.

Select **Load the demo family**. To see the parsers work on files, upload `data/demo/sharma_cas.pdf` (password `AAAPS0000A`, an invented PAN) and `data/demo/sharma_broker.csv` instead.

Only the chat needs an API key. Create a free one in [Google AI Studio](https://aistudio.google.com/apikey), copy `.env.example` to `.env` and paste it there. Google may use free-tier text to improve its products, so the chat refuses any portfolio that was not loaded from the demo files.

## Develop

Needs [uv](https://docs.astral.sh/uv/) and Node 26.

```bash
cd backend && uv sync && uv run pytest
cd frontend && npm ci && npm test
```

## How it fits together

```mermaid
flowchart TD
    user["Dashboard and chat (Next.js)"] --> api["API (FastAPI)"]
    api --> agent["Agent: plans, calls tools, checks every number"]
    agent <--> gemini["Gemini API"]
    agent --> tools
    api --> tools
    subgraph tools["Tools: tested Python, JSON with sources"]
        risk["Risk"]
        signals["Signals"]
        optimise["Optimise: mean-variance, RA-HRL"]
        execution["Execution: simulated orders"]
        compliance["Compliance: suitability, audit log"]
    end
    ingest["Ingest: CAS PDF, broker CSV"] --> store[("Portfolio store")]
    api --> ingest
    tools --> store
    tools --> cache[("Cached prices and NAVs")]
    research["research: PPO + TD3 training"] -. "policies.json" .-> optimise
```

| Path | What it does |
| --- | --- |
| `backend/app/core` | Shared types, the `ToolResult` envelope and the SQLite store |
| `backend/app/market` | Read-only access to cached prices and NAVs, checked against a manifest of hashes |
| `backend/app/ingest` | CAS PDF and broker CSV to one holdings table |
| `backend/app/risk` | Allocation, concentration, sectors, volatility, VaR, CVaR, drawdown and fund overlap |
| `backend/app/backtest` | One harness for every strategy: trades a day after the signal, with costs |
| `backend/app/signals` | Momentum, a Nifty P/E valuation band and an HMM regime filter |
| `backend/app/optimise` | Mean-variance and RA-HRL allocators, compared on the same stocks, dates and costs |
| `backend/app/compliance` | Risk questionnaire, suitability limits and an append-only audit log |
| `backend/app/execution` | Target weights to a simulated whole-share order list |
| `backend/app/agent` | Chat: the model calls the tools above, and code checks its answer |
| `research` | Trains RA-HRL and exports the networks to JSON, so the app needs no deep learning library |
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

## Optimiser results

RA-HRL is a reinforcement learning allocator written for this project. Each quarter a manager (PPO) reads the market, including the HMM regime, and sets a limit on daily tail loss (CVaR). Each month a worker (TD3) tilts the weights towards four stock characteristics. A hard rule then caps each stock at 10% and moves money to cash until the limit is met.

It was trained on data before 2020. These results are out of sample, 1 January 2020 to 22 December 2026, on the same stocks and after the same costs.

| Method | Return a year | Sharpe | Max drawdown | Turnover a year |
| --- | --- | --- | --- | --- |
| Equal weights | 22.7% | 0.92 | 37.2% | 33% |
| Mean-variance | 21.6% | 0.84 | 32.1% | 216% |
| RA-HRL, average of five seeds | 14.6% | 0.55 | 38.8% | 264% |

**RA-HRL lost to both.** The five seeds on their own have Sharpe ratios from 0.45 to 0.64, so this is not one unlucky run. Most of the gap comes from 2020 and 2021: the CVaR limit looks back a year, so after the March 2020 crash it held about half the money in cash and missed the rebound. It returned -7.6% in 2020 against 30.6% for equal weights. Equal weights holding the same cash would have returned -6.9%.

The design was changed once, after a trial trained on data before 2017 and scored on 2017 to 2019. It has not been changed since the 2020 onwards results were seen.

## How the chat is kept honest

- Every number in an answer must match a tool result from that question, at the precision shown. If one does not, the model gets one chance to fix it, and then the answer is withheld.
- Every answer must cite the tool results it used. Select a citation to see the raw output.
- An answer that tells the family to buy or sell is withheld, unless the rebalance tool ran and the result suits their risk profile.
- Steps and tokens are capped for each question.

These checks catch wrong figures and common advice wording. They cannot prove that a sentence uses the right figure for the right thing.

## Deploy for free

Nothing here needs a paid plan. The backend runs on Render's free tier and the frontend on Vercel's.

1. **Backend:** in Render, create a Blueprint from this repo. `render.yaml` picks the free plan and asks for `GEMINI_API_KEY` and `WEALTHLENS_CORS_ORIGINS`, for example `["https://your-app.vercel.app"]`.
2. **Frontend:** in Vercel, import the repo with `frontend` as the root directory. Set `NEXT_PUBLIC_API_URL` to the Render address and `NEXT_PUBLIC_DEMO_ONLY` to `true`.

A public copy refuses uploads, so nobody can send it a real statement. Render stops a free service after 15 idle minutes, so the first visit after that takes about a minute, and the loaded portfolio and audit log start empty.

## Known limits

- The optimiser only uses today's Nifty 50 members that were already listed in 2010, which flatters all three methods.
- The suitability limits are assumptions made for this demo, not regulation. Orders leave out tax on gains.
- The free Gemini models are often overloaded. An answer can take a minute, or ask you to try again.
- Momentum uses today's Nifty 50 members for past dates (survivorship bias), so its returns and its benchmark's are both flattered.
- CAS support covers CAMS and KFintech statements. It has been tested on a synthetic statement in the CAMS detailed layout, not yet on a real one.
- Prices come from yfinance, which is unofficial. The refresh script drops days with no trades and prices that are plainly unit errors, and prints what it dropped.
- ETFs are valued at their market price, which can differ from NAV. On 22 December 2026 the Nasdaq 100 ETF traded about 15% above its NAV.
