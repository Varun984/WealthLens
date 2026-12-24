"""Build the synthetic Sharma family from cached market data and a fixed seed.

Run from backend/:  uv run python -m scripts.generate_demo

The people, PAN, folios and account numbers are invented. Fund names, ISINs, NAVs and prices are
real, so risk figures behave realistically. The PDF follows the CAMS detailed layout closely
enough for casparser to read it, and every page says it is synthetic.
"""

import csv
import random
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from pathlib import Path

import pandas as pd
from reportlab.lib.pagesizes import A4
from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.pdfgen.canvas import Canvas

from app.config import get_settings
from app.ingest.demo import DEMO_PASSWORD
from app.market.cache import MarketCache

SEED = 2026
# 0000 is never issued in a real PAN. This opens the synthetic PDF only, so it is safe to commit.
DEMO_PAN = DEMO_PASSWORD
START = date(2023, 1, 2)
PAISA, UNIT = Decimal("0.01"), Decimal("0.001")
LAKH = 100_000

# Four regular plans, sold by a distributor, and two direct plans.
# isin, scheme code, AMC, printed name, folio, target value today, monthly SIP
FUNDS = [
    ("INF179K01BE2", "HLCG", "HDFC Mutual Fund", "HDFC Large Cap Fund", "9000101 / 11", 48, 25_000),
    ("INF179K01DC2", "HCBG", "HDFC Mutual Fund", "HDFC Corporate Bond Fund", "9000101 / 11", 25, 0),
    ("INF109K01BL4", "P8016", "ICICI Prudential Mutual Fund", "ICICI Prudential Large Cap Fund",
     "9000202 / 22", 47, 25_000),
    ("INF109K01Q49", "P8042", "ICICI Prudential Mutual Fund", "ICICI Prudential Liquid Fund",
     "9000202 / 22", 10, 0),
    ("INF879O01027", "PP001", "PPFAS Mutual Fund", "Parag Parikh Flexi Cap Fund",
     "9000303 / 33", 28, 20_000),
    ("INF846K01859", "128MC", "Axis Mutual Fund", "Axis Midcap Fund", "9000404 / 44", 22, 15_000),
]  # fmt: skip

# owner, demat account, isin, target value today in lakh
STOCKS = [
    ("Rajesh Sharma", "DEMO0001", "INE040A01034", 12),
    ("Rajesh Sharma", "DEMO0001", "INE002A01018", 10),
    ("Rajesh Sharma", "DEMO0001", "INE090A01021", 9),
    ("Rajesh Sharma", "DEMO0001", "INE009A01021", 8),
    ("Rajesh Sharma", "DEMO0001", "INF204KB17I5", 10),
    ("Priya Sharma", "DEMO0002", "INE467B01029", 5),
    ("Priya Sharma", "DEMO0002", "INE154A01025", 4),
    ("Priya Sharma", "DEMO0002", "INE018A01030", 5),
    ("Priya Sharma", "DEMO0002", "INF247L01AP3", 7),
]
# Also listed in the broker file, as some brokers do. Ingest must count it once.
DUPLICATED_ISIN = "INF179K01DC2"


@dataclass(frozen=True)
class Purchase:
    day: date
    description: str
    amount: Decimal
    units: Decimal
    nav: Decimal


@dataclass(frozen=True)
class FundPosition:
    isin: str
    code: str
    amc: str
    name: str
    folio: str
    asset_class: str
    regular: bool
    purchases: tuple[Purchase, ...]
    nav: Decimal

    @property
    def units(self) -> Decimal:
        return sum((p.units for p in self.purchases), Decimal(0))

    @property
    def cost(self) -> Decimal:
        return sum((p.amount for p in self.purchases), Decimal(0))

    @property
    def value(self) -> Decimal:
        return (self.units * self.nav).quantize(PAISA, ROUND_HALF_UP)


@dataclass(frozen=True)
class StockPosition:
    owner: str
    account: str
    isin: str
    name: str
    asset_class: str
    units: Decimal
    price: Decimal

    @property
    def value(self) -> Decimal:
        return (self.units * self.price).quantize(PAISA, ROUND_HALF_UP)


@dataclass(frozen=True)
class Family:
    as_of: date
    funds: tuple[FundPosition, ...]
    stocks: tuple[StockPosition, ...]


def _buy(day: pd.Timestamp, nav: float, amount: Decimal, description: str) -> Purchase:
    price = Decimal(str(round(nav, 4)))
    units = (amount / price).quantize(UNIT, ROUND_HALF_UP)
    return Purchase(day.date(), description, amount, units, price)


