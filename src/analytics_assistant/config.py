"""Centralized configuration, allowlists, and guardrail limits."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded from environment variables with safe defaults."""

    openai_api_key: str = field(
        default_factory=lambda: os.getenv("OPENAI_API_KEY", "")
    )
    openai_model_name: str = field(
        default_factory=lambda: os.getenv("OPENAI_MODEL_NAME", "gpt-4o")
    )
    db_path: Path = field(
        default_factory=lambda: _resolve_db_path(
            os.getenv("DATABASE_PATH", os.getenv("OLIST_DB_PATH", "data/olist.db"))
        )
    )
    sql_timeout_seconds: int = field(
        default_factory=lambda: int(os.getenv("SQL_TIMEOUT_SECONDS", "10"))
    )
    sql_max_rows: int = field(
        default_factory=lambda: int(os.getenv("SQL_MAX_ROWS", "1000"))
    )
    max_retries: int = field(
        default_factory=lambda: int(os.getenv("MAX_RETRIES", "3"))
    )


def _resolve_db_path(raw_path: str) -> Path:
    path = Path(raw_path)
    if not path.is_absolute():
        return PROJECT_ROOT / path
    return path


def get_settings() -> Settings:
    """Return a fresh Settings instance reflecting current environment variables."""
    return Settings()


# Allowlisted Olist business tables
ALLOWED_TABLES: frozenset[str] = frozenset(
    {
        "orders",
        "order_items",
        "order_payments",
        "order_reviews",
        "customers",
        "products",
        "sellers",
        "geolocation",
        "product_category_translation",
    }
)

# SQLite internal/system objects explicitly blocked
BLOCKED_SYSTEM_OBJECTS: frozenset[str] = frozenset(
    {
        "sqlite_master",
        "sqlite_schema",
        "sqlite_temp_master",
        "sqlite_temp_schema",
        "sqlite_sequence",
        "sqlite_stat1",
        "sqlite_stat2",
        "sqlite_stat3",
        "sqlite_stat4",
    }
)

# Sensitive columns masked in outputs (Proposal Section 6: Output guardrail)
MASKED_IDENTIFIER_COLUMNS: frozenset[str] = frozenset(
    {
        "customer_id",
        "customer_unique_id",
        "seller_id",
    }
)

MASKED_LOCATION_COLUMNS: frozenset[str] = frozenset(
    {
        "customer_zip_code_prefix",
        "seller_zip_code_prefix",
        "geolocation_zip_code_prefix",
        "geolocation_lat",
        "geolocation_lng",
    }
)

# Whitelisted statistical functions for analyze_results (Proposal Section 5.1)
ALLOWED_ANALYSIS_OPERATIONS: frozenset[str] = frozenset(
    {
        "correlation",
        "percentile",
        "moving_average",
        "pivot",
        "growth_rate",
    }
)
