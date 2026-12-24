"""Saved reviews. Each one is a single JSON document, replaced after every step."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from app.agent.review.models import Run, Status

_SCHEMA = """
CREATE TABLE IF NOT EXISTS reviews (
    id TEXT PRIMARY KEY,
    portfolio_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL,
    body TEXT NOT NULL
)
"""


class ReviewNotFoundError(LookupError):
    pass


class ReviewStore:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._path = path
        with self._connect() as db:
            db.execute(_SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self._path)
        try:
            with db:
                yield db
        finally:
            db.close()

    def save(self, run: Run) -> None:
        with self._connect() as db:
            db.execute(
                "INSERT INTO reviews VALUES (?, ?, ?, ?, ?) ON CONFLICT (id) DO UPDATE"
                " SET status = excluded.status, body = excluded.body",
                (
                    run.id,
                    run.portfolio_id,
                    run.created_at.isoformat(),
                    run.status,
                    run.model_dump_json(),
                ),
            )

    def claim(self, run: Run, expected: Status) -> bool:
        """Save ``run`` only if its status is still ``expected``, so two clicks can't both win."""
        with self._connect() as db:
            done = db.execute(
                "UPDATE reviews SET status = ?, body = ? WHERE id = ? AND status = ?",
                (run.status, run.model_dump_json(), run.id, expected),
            )
            return done.rowcount == 1

    def load(self, portfolio_id: str, run_id: str) -> Run:
        return self._one("id = ? AND portfolio_id = ?", (run_id, portfolio_id))

    def latest(self, portfolio_id: str) -> Run:
        return self._one("portfolio_id = ? ORDER BY created_at DESC LIMIT 1", (portfolio_id,))

    def _one(self, where: str, values: tuple[str, ...]) -> Run:
        with self._connect() as db:
            row = db.execute(f"SELECT body FROM reviews WHERE {where}", values).fetchone()
        if row is None:
            raise ReviewNotFoundError("There is no such review")
        return Run.model_validate_json(row[0])
