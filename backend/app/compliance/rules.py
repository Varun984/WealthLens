"""Suitability rules: does a portfolio fit a risk profile?

The limits are assumptions made for this demo. They are not taken from any regulation.
"""

from app.compliance.profile import Profile
from app.core.models import Frozen

ROUNDING = 1e-9


class Limits(Frozen):
    equity: float  # Indian and US equity, held directly or through funds
    single_stock: float  # any one directly held stock


LIMITS = {
    Profile.CONSERVATIVE: Limits(equity=0.40, single_stock=0.05),
    Profile.MODERATE: Limits(equity=0.70, single_stock=0.08),
    Profile.AGGRESSIVE: Limits(equity=0.90, single_stock=0.10),
}


class Exposure(Frozen):
    """Shares of the whole portfolio."""

    equity: float
    stocks: dict[str, float]  # by company name


class RuleResult(Frozen):
    rule: str
    limit: float
    actual: float
    passed: bool
    reason: str


class Suitability(Frozen):
    profile: Profile
    suitable: bool
    rules: list[RuleResult]


def check_suitability(exposure: Exposure, profile: Profile) -> Suitability:
    limits = LIMITS[profile]
    equity_ok = exposure.equity <= limits.equity + ROUNDING
    over = {n: w for n, w in exposure.stocks.items() if w > limits.single_stock + ROUNDING}
    largest = max(exposure.stocks.values(), default=0.0)
    rules = [
        RuleResult(
            rule="equity_cap",
            limit=limits.equity,
            actual=exposure.equity,
            passed=equity_ok,
            reason=f"Equity is {exposure.equity:.1%} of the portfolio; the {profile} limit is"
            f" {limits.equity:.0%}",
        ),
        RuleResult(
            rule="single_stock_cap",
            limit=limits.single_stock,
            actual=largest,
            passed=not over,
            reason=(
                f"Over the {profile} limit of {limits.single_stock:.0%} for one stock: "
                + ", ".join(f"{n} {w:.1%}" for n, w in over.items())
                if over
                else f"No stock is over the {profile} limit of {limits.single_stock:.0%}"
            ),
        ),
    ]
    return Suitability(profile=profile, suitable=all(r.passed for r in rules), rules=rules)
