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

在另一个终端从 `starter` 启动 `.\.venv\Scripts\python.exe -m uvicorn kbqa.server:app --host 127.0.0.1 --port 8000`。从仓库根目录执行 `.\starter\.venv\Scripts\python.exe eval/run_eval.py --base-url http://127.0.0.1:8000 --questions eval/public_questions.jsonl --out ../phase-1.1-replay`。主要原始证据放在仓库 `evidence/phase-1.1/`，包括 `audit-before.json`、`audit-after.json`、`pytest-red.txt`、`pytest-green.txt`、`pytest-full.txt`、`report.json` 和 `health-http.txt`。

### 边界记录

- 确认行为，零金额合成行能入库并被台账记为销售，KB-001 明确销售行金额大于零。公开 POS 清洗前的有效候选中零金额为 0。零额是否保留在健康检查和清洗库中的处理边界仍待确认。
- 确认健壮性缺陷，`parse_amount` 对 NaN 返回坏值，对正负 Infinity 抛 `OverflowError`。`parse_qty` 对 Infinity 也抛同类异常，遇到此类输入可中断重建。本次公开 POS 可正常处理，未验证隐藏数据分布。
- 确认行为，`parse_qty("1.9")` 得到 1，`"1.0"` 得到 1，NaN 和不可解析文本返回空，非正数由清洗步骤剔除。小数截断与整数口径存在差异，哪些源格式应接收（例如 `"1.0"`）仍待确认。本阶段只修判重。

## P1.2 指标聚合沿用明细行及退款旧口径

### 现象、假设与验证

P1.1 修复后，清洗库保留 18,168 行，其中 82 行为退款。M03、M06 已通过，M01、M02 的汇总仍失败。假设剩余差异来自汇总 SQL 在过滤行时排除退款，然后按明细条数计单。为隔离清洗因素，两次启动服务都使用 P1.1 同一份 `clean.db`，前后 SHA-256 一致。

用 `starter/scripts/audit_metrics.py` 从只读 SQLite 取明细，再用 Python 筛选范围、拆分正负金额、对销售订单号取集合、按分计算净额、退款、销量和半分进位。另按日期切片逐日计算，对照真实 HTTP 响应。核算没有导入生产聚合逻辑，也没有读取题库。10 组范围包含全局、门店、商品、门店加商品、大小写与空格、空区间和无效门店。修复前 summary 匹配 5/10，daily 匹配 10/10。修复后两者均为 10/10，且每组逐日净额之和等于区间净额。

| 指标 | M01，6 月全店，旧 → 新 | M02，7 月 S02，旧 → 新 | 差异来源 |
|---|---:|---:|---|
| 净营业额 | 158,428 → 157,717 | 41,312 → 41,098 | 加回带负号的退款明细 |
| 退款金额 | 0 → 711 | 0 → 214 | 负金额合计取绝对值 |
| 有效订单数 | 4,343 → 4,286 | 895 → 883 | 正金额明细的订单号去重 |
| 客单价 | 36.48 → 36.80 | 46.16 → 46.54 | 净营业额除以有效订单数后四舍五入 |
| 销量 | 6,601 → 6,572 | 1,338 → 1,333 | 扣除退款商品数量 |

M01 输入为 4,343 条正金额明细（158,428 元、6,601 件）和 17 条退款明细（合计 −711 元、29 件）。正金额行分属 4,286 个订单，故客单价为 `157717 ÷ 4286` 后取两位。M02 为 895 条正金额明细和 3 条退款明细，后者合计 −214 元、5 件。独立核算与修复后的接口响应逐字段一致。P1.1 解决误删明细，P1.2 解决如何聚合已保留明细。

### 根因与修复

P1.1 提交 `87df20c` 的 `starter/kbqa/tools.py:87–105` 中，summary 将 `is_refund = 0` 放在 `WHERE`，所有聚合都失去退款行。退款列是常量零，`COUNT(*)` 按行计单，销量直接加未退款数量，客单价使用这两项错误的输入。`tools.py:116–130` 的 daily 已计入带符号净额且按日去重，但 `is_refund = 0` 也会纳入零金额行。公开库没有这种行，合成用例观察到 daily 返回订单数 1、客单价 0，按 KB-001 应为 0 与 null。

修复提交为 `03dbf0f11a3637c446be1cf216f457bb11f99608`。修改 `tools.py:87` 的汇总 SQL 与 `tools.py:120` 的逐日订单表达式。`WHERE` 只按明细自身日期、门店、商品圈定共同范围。各列用 `CASE WHEN` 选择贡献，只有正金额参与订单计数，负金额参与退款与扣减销量，零金额的贡献为零。`COUNT(DISTINCT CASE WHEN amount_cents > 0 THEN order_id END)` 忽略其他分支产生的 SQL NULL，并对销售订单号去重。既有 `ROUND_HALF_UP` 保留，有效订单为零时仍返回 null。

