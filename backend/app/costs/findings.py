"""What a family pays in commission, and how much of its money buys the same shares twice."""

from collections.abc import Mapping

import pandas as pd


def commission_rate(regular: pd.Series, direct: pd.Series, on: pd.Timestamp) -> float:
    """How much more the direct plan grew over the past year.

    Both plans of a scheme own the same portfolio, so the gap is the extra expense of the regular
    plan, which is what pays the distributor.
    """
    both = pd.concat([regular, direct], axis=1, keys=["regular", "direct"]).dropna().loc[:on]
    year_ago = on - pd.DateOffset(years=1)
    if both.empty or both.index[0] > year_ago:
        raise ValueError("Measuring a commission needs a year of NAVs for both plans")
    then, now = both.loc[:year_ago].iloc[-1], both.iloc[-1]
    return float((now["direct"] / then["direct"]) / (now["regular"] / then["regular"]) - 1)


def duplicated_value(
    weights_a: Mapping[str, float], value_a: float, weights_b: Mapping[str, float], value_b: float
) -> float:
    """Rupees of the same shares held through both funds."""
    return sum(
        min(weights_a[i] * value_a, weights_b[i] * value_b) for i in weights_a.keys() & weights_b
    )
