from pathlib import Path
import shutil
from datetime import date
from kbqa.index import build_index
from kbqa.retriever import Retriever

ROOT = Path(__file__).resolve().parents[2]

def test_store_alias_matches_metadata_only_scope(tmp_path):
    kb = tmp_path / 'kb'
    shutil.copytree(ROOT / 'knowledge_base', kb)
    aliases = kb / 'handbook' / 'KB-003_商品与门店别名词典.md'
    aliases.write_text(aliases.read_text(encoding='utf-8').replace('阿里嘎多、AS', '阿里嘎多、AS、三明治店'), encoding='utf-8')
    (kb / 'notices' / 'KB-901_营业调整.md').write_text('---\ndoc_id: KB-901\ntitle: 营业调整通知\nstores: [S04]\neffective_from: 2026-08-22\n---\n周五、周六营业至 22:00。\n', encoding='utf-8')
    retriever = Retriever(build_index(kb), date(2026, 9, 1))
    result = retriever.search('三明治店周五开到几点', top_k=5)
    assert any(hit.doc_id == 'KB-901' and hit.score > 0 and not hit.padded for hit in result.hits), [(h.doc_id, h.score, h.padded) for h in result.hits]

def test_unrelated_scoped_store_not_used_for_explicit_alias(tmp_path):
    kb = tmp_path / 'kb'
    kb.mkdir()
    (kb / 'KB-930_别名.md').write_text('---\ntitle: 别名\n---\n| 数据库写法 | 门店编号 | 常见别名 |\n|---|---|---|\n| 青松咖啡 | S18 | 松树店 |\n| 红叶咖啡 | S19 | 枫叶店 |\n', encoding='utf-8')
    for number, store in [(931, 'S18'), (932, 'S19')]:
        (kb / f'KB-{number}_通知.md').write_text(f'---\ntitle: 门店营业通知\nstores: [{store}]\n---\n周六营业到晚上九点。', encoding='utf-8')
    r = Retriever(build_index(kb), date(2026, 9, 1))
    hits = r.search('松树店周六营业到几点', top_k=2).hits
    assert any(h.doc_id == 'KB-931' and h.score > 0 and not h.padded for h in hits)
    assert all(h.doc_id != 'KB-932' for h in hits)
