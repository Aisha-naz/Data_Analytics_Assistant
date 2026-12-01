"""Unit tests for whitelisted post-SQL analyze_results tool."""

import json

from analytics_assistant.tools.analysis_tools import analyze_results_impl


def test_correlation_and_percentile() -> None:
    rows = [
        {"delay": -5.0, "score": 5},
        {"delay": -2.0, "score": 5},
        {"delay": 0.0, "score": 4},
        {"delay": 4.0, "score": 2},
        {"delay": 9.0, "score": 1},
    ]
    corr = json.loads(
        analyze_results_impl(
            "correlation",
            '{"x_col": "delay", "y_col": "score", "method": "pearson"}',
            rows=rows,
        )
    )
    assert corr["status"] == "ok"
    assert corr["result"]["correlation"] < -0.9

    pct = json.loads(
        analyze_results_impl(
            "percentile",
            '{"column": "delay", "percentiles": [25, 50, 75]}',
            rows=rows,
        )
    )
    assert pct["status"] == "ok"
    assert pct["result"]["percentiles"]["p50"] == 0.0


def test_moving_average_pivot_and_growth_rate() -> None:
    series_rows = [
        {"month": "2017-01", "revenue": 100.0},
        {"month": "2017-02", "revenue": 150.0},
        {"month": "2017-03", "revenue": 300.0},
    ]
    ma = json.loads(
        analyze_results_impl(
            "moving_average",
            '{"order_col": "month", "value_col": "revenue", "window": 2}',
            rows=series_rows,
        )
    )
    assert ma["status"] == "ok"
    assert ma["result"]["series"][-1]["moving_average"] == 225.0

    gr = json.loads(
        analyze_results_impl(
            "growth_rate",
            '{"period_col": "month", "value_col": "revenue"}',
            rows=series_rows,
        )
    )
    assert gr["status"] == "ok"
    assert gr["result"]["series"][1]["pct_change"] == 50.0
    assert gr["result"]["series"][2]["pct_change"] == 100.0

    pivot_rows = [
        {"state": "SP", "payment_type": "credit_card", "revenue": 200.0},
        {"state": "SP", "payment_type": "boleto", "revenue": 50.0},
        {"state": "RJ", "payment_type": "credit_card", "revenue": 100.0},
    ]
    piv = json.loads(
        analyze_results_impl(
            "pivot",
            '{"index": "state", "columns": "payment_type", "values": "revenue", "aggfunc": "sum"}',
            rows=pivot_rows,
        )
    )
    assert piv["status"] == "ok"
    assert len(piv["result"]["table"]) == 2


def test_non_whitelisted_analysis_rejected() -> None:
    res = json.loads(
        analyze_results_impl("exec_python", "{}", rows=[{"a": 1}])
    )
    assert res["status"] == "rejected"
