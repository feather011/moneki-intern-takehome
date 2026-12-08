# 经营指标与知识库检索服务

Python 服务从 POS SQLite 重建清洗明细，从知识库生成 BM25 检索索引。第一轮评测使用四个接口，系统日期默认为 2026-09-01。接口契约见 [docs/API_CONTRACT.md](docs/API_CONTRACT.md)，缺陷定位和实验记录见 [DEBUG_LOG.md](DEBUG_LOG.md)，测试输出及阶段快照见 [evidence/README.md](evidence/README.md)。

## 环境

需要 Python 3.12，干净环境验证使用 Python 3.12.12。服务依赖 FastAPI、Uvicorn 和 httpx，测试使用 pytest，直接依赖和必要的传递依赖按验证版本锁定在 `starter/requirements.txt`。安装依赖需要访问已配置的 Python 包源。运行、重建和公开评测只使用本地数据与知识库，无需 API Key 或模型服务。

### Windows PowerShell

以下命令从仓库根目录开始。

```powershell
cd starter
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m kbqa.rebuild
.\.venv\Scripts\python.exe -m uvicorn kbqa.server:app --host 127.0.0.1 --port 8000
```

### Linux 或 macOS

```bash
cd starter
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
make rebuild
make run
```

`make rebuild` 对应 `python -m kbqa.rebuild`。清洗库和索引默认分别放在 `starter/var/clean.db` 和 `starter/var/index.json`。指定其他数据时，在重建及启动进程中设置相同的 `DATA_DIR`、`KB_DIR` 和 `VAR_DIR` 环境变量。也可在 POSIX 环境中用 `make rebuild DATA_DIR=/path/data KB_DIR=/path/kb VAR_DIR=/path/var`。替换数据或知识库后重新执行重建，再启动新服务。索引键根据文档相对路径、内容和算法版本变化，未变化时复用缓存。

服务默认地址为 `http://127.0.0.1:8000`。

| 方法 | 路径 | 主要参数 |
|---|---|---|
| GET | `/api/health` | 无 |
| GET | `/api/metrics/summary` | `start`、`end`，可选 `store_id`、`product_id` |
| GET | `/api/metrics/daily` | 参数与 summary 相同 |
| POST | `/api/retrieve` | JSON `query` 和正整数 `top_k` |

日期使用 `YYYY-MM-DD`，两端包含。检索结果包括契约要求的 `doc_id`、`chunk_id`、`score`、`text`，以及 `padded` 和 `eligible` 标记。`padded=true` 表示凑足返回条数，`eligible=false` 表示该片段被版本或适用范围过滤后，仅为满足公开接口条数补入，不应作为现行依据。内部问答的候选不会将补齐结果作为证据。

## 测试与公开评测

启动服务后，在另一个终端从仓库根目录执行。Windows 使用以下命令。

```powershell
.\starter\.venv\Scripts\python.exe -m pytest -p no:cacheprovider -q
.\starter\.venv\Scripts\python.exe eval/run_eval.py --base-url http://127.0.0.1:8000 --questions eval/public_questions.jsonl --out reports
```

Linux 或 macOS 将上面 Python 路径替换为 `starter/.venv/bin/python`。报告写入 `reports/report.json` 和 `reports/report.md`。评测脚本退出成功表示报告写出，成绩应查看报告内容。

## 主要处理和业务假设

- 清洗按 KB-001 规范化，七字段完全相同才去重。净额计入退款，订单按正金额订单号去重，退款按自身日期归属。
- 非有限金额及数量、非整数数量按无法解析数据处理。`2.0` 作为整数 2 接受。
- KB-001 未明确要求删除零金额明细，因此保留其供追溯，但它既非销售也非退款，不计入 Health 的有效销售及退款行数，也不贡献订单与销量。
- 加载 Markdown、TXT、HTML，文件名开头的编号作为文档编号。索引保存全部片段，并用知识库内容校验缓存。
- 中文按单字与相邻双字词建立词项，英文及数字保留词边界。查询侧短英文简称在较长句子中要求大写，单独输入简称可匹配。小写简称嵌在英文句子中可能漏识别。
- 检索采用词法匹配和别名扩展。零分补齐保证接口条数，无法作为相关性证据。旧版本、适用范围、估算文档需要根据返回标记和业务语境检查。`/api/chat` 等其他接口不属于本轮评测范围。

本地公开题库和人工替换语料的验证覆盖有限，新的问题表述、别名和文档组合仍可能改变检索效果。
