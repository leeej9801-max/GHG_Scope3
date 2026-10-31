"""Cat.2 human suitability and acquisition-year records; no new calculator."""
import re
from datetime import date, datetime
from psycopg.types.json import Jsonb

from app.matching.match import normalize
from app.methods.calc import calc_average_data


def state(conn, line_id):
    saved = conn.execute("SELECT payload FROM evidence WHERE purchase_line_id=%s AND kind='capital_input' ORDER BY id DESC LIMIT 1", (line_id,)).fetchone()
    pcf = conn.execute("SELECT payload FROM line_input WHERE purchase_line_id=%s AND kind='pcf'", (line_id,)).fetchone()
    pcf = pcf[0] if pcf else None
    shared = None
    if pcf and pcf.get('supplier_data_id'):
        row = conn.execute("SELECT raw FROM supplier_data WHERE id=%s", (pcf['supplier_data_id'],)).fetchone()
        item = conn.execute("SELECT item_name FROM purchase_line WHERE id=%s", (line_id,)).fetchone()
        shared = ((row[0] or {}).get('capital_confirmations') or {}).get(normalize(item[0])) if row else None
    return {'input': saved[0] if saved else {}, 'pcf': pcf, 'shared': shared}


def factor_snapshot(conn, factor_id):
    row = conn.execute("SELECT id,name,source,version,unit,kgco2e,scope,reference_year,geography FROM factor WHERE id=%s", (factor_id,)).fetchone()
    return dict(zip(('id','name','source','version','unit','kgco2e','scope','reference_year','geography'), row)) if row else None


def suitable(record, material, item, unit):
    return bool(record and material and record.get('boundary') == 'cradle_to_gate'
                and str(record.get('source') or '').strip() and str(record.get('user') or '').strip()
                and record.get('product') == normalize(item) and record.get('material') == material
                and record.get('unit') == unit)


def reusable_average(conn, line_id, factor_id):
    line = conn.execute('SELECT item_name,unit FROM purchase_line WHERE id=%s', (line_id,)).fetchone()
    if not line:
        raise ValueError('구매 행을 찾을 수 없습니다')
    material = factor_snapshot(conn, factor_id)
    records = conn.execute("SELECT payload FROM evidence WHERE kind='capital_input' AND payload->>'method'='average_data' AND payload->>'product'=%s ORDER BY id DESC", (normalize(line[0]),))
    for record, in records:
        if suitable(record, material, *line):
            return {key: record[key] for key in ('boundary','source','user')}
    return None


def year_ready(period, report_year, record):
    # Accept only a single ledger year/date; ranges and unknown formats need an explanation.
    match = re.fullmatch(r'\s*(\d{4})(?:-\d{2}(?:-\d{2}(?:T.*)?)?)?\s*', str(period or ''))
    ledger_year = None
    if match:
        value = str(period).strip()
        try:
            if len(value) == 4:
                ledger_year = date(int(value), 1, 1).year
            elif len(value) == 7:
                ledger_year = date.fromisoformat(value + '-01').year
            else:
                ledger_year = datetime.fromisoformat(value).year
        except ValueError:
            pass
    return bool(record.get('acquisition_year') == report_year and
                (ledger_year == report_year or str(record.get('period_reason') or '').strip()))


def save(conn, line_id, payload):
    from app.pipeline.review import _invalidate_line
    from app.pipeline.run import _evidence
    line = conn.execute("SELECT p.item_name,p.unit,p.period,p.classification,b.report_year FROM purchase_line p JOIN import_batch b ON b.id=p.batch_id WHERE p.id=%s", (line_id,)).fetchone()
    if not line or (line[3] or {}).get('category') != 'cat2':
        raise ValueError('Cat.2 행에만 자본재 확인을 저장할 수 있습니다')
    item, unit, period, _, year = line
    method = payload.get('method', 'auto')
    if method not in {'auto','supplier_specific','average_data','spend_based'}:
        raise ValueError('Cat.2 hybrid는 미지원입니다. 제품 PCF·평균 제품 계수·지출 기반을 사용하세요')
    if not str(payload.get('user') or '').strip():
        raise ValueError('확인자가 필요합니다')
    record = {**payload, 'product': normalize(item)}
    if not year_ready(period, year, record):
        raise ValueError('취득연도는 보고연도여야 합니다. 원장 기간 불일치·확인불가는 확인 사유가 필요합니다')
    material = None
    if method == 'average_data':
        material = factor_snapshot(conn, payload.get('factor_id'))
        if not material or material['scope'] != 'product' or material['kgco2e'] is None:
            raise ValueError('제품 범위의 평균 제품 계수를 선택하세요')
    elif method == 'supplier_specific':
        material = state(conn, line_id)['pcf']
        if not material:
            raise ValueError('먼저 제품 PCF 자료를 입력하거나 연결하세요')
    if material:
        try:
            calc_average_data(1, unit, material['kgco2e'], material['unit'])
        except (TypeError, KeyError) as exc:
            raise ValueError('제품 자료의 계수값·단위 정보가 필요합니다') from exc
        record['material'] = material
        record['unit'] = unit
        if not suitable(record, material, item, unit):
            raise ValueError('해당 제품 생산단계 cradle-to-gate 경계·단위·문서 출처 확인이 필요합니다')
    affected = {line_id}
    if method == 'supplier_specific' and material.get('supplier_data_id'):
        did = material['supplier_data_id']
        raw = conn.execute('SELECT raw FROM supplier_data WHERE id=%s FOR UPDATE', (did,)).fetchone()[0] or {}
        raw.setdefault('capital_confirmations', {})[normalize(item)] = record
        conn.execute('UPDATE supplier_data SET raw=%s WHERE id=%s', (Jsonb(raw), did))
        affected.update(lid for lid, name in conn.execute("SELECT p.id,p.item_name FROM purchase_line p JOIN supplier_link l ON l.purchase_line_id=p.id WHERE l.supplier_data_id=%s AND p.classification->>'category'='cat2'", (did,)) if normalize(name) == normalize(item))
    _evidence(conn, line_id, 'capital_input', record)
    for lid in affected:
        _invalidate_line(conn, lid, 'needs_review')
    return {'changed_line_ids': sorted(affected)}
