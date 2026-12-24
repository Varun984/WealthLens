"""Valuation band: hold more of the index when its P/E is low against recent years."""

import pandas as pd

# On 31 March 2021 NSE moved the index P/E from standalone to consolidated earnings, so it fell
# from 40.43 to 33.20 while the index fell 1%. Earnings per index unit on either side of the
# change (14845.10 / 40.43 and 14690.70 / 33.20) give the factor that joins the two series.
# The factor was known on that day, so using it afterwards is not look-ahead. Before that day a
# single factor on the whole window leaves every percentile unchanged.
SPLICE_DATE = pd.Timestamp("2021-03-31")
SPLICE_FACTOR = (14845.10 / 40.43) / (14690.70 / 33.20)

WINDOW, MIN_HISTORY = 60, 36  # months
CHEAP, EXPENSIVE = 0.2, 0.8
WEIGHT_CHEAP, WEIGHT_FAIR, WEIGHT_EXPENSIVE = 1.0, 0.75, 0.5


def splice_pe(pe: pd.Series) -> pd.Series:
    """Restate P/E from before the change on the consolidated basis."""
    return pe.where(pe.index >= SPLICE_DATE, pe * SPLICE_FACTOR)


def pe_percentile(pe: pd.Series) -> pd.Series:
    """Share of the past five years, including now, with a P/E at or below today's."""
    return pe.rolling(WINDOW, min_periods=MIN_HISTORY).rank(pct=True, method="max")


def equity_weight(percentile: float) -> float:
    if percentile <= CHEAP:
        return WEIGHT_CHEAP
    return WEIGHT_EXPENSIVE if percentile >= EXPENSIVE else WEIGHT_FAIR


def valuation_targets(pe: pd.Series, symbol: str) -> pd.DataFrame:
    return pe_percentile(pe).dropna().map(equity_weight).to_frame(symbol)
