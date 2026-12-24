"""Append-only audit log.

The database itself refuses updates and deletes. Each entry also carries a hash of its contents
and of the entry before it, so a change made outside the app can be detected.
"""

import hashlib
import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.models import Frozen

_SCHEMA = """
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    portfolio_id TEXT NOT NULL,
    event TEXT NOT NULL,
    details TEXT NOT NULL,
    hash TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit
BEGIN SELECT RAISE(ABORT, 'the audit log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit
BEGIN SELECT RAISE(ABORT, 'the audit log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_replace BEFORE INSERT ON audit
WHEN EXISTS (SELECT 1 FROM audit WHERE id = NEW.id)
BEGIN SELECT RAISE(ABORT, 'the audit log is append-only'); END;
"""


class AuditEntry(Frozen):
    id: int
    at: datetime
    portfolio_id: str
    event: str
    details: dict[str, Any]
    hash: str


def _hash(previous: str, at: str, portfolio_id: str, event: str, details: str) -> str:
    content = json.dumps([previous, at, portfolio_id, event, details])
    return hashlib.sha256(content.encode()).hexdigest()


class AuditLog:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._path = path
        with self._connect() as db:
            db.executescript(_SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self._path, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            yield db
        finally:
            db.close()

    def append(self, portfolio_id: str, event: str, details: dict[str, Any]) -> AuditEntry:
        text = json.dumps(details, sort_keys=True)
        at = datetime.now(UTC).isoformat()
        with self._connect() as db:
            # Take the write lock first, so two writers cannot chain to the same entry.
            db.execute("BEGIN IMMEDIATE")
            last = db.execute("SELECT hash FROM audit ORDER BY id DESC LIMIT 1").fetchone()
            digest = _hash(last["hash"] if last else "", at, portfolio_id, event, text)
            row = db.execute(
                "INSERT INTO audit (at, portfolio_id, event, details, hash)"
                " VALUES (?, ?, ?, ?, ?) RETURNING *",
                (at, portfolio_id, event, text, digest),
            ).fetchone()
            db.execute("COMMIT")
        return self._entry(row)

    def entries(self, portfolio_id: str) -> list[AuditEntry]:
        """Oldest first."""
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM audit WHERE portfolio_id = ? ORDER BY id", (portfolio_id,)
            ).fetchall()
        return [self._entry(r) for r in rows]

    def is_intact(self) -> bool:
        with self._connect() as db:
            rows = db.execute("SELECT * FROM audit ORDER BY id").fetchall()
        previous = ""
        for r in rows:
            if r["hash"] != _hash(previous, r["at"], r["portfolio_id"], r["event"], r["details"]):
                return False
            previous = r["hash"]
        return True

    @staticmethod
    def _entry(row: sqlite3.Row) -> AuditEntry:
        return AuditEntry.model_validate({**dict(row), "details": json.loads(row["details"])})
