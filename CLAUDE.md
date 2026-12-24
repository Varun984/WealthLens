# WealthLens

A conflict-free portfolio audit for affluent Indian families: ingest a CAS statement and broker holdings, measure what commissions and duplicated funds cost each year, plan the way out after tax and exit loads, check suitability, and explain every number in a chat whose reliability is measured. Risk, signals and a mean-variance rebalance support the audit.

**Read PLAN.md before starting any task.** It holds the goal, MVP scope, architecture, stack, data sources, week-by-week plan and risks. Stay inside the MVP list unless I say otherwise; put new ideas in the "later" list in PLAN.md.

## Rules

- Work one module at a time. Write tests first, then the implementation, then run the tests.
- Type every function. Quant code: pure functions with unit tests, no I/O. No network calls in tests; use cached data.
- Every agent-facing tool returns JSON with a `sources` field. The agent may only state numbers returned by tools.
- Backtests: fixed date-based train/test split, transaction costs included, report out-of-sample results only.
- Never place real orders. Never give buy/sell advice outside the computed rebalance.
- Only synthetic demo data in the repo. Real statements stay in .gitignore and never appear in code, logs or screenshots.
- Keep PLAN.md's task checklist up to date as modules are finished.

## Commands

- Backend (from `backend/`): `uv sync`, `uv run pytest`, `uv run ruff check .`, `uv run mypy`, `uv run uvicorn app.main:app --reload`
- Frontend (from `frontend/`): `npm ci`, `npm test`, `npm run lint`, `npm run dev`
- Refresh cached market data (network): `uv run python -m scripts.refresh_cache`
- Grade the live chat (network, uses API quota): `uv run python -m scripts.evaluate_agent`
- Record the review and the watcher's year (network, uses API quota): `uv run python -m scripts.record_review`, `uv run python -m scripts.record_watch`. Needed after any change to prompts, tool specs or tool results.
- Compare the team with one agent (network, uses API quota): `uv run python -m scripts.compare_agents`
- Rebuild the demo family (offline): `uv run python -m scripts.generate_demo`
