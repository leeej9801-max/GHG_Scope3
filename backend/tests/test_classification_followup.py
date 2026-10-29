import csv
from io import BytesIO, StringIO
from zipfile import ZipFile

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from psycopg.types.json import Jsonb

from app.api import routes, export_routes
from app.classification import classify, status_text
from app.export.collect import collect_batch
from app.main import app
from app.matching.match import MatchResult
from app.pipeline import classification, confirm, run
from test_classification import purchases
from test_pipeline_db import pipeline_db
from test_export_api import FakeConnection


@pytest.mark.parametrize('item,fixed,party,expected', [
    ('부품 구매','N','own','cat1'), ('설비 구매','Y','own','cat2'),
    ('화물 운송','N','own','scope12'), ('자사 트럭 연료 구매','N','own','scope12'),
    ('택배 서비스','N','third','cat4'), ('폐수 처리 서비스','N','','cat5'),
    ('연료 구매','N','','undecided'), ('연료 상류','N','','cat3'),
    ('장비 임차','N','','undecided'), ('판매 제품 가공','N','','undecided'),
    ('판매 제품 출고 운송','N','third','cat4'),
    ('판매 제품 출고 운송','N','own','scope12'),
])
def test_theory_rules_and_own_transport_boundary(item, fixed, party, expected):
    result = classify(dict(item=item, fixed_asset=fixed, transport_party=party, cost_payer=''))
    assert result['category'] == expected
    assert classify(dict(item=item, fixed_asset=fixed, transport_party=party, cost_payer='self'))['category'] == expected
    assert result['sources']
    assert result['warnings'] == ['운송비 부담자 정보 필요']
    assert '운송비 부담자 정보 필요' in status_text(result)
    if expected == 'undecided':
        assert '정보 필요' in result['reason']


def test_manual_api_persistence_hash_and_nonblocking_notices(pipeline_db, tmp_path, monkeypatch):
    conn, _ = pipeline_db
    batch = purchases(conn, tmp_path, ['N','Y','N',''])
    lids = [r[0] for r in conn.execute('SELECT id FROM purchase_line WHERE batch_id=%s ORDER BY id',(batch,))]
    monkeypatch.setattr(run, 'match_item', lambda *a, **k: MatchResult('matched','matched'))
    conn.execute("INSERT INTO line_input(purchase_line_id,kind,payload) SELECT id,'pcf',%s FROM purchase_line WHERE batch_id=%s", (Jsonb({'kgco2e':3,'unit':'kg'}),batch))
    run.run_pipeline(conn,batch,object())
    def call(fn,*args,**kwargs):
        try: return fn(conn,*args,**kwargs)
        except ValueError as exc: raise HTTPException(400,str(exc))
    monkeypatch.setattr(routes,'_call',call)
    client = TestClient(app)
    url=f'/lines/{lids[0]}/classification'
    original = confirm.line_hash(conn,lids[0])
    for body in ({'category':'cat2','reason':' ','user':'tester'},
                 {'category':'cat2','reason':'reason','user':' '},
                 {'category':'cat999','reason':'reason','user':'tester'}):
        assert client.post(url,json=body).status_code == 400
        assert confirm.line_hash(conn,lids[0]) == original
    for lid in lids:
        assert client.post(f'/lines/{lid}/classification',json={'category':'undecided','reason':'경계 확인 중','user':'tester'}).status_code == 200
    notices = client.get(f'/batches/{batch}/blockers').json()
    assert notices['notices'] == {'undecided':4,'cost_payer_missing':4}
    assert not any(notices['counts'].values())
    assert not notices['unresolved_errors']
    assert client.post(f'/batches/{batch}/confirm',json={'user':'approver'}).json()['confirmed']
    saved_hash=confirm.line_hash(conn,lids[0])
    before=classification.manual_for(conn,lids[0])
    classification.save_transport(conn,batch,[{'supplier_id':'S0','transport_party':'own','cost_payer':'self'}])
    assert classification.manual_for(conn,lids[0]) == before
    run.run_pipeline(conn,batch,object())
    row=client.get(f'/batches/{batch}/lines').json()['lines'][0]
    assert row['classification']['category'] == 'undecided'
    assert row['classification']['automatic']['category'] == 'cat1'
    assert row['classification']['manual'] == before
    assert row['calculation'] is None
    assert confirm.line_hash(conn,lids[0]) != original
    assert not confirm.check_confirmation(conn,batch)['confirmed']
    assert client.post(f'/batches/{batch}/confirm',json={'user':'approver'}).json()['confirmed']
    # Changing only the audit reason changes the hash and invalidates confirmation.
    updated=client.post(url,json={'category':'undecided','reason':'추가 확인','user':'second'}).json()
    assert updated['manual']['modified_by'] == 'second'
    assert updated['manual']['modified_at']
    assert confirm.line_hash(conn,lids[0]) != saved_hash
    assert not confirm.check_confirmation(conn,batch)['confirmed']
    assert conn.execute("SELECT count(*) FROM evidence WHERE purchase_line_id=%s AND kind='classification_manual'",(lids[0],)).fetchone()[0] == 2
    # Restore Cat.1: calculation returns, review is required again.
    assert client.post(url,json={'category':'cat1','reason':'구매로 확인','user':'tester'}).status_code == 200
    run.run_pipeline(conn,batch,object())
    row=client.get(f'/batches/{batch}/lines').json()['lines'][0]
    assert row['status']=='needs_review' and row['calculation'][1] == 6
    assert classification.manual_for(conn,lids[0])['category']=='cat1'


