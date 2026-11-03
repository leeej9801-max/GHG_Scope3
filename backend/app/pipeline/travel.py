"""Cat.6 출장 입력. 행 하나는 교통(거리 기반: km x 인원 x pkm 계수) 또는 숙박(박 x 객실 x 객실박 계수) 중 하나이고, 입력이 없으면 지출 기반이다."""
from psycopg.types.json import Jsonb

from app.methods.calc import calc_average_data
from app.pipeline.capital import factor_snapshot
from app.pipeline.transport import positive

KIND = 'business_travel_input'
_PKM = {'passenger.km', 'pkm', 'passenger-km', 'p.km', 'passenger·km'}
_NIGHT = {'room.night', 'roomnight', 'room-night', 'room per night', 'room.nights'}
UNSUPPORTED = 'Cat.6 {}은(는) 미지원입니다. 거리 기반(교통) · 숙박 · 지출 기반만 사용하세요'


def state(conn, line_id):
    saved = conn.execute("SELECT payload FROM evidence WHERE purchase_line_id=%s AND kind=%s ORDER BY id DESC LIMIT 1", (line_id, KIND)).fetchone()
    return {'input': saved[0] if saved else {}}


def _or1(value):
    return 1 if value in (None, '') else value


def _unit(unit):
    return ''.join(str(unit or '').split()).casefold()


def check_factor(factor, kind):
    """교통은 pkm 계수(scope travel/transport), 숙박은 room.night 계수(scope hotel)만 통과한다."""
    scope = {'transport': ('travel', 'transport'), 'hotel': ('hotel',)}[kind]
    if not factor or factor.get('scope') not in scope:
        raise ValueError('교통 계수(scope=travel)를 선택하세요' if kind == 'transport' else '숙박 계수(scope=hotel)를 선택하세요')
    if factor.get('kgco2e') is None:
        raise ValueError('계수 값이 비어 있어 사용할 수 없습니다')
    ok = _unit(factor.get('unit')) in (_PKM if kind == 'transport' else _NIGHT)
    if not ok:
        raise ValueError(f"계수 단위 {factor.get('unit')!r}는 {'pkm' if kind == 'transport' else '객실박'}이 아니어서 사용할 수 없습니다")
    return factor


def _is_air(conn, factor_id):
    row = conn.execute("SELECT raw FROM factor WHERE id=%s", (factor_id,)).fetchone()
    raw = (row[0] if row else None) or {}
    return raw.get('kgco2e_rf_included') is not None, raw


def applied_factor(conn, record):
    """기록된 입력으로 실제 적용할 계수값과 RF 적용 여부·사유를 낸다. 항공만 RF 포함값을 쓸 수 있다."""
    factor = check_factor(factor_snapshot(conn, record.get('factor_id')), 'transport')
    air, raw = _is_air(conn, factor['id'])
    wanted = bool(record.get('rf'))
    if wanted and air:
        return {**factor, 'kgco2e': float(raw['kgco2e_rf_included'])}, True, 'RF 포함 계수 적용'
    if wanted:
        return factor, False, 'RF는 항공 계수에만 적용되어 무시했습니다'
    return factor, False, 'RF 제외 계수'


def ready(conn, record):
    """입력이 모두 유효하면 계수 스냅샷을, 아니면 None을 돌려준다."""
    try:
        if record.get('kind') == 'hotel':
            positive(record.get('nights'), '숙박 박수'); positive(record.get('rooms'), '객실 수')
            return check_factor(factor_snapshot(conn, record.get('factor_id')), 'hotel')
        positive(record.get('distance_km'), '거리'); positive(record.get('persons'), '인원')
        return applied_factor(conn, record)[0]
    except ValueError:
        return None


def save(conn, line_id, payload):
    from app.pipeline.review import _invalidate_line
    from app.pipeline.run import _evidence
    line = conn.execute("SELECT classification FROM purchase_line WHERE id=%s", (line_id,)).fetchone()
    if not line or (line[0] or {}).get('category') != 'cat6':
        raise ValueError('Cat.6 행에만 출장 입력을 저장할 수 있습니다')
    kind = payload.get('kind') or 'transport'
    if kind not in {'transport', 'hotel'}:
        raise ValueError(UNSUPPORTED.format(kind))
    method = payload.get('method', 'auto')
    if method not in {'auto', 'distance_based', 'average_data', 'spend_based'}:
        raise ValueError(UNSUPPORTED.format(method))
    if not str(payload.get('user') or '').strip():
        raise ValueError('확인자가 필요합니다')
    record = {'kind': kind, 'method': method, 'user': payload['user'].strip()}
    given = any(payload.get(key) not in (None, '') for key in ('distance_km', 'nights', 'factor_id'))
    if method in {'distance_based', 'average_data'} or (method == 'auto' and given):
        if method != 'auto' and (kind == 'transport') == (method == 'average_data'):
            raise ValueError('교통은 거리 기반, 숙박은 객실박 기반 방법만 선택할 수 있습니다')
        if kind == 'transport':
            record.update(distance_km=positive(payload.get('distance_km'), '거리'), persons=positive(_or1(payload.get('persons')), '인원'),
                          rf=bool(payload.get('rf')))
        else:
            record.update(nights=positive(payload.get('nights'), '숙박 박수'), rooms=positive(_or1(payload.get('rooms')), '객실 수'))
        record['factor_id'] = check_factor(factor_snapshot(conn, payload.get('factor_id')), kind)['id']
    _evidence(conn, line_id, KIND, record)
    _invalidate_line(conn, line_id, 'needs_review')
    return {'changed_line_ids': [line_id]}


def calculate(conn, line, method, report_year):
    """교통·숙박 활동량 x 계수. 교통과 숙박은 행이 달라 합산하지 않는다. 계수·결과를 함께 돌려준다."""
    from dataclasses import replace
    from app.quality.dqi import score_dqi
    record = state(conn, line['id'])['input']
    if record.get('kind') == 'hotel':
        factor = check_factor(factor_snapshot(conn, record.get('factor_id')), 'hotel')
        quantity, unit = positive(record['nights'], '숙박 박수') * positive(record['rooms'], '객실 수'), 'room.night'
        result = replace(calc_average_data(quantity, unit, float(factor['kgco2e']), unit), method=method)
        result.inputs.update(nights=record['nights'], rooms=record['rooms'], kind='hotel', factor_name=factor['name'], factor_source=factor['source'])
    else:
        factor, applied, reason = applied_factor(conn, record)
        quantity, unit = positive(record['distance_km'], '거리') * positive(record['persons'], '인원'), 'passenger.km'
        result = replace(calc_average_data(quantity, unit, float(factor['kgco2e']), unit), method=method)
        result.inputs.update(distance_km=record['distance_km'], persons=record['persons'], rf_requested=bool(record.get('rf')), rf_applied=applied, rf_reason=reason, kind='transport', factor_name=factor['name'], factor_source=factor['source'])
    dqi = score_dqi(factor, method, False, report_year, completeness='좋음')
    conn.execute("INSERT INTO calc_line (purchase_line_id,method,activity_value,activity_unit,factor_id,kgco2e,dqi,assumptions) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                 (line['id'], method, quantity, unit, factor['id'], result.kgco2e, Jsonb(dqi),
                  Jsonb({'inputs': result.inputs, 'assumptions': result.assumptions, 'complete': result.complete, 'missing': result.missing, 'formula': result.formula})))
    return result
