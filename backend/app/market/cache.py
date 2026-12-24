"""Read-only access to the market data in data/cache. Never touches the network."""

import csv
import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Literal

import pandas as pd

from app.core.models import AssetClass, Frozen, Isin, Source

_HINT = "run `uv run python -m scripts.refresh_cache` from backend/"


class CacheError(RuntimeError):
    """Cached data is missing or has been changed."""


class Instrument(Frozen):
    isin: Isin
    name: str
    kind: Literal["stock", "etf", "fund"]
    asset_class: AssetClass
    symbol: str | None
    amfi: str | None
    plan: Literal["regular", "direct"] | None = None  # funds only


class ExitLoad(Frozen):
    """The charge for leaving a fund early, for units bought on or after ``start``."""

    start: date
    months: int
    rate: float
    free_share: float  # of the units, which leave without a charge
    on_plan_switch: bool  # False when the fund house waives it between plans of one scheme


class FundPlan(Frozen):
    """A regular plan, which pays a distributor, and the direct plan of the same scheme."""

    regular: Isin
    direct: Isin
    loads: tuple[ExitLoad, ...]  # oldest first


class FundDisclosure(Frozen):
    """A fund's listed equity holdings, as fractions of its net assets."""

    as_of: date
    weights: dict[str, float]
    names: dict[str, str]


class MarketCache:
    def __init__(self, root: Path) -> None:
        self.root = root
        self._frames: dict[str, pd.DataFrame] = {}

    def version(self) -> str:
        """Changes whenever any cached dataset does, so results can be memoised safely."""
        return hashlib.sha256((self.root / "manifest.json").read_bytes()).hexdigest()

    def source(self, dataset: str) -> Source:
        entry = self._entry(dataset)
        return Source(
            id=dataset, ref=f"data/cache/{entry['file']}", as_of=date.fromisoformat(entry["as_of"])
        )

    def instruments(self) -> dict[str, Instrument]:
        """Every known security, keyed by ISIN."""
        with self._verified_path("instruments").open(encoding="utf-8", newline="") as f:
            rows = [{k: v or None for k, v in row.items()} for row in csv.DictReader(f)]
        return {i.isin: i for i in map(Instrument.model_validate, rows)}

    def prices(
        self, symbols: list[str], field: Literal["close", "adj_close"] = "close"
    ) -> pd.DataFrame:
        """Daily prices, one column per symbol. Use ``close`` to value, ``adj_close`` for returns.

        Days a symbol has no price for are NaN; callers decide how to handle the gap.
        """
        return self._wide("prices", "symbol", symbols, field)

    def navs(self, isins: list[str]) -> pd.DataFrame:
        """Daily fund NAVs, one column per ISIN."""
        return self._wide("navs", "isin", isins, "nav")

    def sectors(self) -> dict[str, str]:
        """NSE sector for each listed company, keyed by ISIN."""
        frame = pd.read_csv(self._verified_path("sectors"))
        return dict(zip(frame["isin"], frame["sector"], strict=True))

    def nifty50(self) -> list[str]:
        """Price symbols of today's Nifty 50 members."""
        return [f"{s}.NS" for s in pd.read_csv(self._verified_path("nifty50"))["symbol"]]

    def nifty50_members(self) -> dict[str, tuple[str, str]]:
        """ISIN and company name of today's Nifty 50 members, keyed by price symbol."""
        frame = pd.read_csv(self._verified_path("nifty50"))
        return {
            f"{symbol}.NS": (str(isin), str(name).removesuffix(" Ltd."))
            for symbol, isin, name in zip(
                frame["symbol"], frame["isin"], frame["name"], strict=True
            )
        }

    def fund_holdings(self) -> dict[str, FundDisclosure]:
        """The latest cached portfolio disclosure for each equity fund, keyed by fund ISIN."""
        frame = pd.read_csv(self._verified_path("fund_holdings"))
        disclosed = {
            str(fund): FundDisclosure(
                as_of=rows["as_of"].iloc[0],
                weights=dict(zip(rows["isin"], rows["weight"], strict=True)),
                names=dict(zip(rows["isin"], rows["name"], strict=True)),
            )
            for fund, rows in frame.groupby("fund_isin")
        }
        # Both plans of a scheme own the same portfolio.
        plans = self.fund_plans().values()
        return disclosed | {p.regular: disclosed[p.direct] for p in plans if p.direct in disclosed}

    def fund_plans(self) -> dict[str, FundPlan]:
        """The direct plan and exit loads for each regular plan, keyed by the regular ISIN."""
        plans: dict[str, FundPlan] = {}
        with self._verified_path("fund_plans").open(encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                load = ExitLoad(
                    start=date.fromisoformat(row["load_from"]),
                    months=int(row["load_months"]),
                    rate=float(row["load_rate"]),
                    free_share=float(row["load_free_share"]),
                    on_plan_switch=row["load_on_plan_switch"] == "yes",
                )
                regular = row["regular_isin"]
                earlier = plans[regular].loads if regular in plans else ()
                plans[regular] = FundPlan(
                    regular=regular, direct=row["direct_isin"], loads=(*earlier, load)
                )
        return plans

    def index_valuation(self) -> pd.DataFrame:
        """Month-end Nifty 50 close, P/E, P/B and dividend yield."""
        path = self._verified_path("index_valuation")
        return pd.read_csv(path, parse_dates=["date"], index_col="date")

    def _wide(self, dataset: str, key: str, wanted: list[str], field: str) -> pd.DataFrame:
        if dataset not in self._frames:
            self._frames[dataset] = pd.read_parquet(self._verified_path(dataset))
        frame = self._frames[dataset]
        missing = sorted(set(wanted) - set(frame[key].unique()))
        if missing:
            raise CacheError(f"No cached {dataset} for {', '.join(missing)}: {_HINT}")
        rows = frame[frame[key].isin(wanted)]
        return rows.pivot(index="date", columns=key, values=field).sort_index()[wanted]

    def _entry(self, dataset: str) -> dict[str, str]:
        try:
            manifest = json.loads((self.root / "manifest.json").read_text(encoding="utf-8"))
            entry: dict[str, str] = manifest[dataset]
        except (FileNotFoundError, KeyError) as e:
            raise CacheError(f"{dataset} is not in the cache manifest: {_HINT}") from e
        return entry

    def _verified_path(self, dataset: str) -> Path:
        entry = self._entry(dataset)
        path = self.root / entry["file"]
        if not path.is_file():
            raise CacheError(f"{path.name} is missing: {_HINT}")
        if hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
            raise CacheError(f"{path.name} does not match the cache manifest: {_HINT}")
        return path