同筛选范围内净额可以按日直接加总。一个订单号若出现在多天的正金额销售明细中，逐日各算一单，区间只计一次，日订单数之和可能偏大。客单价按整个区间净额与区间去重订单数重算，日客单价既不能直接相加也不能简单平均。退款和销量可按相同筛选条件分日期相加，当前 daily API 无这两列。

### 回归、调用方和公开评测

`starter/tests/test_metrics.py` 用独立小 SQLite 写入人工构造明细，手算预期。红测失败项为同日多商品和退款、跨日退款且范围内只有退款、联合过滤、零金额、逐日含零金额和补齐、跨日订单去重。空区间 summary、空区间 daily 和 summary 半分进位原本通过。修复后同组 9 项全部通过。

```text
# 修复前，pytest 退出码 1
6 failed, 3 passed in 0.65s
# 修复后，pytest 退出码 0
9 passed in 0.26s
```

全量 Pytest **重跑 139 通过、0 失败，另有 36 个子测试通过和 1 条既有弃用警告**。公开评测从 9/22 到 11/22，只有 M01、M02 转绿，metrics 4/6 → 6/6，retrieval 仍为 5/15，health 仍为 0/1，失败项仍是文档数。15 题检索 HTTP 响应也与 Phase 0 逐条比较，文档 ID、片段、分数、正文及排序完全相同。

第一次全量测试记录 138 通过、1 失败。评测器自测 test_huge_response_body 使用自己的假 HTTP 服务，本次返回 WinError 10054，未命中预期的 MB 报错文本。停掉实际业务服务后，单独复跑该用例通过。评测器及其测试文件没有变动。首次日志与单项复跑分别保存在 pytest-full-first.txt 和 pytest-evaluator-retry.txt。

静态追踪了 `Service`、对话工具分派、`Answerer`、`HybridAnswers` 和 `DataTools` 内部调用者。参数、字段与类型保持一致，调用者会读取纠正后的数值。用真实清洗库验证了 `payment_mix` 总数和净额、5 家门店的 `by_store`、`by_store_category` 调用及 `compare_periods` 的 B 段。`payment_mix` 的分组分子仍使用自己的 SQL，在零金额或同订单跨支付方式时的比例语义需要单独核查。对话路径通过全量冒烟测试，未做对话业务验收。

