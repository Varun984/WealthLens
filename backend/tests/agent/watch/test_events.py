from datetime import date

import pytest

from app.agent.watch.asof import AsOfCache, History, Ledger
from app.agent.watch.events import Memory, WatchEvent, notice
from app.compliance.profile import Profile
from app.core.models import Portfolio
from app.market.cache import MarketCache

HDFC, HDFC_DIRECT = "INF179K01BE2", "INF179K01YV8"


@pytest.fixture
def look(demo_portfolio: Portfolio, cache: MarketCache):  # noqa: ANN201
    full = History(cache.root)

    def run(
        day: date, memory: Memory | None = None, ledger: Ledger | None = None
    ) -> dict[str, list[WatchEvent]]:
        ledger = ledger or Ledger.opening(demo_portfolio, day)
        fresh = [x for x in demo_portfolio.lots if x.bought == day]
        found: dict[str, list[WatchEvent]] = {}
        events = notice(
            ledger, day, AsOfCache(full, day), Profile.MODERATE, memory or Memory(), fresh
        )
        for e in events:
            found.setdefault(e.kind, []).append(e)
        return found

    return run


def test_an_instalment_into_a_regular_plan_is_noticed(look) -> None:  # noqa: ANN001
    texts = [e.text for e in look(date(2026, 3, 4))["instalment"]]
    assert len(texts) == 2
    assert all("25,000 rupees" in t for t in texts)


def test_a_redirected_instalment_is_not(look, demo_portfolio: Portfolio) -> None:  # noqa: ANN001
    day = date(2026, 3, 4)
    ledger = Ledger.opening(demo_portfolio, day).redirect(
        [{"from_isin": HDFC, "to_isin": HDFC_DIRECT}]
    )
    assert len(look(day, None, ledger)["instalment"]) == 1


def test_a_state_is_reported_once(look) -> None:  # noqa: ANN001
    memory = Memory()
    first = look(date(2026, 3, 30), memory)
    assert "market_fall" in first
    assert "Outside" in first["limit"][0].text
    assert "tax_year" in first
    assert look(date(2026, 3, 27), memory).keys() <= {"instalment", "holding_period"}


def test_a_new_exit_load_is_news_only_when_new(look) -> None:  # noqa: ANN001
    memory = Memory()
    assert "exit_load" not in look(date(2026, 6, 12), memory)
    (event,) = look(date(2026, 6, 15), memory)["exit_load"]
    assert "Axis Midcap Fund" in event.text
    assert "3 months" in event.text
