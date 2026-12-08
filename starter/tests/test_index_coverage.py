"""切块结果完整进入索引，并在磁盘往返后保持一致。"""

from kbqa.chunker import chunk_documents
from kbqa.index import build_index, load_index
from kbqa.loader import load_knowledge_base


def test_index_keeps_all_chunker_output(tmp_path):
    (tmp_path / "KB-731_指南.md").write_text(
        "## 库存\ninventory_marker 冷藏。\n\n"
        "## 付款\npayment_marker 收银。\n\n"
        "## 招聘\nhiring_marker 面试。\n",
        encoding="utf-8",
    )
    (tmp_path / "KB-732_制度.md").write_text("## 报销\nexpense_marker 办理。", encoding="utf-8")
    documents, _ = load_knowledge_base(tmp_path)
    expected = chunk_documents(documents)
    index = build_index(tmp_path)

    assert len(expected) == 4
    assert index.chunks == expected
    assert len({chunk.chunk_id for chunk in index.chunks}) == len(index.chunks)
    for term, doc_id in (("inventory_marker", "KB-731#1"), ("hiring_marker", "KB-731#3")):
        positions = index.score_terms({term: 1.0})
        assert [index.chunks[pos].chunk_id for pos in positions] == [doc_id]


def test_persisted_index_retains_every_section_after_reload(tmp_path):
    kb = tmp_path / "kb"
    kb.mkdir()
    (kb / "KB-731_指南.md").write_text(
        "## 领用\nfirst_topic 如何领用。\n\n## 归还\nlast_topic 如何归还。\n",
        encoding="utf-8",
    )
    cache = tmp_path / "index.json"
    built = load_index(kb, cache)
    reloaded = load_index(kb, cache)

    assert [chunk.chunk_id for chunk in reloaded.chunks] == ["KB-731#1", "KB-731#2"]
    assert reloaded.to_json() == built.to_json()
    assert reloaded.postings == built.postings
    assert reloaded.score_terms({"first_topic": 1.0}) == built.score_terms({"first_topic": 1.0})
    assert reloaded.score_terms({"first_topic": 1.0})
