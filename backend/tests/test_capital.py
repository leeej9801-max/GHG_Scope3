"""Fixed synthetic answers; all writes use pipeline_db's temporary schema."""
import csv
from io import BytesIO
from zipfile import ZipFile

import pytest
from openpyxl import load_workbook
from fastapi.testclient import TestClient

from app.pipeline import capital, run, review, confirm, classification
from app.export.collect import collect_batch
from app.export.package_report import build_report
from app.export.package_next import build_next
from app.api import export_routes
from app.main import app
from app.matching.match import MatchResult
from test_pipeline_db import pipeline_db


def setup(conn, tmp_path, monkeypatch):
    path = tmp_path / 'capital.csv'
    with path.open('w', encoding='utf8', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['line_id','item_name','quantity','unit','amount','currency','supplier_id','period','fixed_asset'])
        for i, (item, fixed) in enumerate([('부품','N'),('장비','Y'),('장비 평균','Y'),('장비 지출','Y'),('폐기물 처리','N')]):
            writer.writerow([i,item,2,'개',100,'USD',str(i),'2024-01',fixed])
    batch = run.import_lines(conn, path, 'cat1', 2024)
    ids = [r[0] for r in conn.execute('SELECT id FROM purchase_line WHERE batch_id=%s ORDER BY id', (batch,))]
    factor = conn.execute("INSERT INTO factor(source,version,name,category_major,category_minor,unit,kgco2e,scope,reference_year,geography,raw) VALUES ('synthetic','v1','장비 평균','Cat.2','기타','개',7,'product',2024,'KR','{}') RETURNING id").fetchone()[0]
    conn.execute("INSERT INTO spend_factor(source,version,naics_code,title,kgco2e_per_usd,usd_year,price_basis,raw) VALUES ('synthetic','1','123','장비',0.5,2024,'with_margins','{}')")
    conn.execute("INSERT INTO fx_rate(year,currency,krw_per_unit,source) VALUES (2024,'USD',1300,'synthetic')")
    for lid in ids[:2]:
        review.input_supplier(conn,lid,'pcf',{'kgco2e':3,'unit':'개'})
    monkeypatch.setattr(run, 'match_item', lambda *a, **k: MatchResult('none','confidence'))
    run.run_pipeline(conn,batch,object())
    return batch, ids, factor


def record(method, **extra):
    return {'method':method,'acquisition_year':2024,'user':'tester','boundary':'cradle_to_gate','source':'synthetic product v1 document', **extra}


