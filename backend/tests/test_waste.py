"""Cat.5 waste: fixed independent answers in pipeline_db's temporary schema."""
import csv
import json
from io import BytesIO
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.api import export_routes
from app.export.collect import collect_batch
from app.export.package_report import build_report
from app.main import app
from app.matching.match import MatchResult
from app.pipeline import confirm, review, run, waste
from test_pipeline_db import pipeline_db

ROWS = ['부품', '사업장 폐기물 매립', '사업장 폐기물 소각', '폐수 처리 위탁처리', '폐기물 처리 지출', '재활용 폐기물 위탁']


def factor(conn, name, minor, unit, value, scope='waste'):
    return conn.execute("INSERT INTO factor(source,version,name,category_major,category_minor,unit,kgco2e,scope,reference_year,geography,raw) VALUES ('keiti_2021','v1',%s,'폐기물 처리',%s,%s,%s,%s,2021,'KR',%s::jsonb) RETURNING id",
                        (name, minor, unit, value, scope, json.dumps({'n': name}))).fetchone()[0]


def setup(conn, tmp_path, monkeypatch):
    path = tmp_path / 't.csv'
    with path.open('w', encoding='utf8', newline='') as f:
        w = csv.writer(f)
        w.writerow(['line_id', 'item_name', 'quantity', 'unit', 'amount', 'currency', 'supplier_id', 'period', 'fixed_asset'])
        for i, item in enumerate(ROWS):
            w.writerow([i, item, 2, '개', 100, 'USD', 'S0', '2024-01', 'N'])
    batch = run.import_lines(conn, path, 'cat1', 2024)
    ids = [r[0] for r in conn.execute('SELECT id FROM purchase_line WHERE batch_id=%s ORDER BY id', (batch,))]
    conn.execute("INSERT INTO spend_factor(source,version,naics_code,title,kgco2e_per_usd,usd_year,price_basis,raw) VALUES ('synthetic','1','562','폐기물',0.5,2024,'with_margins','{}')")
    conn.execute("INSERT INTO fx_rate(year,currency,krw_per_unit,source) VALUES (2024,'USD',1300,'synthetic')")
    monkeypatch.setattr(run, 'match_item', lambda *a, **k: MatchResult('none', 'confidence'))
    run.run_pipeline(conn, batch, object())
    return batch, ids


def calc(conn, lid):
    return conn.execute("SELECT method,kgco2e,activity_value,activity_unit,assumptions FROM calc_line WHERE purchase_line_id=%s ORDER BY id DESC", (lid,)).fetchone()


def facs(conn):
    return {
        'landfill': factor(conn, '일반폐기물 매립', '매립', 'kg', 0.5),
        'incin': factor(conn, '지정폐기물 소각', '소각', 'kg', 2.0),
        'water': factor(conn, '폐수 처리', '기타', 'm3', 1.0),
        'recycle': factor(conn, '혼합플라스틱 재활용', '재활용', 'kg', 0.1),
        'null': factor(conn, '값 없음 매립', '매립', 'kg', None),
        'prod': factor(conn, '제품', '제품', 'kg', 1.0, 'product'),
        'bad': factor(conn, '개당 매립', '매립', '개', 1.0),
    }


def test_treatment_rule():
    cases = [({'category_minor': '매립', 'name': 'x'}, '매립'), ({'category_minor': '기타', 'name': '폐수 처리'}, '폐수 처리'),
             ({'category_minor': '폐기물 처리 & 재활용', 'name': '폐기물 소각처리'}, '소각'),
             ({'category_minor': '폐기물 처리 & 재활용', 'name': '폐수종말처리'}, '폐수 처리'), ({'category_minor': 'x', 'name': '하수처리'}, '폐수 처리'),
             ({'category_minor': 'x', 'name': '선별 제품'}, None)]
    for f, kind in cases:
        assert waste.treatment(f) == kind


def test_classification_keywords(pipeline_db, tmp_path, monkeypatch):
    conn, _ = pipeline_db
    batch, ids = setup(conn, tmp_path, monkeypatch)
    cats = [r[0] for r in conn.execute("SELECT classification->>'category' FROM purchase_line WHERE batch_id=%s ORDER BY id", (batch,))]
    assert cats[1:] == ['cat5'] * 5


def test_calculations_rejections_and_fallback(pipeline_db, tmp_path, monkeypatch):
    conn, _ = pipeline_db
    batch, ids = setup(conn, tmp_path, monkeypatch)
    f = facs(conn)
    base = {'user': 't', 'method': 'average_data', 'quantity': 100, 'unit': 'kg', 'factor_id': f['landfill']}
    for override in ({'factor_id': f['null']}, {'factor_id': f['prod']}, {'factor_id': f['bad']}, {'unit': 'm3'}, {'factor_id': f['water']},
                     {'quantity': 0}, {'quantity': -3}, {'unit': '개'}, {'factor_id': 999999}, {'user': ''}):
        with pytest.raises(ValueError):
            waste.save(conn, ids[1], {**base, **override})
    with pytest.raises(ValueError):
        waste.save(conn, ids[0], base)  # not cat5
    waste.save(conn, ids[1], base)
    waste.save(conn, ids[2], {**base, 'method': 'auto', 'quantity': 2, 'unit': 'ton', 'factor_id': f['incin']})
    waste.save(conn, ids[3], {**base, 'quantity': 10, 'unit': 'm3', 'factor_id': f['water']})
    waste.save(conn, ids[5], {**base, 'quantity': 200, 'factor_id': f['recycle']})
    review.choose_naics(conn, ids[4], '562')
    run.run_pipeline(conn, batch, object())
    assert calc(conn, ids[1])[:4] == ('average_data', pytest.approx(50), 100, 'kg')
    inc = calc(conn, ids[2])
    assert inc[:2] == ('average_data', pytest.approx(4000)) and inc[3] == 'ton'  # 2 ton = 2000 kg x 2.0
    assert '에너지 회수 여부 미구분, 연소 배출 포함(보수적)' in inc[4]['assumptions']
    assert calc(conn, ids[3])[:4] == ('average_data', pytest.approx(10), 10, 'm3')
    assert calc(conn, ids[4])[:2] == ('spend_based', pytest.approx(50))
    rec = calc(conn, ids[5])
    assert rec[1] == pytest.approx(20)
    assert 'LCA 기반 계수, GHG Protocol 컷오프 기준보다 보수적일 수 있음' in rec[4]['assumptions']
    assert not any('보수적' in a for a in calc(conn, ids[1])[4]['assumptions'])


