"""Health 通过 HTTP 报告实际进入索引的文档和片段。"""

from pathlib import Path

from fastapi.testclient import TestClient

from kbqa import server
from kbqa.service import Service


def test_health_counts_docs_with_chunks_not_files_or_metadata(tmp_path, monkeypatch):
    kb = tmp_path / "kb"
    kb.mkdir()
    (kb / "README.md").write_text("目录说明", encoding="utf-8")
    (kb / "KB-743_不支持.csv").write_text("非支持格式", encoding="utf-8")
    (kb / "KB-741_多节.md").write_text("## 第一节\n正文甲\n\n## 第二节\n正文乙", encoding="utf-8")
    (kb / "KB-742_空文档.md").write_text("", encoding="utf-8")
    monkeypatch.setenv("DATA_DIR", str(Path(__file__).resolve().parents[2] / "data"))
    monkeypatch.setenv("KB_DIR", str(kb))
    monkeypatch.setenv("VAR_DIR", str(tmp_path / "var"))
    service = Service()
    monkeypatch.setattr(server, "_service", service)

    assert len(list(kb.iterdir())) == 4
    assert service.index.texts["KB-742"] == ""
    # 现有切块器会以标题为已编号的空文档兜底，确实有片段才计入 Health。
    assert [chunk.chunk_id for chunk in service.index.chunks] == ["KB-741#1", "KB-741#2", "KB-742#1"]
    service.index.docs_meta["KB-744"] = {"title": "仅有元数据，无索引片段"}
    assert len(service.index.docs_meta) == 3

    with TestClient(server.app) as client:
        response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["kb_docs"] == 2
    assert response.json()["kb_chunks"] == 3