复现从仓库根目录开始，使用 P1.1 的清洗库。在 `starter` 按 P1.1 同样的命令启动 Uvicorn。

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:NO_PROXY = 'localhost,127.0.0.1'
.\starter\.venv\Scripts\python.exe -m pytest -p no:cacheprovider -q starter/tests/test_metrics.py
.\starter\.venv\Scripts\python.exe starter/scripts/audit_metrics.py starter/var/clean.db --window 2026-06-01 2026-06-30 --window 2026-07-01 2026-07-31 S02 --window 2026-07-10 2026-07-23 ' s04 ' ' p10 '
.\starter\.venv\Scripts\python.exe -m pytest -p no:cacheprovider -q
.\starter\.venv\Scripts\python.exe eval/run_eval.py --base-url http://127.0.0.1:8000 --questions eval/public_questions.jsonl --out ../phase-1.2-replay
```

独立脚本会打印请求、核算输入、完整预期与响应，多组查询中出现差异时返回退出码 1。修复前红测是在保留 `87df20c` 聚合源码时执行。主要原始证据在仓库 `evidence/phase-1.2/`，其中 `audit-before.json` 和 `audit-after.json` 包含全部 10 组查询参数与逐日输出，`pytest-red.txt`、`pytest-green.txt`、`pytest-full.txt` 和 `report.json` 记录完整运行结果。

### 遗留边界

本阶段以正负金额定义统计贡献。零金额留不留在清洗库以及是否计入 Health 有效行仍待明确，清洗策略保持现状。非有限金额、非有限数量和小数数量的异常行为继续列为清洗健壮性问题。检索和 Health 文档数另待授权。


## P2.1 Bug 03 · 缓存键遗漏语料身份

**现象与假设。** 官方跟踪缓存只有 25 篇。对原始知识库冷建能加载 32 篇 Markdown，多出的 7 篇是 KB-011、013、025、026、027、028、029。怀疑替换输入后旧缓存仍被认作命中。

**验证与根因。** 原始 `index.py:23–27` 只哈希三个版本字符串，`load_index` 据此返回现有 JSON。原代码上的合成用例新增文档后仍只返回第一篇。对第二个目录执行官方 `rebuild.main()` 也仍返回第一份语料和同一键。可解析成数组或 null 的坏缓存触发 `AttributeError`。原语料有 36 个文件，其中 35 个有编号，原始冷建依旧漏 2 TXT 和 1 HTML，留给 Bug 04。

**红绿与修复。** `starter/tests/test_index_cache.py` 修复前 5 失败、3 通过，修复后 8 通过。新增、编辑、删除、相对路径移动会变键。相同语料按不同顺序创建或移到另一绝对路径，键相同。禁止调用构建函数仍可加载有效缓存，缺失以及截断 JSON、错误编码、null 和数组会重建。修复使用按相对路径排序的编号文件、原始字节及加载/索引/切块/分词版本计算 SHA-256，给路径和内容分别编码长度。发现构建前后键变化时拒绝发布。缓存通过同目录临时文件原子替换，位置移至 `VAR_DIR/index.json`，官方跟踪缓存留作原始证据。CLI 仍走缓存校验。

**实跑。** `make rebuild PY=.venv/Scripts/python.exe` 和重新启动的 Uvicorn 服务使用分阶段 `VAR_DIR`。32 篇、32 个块，公开 11/22（指标 6/6、检索 5/15、Health 0/1）。红绿输出、盘点和公开报告在 `evidence/phase-2.1/` 的 `bug03-*.txt`、`original-inventory.json`、`bug03/`。

## P2.1 Bug 04 · 知识库加载遗漏 TXT、HTML 及文件编号

**现象、假设与验证。** 缓存保留的 25 篇比磁盘编号文件少 10 篇。原代码冷建恢复 7 篇 Markdown 后仍缺 KB-022、KB-061、KB-062，分别是 UTF-8 TXT、HTML、GBK TXT。这三个文件存在于原语料，且由 `loader.py:13` 支持后缀过滤。原 `load_document` 还优先取元数据编号，合成样本中的 KB-720 被登记为 KB-999，无编号说明也具备用元数据伪造编号的路径。

**红绿与修复。** `starter/tests/test_loader.py` 两项红测均失败。加载和缓存共享后缀映射，增加 TXT、HTML，复用原有 UTF-8→GB18030 解码和 HTML 正文解析。文件名前缀作为唯一编号来源，冲突时发出告警，接受大小写后缀，无编号说明不读取正文。加载版本递增使旧缓存失效。两个新测试与缓存测试合计 10 通过，检查了 GB18030 四字节字符、正文时间、HTML 实体、不可见标签和编号冲突。

**实跑。** 官方重建为 35 篇、35 个块。公开 11/22（指标 6/6、检索 5/15、Health 0/1）。三篇补齐后分数未变，文档是否入库与内容能否进入 top-5 是不同的验证点。证据见 `evidence/phase-2.1/bug04/`、`bug04-*.txt` 和 `chunk-experiment-before.json`。

## P2.1 Bug 05 · 同文档的前序 Chunk 被覆盖

**现象与验证。** 35 篇文档得到 35 个索引块。对同一批加载结果直接执行 `chunk_documents()` 产出 186 块，逐篇比较证明旧索引保留的 35 块正好都是各自最后一块。退款政策 KB-013 在切块器产出 6 块，旧索引文件仅有 `KB-013#6`（复核），缺失包含受理窗口的 `#2`。

**根因与修复。** `index.py` 的 `build_index()` 用 `{chunk.doc_id: chunk}` 承接切块，同文档的旧值被覆盖。直接保留原切块器返回的有序列表，递增索引版本以使误裁剪的磁盘缓存失效。切块器、分词、BM25 和排序算法未改。

**红绿与实跑。** `starter/tests/test_index_coverage.py` 原实现 2 失败。修复后两项与前置测试合计 12 通过，验证所有片段与原切块输出相等、chunk_id 唯一、首尾段落有倒排记录、JSON 往返正文和 posting 一致。官方重建为 35 篇、186 个块，公开 15/22（指标 6/6、检索 9/15、Health 0/1），R02、R03、R07、R08 转绿。证据见 `evidence/phase-2.1/bug05/`、`bug05-*.txt` 与 `chunk-experiment-before.json`。

## P2.1 Bug 06 · Health 把目录文件数当成索引文档数

**现象、验证与根因。** Bug 05 后原始 corpus 36 个文件中有 35 篇被成功加载，35 篇拥有 186 个索引片段。N01 仍把 36 当作索引文档数。原 `service.py:70` 直接遍历目录文件。临时语料中 4 个原始文件，2 篇文档成功加载，3 个索引片段。用例额外注入一条无片段的内存元数据，确保把 Health 改成元数据条数仍然会失败。已有切块器对已编号的空文档生成标题片段，此行为保留。

**红绿与修复。** `starter/tests/test_health_index.py` 的原始响应为 4，期望 2，实际失败。使用 `BM25Index.indexed_doc_count` 对 `chunks` 的 doc_id 去重，Health 和官方重建输出共用。片段数仍为列表长度。该用例与三项前置回归合计 13 通过。

**实跑。** 四个缺陷依次得到 11、11、15、16 分，指标全部为 6/6。最终公开评测 16/22，指标 6/6、检索 9/15、Health 1/1，Health 为 35 篇、186 个片段、18,168 行。全量 Pytest 152 通过、0 失败，另有 36 个子测试通过、1 条原有 Starlette 弃用警告。逐篇核对磁盘缓存的文档集合、正文和 186 个片段，全部与源文档及原切块器一致，chunk_id 无重复。

