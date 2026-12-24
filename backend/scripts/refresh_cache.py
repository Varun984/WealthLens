"""Download market data into data/cache. The only code in the repo that fetches market data.

Run from backend/:  uv run python -m scripts.refresh_cache --end 2026-12-22

Prices come from yfinance and fund NAVs from mfapi.in (a mirror of AMFI's NAV history).
Everything else reads the files written here, so the app and the tests run offline.
"""

import argparse
from datetime import date, timedelta

import pandas as pd
import requests
import yfinance as yf

from app.config import get_settings
from app.market.clean import Correction, apply_corrections, find_bad_ticks
from scripts.manifest import record

START = date(2010, 1, 1)
INDEX_SYMBOLS = ["^NSEI"]
INDEX_FUND = "NIFTYBEES.NS"  # investable, and its adjusted price includes dividends

CORRECTIONS = [
    # The 1:2 bonus went ex on 4 June 2026, but the feed only adjusts prices from 1 January.
    Correction("TRENT.NS", pd.Timestamp("2026-01-01"), "1:2 bonus", ratio=1 / 1.5),
    Correction("ADANIENT.NS", pd.Timestamp("2015-06-03"), "ports and power demerger", ratio=None),
    Correction("TMPV.NS", pd.Timestamp("2025-10-14"), "commercial vehicle demerger", ratio=None),
]


def fetch_prices(symbols: list[str], end: date) -> pd.DataFrame:
    """Daily close (for valuation) and dividend-adjusted close (for returns), in long form."""
    raw = yf.download(
        symbols, start=START, end=end + timedelta(days=1), auto_adjust=False, progress=False
    )
    columns = {"Close": "close", "Adj Close": "adj_close", "Volume": "volume"}
    long = (
        raw[list(columns)]
        .rename(columns=columns)
        .stack(level=1, future_stack=True)
        .dropna()
        .rename_axis(["date", "symbol"])
        .reset_index()
    )
    missing = set(symbols) - set(long["symbol"])
    if missing:
        raise RuntimeError(f"No prices returned for {sorted(missing)}")
    long["date"] = pd.to_datetime(long["date"]).dt.tz_localize(None)
    long = apply_corrections(long, CORRECTIONS)
    long = long.sort_values(["symbol", "date"], ignore_index=True)
    bad = long.groupby("symbol")["close"].transform(find_bad_ticks).astype(bool)
    # With no trades the feed repeats the last price, or gives an ETF's NAV. An index has no volume.
    untraded = (long["volume"] == 0) & ~long["symbol"].isin(INDEX_SYMBOLS)
    print("Dropped bad ticks:", long[bad].to_string(), sep="\n")
    print("Dropped untraded days:", long[untraded].groupby("symbol").size().to_string(), sep="\n")
    kept = long.loc[~bad & ~untraded, ["date", "symbol", "close", "adj_close"]]
    return kept.reset_index(drop=True)


def fetch_navs(codes: dict[str, str], end: date) -> pd.DataFrame:
    """Daily NAV history for each fund, keyed by ISIN. ``codes`` maps ISIN to AMFI code."""
    frames = []
    for isin, code in codes.items():
        response = requests.get(f"https://api.mfapi.in/mf/{code}", timeout=60)
        response.raise_for_status()
        body = response.json()
        if body["meta"].get("isin_growth") not in (isin, None):
            raise RuntimeError(f"AMFI code {code} is not {isin}: {body['meta']}")
        frame = pd.DataFrame(body["data"])
        frame["date"] = pd.to_datetime(frame["date"], format="%d-%m-%Y")
        frame["nav"] = frame["nav"].astype(float)
        frame["isin"] = isin
        frames.append(frame[["date", "isin", "nav"]])
    navs = pd.concat(frames)
    navs = navs[(navs["date"] <= pd.Timestamp(end)) & (navs["nav"] > 0)]
    return navs.drop_duplicates(["isin", "date"]).sort_values(["isin", "date"], ignore_index=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--end", type=date.fromisoformat, default=date.today() - timedelta(days=1))
    end: date = parser.parse_args().end

    cache = get_settings().cache_dir
    instruments = pd.read_csv(cache / "instruments.csv", dtype=str)
    members = pd.read_csv(cache / "nifty50.csv")["symbol"] + ".NS"

    held = instruments["symbol"].dropna()
    symbols = sorted({*held, *members, INDEX_FUND}) + INDEX_SYMBOLS
    funds = instruments.dropna(subset=["amfi"])
    prices = fetch_prices(symbols, end)
    navs = fetch_navs(dict(zip(funds["isin"], funds["amfi"], strict=True)), end)

    prices.to_parquet(cache / "prices.parquet", index=False)
    navs.to_parquet(cache / "navs.parquet", index=False)
    record(cache, "instruments", "instruments.csv", end, "Curated by hand; ISINs checked")
    record(cache, "prices", "prices.parquet", prices["date"].max().date(), "yfinance (NSE)")
    record(
        cache, "navs", "navs.parquet", navs["date"].max().date(), "AMFI NAV history via mfapi.in"
    )
    print(prices.groupby("symbol")["date"].agg(["min", "max", "count"]))
    print(navs.groupby("isin")["date"].agg(["min", "max", "count"]))


if __name__ == "__main__":
    main()
