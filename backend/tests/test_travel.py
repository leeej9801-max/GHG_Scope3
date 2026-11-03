"""Cat.6 business travel: fixed independent answers in pipeline_db's temporary schema."""
import csv
import json
from io import BytesIO
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from app.api import export_routes
from app.export.collect import collect_batch
from app.export.package_report import build_report
from app.factors import desnz
from app.main import app
from app.matching.match import MatchResult
from app.pipeline import confirm, review, run, travel
from test_pipeline_db import pipeline_db

ROWS = ['부품', '자재', '출장 항공', '출장 호텔', '출장 택시', '출장 지출', '출장 철도']


def factor(conn, name, unit, value, scope, raw=None):
    return conn.execute("INSERT INTO factor(source,version,name,category_major,category_minor,unit,kgco2e,scope,reference_year,geography,raw) VALUES ('desnz','v1',%s,'x','x',%s,%s,%s,2026,'GB',%s::jsonb) RETURNING id",
                        (name, unit, value, scope, json.dumps(raw or {'n': name}))).fetchone()[0]


def setup(conn, tmp_path, monkeypatch):
    path = tmp_path / 't.csv'
    with path.open('w', encoding='utf8', newline='') as f:
        w = csv.writer(f)
        w.writerow(['line_id', 'item_name', 'quantity', 'unit', 'amount', 'currency', 'supplier_id', 'period', 'fixed_asset'])
        for i, item in enumerate(ROWS):
            w.writerow([i, item, 2, '개', 100, 'USD', 'S0', '2024-01', 'N'])
    batch = run.import_lines(conn, path, 'cat1', 2024)
    ids = [r[0] for r in conn.execute('SELECT id FROM purchase_line WHERE batch_id=%s ORDER BY id', (batch,))]
    conn.execute("INSERT INTO spend_factor(source,version,naics_code,title,kgco2e_per_usd,usd_year,price_basis,raw) VALUES ('synthetic','1','123','출장',0.5,2024,'with_margins','{}')")
    conn.execute("INSERT INTO fx_rate(year,currency,krw_per_unit,source) VALUES (2024,'USD',1300,'synthetic')")
    monkeypatch.setattr(run, 'match_item', lambda *a, **k: MatchResult('none', 'confidence'))
    run.run_pipeline(conn, batch, object())
    return batch, ids


def test_calculations_rejections_and_fallback(pipeline_db, tmp_path, monkeypatch):
    conn, _ = pipeline_db
    batch, ids = setup(conn, tmp_path, monkeypatch)
    cats = [r[0] for r in conn.execute("SELECT classification->>'category' FROM purchase_line WHERE batch_id=%s ORDER BY id", (batch,))]
    assert cats[2:] == ['cat6'] * 5
    air = factor(conn, '항공', 'passenger.km', 0.06926, 'travel', {'kgco2e_rf_included': 0.11704})
    rail = factor(conn, '철도', 'passenger.km', 0.03092, 'travel')
    hotel = factor(conn, '한국', 'room.night', 55.8, 'hotel')
    bad_unit, null = factor(conn, 'km', 'km', 1, 'travel'), factor(conn, 'null', 'passenger.km', None, 'travel')
    base = {'user': 't', 'kind': 'transport', 'method': 'distance_based', 'distance_km': 1000, 'persons': 2, 'factor_id': air}
    for override in ({'factor_id': bad_unit}, {'factor_id': null}, {'distance_km': 0}, {'distance_km': -5}, {'persons': 0}, {'factor_id': hotel}):
        with pytest.raises(ValueError):
            travel.save(conn, ids[2], {**base, **override})
    with pytest.raises(ValueError):
        travel.save(conn, ids[0], base)  # not cat6
    with pytest.raises(ValueError):
        travel.save(conn, ids[3], {'user': 't', 'kind': 'hotel', 'method': 'distance_based', 'nights': 3, 'factor_id': hotel})
    travel.save(conn, ids[2], base)
    travel.save(conn, ids[3], {'user': 't', 'kind': 'hotel', 'method': 'auto', 'nights': 3, 'factor_id': hotel})
    travel.save(conn, ids[4], {**base, 'rf': True, 'persons': None, 'distance_km': 1000})  # persons default 1
    travel.save(conn, ids[6], {**base, 'rf': True, 'factor_id': rail})  # non-air: rf ignored
    review.choose_naics(conn, ids[5], '123')
    run.run_pipeline(conn, batch, object())
    got = {r[0]: r[1:] for r in conn.execute("SELECT purchase_line_id,method,kgco2e,activity_value,activity_unit,assumptions FROM calc_line WHERE purchase_line_id=ANY(%s)", (ids[2:],))}
    assert got[ids[2]][:4] == ('distance_based', pytest.approx(138.52), 2000, 'passenger.km')
    assert got[ids[2]][4]['inputs']['rf_applied'] is False
    assert got[ids[3]][:4] == ('average_data', pytest.approx(167.4), 3, 'room.night')
    assert got[ids[4]][1] == pytest.approx(117.04 / 1) and got[ids[4]][4]['inputs']['rf_applied'] is True
    assert got[ids[5]][:2] == ('spend_based', 50)
    assert got[ids[6]][1] == pytest.approx(1000 * 2 * 0.03092) and got[ids[6]][4]['inputs']['rf_applied'] is False
    assert 'RF는 항공' in got[ids[6]][4]['inputs']['rf_reason']
    # rf=true, two persons: 1000 x 2 x 0.11704
    travel.save(conn, ids[2], {**base, 'rf': True})
    run.run_pipeline(conn, batch, object())
    assert conn.execute("SELECT kgco2e FROM calc_line WHERE purchase_line_id=%s ORDER BY id DESC", (ids[2],)).fetchone()[0] == pytest.approx(234.08)


