"""Turn target weights into a list of whole-share orders. Nothing here can reach a broker."""

from collections.abc import Mapping, Sequence
from decimal import ROUND_FLOOR, Decimal
from enum import StrEnum
from typing import Literal

from app.core.models import Frozen, Holding

PAISA = Decimal("0.01")


class Side(StrEnum):
    SELL = "sell"
    BUY = "buy"


class Order(Frozen):
    owner: str
    account: str
    side: Side
    isin: str
    name: str
    units: int
    price: Decimal
    value: Decimal


class Position(Frozen):
    owner: str
    isin: str
    name: str
    units: Decimal


class OrderPlan(Frozen):
    simulated: Literal[True] = True
    orders: list[Order]  # sells first, because they pay for the buys
    positions: list[Position]  # what each owner would hold afterwards
    cash_left: Decimal
    estimated_cost: Decimal


def plan_orders(
    holdings: Sequence[Holding],
    weights: Mapping[str, float],
    prices: Mapping[str, Decimal],
    names: Mapping[str, str],
    cost: Decimal,
) -> OrderPlan:
    """Move each owner's own holdings to ``weights``. Shares never cross between owners.

    ``holdings`` are the stocks that may be traded. Units are rounded down, and enough is kept
    back to pay ``cost`` on every rupee traded, so cash never goes negative.
    """
    if min(weights.values(), default=0) < 0 or sum(weights.values()) > 1 + 1e-9:
        raise ValueError("Target weights must be positive and add up to at most 100%")
    orders: list[Order] = []
    positions: list[Position] = []
    cash_left = estimated_cost = Decimal(0)
    for owner in dict.fromkeys(h.owner for h in holdings):
        own = {h.isin: h for h in holdings if h.owner == owner}
        value = sum((h.units * prices[i] for i, h in own.items()), Decimal(0))
        account = max(own.values(), key=lambda h: h.value).account
        # At most everything is sold and rebought, so costs are at most twice the rate.
        spendable = value * (1 - 2 * cost)
        cash = value
        for isin in dict.fromkeys([*own, *weights]):
            price = prices[isin]
            goal = (spendable * Decimal(str(weights.get(isin, 0.0))) / price).to_integral_value(
                ROUND_FLOOR
            )
            held = own[isin].units if isin in own else Decimal(0)
            cash -= goal * price
            if goal:
                positions.append(Position(owner=owner, isin=isin, name=names[isin], units=goal))
            if goal == held:
                continue
            traded = abs(goal - held) * price
            estimated_cost += traded * cost
            cash -= traded * cost
            orders.append(
                Order(
                    owner=owner,
                    account=own[isin].account if isin in own else account,
                    side=Side.BUY if goal > held else Side.SELL,
                    isin=isin,
                    name=names[isin],
                    units=int(abs(goal - held)),
                    price=price,
                    value=traded.quantize(PAISA),
                )
            )
        cash_left += cash
    orders.sort(key=lambda o: o.side is Side.BUY)
    return OrderPlan(
        orders=orders,
        positions=positions,
        cash_left=cash_left.quantize(PAISA),
        estimated_cost=estimated_cost.quantize(PAISA),
    )
