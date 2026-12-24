"""Read a CAMS or KFintech consolidated account statement (CAS) with casparser."""

import io
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

import casparser
from casparser.exceptions import CASParseError, IncorrectPasswordError
from casparser.types import CASData

from app.core.models import AssetClass, Holding, Lot
from app.ingest.models import IngestError, Parsed
from app.market.cache import Instrument

_STATEMENT_TYPES = {"EQUITY": AssetClass.EQUITY, "DEBT": AssetClass.DEBT}
# Statements round units to 3 decimals and NAV to 4, so units x NAV can differ slightly.
_VALUE_TOLERANCE = Decimal("0.0005")


def parse_cas_pdf(content: bytes, password: str, known: Mapping[str, Instrument]) -> Parsed:
    try:
        data = casparser.read_cas_pdf(io.BytesIO(content), password)
    except IncorrectPasswordError:
        raise IngestError("The CAS password is wrong") from None
    except CASParseError:
        raise IngestError(
            "This PDF could not be read as a CAS. Upload the original file from CAMS or KFintech"
        ) from None
    if not isinstance(data, CASData):
        raise IngestError("NSDL and CDSL statements are not supported yet; use CAMS or KFintech")
    return to_holdings(data, known)


_BUYS = {"PURCHASE", "PURCHASE_SIP", "SWITCH_IN", "DIVIDEND_REINVEST"}
_SELLS = {"REDEMPTION", "SWITCH_OUT"}
_CHARGES = {"STT_TAX", "STAMP_DUTY_TAX", "TDS_TAX", "DIVIDEND_PAYOUT"}


def open_lots(scheme: Any, owner: str, account: str) -> list[Lot] | None:  # noqa: ANN401
    """The purchases still held, after removing sales from the oldest first.

    None when the statement can't show them all: it starts part-way through, or it has an entry
    such as a bonus or a gift, whose cost and date follow other rules.
    """
    if scheme.open != 0:
        return None
    lots: list[Lot] = []
    for t in sorted(scheme.transactions, key=lambda t: t.date):
        kind = str(getattr(t.type, "value", t.type))
        if kind in _CHARGES:
            continue
        units = Decimal(t.units or 0)
        if kind in _BUYS and units > 0:
            lots.append(
                Lot(
                    owner=owner,
                    isin=scheme.isin,
                    account=account,
                    bought=t.date,
                    units=units,
                    cost=Decimal(t.amount),
                )
            )
        elif kind in _SELLS and units < 0:
            left = -units
            while left > 0 and lots:
                oldest = lots.pop(0)
                if oldest.units > left:
                    keep = oldest.units - left
                    cost = oldest.cost * keep / oldest.units
                    lots.insert(0, oldest.model_copy(update={"units": keep, "cost": cost}))
                left -= min(left, oldest.units)
        else:
            return None
    return lots if sum(lot.units for lot in lots) == scheme.close else None


def to_holdings(data: Any, known: Mapping[str, Instrument]) -> Parsed:  # noqa: ANN401
    """Turn casparser's result into holdings, skipping schemes that have been fully redeemed."""
    holdings: list[Holding] = []
    lots: list[Lot] = []
    warnings = [f"CAS: {w}" for w in data.parse_warnings]
    for folio in data.folios:
        owner = (folio.name or data.investor_info.name).title()
        for scheme in folio.schemes:
            if scheme.close == 0:
                continue
            if not scheme.isin:
                # Dropping it would understate the family's wealth without anyone noticing.
                raise IngestError(f"No ISIN found in the CAS for {scheme.scheme!r}")
            units, value = Decimal(scheme.close), Decimal(scheme.valuation.value)
            instrument = known.get(scheme.isin)
            if instrument is None:
                warnings.append(f"{scheme.isin} ({scheme.scheme}) is not in the instrument list")
            if abs(units * Decimal(scheme.valuation.nav) - value) > value * _VALUE_TOLERANCE:
                warnings.append(f"{scheme.scheme}: printed value differs from units x NAV")
            found = open_lots(scheme, owner, folio.folio)
            if found is None:
                warnings.append(f"{scheme.scheme}: the statement doesn't show every purchase")
            lots += found or []
            holdings.append(
                Holding(
                    isin=scheme.isin,
                    name=instrument.name if instrument else scheme.scheme,
                    asset_class=instrument.asset_class
                    if instrument
                    else _STATEMENT_TYPES.get(scheme.type or "", AssetClass.OTHER),
                    units=units,
                    value=value,
                    owner=owner,
                    account=folio.folio,
                    as_of=scheme.valuation.date,
                )
            )
    if not holdings:
        raise IngestError("The CAS has no current holdings")
    return Parsed(holdings, warnings, lots)
