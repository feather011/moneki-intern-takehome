"""KB-001 指标回归，使用已清洗字段构造小型 SQLite。"""

from contextlib import closing
import sqlite3

import pytest

from kbqa.tools import DataTools


@pytest.fixture
def data_tools(tmp_path):
    db_path = tmp_path / "clean.db"
    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute("""
            CREATE TABLE sales_clean (
                order_id TEXT, date TEXT, store_id TEXT, product_id TEXT,
                qty INTEGER, amount_cents INTEGER, is_refund INTEGER
            )
        """)
        conn.executemany("INSERT INTO sales_clean VALUES (?, ?, ?, ?, ?, ?, ?)", [
            ("A", "2026-06-01", "S01", "P01", 1, 101, 0),
            ("A", "2026-06-01", "S01", "P02", 2, 200, 0),
            ("B", "2026-06-01", "S01", "P01", 2, 100, 0),
            ("A", "2026-06-01", "S01", "P02", 1, -100, 1),
            ("C", "2026-06-01", "S02", "P01", 1, 999, 0),
            ("Z", "2026-06-02", "S01", "P01", 99, 0, 0),
            ("A", "2026-06-03", "S01", "P01", 1, -101, 1),
            ("A", "2026-06-05", "S01", "P01", 1, 300, 0),
            ("D", "2026-06-10", "S01", "P01", 1, 100, 0),
            ("E", "2026-06-10", "S01", "P01", 1, 101, 0),
        ])
        conn.commit()
    tools = DataTools(db_path)
    try:
        yield tools
    finally:
        tools.close()


@pytest.mark.parametrize(
    ("start", "end", "product", "expected"),
    [
        # 3 条销售明细属于 2 单，另有同一订单的 100 分退款。
        pytest.param("2026-06-01", "2026-06-01", None, (3.01, 1.00, 2, 1.51, 4),
                     id="multi-product-and-same-day-refund"),
        pytest.param("2026-06-03", "2026-06-03", None, (-1.01, 1.01, 0, None, -1),
                     id="cross-day-refund-only"),
        # 筛掉 P02、S02 和 5 日销售，保留 P01 的跨日退款，不计 2 日零金额行。
        pytest.param("2026-06-01", "2026-06-03", " p01 ", (1.00, 1.01, 2, 0.50, 2),
                     id="date-store-product-filters"),
        pytest.param("2026-06-06", "2026-06-07", None, (0.0, 0.0, 0, None, 0),
                     id="empty-date-range"),
        pytest.param("2026-06-10", "2026-06-10", None, (2.01, 0.0, 2, 1.01, 2),
                     id="half-cent-rounds-up"),
        pytest.param("2026-06-02", "2026-06-02", None, (0.0, 0.0, 0, None, 0),
                     id="zero-amount-is-not-a-sale"),
    ],
)
def test_summary_metrics(data_tools, start, end, product, expected):
    revenue, refund, orders, aov, qty = expected
    assert data_tools.query_metrics(start, end, " s01 ", product) == {
        "start": start, "end": end, "store_id": " s01 ", "product_id": product,
        "net_revenue": revenue, "refund_amount": refund, "orders": orders,
        "aov": aov, "qty": qty,
    }


def test_daily_metrics_includes_refund_and_fills_dates(data_tools):
    assert data_tools.daily_metrics("2026-06-01", "2026-06-04", "S01", "P01") == {
        "days": [
            {"date": "2026-06-01", "net_revenue": 2.01, "orders": 2, "aov": 1.01},
            {"date": "2026-06-02", "net_revenue": 0.0, "orders": 0, "aov": None},
            {"date": "2026-06-03", "net_revenue": -1.01, "orders": 0, "aov": None},
            {"date": "2026-06-04", "net_revenue": 0.0, "orders": 0, "aov": None},
        ]
    }


def test_daily_metrics_for_empty_interval(data_tools):
    result = data_tools.daily_metrics("2026-06-06", "2026-06-07", "S01")
    assert result["days"] == [
        {"date": "2026-06-06", "net_revenue": 0.0, "orders": 0, "aov": None},
        {"date": "2026-06-07", "net_revenue": 0.0, "orders": 0, "aov": None},
    ]


def test_summary_counts_order_once_across_days(data_tools):
    start, end = "2026-06-01", "2026-06-05"
    summary = data_tools.query_metrics(start, end, "S01")
    days = data_tools.daily_metrics(start, end, "S01")["days"]

    # A 在 1 日和 5 日各有销售，区间只算一次，日订单数相加会重复。
    assert summary["orders"] == 2
    assert [day["orders"] for day in days] == [2, 0, 0, 0, 1]
    assert summary["net_revenue"] == 5.0
    assert sum(round(day["net_revenue"] * 100) for day in days) == 500
    assert summary["aov"] == 2.5
