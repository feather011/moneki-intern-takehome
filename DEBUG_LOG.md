# 调试日志

## P1.1 销售明细按订单号判重

### 现象与假设

Phase 0 在原始提交 `3af4d5c5b75357ef0fab8f7e03f4fb7089aa9a16` 上完成。N01 的 `valid_sales_rows` 实测 17,839，题库预期 18,168。清洗台账把 429 行记为重复，M01、M02、M03 的汇总和 M06 的逐日指标出现差异。

当时的假设是，按订单号判重会把同订单的不同商品及退款明细一起丢掉。完整的 329 行差额是否都能用这个现象解释，需要从原始 POS 独立复算。

### 验证

依据 `knowledge_base/handbook/KB-001_指标口径手册_v3.md` 第 2–4 节，从原始 SQLite 的 `sales/stores/products` 只读核算。独立脚本 `starter/scripts/audit_cleaning.py` 不调用生产清洗、解析函数，也不读取评测题库。先用 Python 标准库重新解析和筛选，再分别按订单号取首条与按七字段取唯一行。最后用七字段多重集合比较每条记录和出现次数，与修复前后实际 `sales_clean` 对照。

| 阶段 | 本步剔除 | 剩余行 |
|---|---:|---:|
| 原始 POS | 0 | 18,506 |
| 无效日期 | 8 | 18,498 |
| 空金额 | 150 | 18,348 |
| 无效或非正数量 | 30 | 18,318 |
| 无效门店 | 10 | 18,308 |
| 无效商品 | 40 | 18,268 |
| 对照 A，按订单号去重 | 429 | 17,839 |
| 对照 B，按七字段去重 | 100 | 18,168 |

| 同一批去重前数据 | 销售明细 | 退款明细 | 零金额行 |
|---|---:|---:|---:|
| 去重前 | 18,186 | 82 | 0 |
| 按订单号 | 17,802 | 37 | 0 |
| 按七字段 | 18,086 | 82 | 0 |
| 恢复 | 284 | 45 | 0 |

七字段去重后有 326 个订单号对应多条明细。其中 247 个订单有至少两条正金额明细，也都涉及不同商品。82 个订单号同时有正金额销售和退款，这两个群体有重叠。真实重复为应剔除的 100 行。修复前数据库与对照 A 完全相等，修复后与对照 B 完全相等，前五个步骤的剔除数均相同。329 行差额全部由判重键解释。

### 真实数据与最小复现

`ORD116316` 的完整原始记录如下。三条都是 `2026-08-20`、`S04`、支付宝支付，日期可解析、金额非空、数量为正且门店和商品都在维表内，均通过前五步。

| 原始 rowid | 商品 | 数量原值 → 整数 | 金额原值 → 分 | 旧清洗 | 修复后 |
|---|---|---|---|---|---|
| 236 | P07 | `"1"` → 1 | `"22.00"` → 2200 | 保留 | 保留 |
| 1597 | P07 | `"1"` → 1 | `"22.00"` → 2200 | 剔除 | 剔除，七字段与 236 相同 |
| 17486 | P10 | `"1"` → 1 | `"24.00"` → 2400 | 剔除 | 保留，商品和金额不同 |

最终留下两条 `is_refund=0` 的明细，净额 46 元、销量 2，在涵盖这两条的统计范围内有效订单数为 1。`ORD115035` 另有 `2026-08-11` 的 22 元销售（rowid 125）和 `2026-08-13` 的 -22 元退款（rowid 14742），两行同为 S02、P20、数量 1、微信。旧清洗丢弃退款，修复后它以 `amount_cents=-2200`、`is_refund=1` 保留在实际退款日。

最小复现是同一个 `TEST-01` 的两行，日期都为 `2026-06-18`，均为 S01、数量 1、金额 38 元、微信，第二行把商品从 P01 改成 P02。原代码只保留 P01，测试期望 P01 和 P02 同时保留。把第二行换成 P01 且使用 `18-06-2026`、` s01 `、`p01 `、`01`、` ¥38.0 `，规范化后恰好相同，应只留一条。

### 根因与修复

调用链为 `python -m kbqa.rebuild` → `build_clean_db`（`starter/kbqa/cleaning.py:170`）→ `clean_rows`（107 行）→ 写入 `var/clean.db` 的 `sales_clean` 和清洗台账 `meta`。Health 经 `Service.health` → `DataTools.valid_sales_rows` 读取明细行数。启动时，缺少清洗库也会由 `Service.rebuild` 触发清洗。

原始提交的 `cleaning.py:142–146` 构造了七字段 `key`，判重和记录仍使用 `order_id`。修复只把两个操作切换到 `key`，新增一行中文注释。修复提交为 `2feb55272ef051b24005c589c96527920221c810`。明细去重在入库时判断哪条记录是副本。有效订单数在统计时按筛选后的正金额明细对订单号计数，一单多件保留所有明细后仍只算一单，退款明细参与相关金额及数量计算。

