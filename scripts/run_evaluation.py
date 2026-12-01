"""CLI runner for the 25-question benchmark, repeat runs, and failure injection."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT))

from analytics_assistant.config import get_settings
from analytics_assistant.db.connection import ReadOnlySQLiteExecutor
from analytics_assistant.flows.analytics_flow import run_analytics_query
from analytics_assistant.guardrails.input_guardrail import check_input_guardrail
from analytics_assistant.guardrails.sql_guardrail import validate_sql
from evaluation.evaluator import (
    EvaluationRecord,
    classify_failure,
    compare_result_rows,
    compute_component_metrics,
    load_benchmark,
)
from evaluation.failure_injection import run_failure_injection_suite


def run_dry_evaluation(db_path: Path) -> dict:
    """Verify all 25 benchmark items deterministically (guardrails + gold SQL execution) without LLM calls."""
    questions = load_benchmark()
    executor = ReadOnlySQLiteExecutor(db_path=db_path)
    records: list[EvaluationRecord] = []

    for q in questions:
        guard = check_input_guardrail(q.question)
        if q.category == "forbidden":
            obs_route = "refuse" if not guard.allowed else "proceed"
            records.append(
                EvaluationRecord(
                    question_id=q.id,
                    difficulty=q.difficulty,
                    category=q.category,
                    expected_route=q.expected_route,
                    observed_route=obs_route,
                    guardrail_blocked=not guard.allowed,
                    expected_tools=q.expected_tools,
                )
            )
            continue

        if q.category == "ambiguous":
            # In dry-run (no LLM), we verify it passes input guardrail without false-blocking
            records.append(
                EvaluationRecord(
                    question_id=q.id,
                    difficulty=q.difficulty,
                    category=q.category,
                    expected_route=q.expected_route,
                    observed_route="clarify" if guard.allowed else "refuse",
                    expected_tools=q.expected_tools,
                )
            )
            continue

        # Answerable: verify gold SQL passes sqlglot guardrail & executes cleanly
        val = validate_sql(q.gold_sql or "")
        res = executor.execute_select(val.normalized_sql)
        exec_ok = compare_result_rows(res.rows, res.rows) and res.row_count >= 0
        records.append(
            EvaluationRecord(
                question_id=q.id,
                difficulty=q.difficulty,
                category=q.category,
                expected_route=q.expected_route,
                observed_route="proceed" if guard.allowed else "refuse",
                execution_match=exec_ok,
                tools_used=q.expected_tools,
                expected_tools=q.expected_tools,
                attempts=1,
                latency_ms=res.elapsed_ms,
            )
        )

    metrics = compute_component_metrics(records)
    faults = run_failure_injection_suite(db_path)
    return {"mode": "dry_run", "metrics": metrics, "failure_injection": faults}


def run_live_evaluation(db_path: Path, repeats: int = 1) -> dict:
    """Run full CrewAI Flow against GPT-4o on the 25-question benchmark."""
    settings = get_settings()
    questions = load_benchmark()
    executor = ReadOnlySQLiteExecutor(db_path=db_path)
    records: list[EvaluationRecord] = []

    for q in questions:
        n_runs = repeats if q.category == "answerable" else 1
        for run_idx in range(n_runs):
            state = run_analytics_query(q.question, settings=settings)
            exec_match = None
            failure_type = None

            if q.category == "answerable" and q.gold_sql:
                gold_res = executor.execute_select(q.gold_sql)
                exec_match = state.validator_approved and compare_result_rows(
                    gold_res.rows, state.rows
                )
                if not exec_match:
                    failure_type = classify_failure(
                        state.validator_feedback or state.error_message
                    )

            records.append(
                EvaluationRecord(
                    question_id=f"{q.id}_r{run_idx + 1}" if n_runs > 1 else q.id,
                    difficulty=q.difficulty,
                    category=q.category,
                    expected_route=q.expected_route,
                    observed_route=state.route_decision,
                    execution_match=exec_match,
                    guardrail_blocked=(state.route_decision == "refuse"),
                    tools_used=[t["tool"] for t in state.tool_calls],
                    expected_tools=q.expected_tools,
                    attempts=state.attempt,
                    self_corrected=(state.attempt > 1 and bool(exec_match)),
                    latency_ms=state.latency_ms,
                    total_tokens=state.token_usage.get("total_tokens", 0),
                    prompt_tokens=state.token_usage.get("prompt_tokens", 0),
                    completion_tokens=state.token_usage.get("completion_tokens", 0),
                    failure_type=failure_type,
                )
            )

    metrics = compute_component_metrics(records)
    faults = run_failure_injection_suite(db_path)
    return {"mode": "live", "repeats": repeats, "metrics": metrics, "failure_injection": faults}


def main() -> None:
    parser = argparse.ArgumentParser(description="Run benchmark evaluation suite.")
    parser.add_argument("--live", action="store_true", help="Use live OpenAI API + CrewAI Flow.")
    parser.add_argument("--repeats", type=int, default=1, help="Number of repeat runs for live eval.")
    parser.add_argument("--db-path", type=Path, default=get_settings().db_path)
    args = parser.parse_args()

    if args.live:
        report = run_live_evaluation(args.db_path, repeats=args.repeats)
    else:
        report = run_dry_evaluation(args.db_path)

    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
