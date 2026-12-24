from datetime import date

import pytest

from app.costs.switch import (
    Fund,
    Strategy,
    UnitLot,
    best_funds_to_switch,
    exit_load,
    simulate,
)
from app.market.cache import ExitLoad

TODAY = date(2026, 12, 22)
LOAD = ExitLoad(start=date(2013, 1, 1), months=12, rate=0.01, free_share=0.1, on_plan_switch=True)


def fund(**changes: object) -> Fund:
    fields: dict[str, object] = {
        "equity": True, "commission": 0.01, "growth": 0.10, "loads": (),
    }  # fmt: skip
    return Fund(**(fields | changes))  # type: ignore[arg-type]


def lot(value: float, cost: float, bought: date = date(2023, 1, 2), name: str = "A") -> UnitLot:
    return UnitLot(fund=name, bought=bought, cost=cost, value=value)


def test_exit_load_uses_the_rule_in_force_when_the_units_were_bought() -> None:
    newer = LOAD.model_copy(update={"start": date(2026, 6, 15), "months": 3})
    loads = (LOAD, newer)
    # 1% of the 90% that is not free
    assert exit_load(loads, date(2026, 6, 1), TODAY, 1000, plan_switch=True) == pytest.approx(9)
    assert exit_load(loads, date(2026, 7, 1), TODAY, 1000, plan_switch=True) == 0
    assert exit_load(loads, date(2025, 6, 1), TODAY, 1000, plan_switch=True) == 0


def test_exit_load_can_be_waived_for_a_plan_switch_only() -> None:
    waived = (LOAD.model_copy(update={"on_plan_switch": False}),)
    assert exit_load(waived, date(2026, 12, 1), TODAY, 1000, plan_switch=True) == 0
    assert exit_load(waived, date(2026, 12, 1), TODAY, 1000, plan_switch=False) == pytest.approx(9)


def test_switching_now_costs_what_the_rules_say() -> None:
    result = simulate(
        [lot(1_000_000, 675_000)], {"A": fund()}, Strategy.NOW, TODAY, 5, slab_rate=0.30
    )
    first = result.steps[0]
    # Selling 10 lakh pays 10 rupees of STT. Tax is 12.5% on what is left over 1.25 lakh, plus cess.
    assert first.levies == pytest.approx(10 + 0.00005 * first.reinvested / 0.99995)
    assert first.tax == pytest.approx((325_000 - 10 - 125_000) * 0.125 * 1.04)
    assert first.reinvested + first.levies + first.tax + first.exit_load == pytest.approx(1_000_000)


def test_with_no_gain_switching_now_beats_waiting() -> None:
    lots, funds = [lot(1_000_000, 1_000_000)], {"A": fund()}
    final = {s: simulate(lots, funds, s, TODAY, 5, slab_rate=0.30).final for s in Strategy}
    assert final[Strategy.NOW] == pytest.approx(max(final.values()))
    # About five years of a 1% commission on 10 lakh growing at 10%, less tax.
    assert 50_000 < final[Strategy.NOW] - final[Strategy.KEEP] < 80_000


def test_a_large_gain_and_a_short_horizon_favour_waiting() -> None:
    lots, funds = [lot(5_000_000, 1_000_000)], {"A": fund(commission=0.002)}
    final = {s: simulate(lots, funds, s, TODAY, 1, slab_rate=0.30).final for s in Strategy}
    assert final[Strategy.NOW] < final[Strategy.KEEP]


def test_staged_switching_pays_no_tax_on_the_way() -> None:
    lots = [lot(3_000_000, 2_000_000), lot(100_000, 90_000, date(2026, 11, 2))]
    result = simulate(lots, {"A": fund(loads=(LOAD,))}, Strategy.STAGED, TODAY, 5, slab_rate=0.30)
    assert len(result.steps) == 6  # now, then each April from 2027 to 2031
    assert result.steps[1].day == date(2027, 4, 1)
    assert all(s.tax == pytest.approx(0, abs=0.01) and s.exit_load == 0 for s in result.steps)
    assert result.steps[0].sold == pytest.approx(3_000_000 / 8, rel=1e-3)  # 1.25 of 10 lakh gain


def test_staged_switching_follows_first_in_first_out() -> None:
    # The older units must go first, so a newer cheap lot cannot be picked ahead of them.
    lots = [lot(3_000_000, 1_000_000), lot(500_000, 500_000, date(2025, 1, 2))]
    result = simulate(lots, {"A": fund()}, Strategy.STAGED, TODAY, 1, slab_rate=0.30)
    assert result.steps[0].sold == pytest.approx(3_000_000 / 16, rel=1e-3)


def test_debt_gains_are_left_until_the_end_when_staged() -> None:
    funds = {"A": fund(equity=False)}
    result = simulate([lot(200_000, 100_000)], funds, Strategy.STAGED, TODAY, 3, slab_rate=0.30)
    assert result.steps == []


def test_only_the_funds_where_switching_pays_are_picked() -> None:
    funds = {"A": fund(), "B": fund(equity=False, commission=0.0025, growth=0.07)}
    lots = [lot(1_000_000, 900_000), lot(1_000_000, 700_000, date(2024, 1, 2), "B")]
    assert best_funds_to_switch(lots, funds, TODAY, 5, slab_rate=0.30) == ("A",)
    picked = simulate(lots, funds, Strategy.SELECTED, TODAY, 5, slab_rate=0.30, only=("A",))
    assert [s.fund for s in picked.steps[0].sales] == ["A"]
    for other in (Strategy.KEEP, Strategy.NOW):
        assert picked.final > simulate(lots, funds, other, TODAY, 5, slab_rate=0.30).final
