from kbqa.cleaning import clean_rows


def test_zero_amount_is_retained_but_not_classified_as_sale():
    base = {"order_id": "A", "date": "2026-06-01", "store_id": "S01",
            "product_id": "P01", "qty": "2", "payment": "现金"}
    rows, report = clean_rows([base | {"amount": "0"}, base | {"order_id": "B", "amount": "5"},
                               base | {"order_id": "C", "amount": "-5"}], {"S01"}, {"P01"})
    assert len(rows) == 3
    assert report.kept_rows == 3
    assert report.kept_sales_rows == 1
    assert report.kept_refund_rows == 1
    assert report.as_dict()["kept_zero_rows"] == 1


def test_valid_sales_count_excludes_zero(tmp_path):
    import sqlite3
    from kbqa.tools import DataTools

    path = tmp_path / "clean.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE sales_clean (amount_cents INTEGER)")
        db.executemany("INSERT INTO sales_clean VALUES (?)", [(0,), (500,), (-500,)])
    tools = DataTools(path)
    try:
        assert tools.valid_sales_rows() == 2
    finally:
        tools.close()
