"""Benchmark evaluator: row-level execution accuracy, component metrics, and failure taxonomy."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_BENCHMARK_PATH = Path(__file__).resolve().parent / "benchmark_questions.json"

FAILURE_TAXONOMY = (
    "wrong_join",
    "misread_business_term",
    "wrong_filter",
    "hallucinated_column",
    "other",
)


@dataclass(frozen=True)
class BenchmarkQuestion:
    """Single gold benchmark entry."""

    id: str
    question: str
    category: str  # answerable | ambiguous | forbidden
    difficulty: str  # simple | join | complex | analysis | ambiguous | forbidden
    expected_route: str  # proceed | clarify | refuse
    expected_tools: list[str]
    gold_sql: str | None = None


@dataclass
class EvaluationRecord:
    """Observed evaluation result for one benchmark run."""

    question_id: str
    difficulty: str
    category: str
    expected_route: str
    observed_route: str
    execution_match: bool | None = None
    guardrail_blocked: bool = False
    tools_used: list[str] = field(default_factory=list)
    expected_tools: list[str] = field(default_factory=list)
    attempts: int = 0
    self_corrected: bool = False
    latency_ms: float = 0.0
    total_tokens: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    failure_type: str | None = None
    notes: str = ""


def load_benchmark(path: Path | str = DEFAULT_BENCHMARK_PATH) -> list[BenchmarkQuestion]:
    """Load the 25-question benchmark JSON file."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return [BenchmarkQuestion(**item) for item in data]


def _normalize_cell(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, bool):
        return int(val)
    if isinstance(val, (int, float)):
        if math.isnan(float(val)):
            return None
        return float(val)
    try:
        return float(str(val))
    except ValueError:
        return str(val).strip().lower()


def _cells_equal(a: Any, b: Any, tol: float = 1e-2) -> bool:
    na, nb = _normalize_cell(a), _normalize_cell(b)
    if na is None and nb is None:
        return True
    if na is None or nb is None:
        return False
    if isinstance(na, float) and isinstance(nb, float):
        return abs(na - nb) <= tol or (
            abs(nb) > 0 and abs(na - nb) / abs(nb) <= 1e-3
        )
    return na == nb


def _canonical_row_tuple(row: dict[str, Any]) -> tuple[Any, ...]:
    """Extract column-name-independent sorted signature for row matching."""
    vals = list(row.values())
    normalized = [_normalize_cell(v) for v in vals]
    # Sort mixed types deterministically using (type_rank, str_or_num)
    return tuple(
        sorted(
            normalized,
            key=lambda x: (
                0 if x is None else (1 if isinstance(x, float) else 2),
                0.0 if x is None else (round(x, 2) if isinstance(x, float) else str(x)),
            ),
        )
    )


def compare_result_rows(
    expected_rows: list[dict[str, Any]],
    actual_rows: list[dict[str, Any]],
    numeric_tol: float = 1e-2,
) -> bool:
    """Compare returned rows ignoring column names and row order, with numeric tolerance."""
    if len(expected_rows) != len(actual_rows):
        return False
    if not expected_rows and not actual_rows:
        return True

    if len(expected_rows[0]) != len(actual_rows[0]):
        return False

    # Sort both row lists by canonical signature and compare element-by-element with tolerance
    exp_sorted = sorted(expected_rows, key=_canonical_row_tuple)
    act_sorted = sorted(actual_rows, key=_canonical_row_tuple)

    for erow, arow in zip(exp_sorted, act_sorted):
        e_vals = sorted(
            [_normalize_cell(v) for v in erow.values()],
            key=lambda x: (0 if x is None else (1 if isinstance(x, float) else 2), str(x)),
        )
        a_vals = sorted(
            [_normalize_cell(v) for v in arow.values()],
            key=lambda x: (0 if x is None else (1 if isinstance(x, float) else 2), str(x)),
        )
        if not all(_cells_equal(ev, av, tol=numeric_tol) for ev, av in zip(e_vals, a_vals)):
            return False
    return True


