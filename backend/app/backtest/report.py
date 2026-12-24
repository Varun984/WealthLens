"""Out-of-sample results in the form the tools return."""

from collections.abc import Mapping
from datetime import date

import pandas as pd

from app.backtest.config import COST, TEST_START
from app.backtest.engine import BacktestRun, run_backtest
from app.backtest.metrics import Performance, performance
from app.core.models import Frozen


class CurvePoint(Frozen):
    date: date
    values: dict[str, float]


class BacktestReport(Frozen):
    start: date
    end: date
    cost_per_trade: float
    strategy: Performance
    benchmarks: dict[str, Performance]
    curve: list[CurvePoint]


def _measure(run: BacktestRun, cash: pd.Series) -> Performance:
    test = run.returns.index >= TEST_START
    return performance(run.returns[test], cash, run.turnover[test])


def out_of_sample(
    prices: pd.DataFrame,
    strategy: pd.DataFrame,
    benchmarks: Mapping[str, pd.DataFrame],
    cash: pd.Series,
) -> BacktestReport:
    """Backtest target weights and their benchmarks with the same prices, dates and costs."""
    runs = {
        name: run_backtest(prices, targets, cash, COST)
        for name, targets in {"Strategy": strategy, **benchmarks}.items()
    }
    returns = pd.DataFrame({n: r.returns for n, r in runs.items()}).loc[TEST_START:]
    growth = (1 + returns).cumprod()
    month_ends = growth.groupby(pd.DatetimeIndex(growth.index).to_period("M")).tail(1)
    return BacktestReport(
        start=returns.index[0].date(),
        end=returns.index[-1].date(),
        cost_per_trade=COST,
        strategy=_measure(runs["Strategy"], cash),
        benchmarks={n: _measure(runs[n], cash) for n in benchmarks},
        curve=[
            CurvePoint(date=day.date(), values={str(k): round(float(v), 4) for k, v in row.items()})
            for day, (_, row) in zip(
                pd.DatetimeIndex(month_ends.index), month_ends.iterrows(), strict=True
            )
        ],
    )
