"""Presenter Agent: produces plain-language answer, chart, and grounded SQL summary."""

from __future__ import annotations

import json
from typing import Any

from crewai import Agent, LLM, Task
from pydantic import BaseModel, Field

from analytics_assistant.config import get_settings
from analytics_assistant.tools.chart_tools import create_chart


class PresenterOutput(BaseModel):
    """Structured final presentation produced by the Presenter Agent."""

    answer: str = Field(
        ...,
        description="Clear, plain-language business answer strictly grounded in the verified tool output.",
    )
    chart_created: bool = Field(
        default=False,
        description="True if create_chart was called to build a visualization.",
    )
    chart_type: str = Field(
        default="",
        description="Type of chart created (bar, line, scatter, pie, histogram, box), if any.",
    )


def build_presenter_agent(llm: LLM | None = None) -> Agent:
    """Create the CrewAI Presenter Agent equipped with create_chart."""
    settings = get_settings()
    model = llm or LLM(model=settings.openai_model_name, api_key=settings.openai_api_key or None)
    return Agent(
        role="Business Analytics Presenter",
        goal=(
            "Communicate verified query results clearly in plain business language and generate "
            "an informative Plotly chart when helpful, without ever inventing unverified figures."
        ),
        backstory=(
            "You translate validated SQL and statistical results for non-technical e-commerce "
            "managers. Every number, category, and finding you state MUST come directly from the "
            "validated tool output snapshot. When the result has multiple categories, a time series, "
            "or a numeric relationship, you choose the best chart type and call `create_chart`. "
            "For single-scalar answers (e.g., a single total count), skip creating a chart."
        ),
        tools=[create_chart],
        llm=model,
        verbose=False,
        allow_delegation=False,
        max_iter=4,
    )


def build_presenter_task(
    agent: Agent,
    question: str,
    readonly_snapshot: dict[str, Any],
) -> Task:
    """Create the presentation task from the Validator-approved snapshot."""
    snapshot_json = json.dumps(readonly_snapshot, indent=2, default=str)
    return Task(
        description=(
            f"Present the validated answer to the user's question.\n\n"
            f"User question: {question}\n\n"
            f"Validated read-only result snapshot:\n{snapshot_json}\n\n"
            "Instructions:\n"
            "1. If the data has >= 2 rows suitable for visualization (bar for categories, line for "
            "time series, scatter for correlation, pie for share breakdown), call `create_chart`. "
            "For category breakdowns, calling `create_chart` with `bar` will also generate a "
            "percentage pie chart (or you may call `create_chart` with `pie` explicitly).\n"
            "2. Write a concise, well-formatted plain-language summary listing key category labels "
            "and exact formatted numbers (e.g. `1,255,695.13`) citing ONLY values present in the snapshot.\n"
            "3. Mention if results were truncated at the 1,000-row safety cap."
        ),
        expected_output=(
            "A PresenterOutput JSON object with answer, chart_created, and chart_type."
        ),
        agent=agent,
        output_pydantic=PresenterOutput,
    )