def test_mixed_methods_year_review_confirmation_and_exports(pipeline_db, tmp_path, monkeypatch):
    conn,_ = pipeline_db
    batch, ids, factor = setup(conn,tmp_path,monkeypatch)
    old_cat1 = confirm.line_hash(conn,ids[0])
    # Cat.1 hashes do not change even if an irrelevant capital evidence record exists.
    run._evidence(conn,ids[0],'capital_input',record('spend_based'))
    assert confirm.line_hash(conn,ids[0]) == old_cat1
    capital.save(conn,ids[1],record('supplier_specific'))
    capital.save(conn,ids[2],record('average_data',factor_id=factor))
    capital.save(conn,ids[3],record('spend_based'))
    review.choose_naics(conn,ids[3],'123')
    run.run_pipeline(conn,batch,object())
    answers = conn.execute('SELECT purchase_line_id,method,kgco2e FROM calc_line ORDER BY purchase_line_id').fetchall()
    assert answers == [(ids[0],'supplier_specific',6), (ids[1],'supplier_specific',6), (ids[2],'average_data',14), (ids[3],'spend_based',50)]
    assert conn.execute('SELECT status FROM line_review WHERE purchase_line_id=%s',(ids[4],)).fetchone()[0] == 'excluded_category'
    assert review.mark_reviewed_bulk(conn,ids,'tester')['skipped'] == [{'line_id':ids[4],'reason':'Cat.1·2·4 밖으로 분류된 행은 검토·확정 대상이 아닙니다'}]
    confirm.confirm_category(conn,batch,'tester')
    data = collect_batch(conn,batch)
    report = build_report(data)
    assert [(r['카테고리'],r['배출량 (kgCO2e)']) for r in report['요약']] == [('cat1',6),('cat2',70)]
    assert len(report['요약']) == 2
    assert not any('hybrid' in str(r.get('다음 방법')) for rows in build_next(data).values() for r in rows if r.get('카테고리') == 'cat2')
    assert capital.factor_snapshot(conn,factor)['reference_year'] == 2024
    average_row = next(r for r in data.rows if r['id'] == ids[2])
    assert average_row['dqi']['시간']['grade'] == '매우 좋음'
    assert average_row['dqi']['지리']['grade'] == '매우 좋음'
    monkeypatch.setattr(export_routes,'collect_batch',lambda *_: data)
    class Connection:
        def __enter__(self): return self
        def __exit__(self,*_): pass
    monkeypatch.setattr(export_routes,'conninfo',lambda:'unused')
    real_connect = export_routes.psycopg.connect
    monkeypatch.setattr(export_routes.psycopg,'connect',lambda _:Connection())
    client = TestClient(app)
    for package in ('report','next','verifier'):
        url=f'/batches/{batch}/export?package={package}'
        tables = client.get(url+'&format=json').json()
        assert any(r.get('카테고리') == 'cat2' for rows in tables.values() for r in rows)
        if package == 'verifier':
            assert len(tables['증빙이력']) == len(data.evidence)
            assert len(tables['확정기록']) == len(ids)
        with ZipFile(BytesIO(client.get(url+'&format=csv').content)) as z:
            assert any('cat2' in z.read(name).decode('utf-8-sig') for name in z.namelist())
        wb = load_workbook(BytesIO(client.get(url+'&format=xlsx').content))
        assert any(c.value == 'cat2' for sheet in wb for row in sheet for c in row)
        wb.close()
    # Restore real connect before using the fixture's live connection for invalidation.
    monkeypatch.setattr(export_routes.psycopg,'connect',real_connect)
    conn.execute("UPDATE factor SET version='v2',reference_year=2023,geography='US' WHERE id=%s",(factor,))
    assert not confirm.check_confirmation(conn,batch)['confirmed']
    run.run_pipeline(conn,batch,object())
    assert not conn.execute('SELECT 1 FROM calc_line WHERE purchase_line_id=%s',(ids[2],)).fetchone()
    capital.save(conn,ids[2],record('average_data',factor_id=factor,source='new document'))
    assert not confirm.check_confirmation(conn,batch)['confirmed']
    with pytest.raises(ValueError,match='미계산'):
        review.mark_reviewed(conn,ids[2],'tester')
    classification.set_manual(conn,ids[1],'cat4','운송으로 수정','tester')
    assert not conn.execute('SELECT 1 FROM calc_line WHERE purchase_line_id=%s',(ids[1],)).fetchone()


def test_unsuitable_factor_and_hybrid_fallback_and_period(pipeline_db,tmp_path,monkeypatch):
    conn,_ = pipeline_db
    batch,ids,factor = setup(conn,tmp_path,monkeypatch)
    for payload in (record('average_data',factor_id=factor,boundary='unknown'), record('average_data',factor_id=factor,boundary='full_lifecycle'), record('hybrid')):
        with pytest.raises(ValueError): capital.save(conn,ids[2],payload)
    conn.execute("UPDATE factor SET unit='kg' WHERE id=%s",(factor,))
    with pytest.raises(ValueError,match='단위'): capital.save(conn,ids[2],record('average_data',factor_id=factor))
    # An unconfirmed PCF or unsupported hybrid must not block the spend alternative.
    review.input_supplier(conn,ids[3],'hybrid',{'scope12_allocated_kgco2e':5,'materials':[],'other_upstream':[]})
    review.input_supplier(conn,ids[3],'pcf',{'kgco2e':999,'unit':'개'})
    capital.save(conn,ids[3],record('auto'))
    review.choose_naics(conn,ids[3],'123')
    conn.execute("UPDATE purchase_line SET period='2023-12' WHERE id=%s",(ids[3],))
    with pytest.raises(ValueError,match='사유'): capital.save(conn,ids[3],record('spend_based'))
    run.run_pipeline(conn,batch,object())
    with pytest.raises(ValueError): review.mark_reviewed(conn,ids[3],'tester')
    capital.save(conn,ids[3],record('spend_based',period_reason='인도·취득 원장 확인'))
    run.run_pipeline(conn,batch,object())
    assert conn.execute('SELECT method,kgco2e FROM calc_line WHERE purchase_line_id=%s',(ids[3],)).fetchone() == ('spend_based',50)
    review.mark_reviewed(conn,ids[3],'tester')
    conn.execute("UPDATE purchase_line SET period=NULL WHERE id=%s",(ids[3],))
    capital.save(conn,ids[3],record('spend_based',period_reason='취득 증빙 확인'))
    with pytest.raises(ValueError): capital.save(conn,ids[3],record('spend_based',acquisition_year=2023))


