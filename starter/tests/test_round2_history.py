from datetime import date
from pathlib import Path
import shutil
from fastapi.testclient import TestClient
from kbqa import server
from kbqa.service import Service

ROOT = Path(__file__).resolve().parents[2]

def test_public_retrieve_resolves_historical_version(tmp_path, monkeypatch):
    kb = tmp_path / 'kb'
    shutil.copytree(ROOT / 'knowledge_base', kb)
    newer = kb / 'policies' / 'KB-013_退款政策_v2.md'
    newer.write_text(newer.read_text(encoding='utf-8').replace('status: 现行', 'status: 已废止\nsuperseded_by: KB-902'), encoding='utf-8')
    (kb / 'policies' / 'KB-902_退款政策_v3.md').write_text('---\ntitle: 退款政策 v3\nstatus: 现行\neffective_from: 2026-08-01\n---\n外卖订单退款期限为一天。', encoding='utf-8')
    monkeypatch.setenv('DATA_DIR', str(ROOT / 'data'))
    monkeypatch.setenv('KB_DIR', str(kb))
    monkeypatch.setenv('VAR_DIR', str(tmp_path / 'var'))
    service = Service()
    monkeypatch.setattr(server, '_service', service)
    with TestClient(server.app) as client:
        for query, target in [('2026年5月的时候外卖订单的退款期限是多久', 'KB-012'), ('2026年6月的时候充500送多少', 'KB-010'), ('今年7月的时候外卖订单多久内可以退款', 'KB-013')]:
            results = client.post('/api/retrieve', json={'query': query, 'top_k': 5}).json()['results']
            assert any(x['doc_id'] == target and x['eligible'] and not x['padded'] for x in results), (query, results)

def test_historical_dates_follow_replacement_intervals(tmp_path, monkeypatch):
    kb = tmp_path / 'kb'
    kb.mkdir()
    for num, start, successor, value in [(950, '2025-01-01', 951, '五天'), (951, '2026-06-15', 952, '三天'), (952, '2026-08-01', None, '一天')]:
        successor_line = f'superseded_by: KB-{successor}\n' if successor else ''
        (kb / f'KB-{num}_外卖退款.md').write_text(f'---\ntitle: 外卖退款制度\neffective_from: {start}\n{successor_line}---\n外卖订单退款期限{value}。', encoding='utf-8')
    monkeypatch.setenv('DATA_DIR', str(ROOT / 'data'))
    monkeypatch.setenv('KB_DIR', str(kb))
    monkeypatch.setenv('VAR_DIR', str(tmp_path / 'var'))
    service = Service()
    for when, expected in [('2026年6月14日', 'KB-950'), ('2026年6月15日', 'KB-951'), ('2026年7月', 'KB-951'), ('2026年8月1日', 'KB-952')]:
        results = service.retrieve(f'{when}的时候外卖退款期限多久', top_k=3)['results']
        eligible = [x['doc_id'] for x in results if x['eligible'] and not x['padded']]
        assert eligible == [expected], (when, results)