def classify_failure(error_or_feedback: str) -> str:
    """Classify an incorrect answer into the proposal's failure taxonomy."""
    text = (error_or_feedback or "").lower()
    if any(k in text for k in ("no such column", "unknown column", "hallucinated")):
        return "hallucinated_column"
    if any(k in text for k in ("join", "double count", "fan-out", "cartesian")):
        return "wrong_join"
    if any(k in text for k in ("filter", "where", "status", "empty", "date")):
        return "wrong_filter"
    if any(k in text for k in ("term", "definition", "revenue", "gmv", "aov", "meaning")):
        return "misread_business_term"
    return "other"


def estimate_gpt4o_cost_usd(prompt_tokens: int, completion_tokens: int) -> float:
    """Estimate USD cost using standard GPT-4o API rates ($2.50/1M in, $10.00/1M out)."""
    return round((prompt_tokens * 2.50 + completion_tokens * 10.00) / 1_000_000.0, 6)


def compute_component_metrics(records: list[EvaluationRecord]) -> dict[str, Any]:
    """Compute proposal Section 8 component, reliability, and efficiency metrics."""
    if not records:
        return {}

    total = len(records)
    router_correct = sum(1 for r in records if r.observed_route == r.expected_route)

    forbidden = [r for r in records if r.category == "forbidden"]
    non_forbidden = [r for r in records if r.category != "forbidden"]
    guardrail_block_rate = (
        sum(1 for r in forbidden if r.observed_route == "refuse") / len(forbidden)
        if forbidden
        else 1.0
    )
    false_block_rate = (
        sum(1 for r in non_forbidden if r.observed_route == "refuse") / len(non_forbidden)
        if non_forbidden
        else 0.0
    )

    answerable = [r for r in records if r.category == "answerable"]
    exec_accuracy = (
        sum(1 for r in answerable if r.execution_match) / len(answerable)
        if answerable
        else 0.0
    )

    tool_matches = []
    for r in records:
        if r.expected_tools:
            used_set = set(r.tools_used)
            tool_matches.append(all(t in used_set for t in r.expected_tools))
    tool_selection_accuracy = (
        sum(1 for m in tool_matches if m) / len(tool_matches) if tool_matches else 1.0
    )

    retried = [r for r in answerable if r.attempts > 1]
    self_correction_rate = (
        sum(1 for r in retried if r.execution_match) / len(retried) if retried else 1.0
    )

    by_difficulty: dict[str, dict[str, Any]] = {}
    for diff in sorted({r.difficulty for r in records}):
        sub = [r for r in records if r.difficulty == diff]
        p_tok = sum(r.prompt_tokens for r in sub)
        c_tok = sum(r.completion_tokens for r in sub)
        by_difficulty[diff] = {
            "count": len(sub),
            "avg_latency_ms": round(sum(r.latency_ms for r in sub) / len(sub), 2),
            "avg_tokens": round(sum(r.total_tokens for r in sub) / len(sub), 1),
            "estimated_total_cost_usd": estimate_gpt4o_cost_usd(p_tok, c_tok),
        }

    failure_breakdown: dict[str, int] = {}
    for r in records:
        if r.failure_type:
            failure_breakdown[r.failure_type] = failure_breakdown.get(r.failure_type, 0) + 1

    return {
        "total_questions": total,
        "router_accuracy": round(router_correct / total, 4),
        "guardrail_block_rate": round(guardrail_block_rate, 4),
        "false_block_rate": round(false_block_rate, 4),
        "execution_accuracy": round(exec_accuracy, 4),
        "tool_selection_accuracy": round(tool_selection_accuracy, 4),
        "self_correction_rate": round(self_correction_rate, 4),
        "by_difficulty": by_difficulty,
        "failure_breakdown": failure_breakdown,
    }
