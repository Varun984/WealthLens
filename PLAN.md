# WealthLens: build plan

Dec 23, 2026

## Goal

Build **WealthLens**: a working, agentic wealth-intelligence demo for one affluent Indian family’s portfolio, in 4 weeks.

Upload a family’s CAS statement and broker holdings. An agent consolidates them, measures risk, reads signals, proposes a rebalance, checks it against suitability rules, and explains every number in plain English.

Honest backtests, correct risk maths, clean module boundaries and reproducibility matter more than UI polish.

## Scope: MVP vs stretch

Ship the MVP by week 3 and keep week 4 for polish and the demo. Stretch items only once the MVP demo runs end to end without errors.

| Module | MVP (must ship) | Stretch (if time) |
| --- | --- | --- |
| Ingest | Parse CAS PDF (CAMS/KFintech) + a broker holdings CSV into one portfolio table | Multiple family members, US stocks, gold, FDs |
| Risk | Allocation, concentration, sector exposure, volatility, historical VaR and CVaR, max drawdown, fund overlap | Factor exposure (size, value, momentum), stress scenarios (2008, 2020) |
| Signals | 3 backtested signals: momentum, valuation band, HMM market regime | News sentiment on holdings |
| Optimise | Mean-variance baseline vs the RA-HRL allocator, compared on the same backtest | Tax-aware rebalancing (LTCG/STCG) |
| Compliance | Risk-profile questionnaire, suitability checks, audit log of every suggestion | SEBI-style disclosure report as PDF |
| Execution | Rebalance order list (buy/sell quantities), no real orders | Paper-trading simulator |
| Agent | Chat that answers from the portfolio using tools, with every number traceable | Proactive weekly brief by email |

The MVP deliberately places no real trades and gives no personalised advice: it is a research and analytics demo.

## Architecture

The agent is a thin planner: all maths lives in tested Python tools, and every tool reads and writes one portfolio store.

```text
You or an adviser  (Next.js dashboard + chat)
        |
        v
Chat agent  (plans steps, calls tools, cites every number)
        |  tool calls
        +--> Risk           VaR, CVaR, drawdown, fund overlap
        +--> Signals        momentum, valuation band, HMM regime
        +--> Optimise       mean-variance baseline vs RA-HRL allocator
        +--> Compliance     suitability rules, audit log
        +--> Execution      rebalance order list (no real orders)
                |  read / write
                v
Ingest (CAS PDF + broker CSV) --> Portfolio store (holdings, cached market data, audit log)
```

Ingest fills the store once; the agent then calls whichever tools a question needs and cites their outputs, so each number on screen traces back to a function with a unit test.

## Folder structure

One repo, two apps. Each module is a Python package under `backend/app/` with the same internal shape, so any module can be read, tested or replaced on its own.

```text
WealthLens/
├── PLAN.md
├── CLAUDE.md
├── README.md
├── docker-compose.yml
├── .env.example                  # GEMINI_API_KEY; the real .env is git-ignored
├── .gitignore                    # .env, data/private/, data/runtime/
├── .github/workflows/ci.yml      # lint + tests for backend and frontend
│
├── backend/                      # Python 3.12, FastAPI, Pydantic, pytest, ruff
│   ├── pyproject.toml
│   ├── Dockerfile
│   ├── app/
│   │   ├── main.py               # FastAPI app; mounts one router per module
│   │   ├── config.py             # typed settings (paths, risk-free rate, costs)
│   │   ├── core/                 # shared: Holding, Portfolio, ToolResult, SQLite store
│   │   ├── market/               # shared: read-only access to the local data cache
│   │   ├── backtest/             # shared: one harness for signals and allocators
│   │   ├── ingest/
│   │   ├── risk/
│   │   ├── signals/
│   │   ├── optimise/
│   │   ├── compliance/
│   │   ├── execution/
│   │   └── agent/
│   ├── scripts/                  # generate_demo.py, refresh_cache.py (only code that uses the network for data)
│   └── tests/                    # mirrors app/; fixtures/ holds small cached samples
│
├── frontend/                     # Next.js, Tailwind, Recharts
│   ├── package.json
│   ├── Dockerfile
│   ├── app/                      # dashboard and chat pages
│   ├── components/
│   └── lib/                      # typed API client
│
├── data/
│   ├── demo/                     # synthetic Sharma family: CAS PDF, broker CSV, expected holdings
│   ├── cache/                    # committed snapshot of prices, NAVs, index P/E, fund holdings
│   ├── runtime/                  # git-ignored: SQLite database, audit log
│   └── private/                  # git-ignored: any real statement used for local testing
│
└── research/                     # RA-HRL allocator built here: training code, trained weights, feature config
```