**泛化与边界。** 用 P1.2 原始源码在临时语料复现新增、编辑、删除后键始终不变，旧正文仍在。修复后四种快照产生不同键，每次都读取当前正文。另用人工 Markdown、GB18030 TXT 和 HTML 实跑两次官方重建，先得到 3 篇/4 块，两个独立 Python 进程启动 Service 的 Health 和检索响应一致，缓存字节与修改时间不变。替换后重建为 1 篇/1 块，新进程只加载新文档。不同绝对位置的等价语料及损坏缓存已由 Bug 03 红绿覆盖。剩余 6 道检索失败的金标文档均已拥有片段，实测没有直接查询 token 交集，也没有正分候选，需要后续审查分词、跨语言别名和零分补齐。证据见 `evidence/phase-2.1/bug06/`、`synthetic-original.json`、`synthetic-final.json`、`chunks-per-document.csv`、`final-index-audit.json` 和 `pytest-full.txt`。

## P2.2 Bug 07 · 连续中文按空白切分导致召回不足

### 现象与验证

P2.1 的 35 篇文档、186 块为固定语料。R01、R04、R05、R11、R13、R15 未通过，R06 虽通过，其五个结果都是零分补齐。假设原分词把连续中文当一个词，语义相近但文字不完全相同的问句和文档因此没有可匹配的倒排词项。对每个题目记录查询词、金标片段原始与别名注入词、交集、直接 BM25 分数、概念分数、别名、过滤、top-5 和扩大候选后的排名。仓库内精简证据保留 15 题排名和七道重点题各金标文档最高分片段，分别为 `evidence/phase-2.2/trace-before.json`、`evidence/phase-2.2/trace-after.json`。

R01 的查询原样成为一个长词，KB-013 各块直接 BM25 都为 0，没有命中的别名，目标在扩大候选时是零分补齐。R04 的三文鱼问句也成为单词，查询侧没有识别别名。R05、R13、R15 同样无相关原始词项，R11 的目标 KB-028 未获正分，R06 金标是补齐。原始 `starter/kbqa/tokenizer.py:20–22` 对 NFKC、小写归一后的文本只调用 `split()`。这些现象支持分词是主要召回障碍。R04 还依赖别名桥接英文邮件，别名与排序各自的影响需分别评估。

在独立临时目录用六篇人工文档、六条改写问题以及三条负例，分别运行空白、单字、二元组及单字加二元组四种词法，保持同一 BM25 实现。六条正例的 top-1 / top-3 正分命中数依次为 0/0、6/6、6/6、6/6。负例“退款发明”在单字和组合模式下仅因共享“退”字产生正分，提示单字噪声。样本较小且人工构造，不能据此估计泛化准确率。完整输入和候选见 `evidence/phase-2.2/synthetic-comparison.json`。

### 修复与测试

选择标准库正则按连续汉字和 ASCII 字母数字（支持下划线标识符）分段，每段汉字生成全部单字与相邻二元组，标点、空白及中英文边界阻断二元组。沿用 NFKC 和小写归一。查询与块文本共用同一个 `tokenize()`，保留原 `content_tokens()` 按 `STOP_WORDS`、`STOP_CHARS` 排除纯停用词词项的职责，以及原有 BM25 查询侧单字权重 0.3。二元组中只要包含非停用字就保留，可能增加噪声，后续应结合更大语料评估。版本由 `tokenizer-2` 更新为 `tokenizer-3`，旧缓存键从 `3946b908d866…` 迁移为 `81c2894aed32…`。在旧 JSON 副本上验证实际加载会生成新键并重建。未修改 BM25、别名阈值、元数据过滤、切块或排序权重。

回归名为 `starter/tests/test_tokenizer_retrieval.py`。先运行得到 **9 失败、1 通过**，涵盖中文与不同表述的真实 BM25、英文标点、混合商品名、全角、日期和编号、空文本、词项一致性、别名桥接、零分补齐及旧缓存迁移。修复后最初 9 通过、1 失败，是本次 AI 写错了停用词预期：原 `STOP_CHARS` 含“请”，且“了退”并非全停用词。修正测试期望以反映已有语义后为 10 通过。

第一次全量运行 **157 通过、5 失败**。两项既有切块测试使用 `inventory_marker` 等带下划线的标识符，新分词错误拆开了它们。改为把下划线连接的英文数字标识符视作一个词，保留已有能力。两个新真实检索用例被旧 session 夹具的固定 `Retriever.search` 污染，改变夹具作用域并用 `pytest.MonkeyPatch.context()` 在每个用例结束时恢复真实方法。夹具隔离联合测试 29 通过。另一个评测器自测遇到此前 P1.2 见过的 WinError 10054，保留首次全量输出。最终全量重跑 **162 通过、0 失败，另有 36 个子测试通过、1 条既有 Starlette 警告**。上述错误和更正的原始输出保存在 `evidence/phase-2.2/pytest-red.txt`、`pytest-green-initial.txt`、`pytest-full-first.txt`、`pytest-fixture-isolation.txt`、`pytest-full.txt`。

