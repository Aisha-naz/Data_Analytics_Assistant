"""Evaluation suite for the Multi-Agent Natural-Language Data Analytics Assistant."""

from evaluation.evaluator import (
    BenchmarkQuestion,
    EvaluationRecord,
    classify_failure,
    compare_result_rows,
    compute_component_metrics,
    load_benchmark,
)
from evaluation.failure_injection import run_failure_injection_suite

__all__ = [
    "BenchmarkQuestion",
    "EvaluationRecord",
    "classify_failure",
    "compare_result_rows",
    "compute_component_metrics",
    "load_benchmark",
    "run_failure_injection_suite",
]
