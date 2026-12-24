"""Types shared by every module."""

import re
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    computed_field,
    model_validator,
)

_ISIN_SHAPE = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]")


def is_valid_isin(isin: str) -> bool:
    """Check the shape and the ISO 6166 check digit (Luhn, with letters as 10 to 35)."""
    if not _ISIN_SHAPE.fullmatch(isin):
        return False
    digits = [int(d) for ch in isin for d in str(int(ch, 36))]
    doubled = [d * 2 if i % 2 else d for i, d in enumerate(reversed(digits))]
    return sum(d // 10 + d % 10 for d in doubled) % 10 == 0


def _require_isin(isin: str) -> str:
    if not is_valid_isin(isin):
        raise ValueError(f"{isin!r} is not a valid ISIN")
    return isin


Isin = Annotated[str, AfterValidator(_require_isin)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class AssetClass(StrEnum):
    EQUITY = "equity"
    DEBT = "debt"
    GOLD = "gold"
    US_EQUITY = "us_equity"
    CASH = "cash"
    OTHER = "other"


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")


class Holding(Frozen):
    """One security held by one owner. Units and value are exact decimals, value in INR."""

    isin: Isin
    name: Text
    asset_class: AssetClass
    units: Annotated[Decimal, Field(gt=0)]
    value: Annotated[Decimal, Field(ge=0)]
    owner: Text
    account: Text
    as_of: date


class Lot(Frozen):
    """Units of a fund bought on one day and still held. Tax and exit loads depend on these."""

    owner: Text
    isin: Isin
    account: Text
    bought: date
    units: Annotated[Decimal, Field(gt=0)]
    cost: Annotated[Decimal, Field(ge=0)]


class Source(Frozen):
    """Where a number came from."""

    id: Text
    ref: Text
    as_of: date


class Portfolio(Frozen):
    id: Text
    holdings: Annotated[list[Holding], Field(min_length=1)]
    lots: list[Lot] = []  # oldest first; only for funds whose full history was in the statement
    sources: list[Source] = []
    warnings: list[str] = []

    @model_validator(mode="after")
    def _one_row_per_owner_and_isin(self) -> Self:
        seen: set[tuple[str, str]] = set()
        for h in self.holdings:
            if (h.owner, h.isin) in seen:
                raise ValueError(f"{h.isin} appears twice for {h.owner}")
            seen.add((h.owner, h.isin))
        return self

    @computed_field  # type: ignore[prop-decorator]
    @property
    def total_value(self) -> Decimal:
        return sum((h.value for h in self.holdings), Decimal(0))

    @computed_field  # type: ignore[prop-decorator]
    @property
    def as_of(self) -> date:
        """The oldest holding date: the portfolio is only as fresh as its stalest row."""
        return min(h.as_of for h in self.holdings)


class ToolResult[T](Frozen):
    """The one JSON envelope returned to both the agent and the dashboard."""

    tool: Text
    data: T
    sources: Annotated[list[Source], Field(min_length=1)]
    warnings: list[str] = []
