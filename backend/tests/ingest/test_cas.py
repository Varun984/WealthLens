from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.core.models import AssetClass
from app.ingest import cas
from app.ingest.models import IngestError
from app.market.cache import MarketCache
from scripts.generate_demo import DEMO_PASSWORD


@pytest.fixture
def pdf(demo_dir: Path) -> bytes:
    return (demo_dir / "sharma_cas.pdf").read_bytes()


def entry(kind: str, day: date, units: str, amount: str) -> SimpleNamespace:
    return SimpleNamespace(type=kind, date=day, units=Decimal(units), amount=Decimal(amount))


def scheme(**changes: Any) -> SimpleNamespace:  # noqa: ANN401
    fields: dict[str, Any] = {
        "scheme": "HDFC Large Cap Fund",
        "isin": "INF179K01BE2",
        "type": "EQUITY",
        "open": Decimal(0),
        "close": Decimal("10.000"),
        "transactions": [entry("PURCHASE", date(2026, 1, 5), "10.000", "900.00")],
        "valuation": SimpleNamespace(
            date=date(2026, 12, 22), nav=Decimal("100"), value=Decimal("1000.00")
        ),
    }
    return SimpleNamespace(**(fields | changes))


def statement(*schemes: SimpleNamespace, warnings: list[str] | None = None) -> SimpleNamespace:
    folio = SimpleNamespace(folio="123 / 4", name="RAJESH SHARMA", schemes=list(schemes))
    return SimpleNamespace(
        folios=[folio],
        investor_info=SimpleNamespace(name="RAJESH SHARMA"),
        parse_warnings=warnings or [],
    )


def test_wrong_password(pdf: bytes, cache: MarketCache) -> None:
    with pytest.raises(IngestError, match="password") as err:
        cas.parse_cas_pdf(pdf, "not-the-password", cache.instruments())
    assert "not-the-password" not in str(err.value)


@pytest.mark.parametrize("content", [b"", b"this is not a pdf"])
def test_not_a_pdf(content: bytes, cache: MarketCache) -> None:
    with pytest.raises(IngestError):
        cas.parse_cas_pdf(content, "x", cache.instruments())


def test_pdf_from_another_issuer(cache: MarketCache) -> None:
    from io import BytesIO

    from reportlab.pdfgen.canvas import Canvas

    buffer = BytesIO()
    canvas = Canvas(buffer)
    canvas.drawString(50, 700, "An electricity bill")
    canvas.save()
    with pytest.raises(IngestError, match="CAMS or KFintech"):
        cas.parse_cas_pdf(buffer.getvalue(), "", cache.instruments())


def test_demo_statement_reads_every_scheme(pdf: bytes, cache: MarketCache) -> None:
    parsed = cas.parse_cas_pdf(pdf, DEMO_PASSWORD, cache.instruments())
    assert len(parsed.holdings) == 6
    assert {h.owner for h in parsed.holdings} == {"Rajesh Sharma"}
    assert parsed.warnings == []


def test_closed_schemes_are_skipped(cache: MarketCache) -> None:
    parsed = cas.to_holdings(statement(scheme(), scheme(close=Decimal(0))), cache.instruments())
    assert len(parsed.holdings) == 1


def test_scheme_without_isin_fails_rather_than_understating_wealth(cache: MarketCache) -> None:
    with pytest.raises(IngestError, match="ISIN"):
        cas.to_holdings(statement(scheme(isin=None)), cache.instruments())


def test_value_that_disagrees_with_units_times_nav_is_flagged(cache: MarketCache) -> None:
    parsed = cas.to_holdings(statement(scheme(close=Decimal("12"))), cache.instruments())
    assert "units x NAV" in parsed.warnings[0]


def test_parser_warnings_are_passed_on(cache: MarketCache) -> None:
    parsed = cas.to_holdings(statement(scheme(), warnings=["row missing"]), cache.instruments())
    assert parsed.warnings == ["CAS: row missing"]


def test_unlisted_fund_uses_the_statement_type(cache: MarketCache) -> None:
    unlisted = scheme(isin="INF209K01VA3", type="DEBT")
    parsed = cas.to_holdings(statement(unlisted), cache.instruments())
    assert parsed.holdings[0].asset_class is AssetClass.DEBT
    assert "INF209K01VA3" in parsed.warnings[0]


def test_sales_use_up_the_oldest_purchases_first() -> None:
    history = [
        entry("PURCHASE", date(2024, 1, 5), "10.000", "1000.00"),
        entry("PURCHASE_SIP", date(2025, 1, 5), "10.000", "1500.00"),
        entry("REDEMPTION", date(2026, 1, 5), "-14.000", "-2000.00"),
        entry("STT_TAX", date(2026, 1, 5), "0", "0.02"),
    ]
    lots = cas.open_lots(scheme(transactions=history, close=Decimal("6.000")), "R", "1")
    assert lots is not None
    assert [(x.bought, x.units, x.cost) for x in lots] == [
        (date(2025, 1, 5), Decimal("6.000"), Decimal("900.00"))
    ]


@pytest.mark.parametrize(
    "changes",
    [
        {"open": Decimal("5.000")},
        {"close": Decimal("11.000")},
        {"transactions": [entry("BONUS", date(2026, 1, 5), "10.000", "0")]},
    ],
)
def test_an_incomplete_history_gives_no_lots(changes: dict[str, Any]) -> None:
    assert cas.open_lots(scheme(**changes), "R", "1") is None


def test_demo_lots_add_up_to_the_holdings(pdf: bytes, cache: MarketCache) -> None:
    parsed = cas.parse_cas_pdf(pdf, DEMO_PASSWORD, cache.instruments())
    for h in parsed.holdings:
        assert sum(x.units for x in parsed.lots if x.isin == h.isin) == h.units
