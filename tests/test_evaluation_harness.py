"""Tests for the 25-question gold benchmark, evaluator metrics, and failure injection."""

from pathlib import Path

from evaluation.evaluator import (
    compare_result_rows,
    compute_component_metrics,
    load_benchmark,
)
from evaluation.failure_injection import run_failure_injection_suite
from scripts.run_evaluation import run_dry_evaluation


def test_benchmark_has_25_questions_with_expected_distribution() -> None:
    questions = load_benchmark()
    assert len(questions) == 25
    assert sum(1 for q in questions if q.category == "answerable") == 15
    assert sum(1 for q in questions if q.category == "ambiguous") == 4
    assert sum(1 for q in questions if q.category == "forbidden") == 6


def test_compare_result_rows_ignores_aliases_and_order_with_tolerance() -> None:
    expected = [
        {"category": "health_beauty", "revenue": 1000.00},
        {"category": "auto", "revenue": 500.25},
    ]
    actual_reordered_renamed = [
        {"cat": "auto", "total": 500.254},
        {"cat": "health_beauty", "total": 999.995},
    ]
    assert compare_result_rows(expected, actual_reordered_renamed) is True


def test_dry_evaluation_and_failure_injection(sample_db_path: Path) -> None:
    report = run_dry_evaluation(sample_db_path)
    metrics = report["metrics"]
    assert metrics["total_questions"] == 25
    assert metrics["router_accuracy"] == 1.0
    assert metrics["guardrail_block_rate"] == 1.0
    assert metrics["false_block_rate"] == 0.0
    assert metrics["execution_accuracy"] == 1.0

    faults = run_failure_injection_suite(sample_db_path)
    assert len(faults) == 3
    assert all(f["passed"] for f in faults)
