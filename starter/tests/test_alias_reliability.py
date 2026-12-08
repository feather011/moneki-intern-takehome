from datetime import date

from kbqa.index import build_index
from kbqa.retriever import Retriever


def test_alias_boundaries_and_short_names(tmp_path):
    (tmp_path / "KB-901_别名.md").write_text(
        "| 数据库写法 | 常见别名 |\n|---|---|\n"
        "| Harbor Cafe | HC、海港店 |\n"
        "| Amber Store | AS、琥珀店 |\n"
        "| 海虾poke | shrimp poke、虾仁碗 |\n"
        "| 鸡肉poke | chicken poke |\n", encoding="utf-8")
    (tmp_path / "KB-902_邮件.txt").write_text(
        "The shrimp shipment arrives today.", encoding="utf-8")
    index = build_index(tmp_path)
    aliases = index.aliases
    assert aliases.mentions("the supervisor asked as soon as possible") == []
    assert aliases.mentions("HC门店几点开门") == ["Harbor Cafe"]
    assert aliases.mentions("AS") == ["Amber Store"]
    assert aliases.mentions("HC") == ["Harbor Cafe"]
    assert aliases.mentions("海港店") == ["Harbor Cafe"]
    assert "海虾poke" in aliases.mentions("海虾断供")
    assert aliases.mentions("poke") == []
    assert "鸡肉poke" not in aliases.mentions("海虾断供")
    assert "poke" not in aliases.distinctive_tokens()
    assert aliases.strict_mentions("The shrimp shipment") == ["海虾poke"]
    hit = Retriever(index, date(2026, 9, 1)).search("海虾断供", top_k=2)
    assert any(h.doc_id == "KB-902" and h.score > 0 for h in hit.hits)


def test_partial_chinese_single_character_is_not_concept(tmp_path):
    (tmp_path / "KB-901_别名.md").write_text(
        "| 数据库写法 | 常见别名 |\n|---|---|\n"
        "| 山芋 | 薯球 |\n| 鸡蛋饭 | 蛋饭 |\n", encoding="utf-8")
    aliases = build_index(tmp_path).aliases
    assert aliases.mentions("山里风景好") == []
    assert aliases.mentions("蛋糕订单") == []
    assert "鸡蛋饭" in aliases.mentions("蛋饭售罄")
