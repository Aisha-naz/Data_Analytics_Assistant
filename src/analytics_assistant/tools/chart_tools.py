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

# Soft powdered pastel palette for bar, pie, and other charts
POWDER_PALETTE: list[str] = [
    "#A7C7E7",  # powder blue
    "#C3B1E1",  # powder lavender
    "#F4B6C2",  # powder rose
    "#B5E2D8",  # powder mint
    "#F7D6BF",  # powder peach
    "#D5D9E8",  # powder periwinkle
    "#CDEAC0",  # powder sage
    "#E8CBE0",  # powder orchid
]

_TIME_COL_HINTS = ("month", "year", "date", "day", "week", "quarter", "time", "period")


def _format_exact_number(val: Any) -> str:
    """Format numeric values cleanly with thousand separators for hover tooltips."""
    try:
        num = float(val)
    except (TypeError, ValueError):
        return str(val)
    if num.is_integer():
        return f"{int(num):,}"
    return f"{num:,.2f}"


def _is_categorical_breakdown_for_pie(
    df: pd.DataFrame, x_col: str, y_col: str, color_arg: str | None
) -> bool:
    """Check if a bar chart represents a non-time categorical share breakdown suitable for a pie chart."""
    if not y_col:
        return False
    # Allow color_arg either unset or equal to x_col (common when LLMs color bars by category)
    if color_arg is not None and color_arg != x_col:
        return False
    if len(df) < 2 or len(df) > 15:
        return False
    x_lower = x_col.strip().lower()
    if any(hint in x_lower for hint in _TIME_COL_HINTS):
        return False
    vals = pd.to_numeric(df[y_col], errors="coerce").dropna()
    if len(vals) != len(df):
        return False
    return bool((vals >= 0).all() and vals.sum() > 0)


def _build_figure_json(
    df: pd.DataFrame,
    ctype: str,
    x_col: str,
    y_col: str,
    chart_title: str,
    color_arg: str | None,
) -> str:
    """Construct a powdered-palette Plotly figure and serialize it to JSON."""
    if ctype == "bar":
        fig = px.bar(
            df,
            x=x_col,
            y=y_col or None,
            color=color_arg,
            title=chart_title,
            color_discrete_sequence=POWDER_PALETTE,
        )
        if color_arg is None:
            bar_colors = [POWDER_PALETTE[i % len(POWDER_PALETTE)] for i in range(len(df))]
            fig.update_traces(
                marker_color=bar_colors,
                marker_line_color="rgba(100, 116, 139, 0.28)",
                marker_line_width=1,
            )
        else:
            fig.update_traces(
                marker_line_color="rgba(100, 116, 139, 0.28)",
                marker_line_width=1,
            )
        if y_col and color_arg is None:
            exact_labels = [_format_exact_number(v) for v in df[y_col]]
            fig.update_traces(
                customdata=exact_labels,
                hovertemplate=f"<b>%{{x}}</b><br>{y_col}: %{{customdata}}<extra></extra>",
            )
    elif ctype == "line":
        fig = px.line(
            df,
            x=x_col,
            y=y_col,
            color=color_arg,
            markers=True,
            title=chart_title,
            color_discrete_sequence=POWDER_PALETTE,
        )
        if color_arg is None:
            fig.update_traces(
                line=dict(color="#8FAFD4", width=3),
                marker=dict(color="#C3B1E1", size=7),
            )
    elif ctype == "scatter":
        fig = px.scatter(
            df,
            x=x_col,
            y=y_col,
            color=color_arg,
            title=chart_title,
            color_discrete_sequence=POWDER_PALETTE,
        )
        if color_arg is None:
            fig.update_traces(
                marker=dict(color="#A7C7E7", size=9, line=dict(color="#64748B", width=0.8))
            )
    elif ctype == "pie":
        fig = px.pie(
            df,
            names=x_col,
            values=y_col,
            title=chart_title,
            color_discrete_sequence=POWDER_PALETTE,
        )
        exact_labels = [_format_exact_number(v) for v in df[y_col]]
        value_label = y_col or "Value"
        fig.update_traces(
            textinfo="percent",
            textposition="inside",
            marker=dict(line=dict(color="#FFFFFF", width=1.5)),
            customdata=exact_labels,
            hovertemplate=(
                f"<b>%{{label}}</b><br>"
                f"{value_label}: %{{customdata}}<br>"
                f"Share: %{{percent}}<extra></extra>"
            ),
        )
    elif ctype == "histogram":
        fig = px.histogram(
            df,
            x=x_col,
            color=color_arg,
            title=chart_title,
            color_discrete_sequence=POWDER_PALETTE,
        )
        if color_arg is None:
            fig.update_traces(
                marker_color="#B5E2D8",
                marker_line_color="rgba(100, 116, 139, 0.28)",
                marker_line_width=1,
            )
    else:  # box
        fig = px.box(
            df,
            x=x_col,
            y=y_col or None,
            color=color_arg,
            title=chart_title,
            color_discrete_sequence=POWDER_PALETTE,
        )

    fig.update_layout(
        template="plotly_white",
        paper_bgcolor="rgba(255, 255, 255, 0)",
        plot_bgcolor="rgba(244, 247, 252, 0.72)",
        font=dict(color="#334155", size=12),
        title_font=dict(color="#1E293B", size=15),
        xaxis=dict(gridcolor="rgba(148, 163, 184, 0.22)", zerolinecolor="rgba(148, 163, 184, 0.3)"),
        yaxis=dict(gridcolor="rgba(148, 163, 184, 0.22)", zerolinecolor="rgba(148, 163, 184, 0.3)"),
        margin=dict(l=40, r=20, t=50, b=40),
    )
    return fig.to_json()


