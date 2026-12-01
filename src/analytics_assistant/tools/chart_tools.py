"""Chart creation tool producing Plotly JSON specifications from validated query rows."""

from __future__ import annotations

import json
from typing import Any

import pandas as pd
import plotly.express as px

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

SUPPORTED_CHART_TYPES = frozenset({"bar", "line", "scatter", "pie", "histogram", "box"})


def create_chart_impl(
    chart_type: str,
    x_col: str,
    y_col: str = "",
    title: str = "",
    color_col: str = "",
    rows: list[dict[str, Any]] | None = None,
) -> str:
    """Build a Plotly chart from already-masked SQL result rows and store in RunTrace."""
    ctype = (chart_type or "").strip().lower()
    trace = get_current_trace()

    if ctype not in SUPPORTED_CHART_TYPES:
        err = f"Unsupported chart_type '{chart_type}'. Choose from: {', '.join(sorted(SUPPORTED_CHART_TYPES))}."
        if trace:
            trace.record_tool("create_chart", {"chart_type": chart_type}, "rejected", err)
        return json.dumps({"status": "error", "error": err})

    source_rows = rows
    if source_rows is None and trace is not None:
        source_rows = trace.last_rows
    if not source_rows:
        return json.dumps({"status": "error", "error": "No result rows available to chart."})

    df = pd.DataFrame(source_rows)
    if x_col not in df.columns:
        return json.dumps(
            {"status": "error", "error": f"Column '{x_col}' not found in result columns {list(df.columns)}."}
        )
    if y_col and y_col not in df.columns:
        return json.dumps(
            {"status": "error", "error": f"Column '{y_col}' not found in result columns {list(df.columns)}."}
        )

    color_arg = color_col if (color_col and color_col in df.columns) else None
    chart_title = title or f"{y_col or x_col} by {x_col}"

    try:
        if ctype == "bar":
            fig = px.bar(df, x=x_col, y=y_col or None, color=color_arg, title=chart_title)
        elif ctype == "line":
            fig = px.line(df, x=x_col, y=y_col, color=color_arg, markers=True, title=chart_title)
        elif ctype == "scatter":
            fig = px.scatter(df, x=x_col, y=y_col, color=color_arg, title=chart_title)
        elif ctype == "pie":
            fig = px.pie(df, names=x_col, values=y_col, title=chart_title)
        elif ctype == "histogram":
            fig = px.histogram(df, x=x_col, color=color_arg, title=chart_title)
        else:  # box
            fig = px.box(df, x=x_col, y=y_col or None, color=color_arg, title=chart_title)

        fig.update_layout(template="plotly_white", margin=dict(l=40, r=20, t=50, b=40))
        chart_json = fig.to_json()
    except Exception as exc:
        err = f"Failed to generate {ctype} chart: {exc}"
        if trace:
            trace.record_tool("create_chart", {"chart_type": ctype}, "error", err)
        return json.dumps({"status": "error", "error": err})

    if trace:
        trace.chart_json = chart_json
        trace.chart_title = chart_title
        trace.record_tool(
            "create_chart",
            {"chart_type": ctype, "x_col": x_col, "y_col": y_col, "title": chart_title},
            "ok",
        )

    return json.dumps(
        {
            "status": "ok",
            "chart_type": ctype,
            "title": chart_title,
            "x_col": x_col,
            "y_col": y_col,
        }
    )


@tool("create_chart")
def create_chart(
    chart_type: str,
    x_col: str,
    y_col: str = "",
    title: str = "",
    color_col: str = "",
) -> str:
    """Create a Plotly visualization (bar, line, scatter, pie, histogram, box) from the current SQL query results."""
    return create_chart_impl(
        chart_type=chart_type,
        x_col=x_col,
        y_col=y_col,
        title=title,
        color_col=color_col,
    )
