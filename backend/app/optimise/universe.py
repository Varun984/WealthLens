"""The stocks the optimiser chooses from."""

import pandas as pd

from app.market.cache import MarketCache

LISTED_BY = pd.Timestamp("2010-12-31")


def stock_universe(cache: MarketCache) -> pd.DataFrame:
    """Adjusted prices of today's Nifty 50 members that were already listed by the end of 2010.

    The backtest needs the same stocks on every date, so later listings are left out.
    """
    prices = cache.prices(cache.nifty50(), "adj_close")
    return prices.loc[:, prices.loc[:LISTED_BY].notna().any()]
