"""Cat.5 사업장 폐기물 입력. 행 하나는 폐기물 한 종류 x 처리 방법 하나(활동량 x scope=waste 계수)이고, 입력이 없으면 지출 기반이다."""
from dataclasses import replace

from psycopg.types.json import Jsonb

from app.methods.calc import calc_average_data
from app.pipeline.capital import factor_snapshot
from app.pipeline.transport import positive

KIND = 'waste_input'
UNITS = {'kg', 'ton', 'm3'}
UNSUPPORTED = 'Cat.5 {}은(는) 미지원입니다. 폐기물 종류·처리별 계수(평균 데이터)와 지출 기반만 사용하세요'
# 처리 방법은 category_minor(keiti 정확 일치) 다음 이름 키워드로 정한다. kr_lci는 category_minor가 모두 같아 이름으로만 구분한다.
_TREATMENT = (('소각', '소각'), ('매립', '매립'), ('재활용', '재활용'), ('폐수', '폐수 처리'), ('하수', '폐수 처리'))
_NOTE = {
    '재활용': 'LCA 기반 계수, GHG Protocol 컷오프 기준보다 보수적일 수 있음',
    '소각': '에너지 회수 여부 미구분, 연소 배출 포함(보수적)',
}


def treatment(factor):
    minor = str(factor.get('category_minor') or '').strip()
    if minor in {'소각', '매립', '재활용'}:
        return minor
    for key, label in _TREATMENT:
        if key in str(factor.get('name') or ''):
            return label
    return None


def state(conn, line_id):
    saved = conn.execute("SELECT payload FROM evidence WHERE purchase_line_id=%s AND kind=%s ORDER BY id DESC LIMIT 1", (line_id, KIND)).fetchone()
    return {'input': saved[0] if saved else {}}


def _snapshot(conn, factor_id):
    row = conn.execute("SELECT category_minor FROM factor WHERE id=%s", (factor_id,)).fetchone()
    factor = factor_snapshot(conn, factor_id)
    return factor and {**factor, 'category_minor': row[0]}


def check_factor(factor):
    """scope=waste, 값 있음, 단위 kg/ton/m3만 통과한다."""
    if not factor or factor.get('scope') != 'waste':
        raise ValueError('폐기물 계수(scope=waste)를 선택하세요')
    if factor.get('kgco2e') is None:
        raise ValueError('계수 값이 비어 있어 사용할 수 없습니다')
    if str(factor.get('unit') or '').strip().casefold() not in UNITS:
        raise ValueError(f"계수 단위 {factor.get('unit')!r}는 kg·ton·m3가 아니어서 사용할 수 없습니다")
    return factor


def _unit(value):
    unit = str(value or '').strip().casefold()
    if unit in {'t', 'tonne', 'tons'}:
        unit = 'ton'
    if unit not in UNITS:
        raise ValueError('활동량 단위는 kg·ton·m3만 사용할 수 있습니다')
    return unit


def _calc_unit(unit):
    return 't' if unit.strip().casefold() == 'ton' else unit


def _check_units(unit, factor):
    # kg<->ton만 환산한다. m3는 질량으로 환산하지 않는다.
    fu = factor['unit'].strip().casefold()
    if (unit == 'm3') != (fu == 'm3'):
        raise ValueError(f"활동량 단위 {unit!r}와 계수 분모 단위 {fu!r}가 다릅니다(m3는 kg·ton으로 환산하지 않습니다)")


def ready(conn, record):
    """입력이 모두 유효하면 계수 스냅샷을, 아니면 None을 돌려준다."""
    try:
        factor = check_factor(_snapshot(conn, record.get('factor_id')))
        positive(record.get('quantity'), '처리량')
        _check_units(_unit(record.get('unit')), factor)
        return factor
    except ValueError:
        return None


def save(conn, line_id, payload):
    from app.pipeline.review import _invalidate_line
    from app.pipeline.run import _evidence
    line = conn.execute("SELECT classification FROM purchase_line WHERE id=%s", (line_id,)).fetchone()
    if not line or (line[0] or {}).get('category') != 'cat5':
        raise ValueError('Cat.5 행에만 폐기물 입력을 저장할 수 있습니다')
    method = payload.get('method', 'auto')
    if method not in {'auto', 'average_data', 'spend_based'}:
        raise ValueError(UNSUPPORTED.format(method))
    if not str(payload.get('user') or '').strip():
        raise ValueError('확인자가 필요합니다')
    record = {'method': method, 'user': payload['user'].strip()}
    given = any(payload.get(key) not in (None, '') for key in ('quantity', 'factor_id'))
    if method == 'average_data' or (method == 'auto' and given):
        factor = check_factor(_snapshot(conn, payload.get('factor_id')))
        unit = _unit(payload.get('unit'))
        _check_units(unit, factor)
        record.update(quantity=positive(payload.get('quantity'), '처리량'), unit=unit, factor_id=factor['id'])
    _evidence(conn, line_id, KIND, record)
    _invalidate_line(conn, line_id, 'needs_review')
    return {'changed_line_ids': [line_id]}


def calculate(conn, line, method, report_year):
    """처리량 x 폐기물 계수. 처리 방법별 가정 문구를 결과에 남긴다."""
    from app.quality.dqi import score_dqi
    record = state(conn, line['id'])['input']
    factor = check_factor(_snapshot(conn, record.get('factor_id')))
    unit = _unit(record.get('unit'))
    _check_units(unit, factor)
    quantity = positive(record['quantity'], '처리량')
    result = replace(calc_average_data(quantity, _calc_unit(unit), float(factor['kgco2e']), _calc_unit(factor['unit'])), method=method)
    kind = treatment(factor)
    result.assumptions.append(f'처리 방법: {kind or "미구분"}')
    if _NOTE.get(kind):
        result.assumptions.append(_NOTE[kind])
    result.inputs.update(treatment=kind, factor_name=factor['name'], factor_source=factor['source'])
    dqi = score_dqi(factor, method, False, report_year, completeness='좋음')
    conn.execute("INSERT INTO calc_line (purchase_line_id,method,activity_value,activity_unit,factor_id,kgco2e,dqi,assumptions) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                 (line['id'], method, quantity, unit, factor['id'], result.kgco2e, Jsonb(dqi),
                  Jsonb({'inputs': result.inputs, 'assumptions': result.assumptions, 'complete': result.complete, 'missing': result.missing, 'formula': result.formula})))
    return result
