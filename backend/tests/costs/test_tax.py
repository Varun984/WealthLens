from datetime import date

import pytest

from app.costs.tax import Gains, classify, held_beyond, tax_due, tax_year


def test_holding_period_must_be_exceeded_not_just_reached() -> None:
    assert not held_beyond(date(2025, 12, 22), date(2026, 12, 22), 12)
    assert held_beyond(date(2025, 12, 21), date(2026, 12, 22), 12)
    assert not held_beyond(date(2024, 2, 29), date(2025, 2, 28), 12)


def test_tax_year_starts_in_april() -> None:
    assert tax_year(date(2027, 3, 31)) == 2026
    assert tax_year(date(2027, 4, 1)) == 2027


def test_each_kind_of_gain() -> None:
    today = date(2026, 12, 22)
    assert classify(True, date(2025, 1, 1), today, 10) == Gains(equity_long=10)
    assert classify(True, date(2026, 1, 1), today, 10) == Gains(equity_short=10)
    assert classify(False, date(2023, 3, 31), today, 10) == Gains(other_long=10)
    # Debt units bought from 1 April 2023 are taxed as income however long they are held.
    assert classify(False, date(2023, 4, 1), today, 10) == Gains(slab=10)


def test_long_term_equity_is_exempt_up_to_the_limit() -> None:
    assert tax_due(Gains(equity_long=125_000), 0.30) == 0
    # (225,000 - 125,000) x 12.5% x 1.04
    assert tax_due(Gains(equity_long=225_000), 0.30) == pytest.approx(13_000)


def test_the_exemption_does_not_cover_other_gains() -> None:
    assert tax_due(Gains(other_long=100_000), 0.30) == pytest.approx(13_000)
    assert tax_due(Gains(equity_short=100_000), 0.30) == pytest.approx(20_800)
    assert tax_due(Gains(slab=100_000), 0.30) == pytest.approx(31_200)


def test_short_term_losses_offset_any_gain_and_long_term_losses_only_long_term() -> None:
    assert tax_due(Gains(equity_short=-100_000, other_long=100_000), 0.30) == 0
    assert tax_due(Gains(equity_short=100_000, equity_long=-100_000), 0.30) == pytest.approx(20_800)
