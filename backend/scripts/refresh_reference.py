"""Download index members, sectors, fund disclosures and Nifty 50 valuation history.

Run from backend/:  uv run python -m scripts.refresh_reference

Fund houses each publish in their own layout, so there is one reader per layout. The fund links
change every month: update them below, along with their dates, when refreshing.
"""

import io
import re
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import pandas as pd
import pypdfium2 as pdfium
import requests

from app.config import get_settings
from scripts.manifest import record

NIFTY = "https://www.niftyindices.com"
VALUATION_START = "2012-01"
SNAPSHOTS = "https://nsearchives.nseindia.com/content/indices"
PAUSE = 0.4  # seconds between requests to the NSE archive

FUND_FILES = {
    "INF179K01YV8": (
        date(2026, 11, 30),
        "https://files.hdfcfund.com/s3fs-public/2026-12/"
        "Monthly%20HDFC%20Large%20Cap%20Fund%20-%2030%20November%202026.xlsx",
    ),
    "INF879O01027": (
        date(2026, 11, 30),
        "https://amc.ppfas.com/downloads/portfolio-disclosure/2026/"
        "PPFCF_PPFAS_Monthly_Portfolio_Report_November_30_2026.xlsx",
    ),
    "INF846K01EH3": (
        date(2026, 11, 30),
        "https://www.axismf.com/1/5/1423/1484/4575/Portfolios_Nov_2026_b7e26ed0f0.xlsx",
    ),
    # The full November file isn't published at a stable link, so this is the October factsheet.
    # It lumps equity positions under 1% into one 9.73% line, which can't be broken down.
    "INF109K016L0": (
        date(2026, 10, 31),
        "https://www.icicipruamc.com/blob/downloads/Files/Historic%20Factsheets/2026-2027/"
        "Prudent%20October%202026.pdf",
    ),
}


# Names that differ from the NSE list by more than punctuation, or are outside it.
ALIASES = {
    "Shree Cements Ltd.": "INE070A01015",
    "ICICI Prudential Life Insurance Company Ltd.": "INE726G01019",
}


def fetch(url: str) -> bytes:
    response = requests.get(url, timeout=90, headers={"User-Agent": "Mozilla/5.0"})
    response.raise_for_status()
    return response.content


def name_key(name: str) -> str:
    """Company names differ in punctuation and suffixes between publishers."""
    text = re.sub(r"\(.*?\)|[£$#^*@]", " ", name.lower().replace("&", " and "))
    words = re.sub(r"[^a-z0-9 ]", "", text).split()
    return "".join(w for w in words if w not in {"ltd", "limited", "the", "company", "co", "and"})


def is_listed_equity(isin: str) -> bool:
    """Indian ISINs carry the security type in characters 8 and 9; 01 is an equity share."""
    if isin.startswith("INE"):
        return isin[7:9] == "01"
    return not isin.startswith("IN")


def read_isin_sheet(content: bytes) -> pd.DataFrame:
    """HDFC and PPFAS: a sheet with ISIN, name and share of net assets columns."""
    raw = pd.read_excel(io.BytesIO(content), header=None)
    header = next(i for i, row in raw.iterrows() if "ISIN" in row.astype(str).str.strip().tolist())
    titles = [re.sub(r"\s+", " ", str(t)).lower() for t in raw.loc[header]]
    isin = titles.index("isin")
    name = next(i for i, t in enumerate(titles) if t.startswith("name of the instrument"))
    weight = next(i for i, t in enumerate(titles) if t.startswith("% to n"))
    # Shares in PPFAS's arbitrage block are hedged with futures, so they carry no market exposure.
    label = raw[1].astype(str).str.strip()
    marks = label.map({"Arbitrage": True, "Sub Total": False}).astype("boolean")
    hedged = marks.ffill().fillna(False)
    rows = raw.loc[raw[isin].astype(str).str.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}\d") & ~hedged]
    # "$0.00%" is how PPFAS prints a holding too small to round up.
    weights = pd.to_numeric(rows[weight].replace("$0.00%", 0))
    frame = pd.DataFrame({"isin": rows[isin], "name": rows[name], "weight": weights})
    if frame["weight"].sum() > 2:  # published as percentages rather than fractions
        frame["weight"] /= 100
    return frame[frame["isin"].map(is_listed_equity)]


def read_axis(content: bytes) -> pd.DataFrame:
    """Axis: name, sector and weight, with no ISIN."""
    raw = pd.read_excel(io.BytesIO(content), sheet_name="AXISMCF - Midcap", header=None)
    rows = raw[raw[1].notna() & raw[2].notna() & pd.to_numeric(raw[3], errors="coerce").notna()]
    return pd.DataFrame({"name": rows[1], "weight": rows[3].astype(float)})


def read_icici(content: bytes) -> pd.DataFrame:
    """ICICI: a factsheet page mixing company lines with industry subtotals."""
    document = pdfium.PdfDocument(content)
    pages = (page.get_textpage().get_text_range() for page in document)
    text = next(
        t for t in pages if "ICICI Prudential Large Cap Fund" in t and "Company/Issuer" in t
    )
    body = text[text.index("Equity Shares") : text.index("Treasury Bills")]
    body = re.sub(r"\s+", " ", body.replace("•", " "))
    lines = re.findall(r"([A-Za-z].*?) (\d+\.\d\d)%(?: \d+\.\d\d%)?", body)
    frame = pd.DataFrame(lines, columns=["name", "weight"])
    return frame.assign(weight=frame["weight"].astype(float) / 100)


