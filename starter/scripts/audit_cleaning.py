"""按 KB-001 从只读 POS 数据独立核算，并与 clean.db 的全部明细对照。"""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import sqlite3


DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y")
STAGES = ("invalid_date", "empty_amount", "invalid_quantity", "invalid_store", "invalid_product")
SALES_COLUMNS = "order_id, date, store_id, product_id, qty, amount, payment"


def read_only(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def normalized_id(value):
    return str(value or "").strip().upper()


def normalized_date(value):
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(str(value or "").strip(), fmt).date().isoformat()
        except ValueError:
            continue
    return None


def audit(source, cleaned):
    exclusions = Counter(dict.fromkeys(STAGES, 0))
    order_rows = {}
    detail_rows = {}
    order_groups = defaultdict(list)
    raw_rows = []
    with closing(read_only(source)) as db:
        stores = {normalized_id(row[0]) for row in db.execute("SELECT store_id FROM stores")}
        products = {normalized_id(row[0]) for row in db.execute("SELECT product_id FROM products")}
        raw_rows = list(db.execute("SELECT rowid, " + SALES_COLUMNS + " FROM sales ORDER BY rowid"))

    # 前五步来自 KB-001。当前语料没有通过日期检查的非法金额或小数数量。
    for rowid, order, date, store, product, qty, amount, payment in raw_rows:
        day = normalized_date(date)
        if day is None:
            exclusions["invalid_date"] += 1
            continue
        amount_text = str(amount if amount is not None else "").strip().removeprefix("¥").strip()
        if not amount_text:
            exclusions["empty_amount"] += 1
            continue
        money = Decimal(amount_text)
        if not money.is_finite() or money * 100 != (money * 100).to_integral_value():
            raise ValueError(f"金额需要单独核对，源行 {rowid}: {amount!r}")
        try:
            quantity = int(str(qty).strip())
        except ValueError:
            try:
                numeric_qty = Decimal(str(qty).strip())
            except InvalidOperation:
                numeric_qty = None
            if numeric_qty is not None and numeric_qty.is_finite():
                raise ValueError(f"数量格式需要单独核对，源行 {rowid}: {qty!r}") from None
            quantity = 0
        if quantity <= 0:
            exclusions["invalid_quantity"] += 1
            continue
        if normalized_id(store) not in stores:
            exclusions["invalid_store"] += 1
            continue
        if normalized_id(product) not in products:
            exclusions["invalid_product"] += 1
            continue

        # 以独立解析后的明细为输入，分别模拟只取首条和按七字段留唯一行。
        key = (order, day, normalized_id(store), normalized_id(product), quantity, int(money * 100), payment)
        order_groups[order].append((rowid, key))
        order_rows.setdefault(order, key)
        detail_rows.setdefault(key, rowid)

    by_order = Counter(order_rows.values())
    by_detail = Counter({key: 1 for key in detail_rows})
    recovered = by_detail - by_order
    with closing(read_only(cleaned)) as db:
        actual = Counter(db.execute(
            "SELECT order_id, date, store_id, product_id, qty, amount_cents, payment FROM sales_clean"
        ))

    before_dedup = sum(map(len, order_groups.values()))
    by_order_id = defaultdict(list)
    for row in by_detail:
        by_order_id[row[0]].append(row)
    multi_positive = [
        order for order, rows in by_order_id.items()
        if sum(row[5] > 0 for row in rows) > 1
    ]
    multi_product = [
        order for order in multi_positive
        if len({row[3] for row in by_order_id[order] if row[5] > 0}) > 1
    ]
    sale_and_refund = [
        order for order, rows in by_order_id.items()
        if any(row[5] > 0 for row in rows) and any(row[5] < 0 for row in rows)
    ]
    sample_ids = [
        order for order in multi_product
        if len(order_groups[order]) > len(by_order_id[order])
    ][:1] or multi_product[:1]
    sample_ids = list(dict.fromkeys(sample_ids + sale_and_refund[:1]))
    samples = {}
    for order in sample_ids:
        samples[order] = {
            "raw": [row for row in raw_rows if row[1] == order],
            "normalized_with_rowid": order_groups[order],
            "kept_by_order_id": [order_rows[order]],
            "kept_by_seven_fields": by_order_id[order],
        }

    def totals(rows):
        return {
            "rows": rows.total(),
            "positive": sum(count for key, count in rows.items() if key[5] > 0),
            "negative": sum(count for key, count in rows.items() if key[5] < 0),
            "zero": sum(count for key, count in rows.items() if key[5] == 0),
        }

    return {
        "raw_count": len(raw_rows),
        "pre_dedup_exclusions": exclusions,
        "pre_dedup": totals(Counter(key for group in order_groups.values() for _, key in group)),
        "order_id_only": totals(by_order) | {"duplicates_removed": before_dedup - by_order.total()},
        "seven_fields": totals(by_detail) | {"duplicates_removed": before_dedup - by_detail.total()},
        "recovered": totals(recovered),
        "distinct_orders_with_multiple_details": sum(len(rows) > 1 for rows in by_order_id.values()),
        "orders_with_multiple_positive_details": len(multi_positive),
        "orders_with_multiple_positive_products": len(multi_product),
        "orders_with_sale_and_refund": len(sale_and_refund),
        "actual_db": totals(actual),
        "actual_matches_order_id_only": actual == by_order,
        "actual_matches_seven_fields": actual == by_detail,
        "samples": samples,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("cleaned", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.source, args.cleaned), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
