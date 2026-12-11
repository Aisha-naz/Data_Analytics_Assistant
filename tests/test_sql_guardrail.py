"""Unit tests for sqlglot AST SQL guardrail."""

import pytest

from analytics_assistant.guardrails.sql_guardrail import SQLGuardrailError, validate_sql


@pytest.mark.parametrize(
    "valid_sql,expected_tables",
    [
        ("SELECT COUNT(*) FROM orders", ("orders",)),
        (
            "SELECT o.order_status, COUNT(*) FROM orders o JOIN customers c ON o.customer_id = c.customer_id GROUP BY o.order_status",
            ("orders", "customers"),
        ),
        (
            "WITH m AS (SELECT strftime('%Y-%m', order_purchase_timestamp) AS mo, COUNT(*) AS cnt FROM orders GROUP BY mo) "
            "SELECT mo, cnt, LAG(cnt) OVER (ORDER BY mo) AS prev_cnt FROM m",
            ("orders",),
        ),
        (
            "SELECT order_id FROM orders UNION SELECT order_id FROM order_items",
            ("orders", "order_items"),
        ),
    ],
)
def test_valid_select_queries(valid_sql: str, expected_tables: tuple[str, ...]) -> None:
    res = validate_sql(valid_sql)
    assert res.is_valid is True
    for tbl in expected_tables:
        assert tbl in res.referenced_tables


@pytest.mark.parametrize(
    "bad_sql",
    [
        "",
        "DELETE FROM orders WHERE order_id = '1'",
        "DROP TABLE customers",
        "UPDATE order_items SET price = 0",
        "INSERT INTO orders (order_id) VALUES ('x')",
        "SELECT * FROM orders; DROP TABLE orders;",
        "SELECT * FROM sqlite_master",
        "SELECT * FROM sqlite_schema",
        "PRAGMA table_info(orders)",
        "ATTACH DATABASE 'foo.db' AS foo",
        "SELECT * FROM unauthorized_secret_table",
        "WITH d AS (SELECT 1) DELETE FROM orders",
    ],
)
def test_invalid_sql_rejected(bad_sql: str) -> None:
    with pytest.raises(SQLGuardrailError):
        validate_sql(bad_sql)


def test_custom_database_tables_can_be_allowlisted() -> None:
    result = validate_sql(
        "SELECT week, revenue FROM weekly_metrics",
        allowed_tables={"weekly_metrics"},
    )
    assert result.referenced_tables == ("weekly_metrics",)

    with pytest.raises(SQLGuardrailError):
        validate_sql(
            "SELECT * FROM sqlite_master",
            allowed_tables={"weekly_metrics", "sqlite_master"},
        )
