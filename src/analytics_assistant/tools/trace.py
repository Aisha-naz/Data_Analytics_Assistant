"""Context-scoped execution trace for read-only tool telemetry and validation."""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any


@dataclass
class RunTrace:
    """Authoritative record of tool calls, SQL outputs, analysis, and charts for a run."""

    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    last_sql: str = ""
    last_columns: list[str] = field(default_factory=list)
    last_rows: list[dict[str, Any]] = field(default_factory=list)
    last_row_count: int = 0
    last_truncated: bool = False
    last_elapsed_ms: float = 0.0
    last_sql_error: str = ""
    last_analysis: dict[str, Any] | None = None
    chart_json: str | None = None
    chart_title: str = ""
    charts: list[dict[str, str]] = field(default_factory=list)
    clarification_question: str | None = None
    clarification_options: list[str] = field(default_factory=list)
    validator_approved: bool = False
    validator_feedback: str = ""

    def record_tool(
        self, tool_name: str, args: dict[str, Any], status: str, detail: str = ""
    ) -> None:
        self.tool_calls.append(
            {
                "tool": tool_name,
                "args": args,
                "status": status,
                "detail": detail,
            }
        )

    def readonly_snapshot(self) -> dict[str, Any]:
        """Return an immutable-like summary dict for the Validator agent."""
        return {
            "executed_sql": self.last_sql,
            "columns": list(self.last_columns),
            "row_count": self.last_row_count,
            "truncated": self.last_truncated,
            "sample_rows": [dict(r) for r in self.last_rows[:20]],
            "analysis": dict(self.last_analysis) if self.last_analysis else None,
            "last_sql_error": self.last_sql_error,
            "tools_used": [c["tool"] for c in self.tool_calls],
        }


_CURRENT_TRACE: ContextVar[RunTrace | None] = ContextVar(
    "analytics_run_trace", default=None
)


def set_current_trace(trace: RunTrace | None) -> Any:
    """Attach a RunTrace to the current execution context."""
    return _CURRENT_TRACE.set(trace)


def get_current_trace() -> RunTrace | None:
    """Return the active RunTrace, if any."""
    return _CURRENT_TRACE.get()


def reset_current_trace(token: Any) -> None:
    """Reset the RunTrace context variable using its token."""
    _CURRENT_TRACE.reset(token)
