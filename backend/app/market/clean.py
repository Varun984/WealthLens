"""Fix known faults in a price feed."""

from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np
import pandas as pd

SPIKE = 0.50  # NSE circuit limits make a real one-day move this large, and back, implausible
SETTLED = 0.05  # and the prices either side agree to within this
MAX_RUN = 2  # days


def find_bad_ticks(prices: pd.Series) -> pd.Series:
    """Flag one- or two-day jumps that fully reverse.

    These are unit errors in the feed, such as a price 100 times too small. The threshold is
    deliberately high: at 10% this rule removed real crash days from March 2020, which would
    have understated VaR and CVaR. The last point can't be judged, because nothing follows it.
    """
    p = prices.to_numpy(dtype=float)
    bad = np.zeros(len(p), dtype=bool)
    for run in range(1, MAX_RUN + 1):
        for i in range(1, len(p) - run):
            before, after, middle = p[i - 1], p[i + run], p[i : i + run]
            if bad[i - 1] or abs(after / before - 1) > SETTLED:
                continue
            low, high = min(before, after), max(before, after)
            if (middle < low * (1 - SPIKE)).all() or (middle > high * (1 + SPIKE)).all():
                bad[i : i + run] = True
    return pd.Series(bad, index=prices.index)


@dataclass(frozen=True)
class Correction:
    """A corporate action the feed missed or dated wrongly.

    ``ratio`` rescales every earlier price, as for a bonus issue. With no ratio it is a demerger:
    holders received shares in the new company, so the drop was not a loss. Only ``adj_close``
    changes, which makes that day's return zero.
    """

    symbol: str
    day: pd.Timestamp
    reason: str
    ratio: float | None


def apply_corrections(prices: pd.DataFrame, corrections: Iterable[Correction]) -> pd.DataFrame:
    """Return a corrected copy. A correction is skipped if the feed no longer shows the drop."""
    fixed = prices.copy()
    for c in corrections:
        rows = fixed[fixed["symbol"] == c.symbol].sort_values("date")
        before, after = rows[rows["date"] < c.day], rows[rows["date"] >= c.day]
        if before.empty or after.empty:
            continue
        drop = after["adj_close"].iloc[0] / before["adj_close"].iloc[-1]
        if drop > 0.8:
            continue
        columns = ["close", "adj_close"] if c.ratio else ["adj_close"]
        fixed.loc[before.index, columns] *= c.ratio or drop
    return fixed