### 公开评测与别名

官方重建后检查实际 35 文档 / 186 块，逐项比较文档元数据、正文和块内容与 P2.1 一致。真实 HTTP 全量公开评测从 **16/22 到 22/22**，指标 6/6、检索 15/15、Health 1/1。原先 9 题均保持通过。R06 从零分补齐变为 KB-001 正分第 1。每题 top-5 金标位置、分数、是否补齐以及七道重点题各金标文档最高分片段的直接词项分数记录在 `evidence/phase-2.2/P2.2.md` 和 JSON。

R01 的 KB-013#2 通过“外卖”“订单”“退款”等共享词从直接 BM25 零分变为约 18.14，经现有文档先验后最终约 24.49，出现在 top-5 第 2。R04 的中文“三文鱼”现在触发 `AliasTable.mentions()`，英文 `salmon` 是 `distinctive_tokens()` 的独占词，`strict_mentions()` 为相关邮件片段补充中文规范词，`_concept_scores()` 加入别名匹配。共享 `poke` 不属于独占词，单独输入不会触发商品概念。见 `evidence/phase-2.2/alias-comparison.json`。

留下的独立别名缺陷是查询侧 `mentions()` 直接做子串匹配。最小复现 `as soon as possible` 被识别为 Arigato Sando、Super Souper，`the supervisor asked` 被识别为 Arigato Sando，虽然普通英文并未提及门店。`strict_mentions()` 对这两个例子没有误命中。单字及二元组改变的重叠比例还可能使简称误扩展或漏扩展，需另选不依赖公开题目的样本验证。本阶段不调整别名阈值或权重。

### 本轮 AI 用法

用户指定采用固定语料、先对比四种分词并红绿验证。Codex 编写实验、修复、运行测试并记录结果。实际发生的 AI 错误包括误写停用词测试预期、初版分词拆开既有英文下划线标记，以及新集成测试受到旧全局 mock 污染。这些均依据真实失败输出修正。没有记录显示用户亲自运行本轮实验。

修复提交为 `39fb89091d12a56e23f17166863a987ce4adc699`。

## P3 · 查询侧英文别名边界

**现象和假设**。P2.2 实测“the supervisor asked as soon as possible”误识别为门店，怀疑别名使用子串匹配，且普通英文单词与短门店简称存在歧义。

**实验与根因**。构造 Harbor Cafe/HC、Amber Store/AS 和海虾 poke、鸡肉 poke 的临时别名表，原始 `aliases.py:57` 在普通英文里错误返回 Amber Store。两项回归首次 1 失败、1 通过。真实 BM25 测试同时覆盖合法 HC、单独 AS、中文简称、共享 poke 以及 shrimp 英文邮件。

**修复与绿测**。英文别名按字母数字边界匹配，至多两字符的简称出现在较长查询时要求原文大写，独立查询允许匹配。中文不完整匹配必须至少有一个长度不小于二的共享词项。边界规则是对短英文歧义的工程假设，可能漏掉嵌在英文句子中全小写的门店简称。`test_alias_reliability.py` 与分词集成回归 12 通过，包含原始失败复现。原始输出分别为 1 failed/1 passed 和 12 passed，完整命令为 `python -m pytest -p no:cacheprovider -q starter/tests/test_alias_reliability.py starter/tests/test_tokenizer_retrieval.py`。

## P3 · 非有限金额与非法数量

**现象和根因**。P1.1 的探针发现 `parse_amount("Infinity")` 和 `parse_qty("Infinity")` 抛出 `OverflowError`，而 `parse_qty("1.9")` 静默得到 1。原 `cleaning.py:64/76` 直接将 Decimal 转整数，只捕获 InvalidOperation 和 ValueError。

**假设和验证**。KB-001 要求金额可解析、数量为整数。非有限值及非整数数量无法作为有限交易金额或整数数量，按现有坏金额和无效数量路径剔除。允许数值等于整数的 `2.0`，不截断 `1.1`。回归首次报 OverflowError，修复后 `test_non_finite_and_fractional_values_are_rejected` 通过，覆盖正负 Infinity、NaN、sNaN、正负小数和整数写法。执行命令 `python -m pytest -p no:cacheprovider -q starter/tests/test_cleaning_boundaries.py`，红测见 `evidence/phase-3/cleaning-red.txt`，针对该用例绿测 1 passed。

## P3 · 零金额分类与 Health 数量

