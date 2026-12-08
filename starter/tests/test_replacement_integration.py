"""替换 POS 与知识库后，经官方重建和真实 HTTP 检查四个接口。"""

import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pytest


ROOT = Path(__file__).resolve().parents[1]


def create_pos(path):
    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TABLE stores (store_id TEXT, store_name TEXT, category TEXT, district TEXT);
            CREATE TABLE products (product_id TEXT, product_name TEXT, product_category TEXT, unit_price REAL);
            CREATE TABLE sales (order_id TEXT, date TEXT, store_id TEXT, product_id TEXT,
                                qty TEXT, amount TEXT, payment TEXT);
            INSERT INTO stores VALUES ('S81','松林店','饮品','北区'), ('S82','湖畔店','面食','南区');
            INSERT INTO products VALUES ('P81','桂花茶','饮品',15), ('P82','栗子糕','甜点',8);
        """)
        db.executemany("INSERT INTO sales VALUES (?,?,?,?,?,?,?)", [
            ("NEW-1", "2026/8/01", " s81 ", "p81", "2", "¥30", "现金"),
            ("NEW-1", "2026-08-01", "S81", "P81", "2", "30.00", "现金"),
            ("NEW-1", "2026-08-01", "S81", "P82", "1", "8", "现金"),
            ("NEW-1", "03-08-2026", "S81", "P81", "1", "-15", "现金"),
            ("NEW-2", "2026-08-04", "S82", "P82", "1", "8", "卡"),
            ("ZERO", "2026-08-04", "S81", "P82", "1", "0", "现金"),
            ("BAD1", "invalid", "S81", "P81", "1", "12", "现金"),
            ("BAD2", "2026-08-01", "S81", "P81", "1", None, "现金"),
            ("BAD3", "2026-08-01", "S81", "P81", "1.5", "5", "现金"),
            ("BAD4", "2026-08-01", "S99", "P81", "1", "5", "现金"),
            ("BAD5", "2026-08-01", "S81", "P99", "1", "5", "现金"),
            ("BAD6", "2026-08-01", "S81", "P81", "1", "Infinity", "现金"),
        ])


def request(base, method, path, payload=None):
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode()
    req = Request(base + path, data=data, method=method,
                  headers={"Content-Type": "application/json"} if data else {})
    with urlopen(req, timeout=10) as response:
        assert response.status == 200
        assert response.headers.get_content_type() == "application/json"
        return json.load(response)


def test_replacement_corpus_rebuild_and_live_api(tmp_path):
    data = tmp_path / "new-data"
    kb = tmp_path / "new-kb"
    var = tmp_path / "new-var"
    data.mkdir()
    kb.mkdir()
    create_pos(data / "pos.db")
    (kb / "KB-901_别名.md").write_text(
        "| 数据库写法 | 常见别名 |\n|---|---|\n| 桂花茶 | osmanthus tea、桂花饮 |\n"
        "| 松林店 | Pine Cafe、PC |\n", encoding="utf-8")
    (kb / "KB-902_新制度.md").write_text(
        "---\ndoc_id: KB-902\ntitle: 新制度\nstatus: 现行\neffective_from: 2026-01-01\n---\n"
        "## 领用\n杯具领用需要店长批准。", encoding="utf-8")
    (kb / "KB-903_旧制度.txt").write_bytes("历史留档：杯具旧制度三天审核。".encode("gb18030"))
    (kb / "KB-906_旧制度.md").write_text(
        "---\ndoc_id: KB-906\ntitle: 旧制度\nstatus: 已废止\n"
        "effective_from: 2025-01-01\nsuperseded_by: KB-902\n---\n"
        "## 领用\n杯具旧制度需要三天审核。", encoding="utf-8")
    (kb / "KB-904_指南.html").write_text("<html><body><p>桂花茶保存冷藏。</p></body></html>", encoding="utf-8")
    env = os.environ.copy()
    env.update(DATA_DIR=str(data), KB_DIR=str(kb), VAR_DIR=str(var),
               TODAY="2026-09-01", PYTHONUTF8="1", NO_PROXY="localhost,127.0.0.1")
    for key in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
        env.pop(key, None)

    def rebuild():
        subprocess.run([sys.executable, "-m", "kbqa.rebuild"], cwd=ROOT, env=env,
                       check=True, capture_output=True, text=True, timeout=30)

    def launch():
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "kbqa.server:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        base = f"http://127.0.0.1:{port}"
        for _ in range(100):
            try:
                request(base, "GET", "/api/health")
                return process, base
            except (URLError, TimeoutError):
                if process.poll() is not None:
                    raise RuntimeError("service exited before startup")
                time.sleep(.1)
        process.terminate()
        process.wait(timeout=10)
        raise RuntimeError("service did not start")

    rebuild()
    service, base = launch()
    try:
        health = request(base, "GET", "/api/health")
        assert health["valid_sales_rows"] == 4
        assert health["kb_docs"] == 5
        assert health["today"] == "2026-09-01"
        params = urlencode({"start": "2026-08-01", "end": "2026-08-04"})
        summary = request(base, "GET", "/api/metrics/summary?" + params)
        assert {k: summary[k] for k in ("net_revenue", "refund_amount", "orders", "aov", "qty")} == {
            "net_revenue": 31.0, "refund_amount": 15.0, "orders": 2, "aov": 15.5, "qty": 3,
        }
        daily = request(base, "GET", "/api/metrics/daily?" + params)["days"]
        assert [d["net_revenue"] for d in daily] == [38.0, 0.0, -15.0, 8.0]
        assert [d["orders"] for d in daily] == [1, 0, 0, 1]
        hits = request(base, "POST", "/api/retrieve", {"query": "杯具如何领用", "top_k": 3})["results"]
        assert any(h["doc_id"] == "KB-902" and h["score"] > 0 for h in hits)
        assert len(hits) == 3
        assert all(h["doc_id"] != "KB-906" for h in hits)
        historical = request(base, "POST", "/api/retrieve", {"query": "以前杯具旧制度", "top_k": 5})["results"]
        assert any(h["doc_id"] == "KB-906" and h["score"] > 0 for h in historical)
    finally:
        service.terminate()
        service.wait(timeout=10)

    (kb / "KB-902_新制度.md").write_text("## 物资\n叉具借用登记。", encoding="utf-8")
    (kb / "KB-903_旧制度.txt").unlink()
    (kb / "KB-905_新通知.txt").write_text("新公告：雨天调整。", encoding="utf-8")
    rebuild()
    service, base = launch()
    try:
        assert request(base, "GET", "/api/health")["kb_docs"] == 5
        result = request(base, "POST", "/api/retrieve", {"query": "叉具借用", "top_k": 10})["results"]
        assert any(h["doc_id"] == "KB-902" and "叉具" in h["text"] for h in result)
        assert all(h["doc_id"] != "KB-903" for h in result)
        assert any(h["doc_id"] == "KB-905" for h in result)
    finally:
        service.terminate()
        service.wait(timeout=10)
