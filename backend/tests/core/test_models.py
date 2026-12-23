from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from app.core.models import Holding, Portfolio, Source, ToolResult, is_valid_isin


@pytest.mark.parametrize("isin", ["INE009A01021", "INF179K01YV8", "US0378331005"])
def test_real_isins_pass_the_check_digit(isin: str) -> None:
    assert is_valid_isin(isin)


@pytest.mark.parametrize(
    "isin", ["INE009A01022", "INE009A0102", "ine009a01021", "", "INE009A0102X"]
)
def test_bad_isins_fail(isin: str) -> None:
    assert not is_valid_isin(isin)


@pytest.mark.parametrize(
    ("field", "bad"),
    [("isin", "INE009A01022"), ("units", Decimal(0)), ("value", Decimal(-1)), ("owner", " ")],
)
def test_holding_rejects_bad_fields(holding: Holding, field: str, bad: object) -> None:
    fields: dict[str, Any] = holding.model_dump() | {field: bad}
    with pytest.raises(ValidationError):
        Holding(**fields)


def test_portfolio_total_is_the_exact_sum(holding: Holding) -> None:
    other = holding.model_copy(update={"owner": "Priya Sharma", "value": Decimal("0.10")})
    portfolio = Portfolio(id="demo", holdings=[holding, other])
    assert portfolio.total_value == Decimal("11180.10")


def test_portfolio_as_of_is_the_oldest_holding_date(holding: Holding) -> None:
    older = holding.model_copy(update={"owner": "Priya Sharma", "as_of": date(2026, 11, 30)})
    assert Portfolio(id="demo", holdings=[holding, older]).as_of == date(2026, 11, 30)


def test_portfolio_rejects_the_same_owner_and_isin_twice(holding: Holding) -> None:
    with pytest.raises(ValidationError, match="appears twice"):
        Portfolio(id="demo", holdings=[holding, holding])


def test_tool_result_requires_a_source() -> None:
    with pytest.raises(ValidationError):
        ToolResult[dict[str, int]](tool="t", data={"x": 1}, sources=[])


def test_tool_result_json_has_a_sources_field() -> None:
    source = Source(id="prices", ref="data/cache/prices.parquet", as_of=date(2026, 12, 22))
    body = ToolResult[dict[str, int]](tool="t", data={"x": 1}, sources=[source]).model_dump(
        mode="json"
    )
    assert body == {
        "tool": "t",
        "data": {"x": 1},
        "sources": [{"id": "prices", "ref": "data/cache/prices.parquet", "as_of": "2026-12-22"}],
        "warnings": [],
    }
