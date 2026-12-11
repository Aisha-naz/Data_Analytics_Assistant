"""Unit tests for read-only SQLite execution, authorizer, timeout, and 1,000-row cap."""

from pathlib import Path
import sqlite3

import pytest

from analytics_assistant.db.connection import (
    DatabaseExecutionError,
    DatabaseTimeoutError,
    DatabaseUnavailableError,
    ReadOnlySQLiteExecutor,
)


def test_readonly_blocks_writes_and_system_tables(sample_db_path: Path) -> None:
    executor = ReadOnlySQLiteExecutor(db_path=sample_db_path)

    with pytest.raises(DatabaseExecutionError):
        executor.execute_select("DELETE FROM orders")

    with pytest.raises(DatabaseExecutionError):
        executor.execute_select("SELECT * FROM sqlite_master")

    with pytest.raises(DatabaseExecutionError):
        executor.execute_select("PRAGMA table_info(orders)")


def test_row_cap_truncation(sample_db_path: Path) -> None:
    # Self-join 120x120 produces > 1,000 rows, verifying 1,000-row cap
    executor = ReadOnlySQLiteExecutor(db_path=sample_db_path, max_rows=50)
    res = executor.execute_select("SELECT order_id FROM orders")
    assert res.row_count == 50
    assert res.truncated is True

    default_cap_exec = ReadOnlySQLiteExecutor(db_path=sample_db_path)
    res_1000 = default_cap_exec.execute_select(
        "SELECT a.order_id FROM orders a JOIN orders b ON 1=1"
    )
    assert res_1000.row_count == 1000
    assert res_1000.truncated is True


def test_timeout_enforced(sample_db_path: Path) -> None:
    executor = ReadOnlySQLiteExecutor(db_path=sample_db_path, timeout_seconds=0)
    with pytest.raises(DatabaseTimeoutError):
        executor.execute_select("SELECT COUNT(*) FROM orders a JOIN orders b ON 1=1")


def test_missing_database_raises_unavailable(tmp_path: Path) -> None:
    executor = ReadOnlySQLiteExecutor(db_path=tmp_path / "does_not_exist.db")
    with pytest.raises(DatabaseUnavailableError):
        executor.execute_select("SELECT COUNT(*) FROM orders")


def test_connected_database_schema_is_discovered_dynamically(tmp_path: Path) -> None:
    db_path = tmp_path / "custom.sqlite"
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE weekly_metrics (week TEXT, revenue REAL)")
        conn.execute("INSERT INTO weekly_metrics VALUES ('2026-W01', 125.5)")

    executor = ReadOnlySQLiteExecutor(db_path=db_path)
    assert executor.list_tables() == ("weekly_metrics",)
    result = executor.execute_select(
        "SELECT week, revenue FROM weekly_metrics",
        allowed_tables=executor.list_tables(),
    )
    assert result.rows == [{"week": "2026-W01", "revenue": 125.5}]

    with pytest.raises(DatabaseExecutionError):
        executor.execute_select("DELETE FROM weekly_metrics")