def test_empty_shapes_and_draft_banners():
    from types import SimpleNamespace
    data=SimpleNamespace(batch={'id':1,'category':'cat1','report_year':2024,'confirmed':False,'confirmed_by':None,'confirmed_at':None,'scope_hash':None},rows=[],evidence=[])
    assert '요약' in build_report(data) and '품질등급표' in build_report(data)
    assert set(build_next(data)) == {'공급사요청목록','미결행','상향경로'}
    data.rows=[{'id':1,'classification':{'category':'cat1'},'method':'spend_based','kgco2e':10,'dqi':{},'assumptions':{}},
               {'id':2,'classification':{'category':'cat2'},'method':'spend_based','kgco2e':20,'dqi':{'시간':{'grade':'나쁨'}},'assumptions':{}}]
    report=build_report(data)
    assert all(sum('알림' in r for r in rows) == 1 for rows in report.values())
    assert report['개선목록'][-1]['다음 방법'] == 'supplier_specific'


def test_shared_pcf_is_product_and_version_scoped(pipeline_db,tmp_path,monkeypatch):
    from app.pipeline import supplier
    conn,_=pipeline_db
    batch,ids,_=setup(conn,tmp_path,monkeypatch)
    conn.execute("UPDATE purchase_line SET item_name='장비',supplier='1' WHERE id=%s", (ids[0],))
    conn.execute("UPDATE purchase_line SET item_name='장비',supplier='1' WHERE id=%s", (ids[2],))
    conn.execute("UPDATE purchase_line SET supplier='1' WHERE id=%s", (ids[3],))
    supplier.upload(conn,b'supplier_id,item_name,pcf_kgco2e,pcf_unit\n1,device,3,\xe5\x80\x8b\n','pcf.csv',2024)
    # Use the same supported unit as the purchase rows.
    conn.execute("UPDATE supplier_data SET pcf_unit='개'")
    did=conn.execute('SELECT id FROM supplier_data').fetchone()[0]
    supplier.link_manual(conn,did,ids[:4],'tester')
    run.run_pipeline(conn,batch,object())
    cat1_hash=confirm.line_hash(conn,ids[0])
    changed=capital.save(conn,ids[1],record('supplier_specific'))
    assert ids[0] not in changed['changed_line_ids']
    assert conn.execute('SELECT kgco2e FROM calc_line WHERE purchase_line_id=%s',(ids[0],)).fetchone() == (6,)
    assert confirm.line_hash(conn,ids[0]) == cat1_hash
    capital.save(conn,ids[2],record('auto'))
    capital.save(conn,ids[3],record('auto'))
    run.run_pipeline(conn,batch,object())
    assert conn.execute('SELECT method,kgco2e FROM calc_line WHERE purchase_line_id=%s',(ids[2],)).fetchone() == ('supplier_specific',6)
    assert not capital.state(conn,ids[3])['shared']  # Same source record, different product.
    review.mark_reviewed(conn,ids[2],'tester')
    before=confirm.line_hash(conn,ids[2])
    capital.save(conn,ids[1],record('supplier_specific',source='corrected document'))
    assert conn.execute('SELECT kgco2e FROM calc_line WHERE purchase_line_id=%s',(ids[0],)).fetchone() == (6,)
    assert confirm.line_hash(conn,ids[0]) == cat1_hash
    assert confirm.line_hash(conn,ids[2]) != before
    assert not conn.execute('SELECT 1 FROM calc_line WHERE purchase_line_id=%s',(ids[2],)).fetchone()
    supplier.upload(conn,b'supplier_id,item_name,pcf_kgco2e,pcf_unit\n1,device,9,kg\n','pcf-v2.csv',2024)
    new_id=conn.execute('SELECT max(id) FROM supplier_data').fetchone()[0]
    supplier.link_manual(conn,new_id,[ids[2]],'tester')
    assert capital.state(conn,ids[2])['shared'] is None


