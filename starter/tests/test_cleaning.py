"""KB-001 明细身份与退款保留的回归测试。"""

import pytest

from kbqa.cleaning import clean_rows


SALE = {
    "order_id": "TEST-01",
    "date": "2026-06-18",
    "store_id": "S01",
    "product_id": "P01",
    "qty": "1",
    "amount": "38.00",
    "payment": "微信",
}
NORMALIZED_SALE = ("TEST-01", "2026-06-18", "S01", "P01", 1, 3800, "微信", 0)


@pytest.mark.parametrize(
    ("changes", "additional_row"),
    [
        pytest.param({}, None, id="identical-detail"),
        pytest.param(
            {"date": "18-06-2026", "store_id": " s01 ", "product_id": "p01 ",
             "qty": "01", "amount": " ¥38.0 "},
            None,
            id="equivalent-after-normalization",
        ),
        pytest.param(
            {"product_id": "P02"},
            ("TEST-01", "2026-06-18", "S01", "P02", 1, 3800, "微信", 0),
            id="different-product",
        ),
        pytest.param(
            {"amount": "30.00"},
            ("TEST-01", "2026-06-18", "S01", "P01", 1, 3000, "微信", 0),
            id="different-amount",
        ),
        pytest.param(
            {"qty": "2"},
            ("TEST-01", "2026-06-18", "S01", "P01", 2, 3800, "微信", 0),
            id="different-quantity",
        ),
        pytest.param(
            {"date": "2026-06-19", "amount": "-38.00"},
            ("TEST-01", "2026-06-19", "S01", "P01", 1, -3800, "微信", 1),
            id="refund-with-original-order-id",
        ),
        pytest.param(
            {"amount": "-38.00"},
            ("TEST-01", "2026-06-18", "S01", "P01", 1, -3800, "微信", 1),
            id="same-day-refund",
        ),
    ],
)
def test_clean_rows_deduplicates_normalized_details(changes, additional_row):
    rows, report = clean_rows([SALE, SALE | changes], {"S01"}, {"P01", "P02"})

    expected = [NORMALIZED_SALE] if additional_row is None else [NORMALIZED_SALE, additional_row]
    assert rows == expected
    assert report.raw_rows == 2
    assert report.removed["6_duplicate_row"] == (additional_row is None)
    assert report.kept_rows == len(expected)
    assert report.kept_refund_rows == sum(row[-1] for row in expected)
    assert report.kept_sales_rows == len(expected) - report.kept_refund_rows