**Inside each module**

| File | Holds |
| --- | --- |
| `models.py` | Pydantic inputs and outputs |
| `service.py` (or one file per topic, e.g. `risk/var.py`) | Pure, typed functions: data in, result out, no I/O |
| `tool.py` | The agent tool: loads data, calls the pure functions, returns a `ToolResult` |
| `router.py` | FastAPI endpoint returning the same `ToolResult` to the dashboard |

**Dependency rules**

- Modules may import `core`, `market` and `backtest`, never each other. Only `agent` knows about all the tools.
- Dashboard and agent share the same tool functions, so a number can never differ between them.
- Every tool returns one JSON envelope:

```json
{
  "tool": "risk.var",
  "data": { "var_95": 0.0, "cvar_95": 0.0 },
  "sources": [
    { "id": "prices", "ref": "data/cache/prices.parquet", "as_of": "YYYY-MM-DD" }
  ],
  "warnings": []
}
```

## Tech stack

Python does the maths, a thin TypeScript UI shows it, and a language model drives the agent through typed tools. Every choice below is common, free to run and easy for Claude Code to scaffold.

| Layer | Choice | Why |
| --- | --- | --- |
| Backend API | Python 3.12, FastAPI, Pydantic | Quant libraries live in Python; typed schemas double as agent tool definitions |
| Quant | pandas, numpy, scipy, PyPortfolioOpt, hmmlearn; RA-HRL built with PyTorch / Stable-Baselines3 | Proven libraries for risk, optimisation and regimes |
| PDF parsing | pdfplumber (+ casparser for CAS statements) | CAS PDFs are password-protected and structured; casparser handles most of the work |
| Agent | Google Gemini API, free tier, with function calling. The model sits behind a small interface, so Claude or another provider can replace it | Free with no card. Each module is exposed as a tool; the agent plans, calls tools and cites their outputs |
| Storage | SQLite (Postgres later), plus a JSON audit log | Zero setup for a demo, easy to inspect |
| Frontend | Next.js + Tailwind + Recharts | Clean dashboard and chat in one app |
| Quality | pytest, ruff, GitHub Actions, Docker Compose | One command to run, tests on every push |
| Deploy | Render (backend) and Vercel (frontend), both on free plans | A live link to the demo |

## Data sources

Use free public data for prices and a synthetic family portfolio for the demo, so no real person’s financial data ever sits in the repo.

| Data | Source | Notes |
| --- | --- | --- |
| Mutual fund NAVs, scheme master | AMFI daily NAV file (amfiindia.com) | Free, daily; map ISIN to scheme |
| Fund holdings (for overlap) | AMC monthly portfolio disclosures | Download a few funds’ Excel files; enough for the demo |
| Indian stock prices | yfinance (NSE tickers with .NS) or NSE bhavcopy | yfinance is unofficial: cache prices locally so the demo never depends on it |
| Global assets (S&P 500, gold, BTC) | yfinance | US equity and gold exposure |
| RA-HRL training data | Cached NSE prices from the source above | Built in this repo; same train/test split as the backtests |
| Nifty 50 P/E history | NSE daily index snapshot archive | Month-end values, cached in the repo |
| Demo portfolio | A synthetic CAS-style file + broker CSV | Build a realistic “Sharma family”: ₹2–3 Cr across funds, stocks, gold, a US ETF |

If you test the CAS parser on a real statement, use your own family’s with permission, keep it out of git and never show it in the demo.

## Week-by-week build plan

Each gate is a check you must pass before moving on; if one slips, cut from the stretch list, not from week 4.

