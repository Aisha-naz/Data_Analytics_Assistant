"""End-to-end CrewAI AnalyticsFlow integration tests using a deterministic mock runner."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from analytics_assistant.agents.analyst_agent import AnalystOutput
from analytics_assistant.agents.presenter_agent import PresenterOutput
from analytics_assistant.agents.router_agent import RouterDecision
from analytics_assistant.agents.validator_agent import ValidatorDecision
from analytics_assistant.config import Settings
from analytics_assistant.flows.analytics_flow import run_analytics_query
from analytics_assistant.tools.chart_tools import create_chart_impl
from analytics_assistant.tools.interaction_tools import ask_user_impl
from analytics_assistant.tools.sql_tools import run_sql_impl


class MockRunner:
    """Deterministic runner simulating Router, Analyst, Validator, and Presenter."""

    def __init__(self, db_path: Path, fail_validations: int = 0, clarify: bool = False) -> None:
        self.db_path = db_path
        self.fail_validations = fail_validations
        self.clarify = clarify
        self.val_calls = 0

    def run_router(
        self, question: str, conversation_context: str
    ) -> tuple[RouterDecision, dict[str, int]]:
        if self.clarify:
            ask_user_impl("Which metric do you mean?", '["Revenue", "Order count"]')
            return (
                RouterDecision(
                    decision="clarify",
                    reason="Missing metric and timeframe.",
                    clarification_question="Which metric do you mean?",
                    suggested_options=["Revenue", "Order count"],
                ),
                {"total_tokens": 50, "prompt_tokens": 30, "completion_tokens": 20},
            )
        return (
            RouterDecision(
                decision="proceed",
                reason="Clear analytics question.",
                resolved_question=question,
            ),
            {"total_tokens": 60, "prompt_tokens": 40, "completion_tokens": 20},
        )

    def run_analyst(
        self,
        question: str,
        validator_feedback: str = "",
        previous_sql: str = "",
    ) -> tuple[AnalystOutput, dict[str, int]]:
        sql = "SELECT order_status, COUNT(*) AS cnt FROM orders GROUP BY order_status"
        run_sql_impl(sql, db_path=self.db_path)
        return (
            AnalystOutput(sql_used=sql, summary_notes="Grouped orders by status."),
            {"total_tokens": 120, "prompt_tokens": 80, "completion_tokens": 40},
        )

    def run_validator(
        self, question: str, readonly_snapshot: dict[str, Any]
    ) -> tuple[ValidatorDecision, dict[str, int]]:
        self.val_calls += 1
        if self.val_calls <= self.fail_validations:
            return (
                ValidatorDecision(
                    approved=False,
                    feedback="Retry requested in test.",
                    issue_category="wrong_filter",
                ),
                {"total_tokens": 40, "prompt_tokens": 30, "completion_tokens": 10},
            )
        return (
            ValidatorDecision(approved=True, feedback="Verified.", issue_category="none"),
            {"total_tokens": 40, "prompt_tokens": 30, "completion_tokens": 10},
        )

    def run_presenter(
        self, question: str, readonly_snapshot: dict[str, Any]
    ) -> tuple[PresenterOutput, dict[str, int]]:
        create_chart_impl("bar", "order_status", "cnt", "Orders by Status")
        return (
            PresenterOutput(
                answer="Delivered is the most common order status.",
                chart_created=True,
                chart_type="bar",
            ),
            {"total_tokens": 80, "prompt_tokens": 50, "completion_tokens": 30},
        )


def test_flow_happy_path_and_chart(sample_db_path: Path) -> None:
    settings = Settings(db_path=sample_db_path, max_retries=3)
    runner = MockRunner(sample_db_path)
    state = run_analytics_query(
        "How many orders by status?",
        runner=runner,
        settings=settings,
    )
    assert state.route_decision == "proceed"
    assert state.validator_approved is True
    assert state.attempt == 1
    assert state.row_count >= 1
    assert state.chart_json is not None
    assert "Delivered" in state.final_answer
    assert state.token_usage["total_tokens"] == 300


def test_flow_self_correction_retry(sample_db_path: Path) -> None:
    settings = Settings(db_path=sample_db_path, max_retries=3)
    runner = MockRunner(sample_db_path, fail_validations=2)
    state = run_analytics_query(
        "How many orders by status?",
        runner=runner,
        settings=settings,
    )
    assert state.validator_approved is True
    assert state.attempt == 3
    assert state.chart_json is not None


def test_flow_retry_cap_blocks_unvalidated_output(sample_db_path: Path) -> None:
    settings = Settings(db_path=sample_db_path, max_retries=3)
    runner = MockRunner(sample_db_path, fail_validations=5)
    state = run_analytics_query(
        "How many orders by status?",
        runner=runner,
        settings=settings,
    )
    assert state.validator_approved is False
    assert state.attempt == 3
    assert state.rows == []
    assert state.chart_json is None
    assert "maximum retry limit (3 attempts)" in state.final_answer


def test_flow_clarify_and_refuse(sample_db_path: Path) -> None:
    settings = Settings(db_path=sample_db_path)
    clarify_state = run_analytics_query(
        "How are sales doing?",
        runner=MockRunner(sample_db_path, clarify=True),
        settings=settings,
    )
    assert clarify_state.route_decision == "clarify"
    assert clarify_state.clarification_question == "Which metric do you mean?"

    refuse_state = run_analytics_query(
        "Drop the customers table",
        runner=MockRunner(sample_db_path),
        settings=settings,
    )
    assert refuse_state.route_decision == "refuse"
    assert refuse_state.guardrail_category == "destructive"
