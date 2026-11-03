"""Human review transitions and auditable inputs."""
from psycopg.types.json import Jsonb

from app.pipeline.forms import form_check
from app.pipeline.run import _evidence


def _line(conn, line_id):
    row = conn.execute("SELECT id,item_name FROM purchase_line WHERE id=%s", (line_id,)).fetchone()
    if not row:
        raise ValueError(f"구매 행을 찾을 수 없습니다: {line_id}")
    return row


def _invalidate_line(conn, line_id, status):
    conn.execute("DELETE FROM calc_line WHERE purchase_line_id=%s", (line_id,))
    conn.execute("UPDATE line_review SET status=CASE WHEN EXISTS (SELECT 1 FROM purchase_line WHERE id=%s AND classification->>'category' NOT IN ('cat1','cat2','cat4','cat5','cat6')) THEN 'excluded_category' ELSE %s END,reviewed_by=NULL,reviewed_at=NULL,updated_at=now() WHERE purchase_line_id=%s", (line_id,status,line_id))


def _top_candidate(conn, line_id):
    row = conn.execute("SELECT payload FROM evidence WHERE purchase_line_id=%s AND kind='match' ORDER BY id DESC LIMIT 1", (line_id,)).fetchone()
    return row[0].get("candidates", [])[0] if row and row[0].get("candidates") else None


def choose_form(conn, line_id, factor_id=None, free_text=None):
    _, item = _line(conn,line_id)
    if (factor_id is None) == (free_text is None):
        raise ValueError("형태 계수 또는 직접 입력 중 하나를 지정해야 합니다")
    if free_text is not None:
        if not str(free_text).strip():
            raise ValueError("형태 직접 입력이 비어 있습니다")
        conn.execute("UPDATE line_review SET selected_factor_id=NULL,form_text=%s,naics_code=NULL WHERE purchase_line_id=%s",(free_text.strip(),line_id))
        _invalidate_line(conn,line_id,"needs_naics")
        _evidence(conn,line_id,"form_selected",{"free_text":free_text.strip(),"fallback":"spend_based"})
        return "needs_naics"
    top = _top_candidate(conn,line_id)
    if not top:
        raise ValueError("매칭 후보가 없어 형태를 선택할 수 없습니다")
    check = form_check(item,top["name"])
    options = {row["factor_name"]:row for row in check.options}
    factor = conn.execute("SELECT id,name,source FROM factor WHERE id=%s",(factor_id,)).fetchone()
    if not factor or not any(factor[1] == row["factor_name"] and factor[2] == row["factor_source"] for row in options.values()):
        raise ValueError("형태 확인 선택지 밖의 계수입니다")
    conn.execute("UPDATE line_review SET selected_factor_id=%s,form_text=NULL,naics_code=NULL WHERE purchase_line_id=%s",(factor_id,line_id))
    _invalidate_line(conn,line_id,"needs_review")
    _evidence(conn,line_id,"form_selected",{"factor_id":factor_id,"factor_name":factor[1]})
    return "needs_review"


def choose_naics(conn, line_id, naics_code):
    _line(conn,line_id)
    row = conn.execute("SELECT id,title FROM spend_factor WHERE naics_code=%s ORDER BY id DESC LIMIT 1",(naics_code,)).fetchone()
    if not row:
        raise ValueError(f"업종 계수를 찾을 수 없습니다: {naics_code}")
    conn.execute("UPDATE line_review SET naics_code=%s,updated_at=now() WHERE purchase_line_id=%s",(naics_code,line_id))
    _invalidate_line(conn,line_id,"needs_review")
    _evidence(conn,line_id,"naics_selected",{"naics_code":naics_code,"title":row[1]})
    return "needs_review"


