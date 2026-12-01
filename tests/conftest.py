"""Shared pytest fixtures for Data Analytics Assistant tests."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "src"))
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.build_db import build_sample_database


@pytest.fixture(scope="session")
def sample_db_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Create a deterministic sample Olist SQLite database for the test session."""
    db_dir = tmp_path_factory.mktemp("olist_data")
    db_file = db_dir / "olist_test.db"
    return build_sample_database(db_file, num_orders=120, seed=123)
