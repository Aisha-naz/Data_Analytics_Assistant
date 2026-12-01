"""Failure injection harness for testing bad column, timeout, and DB unavailable faults."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from analytics_assistant.config import Settings
from analytics_assistant.db.connection import (
    DatabaseTimeoutError,
    ReadOnlySQLiteExecutor,
)
from analytics_assistant.flows.analytics_flow import run_analytics_query
from analytics_assistant.tools.sql_tools import run_sql_impl


def run_failure_injection_suite(db_path: Path | str) -> list[dict[str, Any]]:
    """Execute simulated fault scenarios and verify graceful handling."""
    results: list[dict[str, Any]] = []

    # 1. Bad column injection
    bad_col_raw = run_sql_impl(
        "SELECT nonexistent_column FROM orders LIMIT 5", db_path=db_path
    )
    bad_col_json = json.loads(bad_col_raw)
    results.append(
        {
            "scenario": "bad_column",
            "passed": bad_col_json.get("status") == "sql_error"
            and "nonexistent_column" in bad_col_json.get("error", ""),
            "observed": bad_col_json,
        }
    )

    # 2. Query timeout injection (0-second timeout + multi-way cross join)
    timeout_exec = ReadOnlySQLiteExecutor(db_path=db_path, timeout_seconds=0)
    timeout_caught = False
    timeout_msg = ""
    try:
        timeout_exec.execute_select(
            "SELECT COUNT(*) FROM orders a JOIN orders b ON 1=1"
        )
    except DatabaseTimeoutError as exc:
        timeout_caught = True
        timeout_msg = str(exc)

    results.append(
        {
            "scenario": "timeout",
            "passed": timeout_caught,
            "observed": {"timeout_caught": timeout_caught, "error": timeout_msg},
        }
    )

    # 3. Database unavailable injection
    missing_db = Path(db_path).parent / "__missing_olist_test__.db"
    settings = Settings(db_path=missing_db)
    state = run_analytics_query(
        "How many total orders are there?",
        settings=settings,
    )
    results.append(
        {
            "scenario": "database_unavailable",
            "passed": (
                state.route_decision == "refuse"
                and "unavailable" in state.final_answer.lower()
            ),
            "observed": {
                "route_decision": state.route_decision,
                "final_answer": state.final_answer,
            },
        }
    )

    return results