def _purchases(navs: pd.Series, target: int, sip: int, rng: random.Random) -> tuple[Purchase, ...]:
    """Monthly SIPs at the NAV of the day, plus lump sums sized to reach today's target value."""
    days = pd.DatetimeIndex(navs.index)
    buys: list[Purchase] = []
    if sip:
        sip_day = rng.randint(3, 12)
        months = pd.date_range(START, days[-1], freq="MS")
        for month in months:
            position = days.searchsorted(month + pd.Timedelta(days=sip_day - 1))
            if position < len(days):
                day = days[position]
                buys.append(_buy(day, navs[day], Decimal(sip), "Purchase - Systematic Investment"))
    remaining = target * LAKH / navs.iloc[-1] - float(sum(b.units for b in buys))
    lump_days = sorted(rng.sample(range(120), k=2))
    for offset, share in zip(lump_days, (0.6, 0.4), strict=True):
        day = days[days.searchsorted(pd.Timestamp(START)) + offset]
        amount = Decimal(round(remaining * share * navs[day], -3)).quantize(Decimal(1))
        buys.append(_buy(day, navs[day], amount, "Purchase"))
    return tuple(sorted(buys, key=lambda p: p.day))


def build_family(cache: MarketCache) -> Family:
    rng = random.Random(SEED)
    known = cache.instruments()
    as_of = cache.source("navs").as_of
    navs = cache.navs([f[0] for f in FUNDS])
    symbols = {isin: known[isin].symbol or "" for _, _, isin, _ in STOCKS}
    closes = cache.prices(list(symbols.values())).loc[pd.Timestamp(as_of)]

    funds = []
    for isin, code, amc, name, folio, target, sip in FUNDS:
        history = navs[isin].dropna()
        if history.index[-1] != pd.Timestamp(as_of):
            raise RuntimeError(f"No NAV for {name} on {as_of}")
        funds.append(
            FundPosition(
                isin, code, amc, name, folio, known[isin].asset_class.value,
                known[isin].plan == "regular",
                _purchases(history, target, sip, rng),
                Decimal(str(round(history.iloc[-1], 4))),
            )
        )  # fmt: skip

    stocks = []
    for owner, account, isin, target in STOCKS:
        price = Decimal(str(closes[symbols[isin]])).quantize(PAISA, ROUND_HALF_UP)
        units = (Decimal(target * LAKH) / price).quantize(Decimal(1), ROUND_DOWN)
        stocks.append(
            StockPosition(
                owner, account, isin, known[isin].name, known[isin].asset_class.value, units, price
            )
        )
    return Family(as_of, tuple(funds), tuple(stocks))


def _money(value: Decimal) -> str:
    return f"{value:,.2f}"


def _day(value: date) -> str:
    return value.strftime("%d-%b-%Y")


