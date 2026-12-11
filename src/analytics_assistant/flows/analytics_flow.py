"""CrewAI Flow orchestrating Router -> Analyst <-> Validator (max 3 retries) -> Presenter."""

from __future__ import annotations

import json
import time
from typing import Any, Protocol

from crewai import Crew, Process
from crewai.flow.flow import Flow, listen, router, start
from pydantic import BaseModel, Field

from analytics_assistant.agents.analyst_agent import (
    AnalystOutput,
    build_analyst_agent,
    build_analyst_task,
)
from analytics_assistant.agents.presenter_agent import (
    PresenterOutput,
    build_presenter_agent,
    build_presenter_task,
)
from analytics_assistant.agents.router_agent import (
    RouterDecision,
    build_router_agent,
    build_router_task,
)
from analytics_assistant.agents.validator_agent import (
    ValidatorDecision,
    build_validator_agent,
    build_validator_task,
)
from analytics_assistant.config import Settings, get_settings
from analytics_assistant.db.connection import (
    DatabaseUnavailableError,
    reset_current_database_path,
    set_current_database_path,
)
from analytics_assistant.guardrails.input_guardrail import check_input_guardrail
from analytics_assistant.guardrails.output_guardrail import (
    OutputGuardrailError,
    ensure_validator_approved,
    mask_rows,
)
from analytics_assistant.tools.chart_tools import ensure_companion_pie_chart
from analytics_assistant.tools.trace import (
    RunTrace,
    reset_current_trace,
    set_current_trace,
)


class AnalyticsFlowState(BaseModel):
    """Shared state across all stages of the CrewAI AnalyticsFlow."""

    question: str = ""
    resolved_question: str = ""
    conversation_history: list[dict[str, str]] = Field(default_factory=list)

    # Routing outcome
    route_decision: str = ""  # "proceed" | "clarify" | "refuse"
    route_reason: str = ""
    guardrail_category: str = "safe"
    clarification_question: str = ""
    clarification_options: list[str] = Field(default_factory=list)

    # Retry & validation state
    attempt: int = 0
    max_retries: int = 3
    validator_approved: bool = False
    validator_feedback: str = ""
    validator_issue_category: str = "none"

    # Verified execution outputs (populated from RunTrace, never raw ungrounded LLM text)
    executed_sql: str = ""
    columns: list[str] = Field(default_factory=list)
    rows: list[dict[str, Any]] = Field(default_factory=list)
    row_count: int = 0
    truncated: bool = False
    analysis_result: dict[str, Any] | None = None
    chart_json: str | None = None
    chart_title: str = ""
    charts: list[dict[str, str]] = Field(default_factory=list)
    final_answer: str = ""
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    error_message: str = ""

    # Telemetry
    latency_ms: float = 0.0
    token_usage: dict[str, int] = Field(
        default_factory=lambda: {"total_tokens": 0, "prompt_tokens": 0, "completion_tokens": 0}
    )


class AgentRunner(Protocol):
    """Abstraction over CrewAI execution to support testing without live API calls."""

    def run_router(
        self, question: str, conversation_context: str
    ) -> tuple[RouterDecision, dict[str, int]]: ...

    def run_analyst(
        self,
        question: str,
        validator_feedback: str = "",
        previous_sql: str = "",
    ) -> tuple[AnalystOutput, dict[str, int]]: ...

    def run_validator(
        self, question: str, readonly_snapshot: dict[str, Any]
    ) -> tuple[ValidatorDecision, dict[str, int]]: ...

    def run_presenter(
        self, question: str, readonly_snapshot: dict[str, Any]
    ) -> tuple[PresenterOutput, dict[str, int]]: ...


def _extract_tokens(crew_output: Any) -> dict[str, int]:
    usage = getattr(crew_output, "token_usage", None)
    if usage is None:
        return {"total_tokens": 0, "prompt_tokens": 0, "completion_tokens": 0}
    if isinstance(usage, dict):
        return {
            "total_tokens": int(usage.get("total_tokens", 0) or 0),
            "prompt_tokens": int(usage.get("prompt_tokens", 0) or 0),
            "completion_tokens": int(usage.get("completion_tokens", 0) or 0),
        }
    return {
        "total_tokens": int(getattr(usage, "total_tokens", 0) or 0),
        "prompt_tokens": int(getattr(usage, "prompt_tokens", 0) or 0),
        "completion_tokens": int(getattr(usage, "completion_tokens", 0) or 0),
    }


def _parse_pydantic(crew_output: Any, model_cls: type[BaseModel]) -> Any:
    pydantic_obj = getattr(crew_output, "pydantic", None)
    if isinstance(pydantic_obj, model_cls):
        return pydantic_obj
    raw = str(getattr(crew_output, "raw", crew_output))
    try:
        return model_cls.model_validate_json(raw)
    except Exception:
        # Attempt to extract JSON object from fenced markdown
        start = raw.find("{")
        end = raw.rfind("}")
        if start != -1 and end != -1 and end > start:
            return model_cls.model_validate_json(raw[start : end + 1])
        raise


