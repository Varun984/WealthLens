"""Capital gains tax on fund units for a resident individual, tax year 2026-27.

Rates and holding periods: Income-tax Act, 2025 as amended by the Finance Act, 2026, from the
ICICI Prudential AMC tax snapshot for 2026-27. Later years are assumed to keep the same rules.
Left out: surcharge, losses brought forward, and the 31 January 2018 cost rule for old units.
"""

import calendar
from dataclasses import astuple, dataclass
from datetime import date

EXEMPTION = 125_000.0  # long-term equity gains, per person and tax year
LONG_TERM = 0.125
EQUITY_SHORT_TERM = 0.20
CESS = 0.04
EQUITY_MONTHS, OTHER_MONTHS = 12, 24
DEBT_CUTOFF = date(2023, 4, 1)


@dataclass(frozen=True)
class Gains:
    """Rupees of gain, or loss when negative, by how they are taxed."""

    equity_long: float = 0.0
    equity_short: float = 0.0
    other_long: float = 0.0
    slab: float = 0.0

    def __add__(self, other: "Gains") -> "Gains":
        return Gains(*(a + b for a, b in zip(astuple(self), astuple(other), strict=True)))


def anniversary(day: date, months: int) -> date:
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def held_beyond(bought: date, on: date, months: int) -> bool:
    return on > anniversary(bought, months)


def tax_year(day: date) -> int:
    """The calendar year in which the April to March tax year began."""
    return day.year if day.month >= 4 else day.year - 1


def classify(equity: bool, bought: date, sold: date, gain: float) -> Gains:
    if equity:
        if held_beyond(bought, sold, EQUITY_MONTHS):
            return Gains(equity_long=gain)
        return Gains(equity_short=gain)
    if bought < DEBT_CUTOFF and held_beyond(bought, sold, OTHER_MONTHS):
        return Gains(other_long=gain)
    return Gains(slab=gain)


def _absorb(loss: float, gain: float) -> tuple[float, float]:
    used = min(loss, max(gain, 0.0))
    return loss - used, gain - used


def tax_due(gains: Gains, slab_rate: float) -> float:
    """Tax and cess on one person's gains for one tax year, after setting losses off."""
    short_loss = max(-gains.equity_short, 0.0) + max(-gains.slab, 0.0)
    long_loss = max(-gains.equity_long, 0.0) + max(-gains.other_long, 0.0)
    short_loss, slab = _absorb(short_loss, max(gains.slab, 0.0))
    short_loss, equity_short = _absorb(short_loss, max(gains.equity_short, 0.0))
    # Gains without an exemption absorb losses first.
    loss, other_long = _absorb(short_loss + long_loss, max(gains.other_long, 0.0))
    _, equity_long = _absorb(loss, max(gains.equity_long, 0.0))
    tax = (
        slab * slab_rate
        + equity_short * EQUITY_SHORT_TERM
        + other_long * LONG_TERM
        + max(equity_long - EXEMPTION, 0.0) * LONG_TERM
    )
    return tax * (1 + CESS)