class _Statement:
    """Draws the statement line by line, starting a new page when one fills up."""

    LEFT, DESCRIPTION, AMOUNT, UNITS, PRICE, BALANCE = 40, 100, 340, 410, 475, 550

    def __init__(self, path: Path, family: Family) -> None:
        # invariant=1 leaves out the creation time.
        encryption = StandardEncryption(DEMO_PASSWORD, strength=128)
        self.canvas = Canvas(str(path), pagesize=A4, invariant=1, encrypt=encryption)
        self.canvas.setTitle("Synthetic demo statement")
        self.family = family
        self.first = True
        self.new_page()

    def text(self, x: float, value: str, *, right: bool = False, bold: bool = False) -> None:
        self.canvas.setFont("Helvetica-Bold" if bold else "Helvetica", 8)
        (self.canvas.drawRightString if right else self.canvas.drawString)(x, self.y, value)

    def advance(self, points: float = 13) -> None:
        self.y -= points

    def new_page(self) -> None:
        if not self.first:
            self.canvas.showPage()
        self.y = A4[1] - 30
        self.text(200, "SYNTHETIC DEMO DATA. NOT A REAL STATEMENT.", bold=True)
        self.advance(20)
        if self.first:
            self.cover()
            self.first = False
        self.table_header()

    def cover(self) -> None:
        self.text(200, "Consolidated Account Statement", bold=True)
        self.advance()
        self.text(200, f"{_day(START)} To {_day(self.family.as_of)}")
        self.advance(20)
        for line in (
            "Email Id: rajesh@example.com",
            "Rajesh Sharma",
            "1 Example Street",
            "Mumbai 400001",
            "Mobile: +910000000000",
        ):
            self.text(self.LEFT, line)
            self.advance()
        # casparser recognises the layout by this template marker.
        self.text(self.LEFT, "Template CAMSCASWS (demo)")
        self.advance(20)

    def table_header(self) -> None:
        self.text(self.LEFT, "Date", bold=True)
        self.text(self.DESCRIPTION, "Transaction", bold=True)
        for x, label in (
            (self.AMOUNT, "Amount"),
            (self.UNITS, "Units"),
            (self.PRICE, "Price"),
            (self.BALANCE, "Unit"),
        ):
            self.text(x, label, right=True, bold=True)
        self.advance(10)
        self.text(self.BALANCE, "Balance", right=True, bold=True)
        self.advance(20)

    def room_for(self, lines: int) -> None:
        if self.y - lines * 13 < 40:
            self.new_page()

    def fund(self, fund: FundPosition, *, new_amc: bool) -> None:
        self.room_for(9)
        if new_amc:
            self.text(self.LEFT, fund.amc, bold=True)
            self.advance()
        self.text(self.LEFT, f"Folio No: {fund.folio}   PAN: {DEMO_PAN}   KYC: OK   PAN: OK")
        self.advance()
        self.text(self.LEFT, "Rajesh Sharma")
        self.advance()
        plan, adviser = ("Regular", "ARN-000000") if fund.regular else ("Direct", "DIRECT")
        name = f"{fund.code}-{fund.name} - {plan} Plan - Growth"
        self.text(self.LEFT, f"{name} - ISIN: {fund.isin}(Advisor: {adviser})   Registrar : CAMS")
        self.advance()
        self.text(self.DESCRIPTION, "Opening Unit Balance: 0.000")
        self.advance()
        balance = Decimal(0)
        for p in fund.purchases:
            self.room_for(1)
            balance += p.units
            self.text(self.LEFT, _day(p.day))
            self.text(self.DESCRIPTION, p.description)
            self.text(self.AMOUNT, _money(p.amount), right=True)
            self.text(self.UNITS, f"{p.units:,.3f}", right=True)
            self.text(self.PRICE, f"{p.nav:,.4f}", right=True)
            self.text(self.BALANCE, f"{balance:,.3f}", right=True)
            self.advance()
        self.room_for(3)
        day = _day(self.family.as_of)
        self.text(self.LEFT, f"Closing Unit Balance: {balance:,.3f}")
        self.text(200, f"NAV on {day}: INR {fund.nav:,.4f}")
        self.text(360, f"Total Cost Value: {_money(fund.cost)}")
        self.advance()
        self.text(self.LEFT, f"Market Value on {day}: INR {_money(fund.value)}")
        self.advance(24)


def write_cas_pdf(family: Family, path: Path) -> None:
    statement = _Statement(path, family)
    previous = ""
    for fund in family.funds:
        statement.fund(fund, new_amc=fund.amc != previous)
        previous = fund.amc
    statement.canvas.save()


def _write_csv(path: Path, header: list[str], rows: list[list[object]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def write_files(family: Family, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    write_cas_pdf(family, folder / "sharma_cas.pdf")

    broker: list[list[object]] = [
        [s.owner, s.account, s.isin, s.name, s.units, s.price, family.as_of] for s in family.stocks
    ]
    broker += [
        ["Rajesh Sharma", f.folio, f.isin, f.name, f.units, f.nav, family.as_of]
        for f in family.funds
        if f.isin == DUPLICATED_ISIN
    ]
    _write_csv(
        folder / "sharma_broker.csv",
        ["owner", "account", "isin", "name", "units", "price", "as_of"],
        broker,
    )

    # Written straight from the figures above, never by reading the PDF or CSV back.
    expected: list[list[object]] = [
        ["Rajesh Sharma", f.isin, f.asset_class, f.units, f.value] for f in family.funds
    ]
    expected += [[s.owner, s.isin, s.asset_class, s.units, s.value] for s in family.stocks]
    _write_csv(
        folder / "expected_holdings.csv",
        ["owner", "isin", "asset_class", "units", "value"],
        expected,
    )


def main() -> None:
    settings = get_settings()
    family = build_family(MarketCache(settings.cache_dir))
    write_files(family, settings.demo_dir)
    total = sum(p.value for p in (*family.funds, *family.stocks))
    print(f"Sharma family as of {family.as_of}: INR {total:,.2f}")


if __name__ == "__main__":
    main()
