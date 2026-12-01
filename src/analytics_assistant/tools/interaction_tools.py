"""Router clarification tool (ask_user)."""

from __future__ import annotations

import json

from analytics_assistant.tools.trace import get_current_trace

try:
    from crewai.tools import tool
except ImportError:  # pragma: no cover
    def tool(name_or_fn):  # type: ignore[misc]
        if callable(name_or_fn):
            return name_or_fn
        def decorator(fn):
            return fn
        return decorator


def ask_user_impl(question: str, options_json: str = "[]") -> str:
    """Record a clarification question for an ambiguous user request."""
    try:
        options = json.loads(options_json) if options_json else []
        if not isinstance(options, list):
            options = [str(options)]
    except json.JSONDecodeError:
        options = []

    trace = get_current_trace()
    if trace:
        trace.clarification_question = question
        trace.clarification_options = [str(o) for o in options]
        trace.record_tool(
            "ask_user",
            {"question": question, "options": trace.clarification_options},
            "ok",
        )

    return json.dumps(
        {
            "status": "clarification_requested",
            "question": question,
            "options": [str(o) for o in options],
        }
    )


@tool("ask_user")
def ask_user(question: str, options_json: str = "[]") -> str:
    """Ask the user a concise clarification question when their analytics request is ambiguous (e.g., undefined metric, timeframe, or scope). options_json is an optional JSON list of suggested choices."""
    return ask_user_impl(question, options_json)
