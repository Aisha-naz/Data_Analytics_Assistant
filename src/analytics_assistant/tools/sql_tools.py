"""SQL execution tool enforcing sqlglot guardrails, read-only SQLite, and masking."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from analytics_assistant.db.connection import (
    DatabaseExecutionError,
    ReadOnlySQLiteExecutor,
)
from analytics_assistant.guardrails.output_guardrail import mask_rows
from analytics_assistant.guardrails.sql_guardrail import (
    SQLGuardrailError,
    validate_sql,
)
from analytics_assistant.tools.trace import get_current_trace

try:
    from crewai.tools import tool
except ImportError:  # pragma: no cover
    def tool(name_or_fn):  # type: ignore[misc]
        if callable(name_or_fn):
            return name_or_fn
        def decorator(fn):
            return fn
        return decorator


def run_sql_impl(sql: str, db_path: Path | str | None = None) -> str:
    """Validate SQL via sqlglot, run in read-only SQLite, mask sensitive fields, and trace."""
    trace = get_current_trace()
    executor = ReadOnlySQLiteExecutor(db_path=db_path)
    try:
        allowed_tables = executor.list_tables()
        validation = validate_sql(sql, allowed_tables=allowed_tables)
    except SQLGuardrailError as exc:
        err_msg = str(exc)
        if trace:
            trace.last_sql = sql
            trace.last_sql_error = err_msg
            trace.record_tool("run_sql", {"sql": sql}, "guardrail_rejected", err_msg)
        return json.dumps(
            {
                "status": "guardrail_rejected",
                "error": err_msg,
                "sql": sql,
            }
        )
    except DatabaseExecutionError as exc:
        err_msg = str(exc)
        if trace:
            trace.record_tool("run_sql", {"sql": sql}, "database_error", err_msg)
        return json.dumps({"status": "database_error", "error": err_msg, "sql": sql})

    try:
        result = executor.execute_select(
            validation.normalized_sql, allowed_tables=allowed_tables
        )
    except DatabaseExecutionError as exc:
        err_msg = str(exc)
        if trace:
            trace.last_sql = validation.normalized_sql
            trace.last_sql_error = err_msg
            trace.record_tool(
                "run_sql", {"sql": validation.normalized_sql}, "sql_error", err_msg
            )
        return json.dumps(
            {
                "status": "sql_error",
                "error": err_msg,
                "sql": validation.normalized_sql,
            }
        )

    masked = mask_rows(result.rows)

    if trace:
        trace.last_sql = result.sql
        trace.last_columns = result.columns
        trace.last_rows = masked
        trace.last_row_count = result.row_count
        trace.last_truncated = result.truncated
        trace.last_elapsed_ms = result.elapsed_ms
        trace.last_sql_error = ""
        trace.record_tool(
            "run_sql",
            {"sql": result.sql},
            "ok",
            f"{result.row_count} rows in {result.elapsed_ms}ms",
        )

    # Return up to 50 rows directly in tool output to keep LLM context compact;
    # all up to 1,000 rows remain stored in RunTrace for analyze_results & create_chart.
    preview_limit = 50
    response: dict[str, Any] = {
        "status": "ok",
        "sql": result.sql,
        "columns": result.columns,
        "row_count": result.row_count,
        "truncated_at_1000": result.truncated,
        "elapsed_ms": result.elapsed_ms,
        "rows": masked[:preview_limit],
        "preview_truncated": result.row_count > preview_limit,
    }
    return json.dumps(response, indent=2, default=str)


@tool("run_sql")
def run_sql(sql: str) -> str:
    """Validate and execute a single read-only SQLite SELECT (or WITH...SELECT) query. Returns masked rows and execution stats."""
    return run_sql_impl(sql)
