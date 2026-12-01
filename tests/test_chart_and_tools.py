"""Unit tests for schema, SQL, chart, and ask_user tools."""

import json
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
        assert trace.chart_json is not None
        assert "Orders by Status" in trace.chart_json

        ask_res = json.loads(
            ask_user_impl("Which timeframe?", '["2017", "2018", "All time"]')
        )
        assert ask_res["status"] == "clarification_requested"
        assert trace.clarification_question == "Which timeframe?"
    finally:
        reset_current_trace(token)