def test_no_input_needs_naics(pipeline_db, tmp_path, monkeypatch):
    conn, _ = pipeline_db
    batch, ids = setup(conn, tmp_path, monkeypatch)
    assert conn.execute("SELECT status FROM line_review WHERE purchase_line_id=%s", (ids[2],)).fetchone() == ('needs_naics',)
    assert not conn.execute("SELECT 1 FROM calc_line WHERE purchase_line_id=%s", (ids[2],)).fetchone()
    travel.save(conn, ids[2], {'user': 't', 'kind': 'transport', 'method': 'auto'})  # no distance
    run.run_pipeline(conn, batch, object())
    assert conn.execute("SELECT status FROM line_review WHERE purchase_line_id=%s", (ids[2],)).fetchone() == ('needs_naics',)


def test_mixed_exports_and_confirmation(pipeline_db, tmp_path, monkeypatch):
    conn, _ = pipeline_db
    batch, ids = setup(conn, tmp_path, monkeypatch)
    air = factor(conn, '항공', 'passenger.km', 0.06926, 'travel', {'kgco2e_rf_included': 0.11704})
    hotel = factor(conn, '한국', 'room.night', 55.8, 'hotel')
    review.input_supplier(conn, ids[0], 'pcf', {'kgco2e': 3, 'unit': '개'})
    travel.save(conn, ids[2], {'user': 't', 'kind': 'transport', 'distance_km': 1000, 'persons': 2, 'factor_id': air})
    travel.save(conn, ids[3], {'user': 't', 'kind': 'hotel', 'nights': 3, 'rooms': 2, 'factor_id': hotel})
    for lid in (ids[1], ids[4], ids[5], ids[6]):
        review.choose_naics(conn, lid, '123')
    run.run_pipeline(conn, batch, object())
    for lid in ids:
        review.mark_reviewed(conn, lid, 't')
    confirm.confirm_category(conn, batch, 't')
    assert confirm.check_confirmation(conn, batch)['confirmed']
    data = collect_batch(conn, batch)
    summary = {r['카테고리']: r['배출량 (kgCO2e)'] for r in build_report(data)['요약']}
    assert summary['cat6'] == pytest.approx(138.52 + 334.8 + 3 * 50)
    total = conn.execute("SELECT sum(c.kgco2e) FROM calc_line c JOIN line_review r ON r.purchase_line_id=c.purchase_line_id WHERE r.status<>'excluded_category'").fetchone()[0]
    assert sum(summary.values()) == pytest.approx(total)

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
        assert any(r.get('카테고리') == 'cat6' for rows in resp.json().values() if isinstance(rows, list) for r in rows if isinstance(r, dict))
        csvr = client.get(url + '&format=csv')
        assert csvr.status_code == 200
        with ZipFile(BytesIO(csvr.content)) as z:
            assert any('cat6' in z.read(n).decode('utf-8-sig') for n in z.namelist())
        xr = client.get(url + '&format=xlsx')
        assert xr.status_code == 200
        wb = load_workbook(BytesIO(xr.content))
        assert any(c.value == 'cat6' for sheet in wb for row in sheet for c in row)
        wb.close()
    assert {r['카테고리']: r['배출량 (kgCO2e)'] for r in client.get(f'/batches/{batch}/export?package=report&format=json').json()['요약']} == summary
    ver = client.get(f'/batches/{batch}/export?package=verifier&format=json').json()
    rec = next(r for r in ver['재계산입력'] if r['행 ID'] == ids[2])
    assert (rec['수량'], rec['단위'], rec['계수값']) == (2000, 'passenger.km', 0.06926)
    hotel_rec = next(r for r in ver['재계산입력'] if r['행 ID'] == ids[3])
    assert (hotel_rec['수량'], hotel_rec['단위'], hotel_rec['계수값']) == (6, 'room.night', 55.8)
    for row in (rec, hotel_rec):
        assert row['수량'] * row['계수값'] == pytest.approx(row['저장 결과 (kgCO2e)'])
    # rf change then hotel change each invalidate confirmation
    travel.save(conn, ids[2], {'user': 't', 'kind': 'transport', 'distance_km': 1000, 'persons': 2, 'factor_id': air, 'rf': True})
    assert not confirm.check_confirmation(conn, batch)['confirmed']
    run.run_pipeline(conn, batch, object())
    for lid in ids:
        review.mark_reviewed(conn, lid, 't')
    confirm.confirm_category(conn, batch, 't')
    assert confirm.check_confirmation(conn, batch)['confirmed']
    travel.save(conn, ids[3], {'user': 't', 'kind': 'hotel', 'nights': 4, 'factor_id': hotel})
    assert not confirm.check_confirmation(conn, batch)['confirmed']