def test_cat1_four_methods_still_share_calculators_in_mixed_batch(pipeline_db,tmp_path,monkeypatch):
    from psycopg.types.json import Jsonb
    conn,_=pipeline_db
    batch,_,factor=setup(conn,tmp_path,monkeypatch)
    ids=[]
    for name in ('cat1-average','cat1-hybrid','cat1-spend'):
        lid=conn.execute("INSERT INTO purchase_line(item_name,quantity,unit,amount,currency,supplier,period,raw,batch_id) VALUES (%s,2,'개',100,'USD','other','2024-01',%s,%s) RETURNING id", (name,Jsonb({'fixed_asset':'N'}),batch)).fetchone()[0]
        conn.execute("INSERT INTO line_review(purchase_line_id) VALUES (%s)",(lid,))
        ids.append(lid)
    review.input_supplier(conn,ids[1],'hybrid',{'scope12_allocated_kgco2e':5,'materials':[{'quantity':2,'unit':'kg','factor':3,'factor_unit':'kg'}],'other_upstream':[{'quantity':2,'unit':'kg','factor':4,'factor_unit':'kg'}]})
    review.choose_naics(conn,ids[2],'123')
    monkeypatch.setattr(run,'match_item',lambda name,**_: MatchResult('matched','matched',candidates=[{'factor_id':factor,'name':'장비 평균','rank':1}]) if name == 'cat1-average' else MatchResult('none','confidence'))
    run.run_pipeline(conn,batch,object())
    assert conn.execute('SELECT method,kgco2e FROM calc_line WHERE purchase_line_id=ANY(%s) ORDER BY purchase_line_id',(ids,)).fetchall() == [('average_data',14),('hybrid',19),('spend_based',50)]


def test_capital_api_trust_boundary_and_calendar(pipeline_db,tmp_path,monkeypatch):
    from fastapi import HTTPException
    from app.api import routes
    conn,_=pipeline_db
    _,ids,factor=setup(conn,tmp_path,monkeypatch)
    def call(fn,*args,**kwargs):
        try: return fn(conn,*args,**kwargs)
        except ValueError as exc: raise HTTPException(400,str(exc))
    monkeypatch.setattr(routes,'_call',call)
    client=TestClient(app)
    url=f'/lines/{ids[2]}/capital-input'
    for extra in ({'method':{}},{'user':[]},{'factor_id':{}},{'source':[]},{'acquisition_year':{}},{'boundary':[]}):
        assert client.post(url,json={**record('average_data',factor_id=factor),**extra}).status_code == 422
    conn.execute("UPDATE purchase_line SET period='2024-99' WHERE id=%s",(ids[2],))
    assert client.post(url,json=record('average_data',factor_id=factor)).status_code == 400
    assert client.post(url,json=record('average_data',factor_id=factor,period_reason='취득 증빙 확인')).status_code == 200
    reuse_url=f'/lines/{ids[2]}/capital-factor-confirmation?factor_id={factor}'
    assert client.get(reuse_url).json()['source'] == 'synthetic product v1 document'
    assert capital.reusable_average(conn,ids[1],factor) is None  # Different product.
    old=confirm.line_hash(conn,ids[2])
    conn.execute("UPDATE factor SET reference_year=2023,geography='US',version='v2' WHERE id=%s",(factor,))
    assert confirm.line_hash(conn,ids[2]) != old
    # A changed factor version/metadata no longer matches the saved suitability record.
    current=capital.state(conn,ids[2])['input']
    assert not capital.suitable(current,capital.factor_snapshot(conn,factor),'장비 평균','개')
    assert client.get(reuse_url).json() is None