class CrewAIAgentRunner:
    """Default production runner executing CrewAI Agents and Tasks."""

    def _kickoff_single(self, agent: Any, task: Any, model_cls: type[BaseModel]) -> tuple[Any, dict[str, int]]:
        crew = Crew(
            agents=[agent],
            tasks=[task],
            process=Process.sequential,
            verbose=False,
        )
        result = crew.kickoff()
        parsed = _parse_pydantic(result, model_cls)
        return parsed, _extract_tokens(result)

    def run_router(
        self, question: str, conversation_context: str
    ) -> tuple[RouterDecision, dict[str, int]]:
        agent = build_router_agent()
        task = build_router_task(agent, question, conversation_context)
        return self._kickoff_single(agent, task, RouterDecision)

    def run_analyst(
        self,
        question: str,
        validator_feedback: str = "",
        previous_sql: str = "",
    ) -> tuple[AnalystOutput, dict[str, int]]:
        agent = build_analyst_agent()
        task = build_analyst_task(
            agent,
            question=question,
            validator_feedback=validator_feedback,
            previous_sql=previous_sql,
        )
        return self._kickoff_single(agent, task, AnalystOutput)

    def run_validator(
        self, question: str, readonly_snapshot: dict[str, Any]
    ) -> tuple[ValidatorDecision, dict[str, int]]:
        agent = build_validator_agent()
        task = build_validator_task(agent, question, readonly_snapshot)
        return self._kickoff_single(agent, task, ValidatorDecision)

    def run_presenter(
        self, question: str, readonly_snapshot: dict[str, Any]
    ) -> tuple[PresenterOutput, dict[str, int]]:
        agent = build_presenter_agent()
        task = build_presenter_task(agent, question, readonly_snapshot)
        return self._kickoff_single(agent, task, PresenterOutput)


def _format_history(history: list[dict[str, str]], limit: int = 6) -> str:
    if not history:
        return ""
    recent = history[-limit:]
    return "\n".join(f"{msg.get('role', 'user')}: {msg.get('content', '')}" for msg in recent)


