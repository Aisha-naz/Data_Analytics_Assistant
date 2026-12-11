"""Analyst Agent: explores schema, writes & repairs SQLite SQL, and runs whitelisted analysis."""

from __future__ import annotations

from crewai import Agent, LLM, Task
from pydantic import BaseModel, Field

from analytics_assistant.config import get_settings
from analytics_assistant.tools.analysis_tools import analyze_results
from analytics_assistant.tools.schema_tools import (
    describe_table,
    lookup_data_dictionary,
)
from analytics_assistant.tools.sql_tools import run_sql


class AnalystOutput(BaseModel):
    """Structured summary produced by the Analyst Agent after executing tools."""

    sql_used: str = Field(..., description="The final SQL query executed via run_sql.")
    summary_notes: str = Field(
        ...,
        description="Concise technical summary of the query logic, joins, and findings.",
    )
    analysis_applied: str = Field(
        default="",
        description="Name of whitelisted analyze_results operation used, if any.",
    )


def build_analyst_agent(llm: LLM | None = None) -> Agent:
    """Create the CrewAI Analyst Agent equipped with schema, SQL, and statistical tools."""
    settings = get_settings()
    model = llm or LLM(model=settings.openai_model_name, api_key=settings.openai_api_key or None)
    return Agent(
        role="Senior SQL & E-Commerce Data Analyst",
        goal=(
            "Explore the connected SQLite schema accurately, write safe read-only SELECT queries "
            "(including joins, CTEs, and window functions), self-correct any SQL errors, and "
            "apply whitelisted statistical analysis when required."
        ),
        backstory=(
            "You are a meticulous data analyst working on the user's read-only SQLite database. "
            "You NEVER guess table or column names: inspect the connected schema with `describe_table` "
            "before writing SQL. Use `lookup_data_dictionary` only when its Olist business definitions "
            "match the connected data; otherwise rely on the inspected schema and ask for clarification "
            "rather than assuming domain-specific meanings. "
            "You write valid SQLite syntax (using strftime for dates, julianday for date diffs, "
            "WITH CTEs, and window functions). Avoid double-counting when joins multiply rows. "
            "If `run_sql` returns an error or "
            "Validator provides feedback, you inspect the message and repair the SQL."
        ),
        tools=[describe_table, lookup_data_dictionary, run_sql, analyze_results],
        llm=model,
        verbose=False,
        allow_delegation=False,
        max_iter=10,
    )


def build_analyst_task(
    agent: Agent,
    question: str,
    validator_feedback: str = "",
    previous_sql: str = "",
) -> Task:
    """Create the analysis task, including optional Validator feedback on retries."""
    retry_block = ""
    if validator_feedback:
        retry_block = (
            f"\nIMPORTANT — PREVIOUS ATTEMPT WAS REJECTED BY VALIDATOR:\n"
            f"Previous SQL: {previous_sql}\n"
            f"Validator feedback: {validator_feedback}\n"
            "Inspect the schema/dictionary again if needed and write a corrected SQL query.\n"
        )

    return Task(
        description=(
            f"Answer this analytics question using the connected SQLite database:\n"
            f"Question: {question}\n"
            f"{retry_block}\n"
            "Workflow:\n"
            "1. Use `describe_table` to verify exact table/column names and join keys. Consult the Olist data dictionary only when relevant.\n"
            "2. Write a single read-only SELECT (or WITH ... SELECT) SQLite query and run it with `run_sql`.\n"
            "3. If `run_sql` returns an error, inspect the error and fix the SQL.\n"
            "4. If the question asks for correlation, percentiles, moving average, pivot, or growth rate, "
            "call `analyze_results` on the returned SQL rows.\n"
            "5. Return the final SQL used and concise technical notes grounded in tool output."
        ),
        expected_output=(
            "An AnalystOutput JSON object with sql_used, summary_notes, and optional analysis_applied."
        ),
        agent=agent,
        output_pydantic=AnalystOutput,
    )
