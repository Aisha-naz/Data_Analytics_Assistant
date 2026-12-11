"""Unit tests for schema, SQL, chart, and ask_user tools."""

import json
import sqlite3
from pathlib import Path

from analytics_assistant.tools.chart_tools import create_chart_impl
from analytics_assistant.tools.interaction_tools import ask_user_impl
from analytics_assistant.tools.schema_tools import (
    describe_table_impl,
    lookup_data_dictionary_impl,
)
from analytics_assistant.tools.sql_tools import run_sql_impl
from analytics_assistant.tools.trace import (
    RunTrace,
    reset_current_trace,
    set_current_trace,
)


def test_describe_table_and_dictionary(sample_db_path: Path) -> None:
    tbl_info = json.loads(describe_table_impl("customers", db_path=sample_db_path))
    assert tbl_info["table_name"] == "customers"
    assert tbl_info["row_count"] == 120
    # Sample rows must mask customer identifiers & zip
    assert tbl_info["sample_rows"][0]["customer_id"].startswith("MASKED_ID_")
    assert tbl_info["sample_rows"][0]["customer_zip_code_prefix"] == "[MASKED_LOCATION]"

    bad_tbl = json.loads(describe_table_impl("sqlite_master", db_path=sample_db_path))
    assert "error" in bad_tbl

    dict_res = json.loads(lookup_data_dictionary_impl("revenue"))
    assert "revenue" in dict_res["matches"]


def test_tools_use_connected_database_schema(tmp_path: Path) -> None:
    db_path = tmp_path / "custom.sqlite"
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE weekly_metrics (week TEXT, revenue REAL)")
        conn.execute("INSERT INTO weekly_metrics VALUES ('2026-W01', 125.5)")

    description = json.loads(describe_table_impl("weekly_metrics", db_path=db_path))
    assert description["columns"][0]["name"] == "week"

    result = json.loads(
        run_sql_impl(
            "SELECT week, revenue FROM weekly_metrics",
            db_path=db_path,
        )
    )
    assert result["status"] == "ok"
    assert result["rows"] == [{"week": "2026-W01", "revenue": 125.5}]

    blocked = json.loads(
        run_sql_impl(
            "SELECT * FROM sqlite_master",
            db_path=db_path,
        )
    )
    assert blocked["status"] == "guardrail_rejected"


def test_run_sql_and_create_chart_with_trace(sample_db_path: Path) -> None:
    trace = RunTrace()
    token = set_current_trace(trace)
    try:
        sql_res = json.loads(
            run_sql_impl(
                "SELECT order_status, COUNT(*) AS cnt FROM orders GROUP BY order_status",
                db_path=sample_db_path,
            )
        )
        assert sql_res["status"] == "ok"
        assert sql_res["row_count"] >= 1
        assert trace.last_row_count == sql_res["row_count"]

        chart_res = json.loads(
            create_chart_impl(
                chart_type="bar",
                x_col="order_status",
                y_col="cnt",
                title="Orders by Status",
            )
        )
        assert chart_res["status"] == "ok"
        assert chart_res["companion_pie_created"] is True
        assert trace.chart_json is not None
        assert "Orders by Status" in trace.chart_json
        assert [c["chart_type"] for c in trace.charts] == ["bar", "pie"]

        pie_spec = json.loads(trace.charts[1]["chart_json"])
        pie_trace = pie_spec["data"][0]
        assert pie_trace["type"] == "pie"
        assert "%{customdata}" in pie_trace["hovertemplate"]
        assert "%{percent}" in pie_trace["hovertemplate"]

        ask_res = json.loads(
            ask_user_impl("Which timeframe?", '["2017", "2018", "All time"]')
        )
        assert ask_res["status"] == "clarification_requested"
        assert trace.clarification_question == "Which timeframe?"
    finally:
        reset_current_trace(token)


def test_time_series_bar_does_not_auto_add_pie() -> None:
    trace = RunTrace()
    token = set_current_trace(trace)
    try:
        rows = [
            {"order_month": "2017-01", "revenue": 1000.50},
            {"order_month": "2017-02", "revenue": 1500.75},
        ]
        res = json.loads(
            create_chart_impl(
                chart_type="bar",
                x_col="order_month",
                y_col="revenue",
                title="Monthly Revenue",
                rows=rows,
            )
        )
        assert res["status"] == "ok"
        assert res["companion_pie_created"] is False
        assert len(trace.charts) == 1
    finally:
        reset_current_trace(token)


def test_bar_with_color_col_same_as_x_still_adds_powdered_pie() -> None:
    from analytics_assistant.tools.chart_tools import POWDER_PALETTE

    trace = RunTrace()
    token = set_current_trace(trace)
    try:
        rows = [
            {"category": "health_beauty", "revenue": 1255695.13},
            {"category": "watches_gifts", "revenue": 1198185.21},
            {"category": "bed_bath_table", "revenue": 1035964.06},
        ]
        res = json.loads(
            create_chart_impl(
                chart_type="bar",
                x_col="category",
                y_col="revenue",
                title="Top Categories by Revenue",
                color_col="category",
                rows=rows,
            )
        )
        assert res["status"] == "ok"
        assert res["companion_pie_created"] is True
        assert [c["chart_type"] for c in trace.charts] == ["bar", "pie"]

        bar_spec = json.loads(trace.charts[0]["chart_json"])
        assert bar_spec["data"][0]["marker"]["color"] == POWDER_PALETTE[:3]

        pie_spec = json.loads(trace.charts[1]["chart_json"])
        assert pie_spec["data"][0]["customdata"] == [
            "1,255,695.13",
            "1,198,185.21",
            "1,035,964.06",
        ]
    finally:
        reset_current_trace(token)
