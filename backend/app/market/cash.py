"""The return on cash: a liquid fund stands in for the risk-free rate."""

import pandas as pd

from app.market.cache import MarketCache

CASH_FUND = "INF109K01Q49"


def cash_returns(cache: MarketCache, days: pd.DatetimeIndex) -> pd.Series:
    nav = cache.navs([CASH_FUND])[CASH_FUND]
    on_days = nav.reindex(nav.index.union(days)).ffill().reindex(days)
    return on_days.pct_change(fill_method=None).fillna(0)
