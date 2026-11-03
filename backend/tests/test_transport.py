"""Cat.4 upstream transport/storage: fixed synthetic answers in pipeline_db's temporary schema."""
import csv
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
from app.pipeline import capital, classification, confirm, review, run, transport
from test_pipeline_db import pipeline_db

TRUCK = 0.192419625
ROWS = [('부품', 'N', 'S0'), ('장비', 'Y', 'S1'), ('트럭 운송', 'N', 'S2'), ('택배 서비스', 'N', 'S2'),
        ('창고 보관', 'N', 'S2'), ('화물 운송', 'N', 'S3'), ('부품 구매', '', 'S4')]


def factor(conn, name, unit, value, scope='transport'):
    return conn.execute("INSERT INTO factor(source,version,name,category_major,category_minor,unit,kgco2e,scope,reference_year,geography,raw) VALUES ('synthetic','v1',%s,'x','x',%s,%s,%s,2024,'KR',jsonb_build_object('n',%s::text)) RETURNING id", (name, unit, value, scope, name)).fetchone()[0]


def setup(conn, tmp_path, monkeypatch):
    path = tmp_path / 't.csv'
    with path.open('w', encoding='utf8', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['line_id', 'item_name', 'quantity', 'unit', 'amount', 'currency', 'supplier_id', 'period', 'fixed_asset'])
        for i, (item, fixed, supplier) in enumerate(ROWS):
            writer.writerow([i, item, 2, '개', 100, 'USD', supplier, '2024-01', fixed])
    batch = run.import_lines(conn, path, 'cat1', 2024)
    ids = [r[0] for r in conn.execute('SELECT id FROM purchase_line WHERE batch_id=%s ORDER BY id', (batch,))]
    truck = factor(conn, '트럭', 'ton.km', TRUCK)
    conn.execute("INSERT INTO spend_factor(source,version,naics_code,title,kgco2e_per_usd,usd_year,price_basis,raw) VALUES ('synthetic','1','123','운송',0.5,2024,'with_margins','{}')")
    conn.execute("INSERT INTO fx_rate(year,currency,krw_per_unit,source) VALUES (2024,'USD',1300,'synthetic')")
    classification.save_transport(conn, batch, [{'supplier_id': 'S2', 'transport_party': 'third', 'cost_payer': 'self'},
                                                {'supplier_id': 'S3', 'transport_party': 'own', 'cost_payer': 'self'}])
    monkeypatch.setattr(run, 'match_item', lambda *a, **k: MatchResult('none', 'confidence'))
    return batch, ids, truck


def test_unit_variants_and_rejections(pipeline_db):
    for unit in ('tonkm', 'tkm', 'ton.km', 'tonㆍkm', 'ton・km', 'ton·km', 'T·km'):
        assert transport.normalize_unit(unit) == 't.km'
    for unit, value in (('kg.km', 1), ('pkm', 1), ('ton.km', None)):
        with pytest.raises(ValueError):
            transport.check_factor({'scope': 'transport', 'unit': unit, 'kgco2e': value})
    with pytest.raises(ValueError):
        transport.check_factor({'scope': 'product', 'unit': 'ton.km', 'kgco2e': 1})
    for bad in (0, -1, None, 'x', float('nan')):
        with pytest.raises(ValueError):
            transport.positive(bad, '질량')


