import json
import shutil
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from app.core.models import AssetClass
from app.market.cache import CacheError, MarketCache


@pytest.fixture
def cache_copy(cache: MarketCache, tmp_path: Path) -> Path:
    shutil.copytree(cache.root, tmp_path / "cache")
    return tmp_path / "cache"


def test_every_instrument_has_history(cache: MarketCache) -> None:
    instruments = cache.instruments()
    assert all(isin == i.isin for isin, i in instruments.items())
    prices = cache.prices([i.symbol for i in instruments.values() if i.symbol])
    navs = cache.navs([i.isin for i in instruments.values() if i.kind == "fund"])
    assert prices.notna().any().all()
    assert navs.notna().any().all()


def test_instrument_lookup(cache: MarketCache) -> None:
    gold = cache.instruments()["INF204KB17I5"]
    assert gold.asset_class is AssetClass.GOLD
    assert gold.symbol == "GOLDBEES.NS"


def test_prices_are_wide_sorted_and_end_at_the_manifest_date(cache: MarketCache) -> None:
    prices = cache.prices(["INFY.NS", "TCS.NS"])
    assert list(prices.columns) == ["INFY.NS", "TCS.NS"]
    assert prices.index.is_monotonic_increasing and prices.index.is_unique
    assert prices.index[-1] == pd.Timestamp(cache.source("prices").as_of)


def test_unknown_symbol_fails_clearly(cache: MarketCache) -> None:
    with pytest.raises(CacheError, match=r"NOPE\.NS.*refresh_cache"):
        cache.prices(["NOPE.NS"])


def test_missing_file_fails_clearly_without_fetching(cache_copy: Path) -> None:
    (cache_copy / "prices.parquet").unlink()
    with pytest.raises(CacheError, match="refresh_cache"):
        MarketCache(cache_copy).prices(["INFY.NS"])


def test_changed_file_is_detected(cache_copy: Path) -> None:
    with (cache_copy / "navs.parquet").open("ab") as f:
        f.write(b"x")
    with pytest.raises(CacheError, match="does not match"):
        MarketCache(cache_copy).navs(["INF179K01YV8"])


def test_source_comes_from_the_manifest(cache: MarketCache) -> None:
    manifest = json.loads((cache.root / "manifest.json").read_text())
    source = cache.source("navs")
    assert source.as_of == date.fromisoformat(manifest["navs"]["as_of"])
    assert source.ref == "data/cache/navs.parquet"


def test_crash_days_are_kept_and_feed_errors_are_not(cache: MarketCache) -> None:
    prices = cache.prices(["INFY.NS", "RELIANCE.NS", "GOLDBEES.NS", "MON100.NS"])
    assert prices.loc["2020-03-23", "INFY.NS"] > 0
    assert prices.loc["2020-03-20", "RELIANCE.NS"] > 0
    assert pd.isna(prices.loc["2019-12-19", "GOLDBEES.NS"])  # 100 times too small
    assert pd.isna(prices.loc["2026-12-21", "MON100.NS"])  # no trades: the feed gave the NAV