def test_desnz_fixture_parse(tmp_path):
    wb = Workbook()
    air = wb.create_sheet(desnz.AIR)
    for _ in range(22):
        air.append([])
    air.append(['Flights', 'Long-haul', 'Economy class', 'passenger.km', 0.11704, 0, 0, 0, 0.06926])
    air.append([None, None, 'Business class', 'passenger.km', 0.3394, 0, 0, 0, 0.20083])
    land = wb.create_sheet(desnz.LAND)
    for _ in range(24):
        land.append([])
    land.append(['Rail', 'National rail', 'passenger.km', 0.03092])
    land.append(['Cars', 'Average car', 'km', 0.17])
    hotel = wb.create_sheet(desnz.HOTEL)
    for _ in range(21):
        hotel.append([])
    hotel.append(['Hotel', 'Korea', 'Room per night', 55.8])
    path = tmp_path / 'f.xlsx'
    wb.save(path)
    rows = {r['name']: r for r in desnz.parse_xlsx(str(path))}
    assert len(rows) == 4
    a = rows['항공 Long-haul Economy class']
    assert (a['kgco2e'], a['raw']['kgco2e_rf_included'], a['scope']) == (0.06926, 0.11704, 'travel')
    assert rows['항공 Long-haul Business class']['kgco2e'] == 0.20083
    assert rows['Rail National rail']['unit'] == 'passenger.km'
    assert (rows['숙박 Korea']['kgco2e'], rows['숙박 Korea']['scope']) == (55.8, 'hotel')


def test_type_switch_discards_old_result(pipeline_db, tmp_path, monkeypatch):
    conn, _ = pipeline_db
    batch, ids = setup(conn, tmp_path, monkeypatch)
    air = factor(conn, '항공', 'passenger.km', 0.06926, 'travel')
    hotel = factor(conn, '한국', 'room.night', 55.8, 'hotel')
    travel.save(conn, ids[2], {'user': 't', 'kind': 'transport', 'distance_km': 1000, 'persons': 2, 'factor_id': air})
    run.run_pipeline(conn, batch, object())
    review.mark_reviewed(conn, ids[2], 't')
    travel.save(conn, ids[2], {'user': 't', 'kind': 'hotel', 'nights': 3, 'rooms': 1, 'factor_id': hotel})
    assert conn.execute("SELECT status FROM line_review WHERE purchase_line_id=%s", (ids[2],)).fetchone()[0] == 'needs_review'
    run.run_pipeline(conn, batch, object())
    rows = conn.execute("SELECT method,kgco2e,activity_unit FROM calc_line WHERE purchase_line_id=%s", (ids[2],)).fetchall()
    assert rows == [('average_data', pytest.approx(167.4), 'room.night')]
