"""Read a broker holdings CSV: owner, account, isin, name, units, price, as_of."""

import csv
import io
from collections.abc import Mapping
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from pydantic import ValidationError

from app.core.models import AssetClass, Holding
from app.ingest.models import IngestError, Parsed
from app.market.cache import Instrument

COLUMNS = ("owner", "account", "isin", "name", "units", "price", "as_of")
PAISA = Decimal("0.01")


def _number(text: str, column: str) -> Decimal:
    try:
        number = Decimal(text.replace(",", ""))
    except InvalidOperation:
        raise ValueError(f"{column} {text!r} is not a number") from None
    if not number.is_finite() or number <= 0:
        raise ValueError(f"{column} must be more than zero, got {text!r}")
    return number


def _parse_row(row: Mapping[str, str], known: Mapping[str, Instrument]) -> Holding:
    units, price = _number(row["units"], "units"), _number(row["price"], "price")
    instrument = known.get(row["isin"])
    return Holding(
        isin=row["isin"],
        name=instrument.name if instrument else row["name"],
        asset_class=instrument.asset_class if instrument else AssetClass.OTHER,
        units=units,
        value=(units * price).quantize(PAISA, ROUND_HALF_UP),
        owner=row["owner"],
        account=row["account"],
        as_of=date.fromisoformat(row["as_of"]),
    )


def _explain(error: ValueError) -> str:
    if isinstance(error, ValidationError):
        return "; ".join(
            f"{e['loc'][0] if e['loc'] else 'row'}: {e['msg'].removeprefix('Value error, ')}"
            for e in error.errors()
        )
    return str(error)


def parse_broker_csv(content: bytes, known: Mapping[str, Instrument]) -> Parsed:
    """Read every row, or fail listing every bad row. A partial portfolio is never returned."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise IngestError("The broker file is not a UTF-8 CSV") from None

    reader = csv.DictReader(io.StringIO(text), skipinitialspace=True)
    missing = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
    if missing:
        raise IngestError(f"The broker CSV is missing these columns: {', '.join(missing)}")

    holdings: list[Holding] = []
    problems: list[str] = []
    warnings: list[str] = []
    for raw in reader:
        line = reader.line_num
        if None in raw or None in raw.values():
            problems.append(f"line {line}: expected {len(reader.fieldnames or [])} columns")
            continue
        row = {k: v.strip() for k, v in raw.items()}
        try:
            holding = _parse_row(row, known)
        except ValueError as e:
            problems.append(f"line {line}: {_explain(e)}")
            continue
        holdings.append(holding)
        if holding.isin not in known:
            warnings.append(f"{holding.isin} ({holding.name}) is not in the instrument list")

    if problems:
        raise IngestError(f"The broker CSV has {len(problems)} bad row(s)", problems)
    if not holdings:
        raise IngestError("The broker CSV has no holdings")
    return Parsed(holdings, warnings)
