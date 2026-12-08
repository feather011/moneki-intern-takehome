"""逐行独立核算 clean.db，并与 summary/daily HTTP 响应对照。"""

import argparse
from contextlib import closing
from datetime import date
import json
from pathlib import Path
import sqlite3
from urllib.parse import urlencode
from urllib.request import urlopen


def calculate(rows):
    sales = [row for row in rows if row["amount_cents"] > 0]
    refunds = [row for row in rows if row["amount_cents"] < 0]
    positive_cents = sum(row["amount_cents"] for row in sales)
    refund_cents = -sum(row["amount_cents"] for row in refunds)
    net_cents = positive_cents - refund_cents
    orders = len({row["order_id"] for row in sales})
    sold = sum(row["qty"] for row in sales)
    refunded = sum(row["qty"] for row in refunds)
    aov = None
    if orders:
        # 以整数分除订单数，余数达到半分就远离零进一。
        whole, remainder = divmod(abs(net_cents), orders)
        aov_cents = whole + (2 * remainder >= orders)
        aov = (-aov_cents if net_cents < 0 else aov_cents) / 100
    return {
        "net_revenue": net_cents / 100, "refund_amount": refund_cents / 100,
        "orders": orders, "aov": aov, "qty": sold - refunded,
    }, {
        "sales_rows": len(sales), "refund_rows": len(refunds),
        "zero_rows": len(rows) - len(sales) - len(refunds),
        "positive_cents": positive_cents, "refund_cents": refund_cents,
        "sold_qty": sold, "refunded_qty": refunded,
    }


def get_json(url, params):
    with urlopen(url + "?" + urlencode(params), timeout=15) as response:
        return json.load(response)


def compare(rows, base_url, window):
    start, end, *filters = window
    store, product = (filters + [None, None])[:2]
    store = store if store != "-" else None
    product = product if product != "-" else None
    params = {"start": start, "end": end}
    params.update({k: v for k, v in {"store_id": store, "product_id": product}.items() if v})
    scoped = [
        row for row in rows
        if start <= row["date"] <= end
        and (not store or row["store_id"] == store.strip().upper())
        and (not product or row["product_id"] == product.strip().upper())
    ]
    expected, inputs = calculate(scoped)
    expected_summary = {"start": start, "end": end, "store_id": store, "product_id": product} | expected
    days = []
    for ordinal in range(date.fromisoformat(start).toordinal(), date.fromisoformat(end).toordinal() + 1):
        day = date.fromordinal(ordinal).isoformat()
        metrics, _ = calculate([row for row in scoped if row["date"] == day])
        days.append({"date": day, **{k: metrics[k] for k in ("net_revenue", "orders", "aov")}})

    summary = get_json(base_url + "/api/metrics/summary", params)
    daily = get_json(base_url + "/api/metrics/daily", params)
    return {
        "params": params, "inputs": inputs,
        "expected_summary": expected_summary, "actual_summary": summary,
        "expected_daily": {"days": days}, "actual_daily": daily,
        "summary_matches": summary == expected_summary, "daily_matches": daily == {"days": days},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cleaned", type=Path)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--window", nargs="+", action="append", required=True,
                        help="START END [STORE] [PRODUCT]，用 - 跳过某个筛选项")
    args = parser.parse_args()
    if any(not 2 <= len(window) <= 4 for window in args.window):
        parser.error("--window 需要两到四个参数")
    with closing(sqlite3.connect(args.cleaned.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        rows = list(db.execute("SELECT order_id, date, store_id, product_id, qty, amount_cents FROM sales_clean"))
    results = [compare(rows, args.base_url.rstrip("/"), window) for window in args.window]
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return int(any(not result["summary_matches"] or not result["daily_matches"] for result in results))


if __name__ == "__main__":
    raise SystemExit(main())