**现象、假设与根因**。KB-001 的销售行定义为金额大于零、退款行定义为金额小于零，清洗剔除步骤没有明确要求剔除零金额。API 将 `valid_sales_rows` 定义为销售行加退款行。此前清洗报告将非退款的零金额行计为销售，Health 对所有清洗行计数。合成测试的正、负、零三行报告销售 2，Health 返回 3，业务口径期望均为销售 1、退款 1、有效行 2。

**选择和验证**。保留零金额明细供追溯，单独报告 `kept_zero_rows`。Health 只计非零行，指标的零金额贡献仍为零。这是对手册未明确清洗保留规则的假设。两项回归修复前 2 失败，修复后与清洗、指标用例合计 19 通过。执行 `python -m pytest -p no:cacheprovider -q starter/tests/test_zero_amount.py starter/tests/test_cleaning_boundaries.py starter/tests/test_cleaning.py starter/tests/test_metrics.py`。原始公开数据无零金额留存行，真实公开数据对照留在最终验收记录。

## P3 · 过滤后 top_k 数量不足

**现象和根因**。合成 4 块索引，旧版制度因现行日期被过滤，`Service.retrieve(top_k=4)` 只返回 3 条，违背索引块足够时恰好返回 top_k 的契约。原 `retriever.search` 的补齐只在 eligible 集合内执行。

**假设与实验**。旧版制度不应冒充现行制度，但公开 API 有返回数量义务。合成 corpus 中还包含现行版本、旧版本、门店范围和周报，真实搜索验证历史查询、固定日期、门店过滤、零分查询、不同 top_k 与排序。两项测试修复前 1 失败、1 通过，实际 3 对期望 4。

**修复与验证**。内部 `search` 默认保持过滤边界。仅 `Service.retrieve` 请求公开补齐，当 eligible 块不够时把被过滤的索引片段作为零分补齐，响应增加 `padded=true, eligible=false` 标志，供调用者识别。已选中的非补齐候选仍按原分数排序，补齐不进入内部 `SearchResult.ranked`。返回结果均带这两个布尔标志。测试经真实 FastAPI TestClient 调用，并与原 API 测试合计 19 通过。红测为 `test_public_api_fills_after_filter_without_admitting_padding_as_evidence`，执行 `python -m pytest -p no:cacheprovider -q starter/tests/test_retrieval_contract.py starter/tests/test_api.py`。不同业务消费方应检查补齐及适用标志，不能把零分补齐当作现行有效依据。

## P3 · 替换数据及语料的真实服务实验

用临时目录构造 2 家新门店、2 种新商品、不同订单和金额，包含重复明细、多商品订单、跨日退款、零金额及日期、金额、数量、外键脏值。人工计算的 8 月 1–4 日净额 31 元、退款 15 元、有效订单 2、客单价 15.50、销量 3。官方 `python -m kbqa.rebuild` 生成临时清洗库与索引，再通过真实 Uvicorn HTTP 检查四个接口，Health 为 4 行销售及退款，逐日净额为 38、0、−15、8。临时知识库含自定义别名、现行与旧制度、Markdown、GB18030 TXT 和 HTML。验证现行与历史查询后停止服务，修改、新增和删除文件，重新执行重建与启动，检索只见更新后的语料。`starter/tests/test_replacement_integration.py::test_replacement_corpus_rebuild_and_live_api` 实跑 1 通过。此样本是人工构造的端到端检查，不能代表招聘方第二套语料的覆盖程度。

## P3 · 提交映射

P2.1 四个独立修复依次为 `e5d584b`（缓存）、`a13c27d`（格式和编号）、`a7bca4a`（全部块）、`a17ca8c`（Health）。P3 英文别名修复 `b22a7ab`、非有限金额及数量修复 `3bf7b8a`、零金额分类修复 `963fd37`、过滤不足时公开检索补齐修复 `e4a7ba7`。

## 第一轮干净环境交付核验

对提交 `c612d6b` 创建本地独立克隆，使用 Python 3.12.10 新建虚拟环境并安装 `starter/requirements.txt`，包源安装成功，FastAPI 0.165.2、Uvicorn 0.56.0、httpx 0.29.0、pytest 9.2.0。没有配置模型 Key。克隆内执行 `python -m kbqa.rebuild`，获得有效销售及退款 18,168 行、35 篇索引文档、186 块。通过真实 Uvicorn HTTP 运行完整公开评测，指标 6/6、检索 15/15、Health 1/1，总分 22/22。

Python 3.12.10 环境完整 Pytest 连跑两次，结果均为 169 passed、1 failed、36 subtests passed。失败项是官方 `eval/tests/test_run_eval.py::TestAdversarialResponses::test_huge_response_body`，其独立假服务返回 WinError 10054，断言要求错误文本包含 MB。单独运行同样失败。改用新建的 Python 3.12.12 虚拟环境，相同单项 1 passed，完整测试 **170 passed、0 failed、36 subtests passed、1 条 Starlette 弃用警告**。评测器及测试源码没有修改。当前证据只能确认两次 Python 3.12.10 环境出现连接重置、另一个 Python 环境通过，尚不能确定是 Python 补丁版本本身导致。依赖未锁定，干净安装可能取得不同版本。