def test_no_input_needs_naics_and_auto_fallback(pipeline_db, tmp_path, monkeypatch):
    conn, _ = pipeline_db
    batch, ids = setup(conn, tmp_path, monkeypatch)
    assert conn.execute("SELECT status FROM line_review WHERE purchase_line_id=%s", (ids[1],)).fetchone() == ('needs_naics',)
    waste.save(conn, ids[1], {'user': 't', 'method': 'auto'})  # no quantity
    run.run_pipeline(conn, batch, object())
    assert conn.execute("SELECT status FROM line_review WHERE purchase_line_id=%s", (ids[1],)).fetchone() == ('needs_naics',)


def test_input_change_invalidates(pipeline_db, tmp_path, monkeypatch):
    conn, _ = pipeline_db
    batch, ids = setup(conn, tmp_path, monkeypatch)
    f = facs(conn)
    waste.save(conn, ids[1], {'user': 't', 'quantity': 100, 'unit': 'kg', 'factor_id': f['landfill']})
    run.run_pipeline(conn, batch, object())
    review.mark_reviewed(conn, ids[1], 't')
    assert conn.execute("SELECT status FROM line_review WHERE purchase_line_id=%s", (ids[1],)).fetchone()[0] == 'reviewed'
    waste.save(conn, ids[1], {'user': 't', 'quantity': 150, 'unit': 'kg', 'factor_id': f['landfill']})
    assert conn.execute("SELECT status FROM line_review WHERE purchase_line_id=%s", (ids[1],)).fetchone()[0] == 'needs_review'
    run.run_pipeline(conn, batch, object())
    assert calc(conn, ids[1])[1] == pytest.approx(75)


def test_mixed_exports_and_confirmation(pipeline_db, tmp_path, monkeypatch):
    conn, _ = pipeline_db
    batch, ids = setup(conn, tmp_path, monkeypatch)
    f = facs(conn)
    review.input_supplier(conn, ids[0], 'pcf', {'kgco2e': 3, 'unit': '개'})
    waste.save(conn, ids[1], {'user': 't', 'quantity': 100, 'unit': 'kg', 'factor_id': f['landfill']})
    waste.save(conn, ids[2], {'user': 't', 'quantity': 2, 'unit': 'ton', 'factor_id': f['incin']})
    waste.save(conn, ids[3], {'user': 't', 'quantity': 10, 'unit': 'm3', 'factor_id': f['water']})
    waste.save(conn, ids[5], {'user': 't', 'quantity': 200, 'unit': 'kg', 'factor_id': f['recycle']})
    review.choose_naics(conn, ids[4], '562')
    run.run_pipeline(conn, batch, object())
    for lid in ids:
        review.mark_reviewed(conn, lid, 't')
    confirm.confirm_category(conn, batch, 't')
    assert confirm.check_confirmation(conn, batch)['confirmed']
    data = collect_batch(conn, batch)
    summary = {r['카테고리']: r['배출량 (kgCO2e)'] for r in build_report(data)['요약']}
    assert summary['cat5'] == pytest.approx(50 + 4000 + 10 + 50 + 20)

    class Connection:
        def __enter__(self): return self
        def __exit__(self, *_): pass
    monkeypatch.setattr(export_routes, 'collect_batch', lambda *_: data)
    monkeypatch.setattr(export_routes, 'conninfo', lambda: 'unused')
    monkeypatch.setattr(export_routes.psycopg, 'connect', lambda _: Connection())
    client = TestClient(app)
    for package in ('report', 'verifier', 'next'):
        url = f'/batches/{batch}/export?package={package}'
        resp = client.get(url + '&format=json')
        assert resp.status_code == 200
        assert any(r.get('카테고리') == 'cat5' for rows in resp.json().values() if isinstance(rows, list) for r in rows if isinstance(r, dict))
        csvr = client.get(url + '&format=csv')
        assert csvr.status_code == 200
        with ZipFile(BytesIO(csvr.content)) as z:
            assert any('cat5' in z.read(n).decode('utf-8-sig') for n in z.namelist())
        xr = client.get(url + '&format=xlsx')
        assert xr.status_code == 200
        wb = load_workbook(BytesIO(xr.content))
        assert any(c.value == 'cat5' for sheet in wb for row in sheet for c in row)
        wb.close()
    ver = client.get(f'/batches/{batch}/export?package=verifier&format=json').json()
    rec = next(r for r in ver['재계산입력'] if r['행 ID'] == ids[2])
    assert (rec['수량'], rec['단위'], rec['계수값']) == (2, 'ton', 2.0)
    waste.save(conn, ids[1], {'user': 't', 'quantity': 101, 'unit': 'kg', 'factor_id': f['landfill']})
    assert not confirm.check_confirmation(conn, batch)['confirmed']