READERS: dict[str, Callable[[bytes], pd.DataFrame]] = {
    "INF179K01YV8": read_isin_sheet,
    "INF879O01027": read_isin_sheet,
    "INF846K01EH3": read_axis,
    "INF109K016L0": read_icici,
}


def fund_holdings(members: pd.DataFrame) -> pd.DataFrame:
    frames = {isin: READERS[isin](fetch(url)) for isin, (_, url) in FUND_FILES.items()}
    known = pd.concat([members, *(f for f in frames.values() if "isin" in f)])
    lookup = {name_key(n): i for n, i in zip(known["name"], known["isin"], strict=True)}
    lookup |= {name_key(n): i for n, i in ALIASES.items()}
    out = []
    for fund, frame in frames.items():
        if "isin" not in frame:
            frame = frame.assign(isin=frame["name"].map(lambda n: lookup.get(name_key(n))))
            print(f"{fund} lines without an ISIN:\n{frame[frame['isin'].isna()].to_string()}")
            frame = frame.dropna(subset=["isin"])
        frame = frame.groupby("isin", as_index=False).agg({"name": "first", "weight": "sum"})
        print(f"{fund}: {len(frame)} holdings, {frame['weight'].sum():.2%} of net assets")
        out.append(frame.assign(fund_isin=fund, as_of=FUND_FILES[fund][0]))
    holdings = pd.concat(out)
    holdings["name"] = holdings["name"].str.replace(r"[£$#^*@]", "", regex=True).str.strip()
    holdings["weight"] = holdings["weight"].round(6)
    return holdings.sort_values(["fund_isin", "weight"], ascending=[True, False])[
        ["fund_isin", "as_of", "isin", "name", "weight"]
    ]


def index_members(list_name: str) -> pd.DataFrame:
    frame = pd.read_csv(io.BytesIO(fetch(f"{NIFTY}/IndexConstituent/{list_name}.csv")))
    frame.columns = [c.strip() for c in frame.columns]
    frame = frame.rename(
        columns={
            "ISIN Code": "isin", "Company Name": "name", "Industry": "sector", "Symbol": "symbol"
        }
    )  # fmt: skip
    return frame[["isin", "symbol", "name", "sector"]].sort_values("isin", ignore_index=True)


def month_end_valuation(month: pd.Period, last: pd.Timestamp) -> dict[str, object] | None:
    """The last snapshot in the month, stepping back over weekends and holidays."""
    for back in range(6):
        day = min(month.end_time.normalize(), last) - pd.Timedelta(days=back)
        if day.dayofweek >= 5:
            continue
        time.sleep(PAUSE)
        response = requests.get(
            f"{SNAPSHOTS}/ind_close_all_{day:%d%m%Y}.csv",
            timeout=30,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        if response.status_code != 200 or not response.text.startswith("Index Name"):
            continue
        table = pd.read_csv(io.StringIO(response.text), na_values="-")
        names = table["Index Name"].str.strip().str.lower()
        match = table[names.isin(["nifty 50", "cnx nifty", "s&p cnx nifty"])]
        if len(match) == 1:
            row = match.iloc[0]
            return {
                "date": day,
                "close": float(row["Closing Index Value"]),
                "pe": float(row["P/E"]),
                "pb": float(row["P/B"]),
                "dividend_yield": float(row["Div Yield"]),
            }
    return None


def valuation_history(last: pd.Timestamp) -> pd.DataFrame:
    """Nifty 50 close, P/E, P/B and dividend yield on the last trading day of each month."""
    months = pd.period_range(VALUATION_START, last, freq="M")
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(lambda m: month_end_valuation(m, last), months))
    print("Months with no valuation:", [str(m) for m, r in zip(months, rows, strict=True) if not r])
    return pd.DataFrame([r for r in rows if r])


def save_csv(cache: Path, dataset: str, frame: pd.DataFrame, as_of: date, source: str) -> None:
    frame.to_csv(cache / f"{dataset}.csv", index=False, lineterminator="\n")
    record(cache, dataset, f"{dataset}.csv", as_of, source)


def main() -> None:
    cache = get_settings().cache_dir
    prices = pd.read_parquet(cache / "prices.parquet")
    last_day = prices["date"].max()
    as_of = last_day.date()

    sectors = index_members("ind_niftytotalmarket_list")
    save_csv(cache, "sectors", sectors, as_of, "NSE Indices, Nifty Total Market list")
    nifty50 = index_members("ind_nifty50list")
    save_csv(cache, "nifty50", nifty50, as_of, "NSE Indices, Nifty 50 list")

    funds = fund_holdings(sectors)
    save_csv(cache, "fund_holdings", funds, funds["as_of"].min(), "Fund house monthly disclosures")
    valuation = valuation_history(last_day)
    save_csv(
        cache, "index_valuation", valuation, valuation["date"].max().date(),
        "NSE Indices daily snapshot archive",
    )  # fmt: skip
    print(valuation.iloc[[0, -1]])


if __name__ == "__main__":
    main()