对照官方原始提交 `3af4d5c` 执行 `git diff 3af4d5c HEAD --exit-code -- eval data knowledge_base`，已跟踪内容一致。人工替换语料和完整测试入口均已随 `starter/tests/` 提交。

### P2.1 修复前测试证据索引

以下名称和计数直接摘自当时的失败输出，运行入口均为 `python -m pytest -p no:cacheprovider -q` 加对应路径。原始缺陷版本与修复提交在 Git 历史中可见。

| 缺陷 | 修复前失败的测试 | 修复前 / 修复后 |
|---|---|---|
| 缓存 `e5d584b` | `test_cache_tracks_document_edits_additions_and_deletions`、`test_cache_key_uses_relative_paths_and_sorted_inputs`、`test_missing_and_damaged_cache_is_rebuilt[null]`、`[[]]`、`test_official_rebuild_uses_replacement_corpus` | 5 failed、3 passed / 8 passed |
| 加载 `a13c27d` | `test_loads_markdown_utf8_gb18030_and_visible_html`、`test_filename_is_authoritative_and_unnumbered_file_excluded` | 2 failed / 与前置测试合计 10 passed |
| 块覆盖 `a7bca4a` | `test_index_keeps_all_chunker_output`、`test_persisted_index_retains_every_section_after_reload` | 2 failed / 与前置测试合计 12 passed |
| Health `a17ca8c` | `test_health_counts_docs_with_chunks_not_files_or_metadata` | 1 failed / 与前置测试合计 13 passed |

### 面试阅读顺序

1. 从 `starter/kbqa/server.py` 和 `service.py` 理解四个接口到业务实现的路径。
2. 读 `cleaning.py:clean_rows` 和 `tools.py:query_metrics/daily_metrics`，说明七字段去重、退款日期、订单计数和空日期。
3. 读 `loader.py`、`chunker.py`、`index.py:content_key/build_index/load_index`，说明格式、全部块和换语料时缓存如何失效。
4. 读 `tokenizer.py`、`aliases.py:mentions/strict_mentions`、`retriever.py:search`，解释中文词项、英文简称歧义、过滤和公开 API 零分补齐。
5. 从本日志 P1.1 的真实订单样本、P1.2 的同库独立核算、P2.1 的 25→32→35 文档和 35→186 块、P2.2 的红绿结果讲定位过程，再说明 P3 替换语料与环境限制。

## 提交前锁定依赖与干净验证

基于先前通过测试的 Windows Python 3.12.12 环境，核对 FastAPI、Uvicorn、httpx、pytest 的安装元数据依赖链，将直接和传递依赖版本写入 `starter/requirements.txt`。`colorama` 由 pytest 在 Windows 需要，使用 `sys_platform == "win32"` 条件。README 两套安装命令使用此文件。旧 `starter/.cache/index.json` 是官方原始提交中的可重建旧缓存，当前代码使用 `VAR_DIR/index.json`，从当前版本移除，历史保留。

提交 `f387924` 的新本地克隆使用全新 Python 3.12.12 虚拟环境，按 README 安装锁定文件，`pip check` 返回 `No broken requirements found`。按 README 的 Windows 重建命令执行，得到 18,168 行、35 文档、186 块。全量 Pytest `170 passed, 1 warning, 36 subtests passed in 69.32s`。真实 Uvicorn 和官方脚本评测 `22.00 / 22.00`，指标 6/6、检索 15/15、Health 1/1。精简可访问证据位于 `evidence/pre-submit/`。提交 `f387924` 之后的变更仅补充此次验证文档和证据。

Python 3.12.10 两次出现官方评测器大响应自测 WinError 10054 的原始记录保留在 `evidence/phase-3/clean-pytest-first.txt`、`clean-pytest-retry.txt`，Python 版本本身是否为原因没有得到确认。通过 Git 对照初始提交，`eval/`、`data/`、`knowledge_base/` 已跟踪内容一致。检查当前跟踪文件，没有虚拟环境、运行缓存或常见凭据格式的匹配。模式扫描不能保证发现所有类型的凭据。

## AI 用法

用户明确授权 P1.1，指定 KB-001 为核算依据、要求先红后绿，并告知 ChatGPT 已独立核对 API 契约、KB-001、`cleaning.py` 和 `tools.py`。Codex 编写并执行独立核算和回归测试，做最小修复、重建、实跑公开评测并记录结果。没有记录显示用户亲自运行了本轮实验。按订单号误删的假设经逐行比对得到验证，本轮没有记录到被实验推翻的 AI 业务诊断或错误修复。

P1.2 由用户验收 P1.1、明确指标口径和零金额处理边界并授权实施。Codex 独立核算、编写红绿回归、修复 SQL、检查调用者和运行评测。本轮没有记录到被实验推翻的 AI 业务诊断或错误修复。