### 回归测试与实跑结果

`starter/tests/test_cleaning.py::test_clean_rows_deduplicates_normalized_details` 有 7 个参数场景。修复前，完全相同、规范化后等价两项通过。仅商品不同、仅金额不同、仅数量不同、跨日退款、同日退款五项均失败，同样表现为结果缺第二条。修复后以同一组测试复跑，7 项通过。

```text
# 原实现，pytest 退出码 1
5 failed, 2 passed in 0.29s
# 修复后，pytest 退出码 0
7 passed in 0.04s
```

原有 starter 用例主要检查 HTTP 状态、字段存在、逐日条数等，Health 不断言有效明细数，未直接核对同订单保留哪些明细。评测器的 Python 单测用假响应验证判分。没有发现需要改写的旧断言，原有测试和评测文件保持原样。

| 检查 | Phase 0 | P1.1 |
|---|---:|---:|
| 全量 Pytest | 123 通过 / 0 失败 | 130 通过 / 0 失败，36 个子测试通过，1 条相同的弃用警告 |
| 公开评测 | 7/22 | 9/22 |
| metrics | 2/6 | 4/6 |
| retrieval | 5/15 | 5/15 |
| health | 0/1 | 0/1 |
| Health 有效明细行数 | 17,839 | 18,168 |
| Health 文档数 / 实际索引文档数 / Chunk 数 | 36 / 25 / 25 | 36 / 25 / 25 |

公开评测只有 M03、M06 转绿。M06 的 6 月 12 日净额从 820 变为 842，订单仍为 27，客单价从 30.37 变为 31.19。N01 的行数通过，文档数仍失败。

M01 汇总实际净额 158,428、退款 0、订单 4,343、销量 6,601。同一份新清洗库用只读 SQL 按 KB-001 汇总为 157,717、711、4,286、6,572。M02 实际为 41,312、0、895、1,338，独立汇总为 41,098、214、883、1,333。`tools.py:87` 的汇总排除退款行，退款常量为零，对留下的明细用 `COUNT(*)`，因此清洗恢复带符号退款和多行订单后，汇总仍会偏差。P1.1 保留聚合源码，待评审后单独处理。

在仓库根目录通过 Windows PowerShell 复现，使用 Python 3.12 环境。红测在只加测试、保留原始 `cleaning.py` 时执行同一条定向命令。独立脚本可分别对重建前后的 SQLite 执行。

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:NO_PROXY = 'localhost,127.0.0.1'
.\starter\.venv\Scripts\python.exe -m pytest -p no:cacheprovider -q starter/tests/test_cleaning.py
Push-Location starter
.\.venv\Scripts\python.exe -m kbqa.rebuild
Pop-Location
.\starter\.venv\Scripts\python.exe starter/scripts/audit_cleaning.py data/pos.db starter/var/clean.db
.\starter\.venv\Scripts\python.exe -m pytest -p no:cacheprovider -q
```

在另一个终端从 `starter` 启动 `.\.venv\Scripts\python.exe -m uvicorn kbqa.server:app --host 127.0.0.1 --port 8000`。从仓库根目录执行 `.\starter\.venv\Scripts\python.exe eval/run_eval.py --base-url http://127.0.0.1:8000 --questions eval/public_questions.jsonl --out ../phase-1.1-replay`。本机原始证据放在仓库同级 `phase-1.1`，包括 `audit-before.json`、`audit-after.json`、`pytest-red.txt`、`pytest-green.txt`、`pytest-full.txt`、`report.json` 和 `health-http.txt`。

### 边界记录

- 确认行为，零金额合成行能入库并被台账记为销售，KB-001 明确销售行金额大于零。公开 POS 清洗前的有效候选中零金额为 0。零额是否保留在健康检查和清洗库中的处理边界仍待确认。
- 确认健壮性缺陷，`parse_amount` 对 NaN 返回坏值，对正负 Infinity 抛 `OverflowError`。`parse_qty` 对 Infinity 也抛同类异常，遇到此类输入可中断重建。本次公开 POS 可正常处理，未验证隐藏数据分布。
- 确认行为，`parse_qty("1.9")` 得到 1，`"1.0"` 得到 1，NaN 和不可解析文本返回空，非正数由清洗步骤剔除。小数截断与整数口径存在差异，哪些源格式应接收（例如 `"1.0"`）仍待确认。本阶段只修判重。

## AI 用法

用户明确授权 P1.1，指定 KB-001 为核算依据、要求先红后绿，并告知 ChatGPT 已独立核对 API 契约、KB-001、`cleaning.py` 和 `tools.py`。Codex 编写并执行独立核算和回归测试，做最小修复、重建、实跑公开评测并记录结果。没有记录显示用户亲自运行了本轮实验。按订单号误删的假设经逐行比对得到验证，本轮没有记录到被实验推翻的 AI 业务诊断或错误修复。
