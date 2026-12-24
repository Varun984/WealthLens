"""Regime signal: hold the index in calm markets and cash in turbulent ones."""

import pandas as pd


def regime_targets(probability: pd.Series, symbol: str) -> pd.DataFrame:
    """Hold the index when calm and cash when turbulent, trading only when the regime changes."""
    weight = (probability < 0.5).astype(float)
    return weight[weight.ne(weight.shift())].to_frame(symbol)
