from decimal import Decimal

import pytest

from app.core.models import Holding
from app.execution.orders import Side, plan_orders

ITC, INFY = "INE154A01025", "INE009A01021"
PRICES = {INFY: Decimal("1000"), ITC: Decimal("300")}
NAMES = {INFY: "Infosys", ITC: "ITC"}
COST = Decimal("0.002")


def _infosys(holding: Holding, owner: str = "Rajesh Sharma", units: int = 100) -> Holding:
    return holding.model_copy(
        update={"owner": owner, "units": Decimal(units), "value": Decimal(units * 1000)}
    )


def test_half_moves_into_another_stock(holding: Holding) -> None:
    plan = plan_orders([_infosys(holding)], {INFY: 0.5, ITC: 0.5}, PRICES, NAMES, COST)
    # 100,000 less 0.4% set aside for costs is 99,600: 49 whole Infosys and 166 whole ITC.
    orders = {(o.side, o.isin): o.units for o in plan.orders}
    assert orders == {(Side.SELL, INFY): 51, (Side.BUY, ITC): 166}
    assert plan.orders[0].side is Side.SELL
    assert plan.estimated_cost == Decimal("201.60")  # 0.2% of 51,000 + 49,800
    assert plan.cash_left == Decimal("998.40")  # 51,000 - 49,800 - 201.60


def test_value_is_conserved(holding: Holding) -> None:
    plan = plan_orders([_infosys(holding)], {INFY: 0.3, ITC: 0.6}, PRICES, NAMES, COST)
    after = sum(PRICES[p.isin] * p.units for p in plan.positions)
    assert after + plan.cash_left + plan.estimated_cost == Decimal(100000)


def test_each_owner_keeps_their_own_money(holding: Holding) -> None:
    rows = [_infosys(holding), _infosys(holding, "Priya Sharma", 10)]
    plan = plan_orders(rows, {ITC: 1.0}, PRICES, NAMES, COST)
    bought = {o.owner: o.units for o in plan.orders if o.side is Side.BUY}
    assert bought == {"Rajesh Sharma": 332, "Priya Sharma": 33}


def test_no_order_when_nothing_changes(holding: Holding) -> None:
    plan = plan_orders([_infosys(holding, units=2)], {INFY: 0.6}, PRICES, NAMES, Decimal(0))
    assert [o.units for o in plan.orders] == [1]
    assert plan_orders([_infosys(holding)], {INFY: 1.0}, PRICES, NAMES, Decimal(0)).orders == []


@pytest.mark.parametrize("weights", [{INFY: 1.2}, {INFY: -0.1}])
def test_impossible_weights_are_rejected(holding: Holding, weights: dict[str, float]) -> None:
    with pytest.raises(ValueError, match="weights"):
        plan_orders([_infosys(holding)], weights, PRICES, NAMES, COST)


def test_plan_is_always_marked_as_a_simulation(holding: Holding) -> None:
    assert plan_orders([_infosys(holding)], {INFY: 1.0}, PRICES, NAMES, COST).simulated is True
