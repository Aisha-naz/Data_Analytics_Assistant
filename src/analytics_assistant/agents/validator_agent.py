"""Validator Agent: independently reviews read-only Analyst output before presentation."""

from __future__ import annotations

import json
from typing import Any, Literal

from crewai import Agent, LLM, Task
from pydantic import BaseModel, Field

from analytics_assistant.config import get_settings


class ValidatorDecision(BaseModel):
    """Structured approval or rejection decision from the Validator Agent."""

    approved: bool = Field(
        ..., description="True if the SQL and result plausibly and accurately answer the question."
    )
    feedback: str = Field(
        ...,
        description="Specific actionable feedback if rejected, or brief verification note if approved.",
    )
    issue_category: Literal[
        "none",
        "empty_result",
        "implausible",
        "wrong_filter",
        "wrong_join",
        "misread_term",
        "sql_error",
    ] = Field(default="none", description="Classification of any detected issue.")


def build_validator_agent(llm: LLM | None = None) -> Agent:
    """Create the CrewAI Validator Agent (read-only observer, no SQL execution tools)."""
    settings = get_settings()
    model = llm or LLM(model=settings.openai_model_name, api_key=settings.openai_api_key or None)
    return Agent(
        role="Independent Analytics Result Validator",
        goal=(
            "Independently verify that the Analyst's executed SQL and returned rows accurately "
            "and plausibly answer the user's question without wrong joins, wrong filters, or empty failures."
        ),
        backstory=(
            "You are a strict QA reviewer separated from the Analyst to prevent self-approval bias. "
            "You inspect a read-only snapshot of the executed SQL, row count, sample rows, and "
            "statistical analysis. You reject results that have SQL errors, suspiciously empty rows "
            "caused by wrong filter values (e.g., wrong status or Portuguese vs English category mismatch), "
            "implausible values (e.g., inflated revenue from joining order_items and order_payments without "
            "pre-aggregating), or missing requested breakdowns. You approve when the query and output are sound."
        ),
        tools=[],
        llm=model,
        verbose=False,
        allow_delegation=False,
        max_iter=3,
    )


def build_validator_task(
    agent: Agent,
    question: str,
    readonly_snapshot: dict[str, Any],
) -> Task:
    """Create the independent validation task from a read-only snapshot of Analyst outputs."""
    snapshot_json = json.dumps(readonly_snapshot, indent=2, default=str)
    return Task(
        description=(
            f"Independently verify whether the Analyst's result answers the user's question.\n\n"
            f"User question: {question}\n\n"
            f"Read-only snapshot of Analyst execution:\n{snapshot_json}\n\n"
            "Check for:\n"
            "1. Unresolved SQL error or missing SQL execution.\n"
            "2. Empty result (`row_count == 0`) when the question expects data (e.g., wrong filter literal).\n"
            "3. Wrong join or fan-out double counting (e.g., joining order_items and order_payments directly).\n"
            "4. Missing requested columns, timeframe, grouping, or statistical analysis.\n"
            "5. Implausible numbers.\n\n"
            "Return approved=True only if the result is trustworthy; otherwise approved=False with clear feedback."
        ),
        expected_output=(
            "A ValidatorDecision JSON object with approved (bool), feedback, and issue_category."
        ),
        agent=agent,
        output_pydantic=ValidatorDecision,
    )
