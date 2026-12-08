"""分词和真实 BM25 检索的回归。"""

from datetime import date
from pathlib import Path
import json
import re

import pytest

from kbqa.index import build_index, load_index
from kbqa.retriever import Retriever
from kbqa.tokenizer import content_tokens, normalise, tokenize


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("退款申请", ["退", "款", "申", "请", "退款", "款申", "申请"]),
        ("牛肉poke", ["牛", "肉", "牛肉", "poke"]),
        ("Salmon,POKE!", ["salmon", "poke"]),
        ("Ｓ０５和２０２６-０９-０１", ["s05", "和", "2026", "09", "01"]),
        ("", []),
        ("甲，乙 丙A丁", ["甲", "乙", "丙", "a", "丁"]),
    ],
)
def test_tokenize_boundaries(text, expected):
    assert tokenize(text) == expected


def test_content_tokens_excludes_only_stop_terms():
    assert content_tokens("的了退款和申请") == ["退", "款", "申", "了退", "退款", "款和", "和申", "申请"]
    assert normalise("Ｓ０２ PＯＫＥ") == "s02 poke"


def test_real_bm25_matches_chinese_paraphrase_and_zero_score(tmp_path):
    (tmp_path / "KB-901_退换.md").write_text(
        "## 门店流程\n商品发生质量问题可以办理退货。", encoding="utf-8"
    )
    (tmp_path / "KB-902_培训.md").write_text("## 培训\n新人学习排班流程。", encoding="utf-8")
    idx = build_index(tmp_path)
    retriever = Retriever(idx, date(2026, 9, 1))

    result = retriever.search("质量有问题怎么退货", top_k=2)
    assert result.hits[0].doc_id == "KB-901"
    assert result.hits[0].score > 0
    assert not result.hits[0].padded
    term_scores = idx.score_terms(retriever._weights("质量有问题怎么退货"))
    assert term_scores
    assert "质量" in idx.postings

    unknown = retriever.search("zxqwv987", top_k=2)
    assert all(hit.score == 0 and hit.padded for hit in unknown.hits)
    assert unknown.coverage == 0


def test_mixed_alias_matches_english_document(tmp_path):
    (tmp_path / "KB-903_别名.md").write_text(
        "| 数据库写法 | 常见别名 |\n|---|---|\n"
        "| 海虾poke | shrimp poke、虾仁碗 |\n"
        "| 鸡肉poke | chicken poke |\n", encoding="utf-8"
    )
    (tmp_path / "KB-904_供应.txt").write_text(
        "The shrimp shipment arrived after a cold chain incident.", encoding="utf-8"
    )
    idx = build_index(tmp_path)
    r = Retriever(idx, date(2026, 9, 1))
    assert "海虾poke" in idx.aliases.mentions("海虾供货发生什么")
    assert "海虾poke" in idx.aliases.strict_mentions("The shrimp shipment arrived.")
    assert idx.aliases.distinctive_tokens()["shrimp"] == "海虾poke"
    assert "poke" not in idx.aliases.distinctive_tokens()
    result = r.search("海虾供货发生什么", top_k=2)
    hit = next(hit for hit in result.hits if hit.doc_id == "KB-904")
    assert hit.score > 0 and not hit.padded


def test_old_tokenizer_cache_key_forces_rebuild(tmp_path, monkeypatch):
    (tmp_path / "KB-905_文档.md").write_text("## 条例\n办理采购审批手续。", encoding="utf-8")
    cache = tmp_path / "index.json"
    current = load_index(tmp_path, cache)
    import kbqa.index as index_module
    monkeypatch.setattr(index_module, "TOKENIZER_VERSION", "tokenizer-2")
    old_key = index_module.content_key(tmp_path)
    monkeypatch.undo()
    payload = current.to_json()
    payload["key"] = old_key
    payload["chunks"] = []
    cache.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    migrated = load_index(tmp_path, cache)
    assert migrated.key != old_key
    assert migrated.chunks
    assert "采购" in migrated.postings
