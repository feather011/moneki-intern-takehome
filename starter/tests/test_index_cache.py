"""索引缓存的输入身份、命中及恢复。"""

import json
from pathlib import Path
import shutil

import pytest

from kbqa import config, rebuild
from kbqa.index import content_key, load_index


def test_cache_tracks_document_edits_additions_and_deletions(tmp_path):
    kb = tmp_path / "kb"
    kb.mkdir()
    doc = kb / "KB-701_手册.md"
    doc.write_text("旧版内容", encoding="utf-8")
    cache = tmp_path / "cache.json"
    initial = load_index(kb, cache)
    assert initial.texts == {"KB-701": "旧版内容"}

    extra = kb / "KB-702_通知.md"
    extra.write_text("新增通知", encoding="utf-8")
    added = load_index(kb, cache)
    doc.write_text("新版内容", encoding="utf-8")
    edited = load_index(kb, cache)
    extra.unlink()
    deleted = load_index(kb, cache)

    assert added.texts == {"KB-701": "旧版内容", "KB-702": "新增通知"}
    assert edited.texts == {"KB-701": "新版内容", "KB-702": "新增通知"}
    assert deleted.texts == {"KB-701": "新版内容"}
    assert len({initial.key, added.key, edited.key, deleted.key}) == 4


def test_cache_key_uses_relative_paths_and_sorted_inputs(tmp_path):
    original = tmp_path / "old"
    subdir = original / "subdir"
    subdir.mkdir(parents=True)
    (original / "KB-701_a.md").write_text("甲", encoding="utf-8")
    doc = subdir / "KB-702_b.md"
    doc.write_text("乙", encoding="utf-8")
    (original / "README.md").write_text("说明一", encoding="utf-8")

    # 交换创建顺序、移动整个目录，且修改不入库的说明文件。
    moved = tmp_path / "new"
    (moved / "subdir").mkdir(parents=True)
    shutil.copyfile(doc, moved / "subdir" / doc.name)
    shutil.copyfile(original / "KB-701_a.md", moved / "KB-701_a.md")
    (moved / "README.md").write_text("说明二", encoding="utf-8")
    assert content_key(original) == content_key(moved)
    assert content_key(moved) == content_key(moved)

    (moved / "subdir" / doc.name).rename(moved / doc.name)
    assert content_key(original) != content_key(moved)


@pytest.mark.parametrize("damaged", [b"{", b"\xff", b"null", b"[]"])
def test_missing_and_damaged_cache_is_rebuilt(tmp_path, damaged):
    (tmp_path / "KB-701_a.md").write_text("正文", encoding="utf-8")
    cache = tmp_path / "index.json"
    expected = load_index(tmp_path, cache).to_json()
    cache.write_bytes(damaged)

    assert load_index(tmp_path, cache).to_json() == expected
    assert json.loads(cache.read_text(encoding="utf-8")) == expected


def test_unchanged_corpus_reuses_disk_cache(tmp_path, monkeypatch):
    (tmp_path / "KB-701_a.md").write_text("正文", encoding="utf-8")
    cache = tmp_path / "index.json"
    expected = load_index(tmp_path, cache).to_json()

    def fail_build(kb_dir):
        pytest.fail(f"意外重建已命中的缓存：{kb_dir}")

    monkeypatch.setattr("kbqa.index.build_index", fail_build)
    assert load_index(tmp_path, cache).to_json() == expected


def test_official_rebuild_uses_replacement_corpus(tmp_path, monkeypatch):
    # 原实现也只可在临时路径落盘。修复后 VAR_DIR 本身就能隔离缓存。
    monkeypatch.setattr(config, "PROJECT_DIR", tmp_path)
    monkeypatch.setenv("DATA_DIR", str(Path(__file__).resolve().parents[2] / "data"))
    monkeypatch.setenv("VAR_DIR", str(tmp_path / "var"))
    for suffix, doc_id, body in (("original", "KB-701", "旧语料"), ("replacement", "KB-702", "新语料")):
        kb = tmp_path / suffix
        kb.mkdir()
        (kb / f"{doc_id}_文件.md").write_text(body, encoding="utf-8")
        monkeypatch.setenv("KB_DIR", str(kb))
        assert rebuild.main() == 0
        cache = json.loads(config.load_settings().index_path.read_text(encoding="utf-8"))
        assert cache["texts"] == {doc_id: body}
    assert config.load_settings().index_path == tmp_path / "var" / "index.json"