def _upsert_trace_chart(
    trace: Any, chart_type: str, title: str, chart_json: str
) -> None:
    """Store chart in RunTrace, replacing any existing chart of the same type."""
    entry = {"chart_type": chart_type, "title": title, "chart_json": chart_json}
    existing_idx = next(
        (i for i, c in enumerate(trace.charts) if c.get("chart_type") == chart_type),
        None,
    )
    if existing_idx is not None:
        trace.charts[existing_idx] = entry
    else:
        trace.charts.append(entry)

    trace.chart_json = trace.charts[0]["chart_json"]
    trace.chart_title = trace.charts[0]["title"]


def ensure_companion_pie_chart(trace: Any) -> bool:
    """Ensure a categorical result in RunTrace also has a percentage pie chart."""
    if trace is None or not trace.last_rows:
        return False
    if any(c.get("chart_type") == "pie" for c in trace.charts):
        return False

    # Only auto-add pie chart when there is already a bar chart (or categorical summary)
    # and never for line/scatter/box/histogram results
    if trace.charts and not any(c.get("chart_type") == "bar" for c in trace.charts):
        return False

    df = pd.DataFrame(trace.last_rows)
    if len(df) < 2 or len(df) > 15 or len(df.columns) < 2:
        return False

    # Identify first non-time string/categorical column and first positive numeric column
    cat_cols = [
        c
        for c in df.columns
        if not pd.api.types.is_numeric_dtype(df[c])
        and not any(h in str(c).lower() for h in _TIME_COL_HINTS)
    ]
    num_cols = [
        c
        for c in df.columns
        if pd.api.types.is_numeric_dtype(pd.to_numeric(df[c], errors="coerce"))
        and pd.to_numeric(df[c], errors="coerce").notna().all()
        and (pd.to_numeric(df[c], errors="coerce") >= 0).all()
        and pd.to_numeric(df[c], errors="coerce").sum() > 0
    ]
    if not cat_cols or not num_cols:
        return False

    x_col = str(cat_cols[0])
    y_col = str(num_cols[0])

    if not trace.charts:
        bar_title = f"{y_col} by {x_col}"
        bar_json = _build_figure_json(df, "bar", x_col, y_col, bar_title, None)
        _upsert_trace_chart(trace, "bar", bar_title, bar_json)

    pie_title = f"{y_col} Share (%) by {x_col}"
    pie_json = _build_figure_json(df, "pie", x_col, y_col, pie_title, None)
    _upsert_trace_chart(trace, "pie", pie_title, pie_json)
    return True


def create_chart_impl(
    chart_type: str,
    x_col: str,
    y_col: str = "",
    title: str = "",
    color_col: str = "",
    rows: list[dict[str, Any]] | None = None,
) -> str:
    """Build a powdered-color Plotly chart from masked SQL rows and store in RunTrace.

    When generating a categorical bar chart with positive numeric values, also creates
    a companion pie chart showing percentage shares and exact hover values.
    """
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
    if ctype == "bar" and color_arg == x_col:
        color_arg = None
    chart_title = title or f"{y_col or x_col} by {x_col}"

    try:
        chart_json = _build_figure_json(df, ctype, x_col, y_col, chart_title, color_arg)
        pie_added = False
        pie_title = ""
        pie_json = ""

        if ctype == "bar" and _is_categorical_breakdown_for_pie(df, x_col, y_col, color_arg):
            pie_title = f"{y_col} Share (%) by {x_col}"
            pie_json = _build_figure_json(df, "pie", x_col, y_col, pie_title, None)
            pie_added = True
    except Exception as exc:
        err = f"Failed to generate {ctype} chart: {exc}"
        if trace:
            trace.record_tool("create_chart", {"chart_type": ctype}, "error", err)
        return json.dumps({"status": "error", "error": err})

    if trace:
        _upsert_trace_chart(trace, ctype, chart_title, chart_json)
        if pie_added and not any(c.get("chart_type") == "pie" for c in trace.charts):
            _upsert_trace_chart(trace, "pie", pie_title, pie_json)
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
            "companion_pie_created": pie_added,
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
