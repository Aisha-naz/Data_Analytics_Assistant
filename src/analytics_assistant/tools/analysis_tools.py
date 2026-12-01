"""Whitelisted post-SQL statistical analysis tool (Proposal Section 5.1)."""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pandas as pd

from analytics_assistant.config import ALLOWED_ANALYSIS_OPERATIONS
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


def analyze_results_impl(
    operation: str,
    params_json: str = "{}",
    rows: list[dict[str, Any]] | None = None,
) -> str:
    """Run a strictly whitelisted statistical computation on rows already returned by SQL."""
    op = (operation or "").strip().lower()
    trace = get_current_trace()

    if op not in ALLOWED_ANALYSIS_OPERATIONS:
        err = (
            f"Operation '{operation}' is not permitted. "
            f"Allowed operations: {', '.join(sorted(ALLOWED_ANALYSIS_OPERATIONS))}."
        )
        if trace:
            trace.record_tool("analyze_results", {"operation": operation}, "rejected", err)
        return json.dumps({"status": "rejected", "error": err})

    try:
        params = json.loads(params_json) if params_json else {}
    except json.JSONDecodeError as exc:
        return json.dumps({"status": "error", "error": f"Invalid params_json: {exc}"})

    source_rows = rows
    if source_rows is None and trace is not None:
        source_rows = trace.last_rows
    if not source_rows:
        return json.dumps(
            {
                "status": "error",
                "error": "No SQL rows available to analyze. Run run_sql first.",
            }
        )

    df = pd.DataFrame(source_rows)

    try:
        if op == "correlation":
            x_col = params["x_col"]
            y_col = params["y_col"]
            method = params.get("method", "pearson")
            if method not in {"pearson", "spearman", "kendall"}:
                method = "pearson"
            sub = df[[x_col, y_col]].apply(pd.to_numeric, errors="coerce").dropna()
            if len(sub) < 2:
                raise ValueError("Need at least 2 valid numeric pairs for correlation.")
            corr_val = float(sub[x_col].corr(sub[y_col], method=method))
            result = {
                "operation": "correlation",
                "method": method,
                "x_col": x_col,
                "y_col": y_col,
                "sample_size": int(len(sub)),
                "correlation": round(corr_val, 4),
            }

        elif op == "percentile":
            col = params["column"]
            percentiles = params.get("percentiles", [25, 50, 75, 90, 95])
            series = pd.to_numeric(df[col], errors="coerce").dropna()
            if series.empty:
                raise ValueError(f"Column '{col}' contains no valid numeric values.")
            pct_map = {
                f"p{p}": round(float(np.percentile(series, p)), 4) for p in percentiles
            }
            result = {
                "operation": "percentile",
                "column": col,
                "count": int(len(series)),
                "min": round(float(series.min()), 4),
                "max": round(float(series.max()), 4),
                "mean": round(float(series.mean()), 4),
                "std": round(float(series.std(ddof=1)), 4) if len(series) > 1 else 0.0,
                "percentiles": pct_map,
            }

        elif op == "moving_average":
            order_col = params.get("order_col") or params.get("date_col")
            val_col = params["value_col"]
            window = max(1, int(params.get("window", 3)))
            work = df.copy()
            if order_col and order_col in work.columns:
                work = work.sort_values(by=order_col)
            work[val_col] = pd.to_numeric(work[val_col], errors="coerce")
            work["moving_average"] = work[val_col].rolling(window=window, min_periods=1).mean().round(4)
            cols_to_show = [c for c in [order_col, val_col, "moving_average"] if c and c in work.columns]
            result = {
                "operation": "moving_average",
                "window": window,
                "value_col": val_col,
                "series": work[cols_to_show].to_dict(orient="records"),
            }

        elif op == "pivot":
            index_col = params["index"]
            columns_col = params.get("columns")
            values_col = params["values"]
            aggfunc = params.get("aggfunc", "sum")
            if aggfunc not in {"sum", "mean", "count", "min", "max"}:
                aggfunc = "sum"
            work = df.copy()
            work[values_col] = pd.to_numeric(work[values_col], errors="coerce")
            pivoted = pd.pivot_table(
                work,
                index=index_col,
                columns=columns_col,
                values=values_col,
                aggfunc=aggfunc,
                fill_value=0,
            ).round(4)
            result = {
                "operation": "pivot",
                "index": index_col,
                "columns": columns_col,
                "values": values_col,
                "aggfunc": aggfunc,
                "table": pivoted.reset_index().to_dict(orient="records"),
            }

        else:  # growth_rate
            period_col = params["period_col"]
            val_col = params["value_col"]
            work = df[[period_col, val_col]].copy().sort_values(by=period_col)
            work[val_col] = pd.to_numeric(work[val_col], errors="coerce")
            work["pct_change"] = (work[val_col].pct_change() * 100.0).round(2)
            result = {
                "operation": "growth_rate",
                "period_col": period_col,
                "value_col": val_col,
                "series": work.where(pd.notnull(work), None).to_dict(orient="records"),
            }
    except (KeyError, ValueError, TypeError) as exc:
        err = f"Analysis error for '{op}': {exc}"
        if trace:
            trace.record_tool("analyze_results", {"operation": op, "params": params}, "error", err)
        return json.dumps({"status": "error", "error": err})

    if trace:
        trace.last_analysis = result
        trace.record_tool("analyze_results", {"operation": op, "params": params}, "ok")

    return json.dumps({"status": "ok", "result": result}, indent=2, default=str)


@tool("analyze_results")
def analyze_results(operation: str, params_json: str = "{}") -> str:
    """Run a whitelisted statistical analysis (correlation, percentile, moving_average, pivot, growth_rate) on the rows already returned by run_sql.

    params_json examples:
    - correlation: '{"x_col": "price", "y_col": "review_score", "method": "pearson"}'
    - percentile: '{"column": "delivery_days", "percentiles": [25, 50, 75, 90]}'
    - moving_average: '{"order_col": "month", "value_col": "revenue", "window": 3}'
    - pivot: '{"index": "state", "columns": "payment_type", "values": "revenue", "aggfunc": "sum"}'
    - growth_rate: '{"period_col": "month", "value_col": "revenue"}'
    """
    return analyze_results_impl(operation, params_json)