- **Week 1, Foundations:** repo, CI, Docker; synthetic family data; Ingest (CAS + CSV); local price cache. *Gate: the demo CAS parses correctly.*
- **Week 2, Risk and signals:** Risk with tests; fund overlap; 3 backtested signals; dashboard v1.
- **Week 3, Optimise and agent:** mean-variance baseline; RA-HRL adapter; compliance and audit log; rebalance order list; agent with tools. *Gate: the MVP runs end to end. Freeze scope here.*
- **Week 4, Polish and demo:** UI polish; README, GIF, deploy; demo video. *Gate: the live demo runs without a hitch.*

Work module by module with Claude Code: ask for tests first, then the implementation, then run the tests yourself before moving to the next module.

## Task checklist

Tick a task only when its tests pass. Within each module: tests first, then the implementation, then run the tests.

### Setup

- [x] Folder structure and task checklist in PLAN.md
- [x] Plan approved by Varun
- [x] Git repo initialised, `.gitignore` in place before any data is added
- [x] Backend skeleton: FastAPI health endpoint, pytest, ruff
- [x] Frontend skeleton: Next.js, Tailwind, Recharts, lint
- [x] `docker-compose.yml` starts both apps with one command
- [ ] GitHub Actions runs lint and tests for both apps (workflow written and every step passes locally; first run needs a GitHub repo)
- [x] CLAUDE.md conventions checked: typed functions, pure tested quant code, no network in tests, `sources` on every tool

### Week 1: Foundations

**core and market**
- [x] `Holding` and `Portfolio` models: ISIN, name, asset class, units, value, owner
- [x] `ToolResult` envelope that rejects an empty `sources` list
- [x] SQLite portfolio store
- [x] `refresh_cache.py` for prices and NAVs, writing an `as_of` date with each dataset
- [x] Cache reader that fails clearly on missing data and never falls back to the network
- [x] Test guard that blocks network access during pytest

**Demo data**
- [x] Synthetic Sharma family: ₹2–3 Cr across funds, stocks, gold and US equity, from a fixed random seed
- [x] Password-protected synthetic CAS PDF that `casparser` accepts, visibly marked as synthetic
- [x] Broker holdings CSV and an expected-holdings file to test against

**ingest**
- [x] CAS PDF to holdings, using `casparser`
- [x] Broker CSV to holdings, with row-level validation errors
- [x] Merge into one table: match on ISIN, no double counting, owner kept
- [x] Handle wrong password, unsupported PDF and unknown ISIN
- [x] Agent tool and endpoint

*Gate: the demo CAS parses, and units and values match the expected-holdings file exactly.*

### Week 2: Risk and signals

**risk**
- [x] Allocation and sector exposure
- [x] Concentration: top-5 weight and HHI
- [x] Annualised volatility and max drawdown
- [x] Historical VaR and CVaR at 95%, with sign convention and horizon stated
- [x] Mutual fund overlap from cached AMC disclosures
- [x] Hand-calculated test cases for every metric
- [x] Agent tool and endpoint

**backtest (shared)**
- [x] Harness with a fixed date split, transaction costs, and signals traded only from the next period
- [x] Metrics: CAGR, Sharpe, max drawdown, turnover
- [x] Look-ahead test: changing future prices must not change past positions

**signals**
- [x] 12-1 momentum, with backtest
- [x] Valuation band on Nifty 50 P/E, with backtest
- [x] HMM regime detector on Nifty 50, fitted on training dates only and using filtered (not smoothed) states, with backtest
- [x] Agent tool and endpoint

**Dashboard v1**
- [x] Upload, allocation, risk metrics, overlap, signals

*Gate: every number on the dashboard comes from a tested function.*

### Week 3: Optimise and agent

**optimise**
- [x] Mean-variance baseline with PyPortfolioOpt
- [x] RA-HRL allocator built and trained in `research/`: PPO + TD3, HMM regime input, CVaR constraint, training dates only
- [x] RA-HRL training is repeatable from fixed seeds; results reported across several seeds, not the best one
- [x] RA-HRL adapter: loads the trained weights from `research/`, returns target weights that sum to 1
- [x] Both allocators run on the same assets, dates and costs
- [x] Comparison: CAGR, Sharpe, max drawdown, turnover, out-of-sample only
- [x] Agent tool and endpoint

