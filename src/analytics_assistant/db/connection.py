"""Read-only SQLite execution engine with authorizer, timeout, and row cap."""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from analytics_assistant.config import (
    ALLOWED_TABLES,
    BLOCKED_SYSTEM_OBJECTS,
    Settings,
    get_settings,
)


class DatabaseExecutionError(Exception):
    """Raised when SQL execution fails due to SQL syntax, schema, or guardrail issues."""


class DatabaseTimeoutError(DatabaseExecutionError):
    """Raised when SQL execution exceeds the configured timeout."""


class DatabaseUnavailableError(DatabaseExecutionError):
    """Raised when the SQLite database file is missing or unreadable."""


@dataclass(frozen=True)
class SQLExecutionResult:
    """Container for raw query execution results before presentation."""

    sql: str
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    truncated: bool
    elapsed_ms: float


def _sqlite_authorizer(
    action: int,
    arg1: str | None,
    arg2: str | None,
    db_name: str | None,
    trigger_name: str | None,
) -> int:
    """SQLite authorizer callback allowing only SELECT/READ/FUNCTION on allowlisted tables."""
    if action == sqlite3.SQLITE_SELECT:
        return sqlite3.SQLITE_OK

    if action == sqlite3.SQLITE_READ:
        table = (arg1 or "").lower()
        if table in BLOCKED_SYSTEM_OBJECTS or table.startswith("sqlite_"):
            return sqlite3.SQLITE_DENY
        if table and table not in ALLOWED_TABLES:
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    if action == sqlite3.SQLITE_FUNCTION:
        return sqlite3.SQLITE_OK

    # Deny all writes, DDL, PRAGMA, ATTACH, DETACH, TRANSACTION modifications, etc.
    return sqlite3.SQLITE_DENY


class ReadOnlySQLiteExecutor:
    """Executes validated read-only SELECT queries against the Olist SQLite database."""

    def __init__(
        self,
        db_path: Path | str | None = None,
        timeout_seconds: int | None = None,
        max_rows: int | None = None,
        settings: Settings | None = None,
    ) -> None:
        cfg = settings or get_settings()
        self.db_path = Path(db_path) if db_path is not None else cfg.db_path
        self.timeout_seconds = (
            timeout_seconds if timeout_seconds is not None else cfg.sql_timeout_seconds
        )
        self.max_rows = max_rows if max_rows is not None else cfg.sql_max_rows

    def _open_readonly_connection(self) -> sqlite3.Connection:
        if not self.db_path.exists():
            raise DatabaseUnavailableError(
                f"SQLite database not found at '{self.db_path}'. "
                "Run 'python scripts/build_db.py' to create it."
            )

        resolved = self.db_path.resolve()
        uri = f"{resolved.as_uri()}?mode=ro"
        try:
            conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        except sqlite3.Error as exc:
            raise DatabaseUnavailableError(
                f"Unable to open database in read-only mode: {exc}"
            ) from exc

        conn.row_factory = sqlite3.Row
        conn.set_authorizer(_sqlite_authorizer)
        return conn

    def execute_select(self, sql: str) -> SQLExecutionResult:
        """Execute a read-only SELECT query with timeout and row-cap enforcement."""
        conn = self._open_readonly_connection()
        start_time = time.perf_counter()

        def _progress_handler() -> int:
            if (time.perf_counter() - start_time) > self.timeout_seconds:
                return 1  # Interrupts query with OperationalError: interrupted
            return 0

        # Check every 10,000 SQLite VM steps
        conn.set_progress_handler(_progress_handler, 10_000)

        try:
            cursor = conn.cursor()
            cursor.execute(sql)
            columns = [desc[0] for desc in (cursor.description or [])]
            fetched = cursor.fetchmany(self.max_rows + 1)
            truncated = len(fetched) > self.max_rows
            if truncated:
                fetched = fetched[: self.max_rows]

            rows = [dict(zip(columns, tuple(row))) for row in fetched]
            elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 2)
            return SQLExecutionResult(
                sql=sql,
                columns=columns,
                rows=rows,
                row_count=len(rows),
                truncated=truncated,
                elapsed_ms=elapsed_ms,
            )
        except sqlite3.OperationalError as exc:
            msg = str(exc).lower()
            if "interrupted" in msg:
                raise DatabaseTimeoutError(
                    f"Query exceeded the {self.timeout_seconds}-second execution limit."
                ) from exc
            raise DatabaseExecutionError(f"SQLite operational error: {exc}") from exc
        except sqlite3.DatabaseError as exc:
            raise DatabaseExecutionError(f"SQLite error: {exc}") from exc
        finally:
            conn.close()

    def get_table_schema(self, table_name: str) -> dict[str, Any]:
        """Inspect columns and row count for an allowlisted table without using PRAGMA."""
        normalized = table_name.strip().lower()
        if normalized not in ALLOWED_TABLES:
            raise DatabaseExecutionError(
                f"Table '{table_name}' is not in the allowlisted business tables."
            )

        conn = self._open_readonly_connection()
        try:
            cursor = conn.cursor()
            # Retrieve column names via zero-row SELECT (respects read-only authorizer)
            cursor.execute(f'SELECT * FROM "{normalized}" LIMIT 0')
            col_names = [desc[0] for desc in (cursor.description or [])]

            # Infer types via a small sample query
            cursor.execute(f'SELECT * FROM "{normalized}" LIMIT 5')
            sample_rows = [dict(row) for row in cursor.fetchall()]

            cursor.execute(f'SELECT COUNT(*) AS cnt FROM "{normalized}"')
            row_count = int(cursor.fetchone()["cnt"])

            return {
                "table_name": normalized,
                "columns": col_names,
                "row_count": row_count,
                "sample_rows": sample_rows,
            }
        except sqlite3.Error as exc:
            raise DatabaseExecutionError(
                f"Failed to describe table '{normalized}': {exc}"
            ) from exc
        finally:
            conn.close()