def test_distance_spend_storage_and_mixed_exports(pipeline_db, tmp_path, monkeypatch):
    conn, _ = pipeline_db
    batch, ids, truck = setup(conn, tmp_path, monkeypatch)
    for lid in ids[:2]:
        review.input_supplier(conn, lid, 'pcf', {'kgco2e': 3, 'unit': '개'})
    run.run_pipeline(conn, batch, object())  # classifies rows
    capital.save(conn, ids[1], {'method': 'supplier_specific', 'acquisition_year': 2024, 'user': 't', 'boundary': 'cradle_to_gate', 'source': 'synthetic product v1 document'})
    kg_km, pkm, empty = factor(conn, 'kg', 'kg.km', 1), factor(conn, '여객', 'pkm', 1), factor(conn, '빈값', 'tonkm', None)
    cats = [r[0] for r in conn.execute("SELECT classification->>'category' FROM purchase_line WHERE batch_id=%s ORDER BY id", (batch,))]
    assert cats == ['cat1', 'cat2', 'cat4', 'cat4', 'cat4', 'scope12', 'undecided']
    base = {'user': 't', 'method': 'distance_based', 'mass_t': 10, 'distance_km': 250}
    for bad in ({'factor_id': kg_km}, {'factor_id': pkm}, {'factor_id': empty}, {'factor_id': truck, 'mass_t': 0}, {'factor_id': truck, 'distance_km': -1}):
        with pytest.raises(ValueError):
            transport.save(conn, ids[2], {**base, **bad})
    for unsupported in ('fuel_based', 'hybrid', 'supplier_specific', 'average_data'):
        with pytest.raises(ValueError, match='거리 기반'):
            transport.save(conn, ids[2], {**base, 'method': unsupported, 'factor_id': truck})
    with pytest.raises(ValueError, match='보관'):
        transport.save(conn, ids[4], {**base, 'factor_id': truck})
    with pytest.raises(ValueError):
        transport.save(conn, ids[0], {**base, 'factor_id': truck})
    # No distance input: auto falls back to spend_based; without NAICS it waits for a human.
    cat4 = [ids[2], ids[3], ids[4]]
    assert conn.execute("SELECT status FROM line_review WHERE purchase_line_id=ANY(%s)", (cat4,)).fetchall() == [('needs_naics',)] * 3
    assert not conn.execute("SELECT 1 FROM calc_line WHERE purchase_line_id=ANY(%s)", (cat4,)).fetchone()
    for lid in cat4:
        review.choose_naics(conn, lid, '123')
    transport.save(conn, ids[2], {**base, 'factor_id': truck})
    run.run_pipeline(conn, batch, object())
    answers = conn.execute("SELECT purchase_line_id,method,kgco2e,activity_value,activity_unit FROM calc_line ORDER BY purchase_line_id").fetchall()
    assert [a[:2] for a in answers] == [(ids[0], 'supplier_specific'), (ids[1], 'supplier_specific'), (ids[2], 'distance_based'), (ids[3], 'spend_based'), (ids[4], 'spend_based')]
    assert answers[2][2:] == (pytest.approx(481.0490625), 2500, 't.km')
    assert answers[3][2] == answers[4][2] == 50 * 1  # 100 USD x 0.5 kgCO2e/USD
    assert conn.execute("SELECT count(*) FROM line_review WHERE status='excluded_category'").fetchone()[0] == 2
    for lid in ids[:5]:
        review.mark_reviewed(conn, lid, 't')
    confirm.confirm_category(conn, batch, 't')
    data = collect_batch(conn, batch)
    summary = {r['카테고리']: r['배출량 (kgCO2e)'] for r in build_report(data)['요약']}
    assert summary['cat4'] == pytest.approx(581.0490625)
    assert sum(summary.values()) == pytest.approx(sum(a[2] for a in answers))  # no double counting
    class Connection:
        def __enter__(self): return self
        def __exit__(self, *_): pass
    monkeypatch.setattr(export_routes, 'collect_batch', lambda *_: data)
    monkeypatch.setattr(export_routes, 'conninfo', lambda: 'unused')
    monkeypatch.setattr(export_routes.psycopg, 'connect', lambda _: Connection())
    client = TestClient(app)
    for package in ('report', 'verifier'):
        url = f'/batches/{batch}/export?package={package}'
        assert any(r.get('카테고리') == 'cat4' for rows in client.get(url + '&format=json').json().values() for r in rows)
        with ZipFile(BytesIO(client.get(url + '&format=csv').content)) as z:
            assert any('cat4' in z.read(n).decode('utf-8-sig') for n in z.namelist())
        wb = load_workbook(BytesIO(client.get(url + '&format=xlsx').content))
        assert any(c.value == 'cat4' for sheet in wb for row in sheet for c in row)
        wb.close()
    exported = {r['카테고리']: r['배출량 (kgCO2e)'] for r in client.get(f'/batches/{batch}/export?package=report&format=json').json()['요약']}
    assert exported == summary
    recalc = client.get(f'/batches/{batch}/export?package=verifier&format=json').json()['재계산입력']
    row = next(r for r in recalc if r['행 ID'] == ids[2])
    assert (row['수량'], row['단위'], row['계수값']) == (2500, 't.km', TRUCK)
    # Input change after confirmation invalidates it; reclassifying leaves no stale calculation.
    assert confirm.check_confirmation(conn, batch)['confirmed']
    transport.save(conn, ids[2], {**base, 'factor_id': truck, 'distance_km': 300})
    assert not confirm.check_confirmation(conn, batch)['confirmed']
    classification.set_manual(conn, ids[2], 'cat7', '품목 재분류', 't')
    run.run_pipeline(conn, batch, object())
    assert not conn.execute("SELECT 1 FROM calc_line WHERE purchase_line_id=%s", (ids[2],)).fetchone()


def test_user_can_fix_spend_over_complete_distance_input(pipeline_db, tmp_path, monkeypatch):
    conn, _ = pipeline_db
    batch, ids, truck = setup(conn, tmp_path, monkeypatch)
    run.run_pipeline(conn, batch, object())
    review.choose_naics(conn, ids[2], '123')
    transport.save(conn, ids[2], {'user': 't', 'method': 'spend_based'})
    run.run_pipeline(conn, batch, object())
    assert conn.execute("SELECT method,kgco2e FROM calc_line WHERE purchase_line_id=%s", (ids[2],)).fetchone() == ('spend_based', 50)
    transport.save(conn, ids[2], {'user': 't', 'mass_t': 10, 'distance_km': 250, 'factor_id': truck})
    run.run_pipeline(conn, batch, object())
    assert conn.execute("SELECT method FROM calc_line WHERE purchase_line_id=%s ORDER BY id DESC", (ids[2],)).fetchone() == ('distance_based',)
