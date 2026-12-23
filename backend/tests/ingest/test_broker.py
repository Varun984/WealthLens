from decimal import Decimal

import pytest

from app.core.models import AssetClass
from app.ingest.broker import parse_broker_csv
from app.ingest.models import IngestError
from app.market.cache import MarketCache

HEADER = "owner,account,isin,name,units,price,as_of\n"
GOOD = "Priya Sharma,DEMO0002,INE467B01029,TCS,10,2533.05,2026-12-22\n"


def parse(text: str, cache: MarketCache):  # noqa: ANN201
    return parse_broker_csv(text.encode(), cache.instruments())


def test_row_becomes_a_holding(cache: MarketCache) -> None:
    parsed = parse(HEADER + GOOD, cache)
    [h] = parsed.holdings
    assert (h.isin, h.owner, h.account) == ("INE467B01029", "Priya Sharma", "DEMO0002")
    assert h.asset_class is AssetClass.EQUITY
    assert h.units == Decimal("10")
    assert h.value == Decimal("25330.50")
    assert parsed.warnings == []


def test_accepts_bom_spaces_and_thousands_separators(cache: MarketCache) -> None:
    row = ' Priya Sharma ,D1, INE467B01029 ,TCS,"1,000","2,533.00",2026-12-22\n'
    [h] = parse("\ufeff" + HEADER + row, cache).holdings
    assert (h.owner, h.units, h.value) == ("Priya Sharma", Decimal(1000), Decimal("2533000.00"))


def test_every_bad_row_is_reported_with_its_line_number(cache: MarketCache) -> None:
    text = (
        HEADER
        + GOOD
        + "Priya Sharma,D1,INE467B01028,TCS,10,2533,2026-12-22\n"
        + "Priya Sharma,D1,INE467B01029,TCS,ten,2533,2026-12-22\n"
        + "Priya Sharma,D1,INE467B01029,TCS,-1,2533,2026-12-22\n"
        + "Priya Sharma,D1,INE467B01029,TCS,NaN,2533,2026-12-22\n"
        + "Priya Sharma,D1,INE467B01029,TCS,1,2533,22/12/2026\n"
        + "Priya Sharma,D1,INE467B01029,TCS,1\n"
    )
    with pytest.raises(IngestError) as err:
        parse(text, cache)
    assert [d.split(":")[0] for d in err.value.details] == [f"line {n}" for n in range(3, 9)]


@pytest.mark.parametrize("text", ["", HEADER, "owner,isin\nA,B\n"])
def test_empty_or_wrong_columns(text: str, cache: MarketCache) -> None:
    with pytest.raises(IngestError):
        parse(text, cache)


def test_not_text(cache: MarketCache) -> None:
    with pytest.raises(IngestError, match="UTF-8"):
        parse_broker_csv(b"\xff\xfe\x00\x01", cache.instruments())


def test_unknown_isin_is_kept_and_flagged(cache: MarketCache) -> None:
    parsed = parse(HEADER + "Priya Sharma,D1,US0378331005,Apple,1,100,2026-12-22\n", cache)
    assert parsed.holdings[0].asset_class is AssetClass.OTHER
    assert "US0378331005" in parsed.warnings[0]
