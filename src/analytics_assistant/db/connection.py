"""Read-only SQLite execution engine with authorizer, timeout, and row cap."""

from __future__ import annotations

import sqlite3
import time
from contextvars import ContextVar, Token
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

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


_CURRENT_DATABASE_PATH: ContextVar[Path | None] = ContextVar(
    "analytics_database_path", default=None
)


def set_current_database_path(path: Path | str | None) -> Token[Path | None]:
    """Set the SQLite database used by tools in the current flow context."""
    return _CURRENT_DATABASE_PATH.set(Path(path) if path is not None else None)


def reset_current_database_path(token: Token[Path | None]) -> None:
    """Restore the database context after a flow finishes."""
    _CURRENT_DATABASE_PATH.reset(token)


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
    allowed_tables: frozenset[str] = ALLOWED_TABLES,
) -> int:
    """SQLite authorizer callback allowing only SELECT/READ/FUNCTION on allowlisted tables."""
    if action == sqlite3.SQLITE_SELECT:
        return sqlite3.SQLITE_OK

    if action == sqlite3.SQLITE_READ:
        table = (arg1 or "").lower()
        if table in BLOCKED_SYSTEM_OBJECTS or table.startswith("sqlite_"):
            return sqlite3.SQLITE_DENY
        if table and table not in allowed_tables:
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    if action == sqlite3.SQLITE_FUNCTION:
        return sqlite3.SQLITE_OK

    # Deny all writes, DDL, PRAGMA, ATTACH, DETACH, TRANSACTION modifications, etc.
    return sqlite3.SQLITE_DENY


class ReadOnlySQLiteExecutor:
    """Executes validated read-only SELECT queries against the connected SQLite database."""

    def __init__(
        self,
        db_path: Path | str | None = None,
        timeout_seconds: int | None = None,
        max_rows: int | None = None,
        settings: Settings | None = None,
    ) -> None:
        cfg = settings or get_settings()
        selected_path = db_path or _CURRENT_DATABASE_PATH.get()
        self.db_path = Path(selected_path) if selected_path is not None else cfg.db_path
        self.timeout_seconds = (
            timeout_seconds if timeout_seconds is not None else cfg.sql_timeout_seconds
        )
        self.max_rows = max_rows if max_rows is not None else cfg.sql_max_rows

    def _database_uri(self) -> str:
        if not self.db_path.exists():
            raise DatabaseUnavailableError(
                f"SQLite database not found at '{self.db_path}'. "
                "Choose an existing SQLite database file and try again."
            )

        resolved = self.db_path.resolve()
        return f"{resolved.as_uri()}?mode=ro"

    def list_tables(self) -> tuple[str, ...]:
        """List user tables from the selected database using a private read-only connection."""
        uri = self._database_uri()
        try:
            conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        except sqlite3.Error as exc:
            raise DatabaseUnavailableError(
                f"Unable to open database in read-only mode: {exc}"
            ) from exc

        try:
            cursor = conn.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
            return tuple(str(row[0]) for row in cursor.fetchall())
        except sqlite3.Error as exc:
            raise DatabaseExecutionError(f"Unable to inspect SQLite schema: {exc}") from exc
        finally:
            conn.close()

    def _open_readonly_connection(
        self, allowed_tables: Iterable[str] | None = None
    ) -> sqlite3.Connection:
        uri = self._database_uri()
        tables = frozenset(
            name.lower()
            for name in (
                allowed_tables if allowed_tables is not None else self.list_tables()
            )
        )
        try:
            conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        except sqlite3.Error as exc:
            raise DatabaseUnavailableError(
                f"Unable to open database in read-only mode: {exc}"
            ) from exc

        conn.row_factory = sqlite3.Row
        conn.set_authorizer(
            lambda action, arg1, arg2, db_name, trigger_name: _sqlite_authorizer(
                action, arg1, arg2, db_name, trigger_name, tables
            )
        )
        return conn

    def execute_select(
        self, sql: str, allowed_tables: Iterable[str] | None = None
    ) -> SQLExecutionResult:
        """Execute a read-only SELECT query with timeout and row-cap enforcement."""
        tables = tuple(allowed_tables) if allowed_tables is not None else self.list_tables()
        conn = self._open_readonly_connection(tables)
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
        """Inspect columns and row count for a connected database table without PRAGMA."""
        normalized = table_name.strip().lower()
        allowed_tables = self.list_tables()
        if normalized not in {table.lower() for table in allowed_tables}:
            raise DatabaseExecutionError(
                f"Table '{table_name}' is not present in the connected database."
            )

        conn = self._open_readonly_connection(allowed_tables)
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