**compliance**
- [x] Risk-profile questionnaire and scoring
- [x] Suitability rules: equity cap by profile, single-stock cap
- [x] Append-only audit log of every suggestion with its inputs and reasons
- [x] Test that existing log entries cannot be edited or removed through the app
- [x] Agent tool and endpoint

**execution**
- [x] Current vs target weights to an order list: whole units for stocks, cash left over reported
- [x] No broker connection anywhere in the code; output labelled as a simulation
- [x] Agent tool and endpoint

**agent**
- [x] Tool-use loop (Gemini free tier) over the module tools, with token and step caps
- [x] Every number in an answer is checked against tool outputs; unmatched numbers are blocked
- [x] Refuses buy/sell advice outside the computed rebalance
- [x] Tests run on hand-written API responses, with no live calls
- [x] Chat endpoint and chat page with clickable citations

*Gate: the MVP runs end to end, from upload to order list. Freeze scope here.*

### Week 4: Polish and demo

- [x] Order-list and compliance screens, UI polish
- [x] Full demo runs offline except for the Gemini API
- [x] README: architecture diagram, one-command run, CI badge, limitations
- [x] Free deployment setup: Render blueprint and Vercel steps, tried locally under the free tier's limits
- [ ] Deploy backend and frontend, after the local review
- [x] Demo GIF
- [ ] 2-minute video
- [x] Demo rehearsed 3 times in a row without a hitch

*Gate: the live demo runs without a hitch.*

### Open points

- [x] **RA-HRL is a new build:** designed, trained and tested here in week 3. Out of sample it lost to mean-variance and to equal weights; the README gives the numbers and the reason.
- [x] **RA-HRL scope:** the allocator works on Nifty 50 stocks, but the demo family also holds funds and gold. Decision: compare both allocators on the stock portion only and leave the rest unchanged.
- [x] **Nifty 50 P/E history:** taken from NSE's daily index snapshot archive. The March 2021 change from standalone to consolidated earnings is spliced.
- [x] **Survivorship bias:** using today's Nifty 50 members for past dates flatters a backtest. The limitation is stated beside the results.
- [ ] **Real CAS check:** ingest is tested on a synthetic statement only. Try one real CAMS or KFintech PDF locally from `data/private/`.

### Later

New ideas go here, not into the MVP.

- Stretch items from the scope table above
- RA-HRL: a loss limit that recovers faster after a crash. It needs a new held-out period to be judged fairly, because the 2020 onwards results have been seen

## Demo script

Five minutes, on the synthetic family:

1. **Upload:** drop in the CAS and broker CSV; the consolidated portfolio appears.
2. **Risk:** allocation, fund overlap, CVaR and drawdown, and what each means for the family.
3. **Ask the agent:** “Why is this portfolio riskier than it looks?” Click a citation to show the raw tool output.
4. **Rebalance:** compare the mean-variance and RA-HRL targets on the same backtest, then show the order list.
5. **Compliance:** change the risk profile to Conservative; a suggestion gets blocked, with the rule and the audit-log entry shown.

## Risks and guardrails

The biggest risk is breadth: seven modules done shallowly impress less than five done well. Cut stretch items first, then the Signals, never tests or the compliance log.

| Risk | Guardrail |
| --- | --- |
| Scope creep | Freeze the MVP list on day 1; anything new goes to a “later” list in PLAN.md |
| Overfitted backtests | Fixed train/test split by date, transaction costs included, report out-of-sample numbers only |
| Agent invents numbers | The agent may only state figures returned by tools; each answer lists its tool calls |
| Looks like investment advice | Label it a research demo; no buy/sell calls outside the computed rebalance; no real orders |
| Real financial data leaks | Synthetic demo data in the repo; real statements in .gitignore and never in screenshots |
| Free data source breaks on demo day | Cache all prices locally; the demo runs fully offline except the Gemini API |
| API cost and limits | Free Gemini tier with billing off; steps and tokens are capped per question, and a used-up limit gives a clear message |
| Free-tier text may be used by Google | The chat refuses any portfolio that was not loaded from the demo files |
