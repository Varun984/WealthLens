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
    sector: str | None
    symbol: str | None
    amfi: str | None


class MarketCache:
    def __init__(self, root: Path) -> None:
        self.root = root
        self._frames: dict[str, pd.DataFrame] = {}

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

    def _wide(self, dataset: str, key: str, wanted: list[str], field: str) -> pd.DataFrame:
        if dataset not in self._frames:
            self._frames[dataset] = pd.read_parquet(self._verified_path(dataset))
        frame = self._frames[dataset]
        missing = sorted(set(wanted) - set(frame[key]))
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