P3 中用户批准合并别名可靠性、接口契约和交付核验，指定受保护目录和逐缺陷提交边界。Codex 设计并运行测试、实现修复、创建本地提交和执行干净克隆验证。没有证据表明用户亲自运行这些实验。此前 P2.2 曾写错停用词预期、拆开下划线标识符并遗漏夹具污染，已经在 P2.2 节按实际红绿结果记录。

## 第二轮 · 门店别名与元数据适用范围

**现象与复现。** 将知识库复制到 pytest 临时目录，在别名表为 S04 增加“三明治店”，新增正文不含门店名、头部仅声明 `stores: [S04]` 的营业通知，真实 BM25 检索“ 三明治店周五开到几点”（实际查询无前导空格）。修复前目标未进前五，红测 `evidence/round-2/store-red.txt`：1 failed。原知识库未修改。

**假设和验证。** 别名能识别为门店，但片段索引只使用正文词项，头部适用门店未参与召回；查询侧也未将明确门店别名传入适用范围过滤。第一次只给索引添加门店词项后目标仍未进入前五，说明光有词项不足以保证排序；随后让唯一明确命中的门店参与范围筛选，并仅对明确声明适用门店的文档应用既有门店加权，目标进入前五。这里调整加权系数为 1.5；它是启发式排序而非正确性的证明。

**修复与测试。** 对显式声明的门店编号及其规范名建立词项，更新索引版本以重建旧缓存；查询存在唯一明确门店时应用门店范围过滤，避免将模糊商品匹配当作门店。另用 S18/S19 和新别名构造范围对照。`python -m pytest -p no:cacheprovider -q starter/tests/test_round2_store.py starter/tests/test_retrieval_contract.py`：4 passed，输出 `evidence/round-2/store-green.txt`。过程中误指定不存在的 `test_aliases.py`，pytest 报找不到文件、未运行测试，随后改为实际存在的文件重新执行。

## 第二轮 · 按历史查询时间选择制度版本

**复现。** 将知识库复制到 pytest 临时目录，把退款 v2 标记为被人工新增的 v3 取代（新版本于 2026-08-01 生效）；通过真实 FastAPI `/api/retrieve` 分别查询 2026 年 5 月退款、6 月储值、今年 7 月退款。修复前首个查询返回新版本、目标旧版未进入有效前五，`evidence/round-2/history-red.txt`：1 failed。原知识库未修改。

**根因。** 公开接口直接调用检索器，未将问句时间传入 `as_of`，因此使用系统日判断是否已被取代；同时无明确时点的历史关键词机制会放宽时间过滤，并不能保证命中所问时间有效的版本。

**修复。** 公开入口复用已有 `parse_time`：识别到时间窗口时，把其 `as_of` 传入检索，按该时点的生效起点及后继版本生效日期过滤，并关闭不限定时点的旧版宽松模式。无时间窗口时保留原有“以前/旧版”行为。现有解析器将过去的月份或区间末日作为时点；月内发生换版时这不代表整个月只有一个版本，是本实现的明确限制，不应把月末结果推广到月初。

**验证。** 原语料复制与新增版本覆盖三种反馈问题，另用三代人工制度检查取代日前一天、当天和后续月份；加上已有检索契约测试，`python -m pytest -p no:cacheprovider -q starter/tests/test_round2_history.py starter/tests/test_retrieval_contract.py` 为 4 passed，见 `evidence/round-2/history-green.txt`。过滤后仅作为数量补齐的非适用片段不能当作历史有效证据。

### 第二轮提交与整体回归

门店别名修复提交 be1b974；历史时间版本筛选修复提交 4d0e585。官方重建得到 18,168 条销售和退款、35 篇文档、186 个片段；真实 HTTP 公开评测 22/22（指标 6/6、检索 15/15、Health 1/1），报告见 evidence/round-2/public/。招聘方第三套数据及 42 道题没有提供，无法本地声称复测分数。

Python 3.12.10 全量测试得到 173 passed、1 failed、36 subtests passed；新建 Python 3.12.12 环境按锁定依赖安装后首次全量同样得到 173 passed、1 failed、36 subtests passed。失败均为官方评测器 test_huge_response_body 遇到 WinError 10054，未包含预期的 MB；单项复跑 1 passed，随后 Python 3.12.12 完整复跑 174 passed、36 subtests passed、1 warning。原始输出分别见 evidence/round-2/pytest-full.txt、pytest-31212.txt、pytest-huge-retry.txt、pytest-31212-retry.txt。两种 Python 环境均出现过连接重置，原因未确认。

LEARNING.md 根据真实协作和第一轮已有记录起草，AI 的错误明确归属于 AI；第一人称学习感受由用户在对外提交前核对。反馈用例在临时目录构造，eval/、data/、knowledge_base/ 的已跟踪内容与第一轮冻结版本一致。
