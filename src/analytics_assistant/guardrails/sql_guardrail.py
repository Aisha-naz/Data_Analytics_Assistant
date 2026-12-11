"""AST-based SQL guardrail using sqlglot (single SELECT / WITH...SELECT only)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

from analytics_assistant.config import ALLOWED_TABLES, BLOCKED_SYSTEM_OBJECTS


class SQLGuardrailError(ValueError):
    """Raised when a SQL statement violates read-only or allowlist rules."""


@dataclass(frozen=True)
class SQLValidationResult:
    """Result of validating a SQL string via sqlglot."""

    is_valid: bool
    normalized_sql: str
    referenced_tables: tuple[str, ...]
    reason: str


_FORBIDDEN_EXPRESSIONS: tuple[type[exp.Expression], ...] = tuple(
    cls
    for cls in (
        getattr(exp, "Insert", None),
        getattr(exp, "Update", None),
        getattr(exp, "Delete", None),
        getattr(exp, "Drop", None),
        getattr(exp, "Alter", None),
        getattr(exp, "Create", None),
        getattr(exp, "Command", None),
        getattr(exp, "Pragma", None),
        getattr(exp, "Attach", None),
        getattr(exp, "Detach", None),
        getattr(exp, "Merge", None),
        getattr(exp, "TruncateTable", None),
        getattr(exp, "Grant", None),
        getattr(exp, "Revoke", None),
        getattr(exp, "Transaction", None),
        getattr(exp, "Commit", None),
        getattr(exp, "Rollback", None),
    )
    if cls is not None
)

_ALLOWED_ROOT_EXPRESSIONS: tuple[type[exp.Expression], ...] = tuple(
    cls
    for cls in (
        exp.Select,
        getattr(exp, "Union", None),
        getattr(exp, "Intersect", None),
        getattr(exp, "Except", None),
    )
    if cls is not None
)


def validate_sql(
    sql: str, allowed_tables: Iterable[str] = ALLOWED_TABLES
) -> SQLValidationResult:
    """Parse SQL with sqlglot and enforce single-SELECT + table allowlist rules."""
    raw = (sql or "").strip()
    if not raw:
        raise SQLGuardrailError("SQL query is empty.")

    # Quick keyword check for SQLite commands sqlglot might parse as Command
    lowered = raw.lower()
    if any(
        lowered.startswith(prefix)
        for prefix in ("pragma ", "attach ", "detach ", "vacuum", "reindex")
    ):
        raise SQLGuardrailError(
            "Forbidden SQLite administrative command (PRAGMA/ATTACH/DETACH/VACUUM)."
        )

    try:
        parsed = sqlglot.parse(raw, read="sqlite")
    except ParseError as exc:
        raise SQLGuardrailError(f"SQL syntax parse error: {exc}") from exc

    # Filter out empty trailing expressions caused by a single trailing semicolon
    statements = [stmt for stmt in parsed if stmt is not None]
    if len(statements) != 1:
        raise SQLGuardrailError(
            f"Expected exactly 1 SQL statement, found {len(statements)}. Stacked statements are blocked."
        )

    stmt = statements[0]
    if not isinstance(stmt, _ALLOWED_ROOT_EXPRESSIONS):
        raise SQLGuardrailError(
            f"Only SELECT (or WITH ... SELECT) statements are allowed; got {type(stmt).__name__}."
        )

    # Walk entire AST to ensure no nested DML/DDL/Command expressions exist
    for node in stmt.walk():
        if _FORBIDDEN_EXPRESSIONS and isinstance(node, _FORBIDDEN_EXPRESSIONS):
            raise SQLGuardrailError(
                f"Forbidden SQL operation detected in AST: {type(node).__name__}."
            )

    # Collect CTE alias names so they are not mistaken for physical tables
    cte_names: set[str] = set()
    for cte in stmt.find_all(exp.CTE):
        alias = cte.alias_or_name
        if alias:
            cte_names.add(alias.lower())

    allowed_table_names = {table.lower() for table in allowed_tables}
    referenced: list[str] = []
    for table_node in stmt.find_all(exp.Table):
        table_name = (table_node.name or "").strip().lower()
        if not table_name or table_name in cte_names:
            continue

        if table_name in BLOCKED_SYSTEM_OBJECTS or table_name.startswith("sqlite_"):
            raise SQLGuardrailError(
                f"Access to SQLite system object '{table_name}' is blocked."
            )

        if table_name not in allowed_table_names:
            raise SQLGuardrailError(
                f"Table '{table_name}' is not in the connected database allowlist."
            )

        if table_name not in referenced:
            referenced.append(table_name)

    normalized_sql = stmt.sql(dialect="sqlite")
    return SQLValidationResult(
        is_valid=True,
        normalized_sql=normalized_sql,
        referenced_tables=tuple(referenced),
        reason="Valid single read-only SELECT statement.",
    )