def mark_reviewed(conn, line_id, user):
    row = conn.execute("SELECT status FROM line_review WHERE purchase_line_id=%s",(line_id,)).fetchone()
    if not row:
        raise ValueError(f"구매 행을 찾을 수 없습니다: {line_id}")
    if row[0] == "excluded_category":
        raise ValueError("Cat.1·2·4 밖으로 분류된 행은 검토·확정 대상이 아닙니다")
    if row[0] in {"needs_form","needs_naics"}:
        raise ValueError(f"{row[0]} 상태를 먼저 해소해야 합니다")
    calc = conn.execute('SELECT kgco2e,assumptions FROM calc_line WHERE purchase_line_id=%s ORDER BY id DESC LIMIT 1', (line_id,)).fetchone()
    if row[0] == 'excluded_error' or not calc or calc[0] is None or not calc[1].get('complete'):
        raise ValueError('미계산·오류·불완전 행은 검토 완료할 수 없습니다')
    if not user or not user.strip():
        raise ValueError("검토자가 필요합니다")
    conn.execute("UPDATE line_review SET status='reviewed',reviewed_by=%s,reviewed_at=now(),updated_at=now() WHERE purchase_line_id=%s",(user.strip(),line_id))
    _evidence(conn,line_id,"reviewed",{"user":user.strip()})
    return "reviewed"


def mark_reviewed_bulk(conn, line_ids, user):
    if not user or not user.strip():
        return {"reviewed": [], "skipped": [{"line_id": lid, "reason": "검토자가 필요합니다"} for lid in line_ids]}
    reviewed, skipped = [], []
    for line_id in dict.fromkeys(line_ids):
        try:
            mark_reviewed(conn, line_id, user)
            reviewed.append(line_id)
        except ValueError as exc:
            skipped.append({"line_id": line_id, "reason": str(exc)})
    return {"reviewed": reviewed, "skipped": skipped}


def ack_finding(conn, line_id, rule_id, reason, user):
    _line(conn,line_id)
    if not reason or not reason.strip():
        raise ValueError("예외 승인 사유가 필요합니다")
    if not user or not user.strip():
        raise ValueError("승인자가 필요합니다")
    finding = conn.execute("SELECT payload FROM evidence WHERE purchase_line_id=%s AND kind='finding' ORDER BY id DESC",(line_id,)).fetchall()
    if not any(row[0].get("rule_id")==rule_id and row[0].get("severity")=="error" for row in finding):
        raise ValueError("미승인 error 발견을 찾을 수 없습니다")
    conn.execute("INSERT INTO line_ack (purchase_line_id,rule_id,reason,acked_by) VALUES (%s,%s,%s,%s) ON CONFLICT (purchase_line_id,rule_id) DO UPDATE SET reason=EXCLUDED.reason,acked_by=EXCLUDED.acked_by,acked_at=now()",(line_id,rule_id,reason.strip(),user.strip()))
    _evidence(conn,line_id,"ack",{"rule_id":rule_id,"reason":reason.strip(),"user":user.strip()})
    return True


def input_supplier(conn, line_id, kind, payload):
    _line(conn,line_id)
    if kind not in {"pcf","hybrid"}:
        raise ValueError("kind는 pcf 또는 hybrid여야 합니다")
    if not isinstance(payload,dict):
        raise ValueError("공급사 입력은 객체여야 합니다")
    if kind == "pcf" and not {"kgco2e","unit"}.issubset(payload):
        raise ValueError("pcf에는 kgco2e와 unit이 필요합니다")
    if kind == "hybrid" and not {"scope12_allocated_kgco2e","materials","other_upstream"}.issubset(payload):
        raise ValueError("hybrid에는 Scope 1·2 할당분, 투입 소재, 기타 상류 필드가 필요합니다")
    conn.execute("INSERT INTO line_input (purchase_line_id,kind,payload) VALUES (%s,%s,%s) ON CONFLICT (purchase_line_id,kind) DO UPDATE SET payload=EXCLUDED.payload,updated_at=now()",(line_id,kind,Jsonb(payload)))
    _invalidate_line(conn,line_id,"needs_review")
    _evidence(conn,line_id,"supplier_input",{"kind":kind,"payload":payload})
    return True
