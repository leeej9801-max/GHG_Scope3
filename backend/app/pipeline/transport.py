"""Cat.4 상류 운송·보관 입력: 거리 기반(t × km × 계수) 또는 지출 기반만 지원한다."""
from math import isfinite

from app.pipeline.capital import factor_snapshot

KIND = 'upstream_transport_input'
_TKM = {'tonkm', 'tkm', 'ton.km', 'tonㆍkm', 'ton・km', 'ton·km', 't.km', 't·km', 'tㆍkm', 't・km'}
_STORAGE = ('보관', '창고')
UNSUPPORTED = 'Cat.4 {}은(는) 미지원입니다. 거리 기반(질량·거리·운송수단 계수) 또는 지출 기반을 사용하세요'


def state(conn, line_id):
    saved = conn.execute("SELECT payload FROM evidence WHERE purchase_line_id=%s AND kind=%s ORDER BY id DESC LIMIT 1", (line_id, KIND)).fetchone()
    return {'input': saved[0] if saved else {}}


def is_storage(item):
    return any(word in str(item or '') for word in _STORAGE)


def normalize_unit(unit):
    key = ''.join(str(unit or '').split()).casefold()
    return 't.km' if key in _TKM else key


def check_factor(factor):
    """t·km 계수만 통과시킨다. 거부 사유를 ValueError로 낸다."""
    if not factor or factor.get('scope') != 'transport':
        raise ValueError('운송수단 계수(scope=transport)를 선택하세요')
    if factor.get('kgco2e') is None:
        raise ValueError('계수 값이 비어 있어 사용할 수 없습니다')
    if normalize_unit(factor.get('unit')) != 't.km':
        raise ValueError(f"계수 단위 {factor.get('unit')!r}는 t·km가 아니어서 사용할 수 없습니다(kg.km·pkm 제외)")
    return factor


def positive(value, label):
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f'{label}은(는) 양수여야 합니다') from None
    if not isfinite(number) or number <= 0:
        raise ValueError(f'{label}은(는) 양수여야 합니다')
    return number


def distance_ready(conn, record):
    """거리 기반 입력이 모두 유효하면 계수 스냅샷을, 아니면 None을 돌려준다."""
    try:
        positive(record.get('mass_t'), '질량'); positive(record.get('distance_km'), '거리')
        return check_factor(factor_snapshot(conn, record.get('factor_id')))
    except ValueError:
        return None


def save(conn, line_id, payload):
    from app.pipeline.review import _invalidate_line
    from app.pipeline.run import _evidence
    line = conn.execute("SELECT item_name,classification FROM purchase_line WHERE id=%s", (line_id,)).fetchone()
    if not line or (line[1] or {}).get('category') != 'cat4':
        raise ValueError('Cat.4 행에만 운송 입력을 저장할 수 있습니다')
    method = payload.get('method', 'auto')
    if method not in {'auto', 'distance_based', 'spend_based'}:
        raise ValueError(UNSUPPORTED.format(method))
    if not str(payload.get('user') or '').strip():
        raise ValueError('확인자가 필요합니다')
    record = {'method': method, 'user': payload['user'].strip()}
    given = any(payload.get(key) not in (None, '') for key in ('mass_t', 'distance_km', 'factor_id'))
    if method == 'distance_based' or (method == 'auto' and given):
        if is_storage(line[0]):
            raise ValueError('보관 행은 거리 기반이 아닌 지출 기반만 지원합니다')
        record.update(mass_t=positive(payload.get('mass_t'), '질량'), distance_km=positive(payload.get('distance_km'), '거리'),
                      factor_id=check_factor(factor_snapshot(conn, payload.get('factor_id')))['id'])
    _evidence(conn, line_id, KIND, record)
    _invalidate_line(conn, line_id, 'needs_review')
    return {'changed_line_ids': [line_id]}
