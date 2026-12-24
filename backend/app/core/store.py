"""SQLite portfolio store. Decimals are stored as text, so nothing is rounded."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from app.core.models import Holding, Lot, Portfolio, Source

_SCHEMA = """
CREATE TABLE IF NOT EXISTS portfolios (
    id TEXT PRIMARY KEY,
    sources TEXT NOT NULL,
    warnings TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS holdings (
    portfolio_id TEXT NOT NULL REFERENCES portfolios (id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    isin TEXT NOT NULL,
    name TEXT NOT NULL,
    asset_class TEXT NOT NULL,
    units TEXT NOT NULL,
    value TEXT NOT NULL,
    owner TEXT NOT NULL,
    account TEXT NOT NULL,
    as_of TEXT NOT NULL,
    PRIMARY KEY (portfolio_id, owner, isin)
);
CREATE TABLE IF NOT EXISTS lots (
    portfolio_id TEXT NOT NULL REFERENCES portfolios (id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    owner TEXT NOT NULL,
    isin TEXT NOT NULL,
    account TEXT NOT NULL,
    bought TEXT NOT NULL,
    units TEXT NOT NULL,
    cost TEXT NOT NULL,
    PRIMARY KEY (portfolio_id, position)
);
"""


class PortfolioNotFoundError(LookupError):
    def __init__(self, portfolio_id: str) -> None:
        super().__init__(f"No portfolio called {portfolio_id!r}")


class PortfolioStore:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._path = path
        with self._connect() as db:
            db.executescript(_SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self._path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def save(self, portfolio: Portfolio) -> None:
        """Insert the portfolio, or replace it if the id already exists."""
        sources = json.dumps([s.model_dump(mode="json") for s in portfolio.sources])
        rows = [
            {"portfolio_id": portfolio.id, "position": i, **h.model_dump(mode="json")}
            for i, h in enumerate(portfolio.holdings)
        ]
        with self._connect() as db:
            db.execute("DELETE FROM portfolios WHERE id = ?", (portfolio.id,))
            db.execute(
                "INSERT INTO portfolios VALUES (?, ?, ?)",
                (portfolio.id, sources, json.dumps(portfolio.warnings)),
            )
            db.executemany(
                "INSERT INTO holdings VALUES (:portfolio_id, :position, :isin, :name,"
                " :asset_class, :units, :value, :owner, :account, :as_of)",
                rows,
            )
            db.executemany(
                "INSERT INTO lots VALUES (:portfolio_id, :position, :owner, :isin, :account,"
                " :bought, :units, :cost)",
                [
                    {"portfolio_id": portfolio.id, "position": i, **lot.model_dump(mode="json")}
                    for i, lot in enumerate(portfolio.lots)
                ],
            )

    def load(self, portfolio_id: str) -> Portfolio:
        with self._connect() as db:
            head = db.execute("SELECT * FROM portfolios WHERE id = ?", (portfolio_id,)).fetchone()
            if head is None:
                raise PortfolioNotFoundError(portfolio_id)
            rows = db.execute(
                "SELECT * FROM holdings WHERE portfolio_id = ? ORDER BY position", (portfolio_id,)
            ).fetchall()
            lots = db.execute(
                "SELECT * FROM lots WHERE portfolio_id = ? ORDER BY position", (portfolio_id,)
            ).fetchall()
        return Portfolio(
            id=portfolio_id,
            holdings=[Holding.model_validate(dict(r)) for r in rows],
            lots=[Lot.model_validate(dict(r)) for r in lots],
            sources=[Source.model_validate(s) for s in json.loads(head["sources"])],
            warnings=json.loads(head["warnings"]),
        )