class AnalyticsFlow(Flow[AnalyticsFlowState]):
    """CrewAI Flow managing input guardrails, routing, Analyst-Validator retry loop, and presentation."""

    def __init__(
        self,
        runner: AgentRunner | None = None,
        trace: RunTrace | None = None,
        settings: Settings | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.runner = runner or CrewAIAgentRunner()
        self.trace = trace or RunTrace()
        self.settings = settings or get_settings()

    def _accumulate_tokens(self, usage: dict[str, int]) -> None:
        for k in ("total_tokens", "prompt_tokens", "completion_tokens"):
            self.state.token_usage[k] = self.state.token_usage.get(k, 0) + int(
                usage.get(k, 0) or 0
            )

    @start()
    def route_request(self) -> str:
        """Apply deterministic input guardrail first, then invoke Router Agent."""
        self.state.max_retries = self.settings.max_retries

        # Layer 1: Deterministic code-enforced input guardrail
        guard = check_input_guardrail(self.state.question)
        self.state.guardrail_category = guard.category
        if not guard.allowed:
            self.state.route_decision = "refuse"
            self.state.route_reason = guard.reason
            self.state.final_answer = guard.reason
            return "refused"

        # Check database availability early before spending LLM tokens on SQL
        if not self.settings.db_path.exists():
            msg = (
                f"The connected SQLite database is unavailable at '{self.settings.db_path}'. "
                "Reconnect to a readable database and try again."
            )
            self.state.route_decision = "refuse"
            self.state.route_reason = "Database unavailable."
            self.state.error_message = msg
            self.state.final_answer = msg
            return "failed"

        # Layer 2: LLM Router Agent
        ctx = _format_history(self.state.conversation_history)
        try:
            decision, tokens = self.runner.run_router(self.state.question, ctx)
            self._accumulate_tokens(tokens)
        except Exception as exc:
            self.state.route_decision = "refuse"
            self.state.error_message = f"Router service error: {exc}"
            self.state.final_answer = (
                "I could not process your request right now due to an assistant service error. "
                "Please verify your API key and try again."
            )
            return "failed"

        self.state.route_decision = decision.decision
        self.state.route_reason = decision.reason

        if decision.decision == "refuse":
            self.state.final_answer = (
                f"I cannot fulfill this request: {decision.reason}"
            )
            return "refused"

        if decision.decision == "clarify":
            q = (
                self.trace.clarification_question
                or decision.clarification_question
                or "Could you clarify what metric, category, or timeframe you would like to analyze?"
            )
            opts = self.trace.clarification_options or decision.suggested_options
            self.state.clarification_question = q
            self.state.clarification_options = opts
            self.state.final_answer = q
            return "clarify"

        self.state.resolved_question = decision.resolved_question or self.state.question
        return "proceed"

    @router(route_request)
    def after_route(self, route_status: str) -> str:
        return route_status

    @listen("proceed")
    def analyze_and_validate(self) -> str:
        """Run Analyst <-> Validator feedback loop with max_retries cap (default 3)."""
        target_question = self.state.resolved_question or self.state.question
        max_attempts = max(1, self.state.max_retries)

        for attempt_idx in range(1, max_attempts + 1):
            self.state.attempt = attempt_idx
            try:
                _, a_tokens = self.runner.run_analyst(
                    question=target_question,
                    validator_feedback=self.state.validator_feedback,
                    previous_sql=self.state.executed_sql,
                )
                self._accumulate_tokens(a_tokens)
            except DatabaseUnavailableError as exc:
                self.state.error_message = str(exc)
                self.state.final_answer = (
                    "The database became unavailable during query execution. Please try again later."
                )
                return "failed"
            except Exception as exc:
                self.state.error_message = f"Analyst execution error: {exc}"
                self.state.validator_approved = False
                self.state.validator_feedback = str(exc)
                continue

            # Sync authoritative trace snapshot
            snapshot = self.trace.readonly_snapshot()
            self.state.executed_sql = snapshot["executed_sql"]
            self.state.columns = snapshot["columns"]
            self.state.rows = mask_rows(self.trace.last_rows)
            self.state.row_count = snapshot["row_count"]
            self.state.truncated = snapshot["truncated"]
            self.state.analysis_result = snapshot["analysis"]
            self.state.tool_calls = list(self.trace.tool_calls)

            try:
                val_decision, v_tokens = self.runner.run_validator(
                    question=target_question,
                    readonly_snapshot=snapshot,
                )
                self._accumulate_tokens(v_tokens)
            except Exception as exc:
                self.state.error_message = f"Validator error: {exc}"
                self.state.validator_approved = False
                self.state.validator_feedback = str(exc)
                continue

            self.trace.validator_approved = val_decision.approved
            self.trace.validator_feedback = val_decision.feedback
            self.state.validator_approved = val_decision.approved
            self.state.validator_feedback = val_decision.feedback
            self.state.validator_issue_category = val_decision.issue_category

            if val_decision.approved:
                return "validated"

        # Exceeded retry cap without approval — Output guardrail blocks unvalidated data
        self.state.rows = []
        self.state.final_answer = (
            "I could not verify a reliable answer within the maximum retry limit "
            f"({max_attempts} attempts). Last validation note: "
            f"{self.state.validator_feedback or self.state.error_message or 'Query validation failed.'}"
        )
        return "failed"

    @router(analyze_and_validate)
    def after_validation(self, validation_status: str) -> str:
        return validation_status

    @listen("validated")
    def present_result(self) -> str:
        """Present plain-language answer, chart, and SQL after Validator approval."""
        try:
            ensure_validator_approved(
                self.state.validator_approved, self.state.validator_feedback
            )
        except OutputGuardrailError as exc:
            self.state.error_message = str(exc)
            self.state.final_answer = str(exc)
            return "failed"

        target_question = self.state.resolved_question or self.state.question
        snapshot = self.trace.readonly_snapshot()
        try:
            pres, p_tokens = self.runner.run_presenter(
                question=target_question,
                readonly_snapshot=snapshot,
            )
            self._accumulate_tokens(p_tokens)
            self.state.final_answer = pres.answer
        except Exception as exc:
            # Graceful fallback: present validated structured summary directly
            self.state.error_message = f"Presenter warning: {exc}"
            self.state.final_answer = (
                f"Query succeeded and returned {self.state.row_count} row(s). "
                "See the data table and SQL query below."
            )

        ensure_companion_pie_chart(self.trace)
        self.state.chart_json = self.trace.chart_json
        self.state.chart_title = self.trace.chart_title
        self.state.charts = list(self.trace.charts)
        self.state.tool_calls = list(self.trace.tool_calls)
        return "done"


def run_analytics_query(
    question: str,
    conversation_history: list[dict[str, str]] | None = None,
    runner: AgentRunner | None = None,
    settings: Settings | None = None,
) -> AnalyticsFlowState:
    """Execute the full CrewAI AnalyticsFlow for a single user turn and return final state."""
    trace = RunTrace()
    token = set_current_trace(trace)
    database_token = set_current_database_path(
        (settings or get_settings()).db_path
    )
    start_ts = time.perf_counter()

    try:
        flow = AnalyticsFlow(runner=runner, trace=trace, settings=settings)
        flow.kickoff(
            inputs={
                "question": question,
                "conversation_history": conversation_history or [],
            }
        )
        flow.state.latency_ms = round((time.perf_counter() - start_ts) * 1000.0, 2)
        return flow.state
    finally:
        reset_current_trace(token)
        reset_current_database_path(database_token)
