import sqlite3
from pathlib import Path

import pytest

from app.compliance.audit import AuditLog


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "audit.db"


def test_entries_come_back_in_order_with_their_details(path: Path) -> None:
    log = AuditLog(path)
    log.append("p", "suggestion", {"method": "mean_variance", "reasons": ["a"]})
    log.append("other", "suggestion", {})
    second = log.append("p", "blocked", {"n": 2})
    entries = AuditLog(path).entries("p")
    assert [e.event for e in entries] == ["suggestion", "blocked"]
    assert entries[0].details == {"method": "mean_variance", "reasons": ["a"]}
    assert entries[1] == second


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE audit SET details = '{}'",
        "DELETE FROM audit",
        "INSERT OR REPLACE INTO audit SELECT * FROM audit",
    ],
)
def test_the_database_refuses_edits(path: Path, sql: str) -> None:
    AuditLog(path).append("p", "suggestion", {"x": 1})
    db = sqlite3.connect(path)
    with pytest.raises(sqlite3.Error):
        db.execute(sql)
    db.close()
    assert AuditLog(path).entries("p")[0].details == {"x": 1}


def test_a_change_made_behind_the_apps_back_is_detected(path: Path) -> None:
    log = AuditLog(path)
    for n in range(3):
        log.append("p", "suggestion", {"n": n})
    assert log.is_intact()
    db = sqlite3.connect(path)
    db.execute("DROP TRIGGER audit_no_update")
    db.execute("UPDATE audit SET details = '{\"n\": 9}' WHERE id = 2")
    db.commit()
    db.close()
    assert not log.is_intact()


def test_the_class_offers_no_way_to_edit() -> None:
    public = {n for n in dir(AuditLog) if not n.startswith("_")}
    assert public == {"append", "entries", "is_intact"}