def test_export_undecided_color_all_formats_and_packages(pipeline_db,tmp_path,monkeypatch):
    conn,_=pipeline_db
    batch=purchases(conn,tmp_path,['N','Y','N',''])
    monkeypatch.setattr(run,'match_item',lambda *a,**k: MatchResult('matched','matched'))
    run.run_pipeline(conn,batch,object())
    manual_id=conn.execute("SELECT id FROM purchase_line WHERE batch_id=%s ORDER BY id DESC LIMIT 1", (batch,)).fetchone()[0]
    classification.set_manual(conn,manual_id,'undecided','원장 확인 중','tester')
    data=collect_batch(conn,batch)
    monkeypatch.setattr(export_routes,'collect_batch',lambda *_: data)
    monkeypatch.setattr(export_routes,'conninfo',lambda:'unused')
    monkeypatch.setattr(export_routes.psycopg,'connect',lambda _:FakeConnection())
    client=TestClient(app)
    undecided={row['id'] for row in data.rows if row['classification']['category']=='undecided'}
    assert len(undecided)==2
    for package in ('verifier','report','next'):
        url=f'/batches/{batch}/export?package={package}'
        tables=client.get(url+'&format=json').json()
        detail=[r for rows in tables.values() for r in rows if str(r.get('행 ID')) in {str(i) for i in undecided}]
        assert bool(detail) == (package=='verifier')
        assert all(r['분류 상태'].startswith('판단 불가') for r in detail)
        for r in detail:
            if str(r['행 ID']) == str(manual_id):
                assert r['분류 수정자']=='tester' and r['분류 수정 시각']
                assert r['분류 수정 사유']=='원장 확인 중'
        if package == 'report':
            assert next(r['분류 상태'] for r in tables['요약'] if '분류 상태' in r)=='운송비 부담자 정보 필요 1행'
        with ZipFile(BytesIO(client.get(url+'&format=csv').content)) as archive:
            for name in archive.namelist():
                rows=list(csv.DictReader(StringIO(archive.read(name).decode('utf-8-sig'))))
                for row in rows:
                    if row.get('행 ID') in {str(i) for i in undecided}:
                        assert row['분류 상태'].startswith('판단 불가')
        wb=load_workbook(BytesIO(client.get(url+'&format=xlsx').content))
        red=0
        for sheet in wb:
            heads=[c.value for c in sheet[1]]
            for cells in list(sheet.rows)[1:]:
                values=dict(zip(heads,[c.value for c in cells]))
                if str(values.get('행 ID')) in {str(i) for i in undecided}:
                    assert all(c.fill.fill_type=='solid' and c.fill.fgColor.rgb=='FFFF0000' for c in cells)
                    red+=1
        assert bool(red)==(package=='verifier')
        wb.close()
    # Missing cost payer also appears on Cat.1 rows in the follow-up package.
    tables=client.get(f'/batches/{batch}/export?package=next&format=json').json()
    assert any('운송비 부담자 정보 필요' in r.get('분류 상태','') for rows in tables.values() for r in rows)
