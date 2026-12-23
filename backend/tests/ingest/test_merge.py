from datetime import date
from decimal import Decimal

from app.core.models import Holding
from app.ingest.merge import merge_holdings


def test_same_account_in_both_files_counts_once(holding: Holding) -> None:
    merged = merge_holdings([holding], [holding])
    assert merged.holdings == [holding]
    assert "counted once" in merged.warnings[0]


def test_account_format_differences_do_not_hide_a_duplicate(holding: Holding) -> None:
    a = holding.model_copy(update={"account": "1234567 / 89"})
    b = holding.model_copy(update={"account": "1234567/89", "owner": "RAJESH SHARMA"})
    assert merge_holdings([a], [b]).holdings == [a]


def test_conflicting_duplicate_keeps_the_cas_figure_and_says_so(holding: Holding) -> None:
    broker = holding.model_copy(update={"units": Decimal("11")})
    merged = merge_holdings([holding], [broker])
    assert merged.holdings[0].units == Decimal("10")
    assert "disagree" in merged.warnings[0]


def test_same_isin_in_two_accounts_is_added_up(holding: Holding) -> None:
    other = holding.model_copy(update={"account": "DEMO0009"})
    [h] = merge_holdings([holding], [other]).holdings
    assert (h.units, h.value) == (Decimal("20"), Decimal("22360.00"))
    assert h.account == "DEMO0001; DEMO0009"


def test_two_rows_for_one_account_in_the_same_file_are_added_up(holding: Holding) -> None:
    [h] = merge_holdings([], [holding, holding]).holdings
    assert h.units == Decimal("20")
    assert h.account == "DEMO0001"


def test_owners_stay_separate(holding: Holding) -> None:
    priya = holding.model_copy(update={"owner": "Priya Sharma", "account": "DEMO0002"})
    assert [h.owner for h in merge_holdings([holding], [priya]).holdings] == [
        "Priya Sharma",
        "Rajesh Sharma",
    ]


def test_mixed_dates_are_flagged_and_the_oldest_is_kept(holding: Holding) -> None:
    older = holding.model_copy(update={"account": "D2", "as_of": date(2026, 11, 30)})
    merged = merge_holdings([holding], [older])
    assert merged.holdings[0].as_of == date(2026, 11, 30)
    assert "different dates" in merged.warnings[0]
