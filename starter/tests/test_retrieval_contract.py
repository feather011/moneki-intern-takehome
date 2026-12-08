from datetime import date
from pathlib import Path

import pytest

from kbqa.config import load_settings
from kbqa.index import build_index
from kbqa.retriever import Retriever
from kbqa.service import Service


@pytest.fixture
def corpus(tmp_path):
    kb = tmp_path / "kb"
    kb.mkdir()
    (kb / "KB-911_旧版.md").write_text(
        "---\ndoc_id: KB-911\ntitle: 配送制度旧版\nstatus: 已废止\n"
        "effective_from: 2025-01-01\nsuperseded_by: KB-912\n---\n## 旧规定\n配送制度旧版三天。", encoding="utf-8")
    (kb / "KB-912_新版.md").write_text(
        "---\ndoc_id: KB-912\ntitle: 配送制度新版\nstatus: 现行\n"
        "effective_from: 2026-01-01\n---\n## 新规定\n配送制度新版一天。", encoding="utf-8")
    (kb / "KB-913_门店.md").write_text(
        "---\ndoc_id: KB-913\ntitle: S09门店制度\nstores: [S09]\n---\n## 门店\n特殊排班流程。", encoding="utf-8")
    (kb / "KB-914_周报.md").write_text(
        "---\ndoc_id: KB-914\ntitle: 店长周报\ntype: 周报\n---\n## 估算\n配送估算数字。", encoding="utf-8")
    return kb


def test_search_version_store_and_topk(corpus):
    index = build_index(corpus)
    r = Retriever(index, date(2026, 9, 1))
    current = r.search("配送制度", top_k=2)
    assert current.hits[0].doc_id == "KB-912"
    assert "KB-911" not in [h.doc_id for h in current.ranked]
    historic = r.search("以前配送制度", top_k=2, historical=True)
    assert any(h.doc_id == "KB-911" for h in historic.ranked)
    assert r._eligible("KB-911", date(2025, 12, 31), None) is None
    assert r._eligible("KB-912", date(2025, 12, 31), None) is not None
    assert r._eligible("KB-913", date(2026, 9, 1), "S08") is not None
    assert r._eligible("KB-913", date(2026, 9, 1), "S09") is None
    assert index.docs_meta["KB-914"]["estimates_only"] is True
    for count in (1, 2, 3):
        result = r.search("zxqwv912", top_k=count)
        assert len(result.hits) == count
        assert all(h.padded and h.score == 0 for h in result.hits)
        assert result.ranked == []
        assert [h.score for h in result.hits] == sorted((h.score for h in result.hits), reverse=True)


def test_public_api_fills_after_filter_without_admitting_padding_as_evidence(corpus, monkeypatch, tmp_path):
    monkeypatch.setenv("DATA_DIR", str(Path(__file__).resolve().parents[2] / "data"))
    monkeypatch.setenv("KB_DIR", str(corpus))
    monkeypatch.setenv("VAR_DIR", str(tmp_path / "var"))
    service = Service()
    index = service.index
    assert len(index.chunks) >= 4
    from fastapi.testclient import TestClient
    from kbqa import server

    monkeypatch.setattr(server, "_service", service)
    with TestClient(server.app) as client:
        response = client.post("/api/retrieve", json={"query": "配送制度", "top_k": len(index.chunks)})
    assert response.status_code == 200
    result = response.json()
    assert len(result["results"]) == len(index.chunks)
    assert any(not item["eligible"] and item["padded"] and item["score"] == 0
               for item in result["results"])
    assert [h["score"] for h in result["results"]] == sorted((h["score"] for h in result["results"]), reverse=True)
    internal = service.retriever.search("配送制度", top_k=len(index.chunks))
    assert all(h.doc_id != "KB-911" for h in internal.hits)
    assert all(not h.padded for h in internal.ranked)
    assert len(service.retrieve("配送制度", top_k=len(index.chunks) + 10)["results"]) == len(index.chunks)
