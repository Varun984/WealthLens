"""Read a CAMS or KFintech consolidated account statement (CAS) with casparser."""

import io
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

import casparser
from casparser.exceptions import CASParseError, IncorrectPasswordError
from casparser.types import CASData

from app.core.models import AssetClass, Holding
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


def to_holdings(data: Any, known: Mapping[str, Instrument]) -> Parsed:  # noqa: ANN401
    """Turn casparser's result into holdings, skipping schemes that have been fully redeemed."""
    holdings: list[Holding] = []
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
    return Parsed(holdings, warnings)
