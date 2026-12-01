"""Schema exploration tools: describe_table and lookup_data_dictionary."""

from __future__ import annotations

import json
from pathlib import Path

from analytics_assistant.config import ALLOWED_TABLES
from analytics_assistant.db.connection import (
    DatabaseExecutionError,
    ReadOnlySQLiteExecutor,
)
from analytics_assistant.db.data_dictionary import (
    DATA_DICTIONARY,
    TABLE_DESCRIPTIONS,
    get_table_metadata,
    lookup_business_term,
)
from analytics_assistant.guardrails.output_guardrail import mask_rows
from analytics_assistant.tools.trace import get_current_trace

try:
    from crewai.tools import tool
except ImportError:  # pragma: no cover - fallback when crewai is absent
    def tool(name_or_fn):  # type: ignore[misc]
        if callable(name_or_fn):
            return name_or_fn
        def decorator(fn):
            return fn
        return decorator


def describe_table_impl(
    table_name: str, db_path: Path | str | None = None
) -> str:
    """Inspect columns, row count, domain notes, and masked sample rows for a table."""
    normalized = (table_name or "").strip().lower()
    trace = get_current_trace()

    if normalized in {"all", "tables", "list"}:
        payload = {
            "allowed_tables": sorted(ALLOWED_TABLES),
            "descriptions": {
                t: TABLE_DESCRIPTIONS[t]["description"] for t in sorted(ALLOWED_TABLES)
            },
        }
        if trace:
            trace.record_tool("describe_table", {"table_name": normalized}, "ok")
        return json.dumps(payload, indent=2)

    if normalized not in ALLOWED_TABLES:
        err = (
            f"Table '{table_name}' is not allowlisted. "
            f"Allowed tables: {', '.join(sorted(ALLOWED_TABLES))}."
        )
        if trace:
            trace.record_tool("describe_table", {"table_name": table_name}, "rejected", err)
        return json.dumps({"error": err})

    executor = ReadOnlySQLiteExecutor(db_path=db_path)
    try:
        schema = executor.get_table_schema(normalized)
    except DatabaseExecutionError as exc:
        if trace:
            trace.record_tool("describe_table", {"table_name": normalized}, "error", str(exc))
        return json.dumps({"error": str(exc)})

    meta = get_table_metadata(normalized) or {}
    masked_samples = mask_rows(schema["sample_rows"])
    payload = {
        "table_name": normalized,
        "description": meta.get("description", ""),
        "primary_key": meta.get("primary_key", ""),
        "foreign_keys": meta.get("foreign_keys", {}),
        "notes": meta.get("notes", ""),
        "row_count": schema["row_count"],
        "columns": [
            {
                "name": col,
                "meaning": meta.get("columns", {}).get(col, ""),
            }
            for col in schema["columns"]
        ],
        "sample_rows": masked_samples,
    }
    if trace:
        trace.record_tool("describe_table", {"table_name": normalized}, "ok")
    return json.dumps(payload, indent=2, default=str)


def lookup_data_dictionary_impl(term: str) -> str:
    """Look up Olist business terms, KPI formulas, and join conventions."""
    normalized = (term or "").strip().lower()
    trace = get_current_trace()

    if normalized in {"", "all", "overview", "terms"}:
        payload = {
            "business_terms": DATA_DICTIONARY,
            "tables": sorted(ALLOWED_TABLES),
        }
    else:
        matches = lookup_business_term(normalized)
        payload = {
            "query": term,
            "matches": matches if matches else "No direct match; available terms: "
            + ", ".join(sorted(DATA_DICTIONARY.keys())),
        }

    if trace:
        trace.record_tool("lookup_data_dictionary", {"term": term}, "ok")
    return json.dumps(payload, indent=2)


@tool("describe_table")
def describe_table(table_name: str) -> str:
    """Inspect schema, column meanings, foreign keys, row count, and masked sample rows for an allowlisted Olist table (or pass 'all' to list tables)."""
    return describe_table_impl(table_name)


@tool("lookup_data_dictionary")
def lookup_data_dictionary(term: str) -> str:
    """Look up Olist e-commerce business definitions, revenue/delivery/customer formulas, and table relationships. Pass 'all' for full dictionary."""
    return lookup_data_dictionary_impl(term)
