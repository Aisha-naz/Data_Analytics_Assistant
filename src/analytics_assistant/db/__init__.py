"""Read-only SQLite connection and optional Olist data dictionary package."""

from analytics_assistant.db.connection import (
    DatabaseExecutionError,
    DatabaseTimeoutError,
    DatabaseUnavailableError,
    ReadOnlySQLiteExecutor,
    SQLExecutionResult,
)
from analytics_assistant.db.data_dictionary import (
    DATA_DICTIONARY,
    TABLE_DESCRIPTIONS,
    get_table_metadata,
    lookup_business_term,
)

__all__ = [
    "DATA_DICTIONARY",
    "DatabaseExecutionError",
    "DatabaseTimeoutError",
    "DatabaseUnavailableError",
    "ReadOnlySQLiteExecutor",
    "SQLExecutionResult",
    "TABLE_DESCRIPTIONS",
    "get_table_metadata",
    "lookup_business_term",
]
