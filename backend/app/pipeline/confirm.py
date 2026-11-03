"""Category blockers and input-hash based confirmation."""
import hashlib
import json
from psycopg.types.json import Jsonb

from app.pipeline.run import _evidence


def blockers(conn, batch_id):
    counts = {s:0 for s in ("needs_form","needs_naics","needs_review","excluded_error")}
    ids = {s:[] for s in counts}
    for line_id,status in conn.execute("SELECT id,status FROM purchase_line JOIN line_review ON id=purchase_line_id WHERE batch_id=%s",(batch_id,)):
        if status in counts:
            counts[status]+=1; ids[status].append(line_id)
    from app.pipeline.capital import state, year_ready
    for lid, category, period, year, status, kg, assumptions in conn.execute(
        "SELECT p.id,p.classification->>'category',p.period,b.report_year,r.status,c.kgco2e,c.assumptions "
        "FROM purchase_line p JOIN import_batch b ON b.id=p.batch_id JOIN line_review r ON r.purchase_line_id=p.id "
        "LEFT JOIN LATERAL (SELECT kgco2e,assumptions FROM calc_line WHERE purchase_line_id=p.id ORDER BY id DESC LIMIT 1) c ON true WHERE p.batch_id=%s", (batch_id,)):
        if category not in {'cat1','cat2','cat4','cat5','cat6'}:
            continue
        invalid = kg is None or not (assumptions or {}).get('complete')
        invalid = invalid or (category == 'cat2' and not year_ready(period, year, state(conn, lid)['input']))
        if invalid and lid not in ids['excluded_error'] and status not in {'needs_form','needs_naics','needs_review'}:
            counts['excluded_error'] += 1
            ids['excluded_error'].append(lid)
    unresolved = conn.execute("SELECT e.purchase_line_id,e.payload->>'rule_id' FROM evidence e LEFT JOIN line_ack a ON a.purchase_line_id=e.purchase_line_id AND a.rule_id=e.payload->>'rule_id' WHERE e.kind='finding' AND e.payload->>'severity'='error' AND e.purchase_line_id IN (SELECT id FROM purchase_line WHERE batch_id=%s) AND a.purchase_line_id IS NULL",(batch_id,)).fetchall()
    results = [r[0] or {} for r in conn.execute("SELECT classification FROM purchase_line WHERE batch_id=%s", (batch_id,))]
    notices = {"undecided": sum(r.get("category") == "undecided" for r in results),
               "cost_payer_missing": sum("운송비 부담자 정보 필요" in r.get("warnings", []) for r in results)}
    return {"notices":notices,"counts":counts,"line_ids":ids,"unresolved_errors":[{"line_id":r[0],"rule_id":r[1]} for r in unresolved]}


def _canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),default=str)


def line_hash(conn,line_id):
    line=conn.execute("SELECT p.item_name,p.quantity,p.unit,p.amount,p.currency,p.supplier,p.period,b.report_year,r.selected_factor_id,r.form_text,r.naics_code FROM purchase_line p JOIN import_batch b ON b.id=p.batch_id JOIN line_review r ON r.purchase_line_id=p.id WHERE p.id=%s",(line_id,)).fetchone()
    if not line: raise ValueError(f"구매 행을 찾을 수 없습니다: {line_id}")
    inputs=conn.execute("SELECT kind,payload FROM line_input WHERE purchase_line_id=%s ORDER BY kind",(line_id,)).fetchall()
    factor=conn.execute("SELECT source,version,name,unit,kgco2e FROM factor WHERE id=%s",(line[8],)).fetchone() if line[8] else None
    spend=conn.execute("SELECT source,version,kgco2e_per_usd,usd_year,price_basis FROM spend_factor WHERE naics_code=%s ORDER BY id DESC LIMIT 1",(line[10],)).fetchone() if line[10] else None
    fx=conn.execute("SELECT year,currency,krw_per_unit,source FROM fx_rate WHERE year=%s AND currency='USD' ORDER BY is_override DESC,id DESC LIMIT 1",(line[7],)).fetchone() if line[10] else None
    calcs=conn.execute("SELECT assumptions FROM calc_line WHERE purchase_line_id=%s ORDER BY id",(line_id,)).fetchall()
    classification_inputs=conn.execute(
        "SELECT p.raw->>'fixed_asset',t.transport_party,t.cost_payer,p.classification "
        "FROM purchase_line p JOIN import_batch b ON b.id=p.batch_id "
        "LEFT JOIN supplier_transport t ON t.report_year=b.report_year AND t.supplier_id=p.supplier WHERE p.id=%s", (line_id,)).fetchone()
    body={"purchase":line[:7],"report_year":line[7],"selected_factor_id":line[8],"form_text":line[9],"naics_code":line[10],"factor":factor,"spend_factor":spend,"fx":fx,"supplier_inputs":inputs,"calc":calcs}
    from app.pipeline.classification import manual_for
    body["classification"] = classification_inputs
    body["manual_classification"] = manual_for(conn, line_id)
    if (classification_inputs[3] or {}).get('category') == 'cat2':
        from app.pipeline.capital import state, factor_snapshot
        capital = state(conn, line_id)
        body['capital'] = capital
        body['capital_factor'] = factor_snapshot(conn, capital['input'].get('factor_id'))
    if (classification_inputs[3] or {}).get('category') == 'cat4':
        from app.pipeline.transport import state as transport_state
        from app.pipeline.capital import factor_snapshot
        transport = transport_state(conn, line_id)
        body['transport'] = transport
        body['transport_factor'] = factor_snapshot(conn, transport['input'].get('factor_id'))
    if (classification_inputs[3] or {}).get('category') == 'cat5':
        from app.pipeline.waste import state as waste_state, _snapshot
        waste = waste_state(conn, line_id)
        body['waste'] = waste
        body['waste_factor'] = _snapshot(conn, waste['input'].get('factor_id'))
    if (classification_inputs[3] or {}).get('category') == 'cat6':
        from app.pipeline.travel import state as travel_state, _is_air
        from app.pipeline.capital import factor_snapshot
        travel = travel_state(conn, line_id)
        body['travel'] = travel
        body['travel_factor'] = factor_snapshot(conn, travel['input'].get('factor_id'))
        body['travel_rf_value'] = _is_air(conn, travel['input'].get('factor_id'))[1].get('kgco2e_rf_included')
    return hashlib.sha256(_canonical(body).encode()).hexdigest()


def _active(conn,batch_id):
    return conn.execute("SELECT id,scope_hash,line_hashes FROM category_confirmation WHERE batch_id=%s AND active ORDER BY id DESC LIMIT 1",(batch_id,)).fetchone()


def confirm_category(conn,batch_id,user):
    if not user or not user.strip(): raise ValueError("확정자가 필요합니다")
    blocked=blockers(conn,batch_id)
    if any(blocked["counts"].values()) or blocked["unresolved_errors"]:
        raise ValueError(f"카테고리 확정 차단: {blocked}")
    hashes={str(row[0]):line_hash(conn,row[0]) for row in conn.execute("SELECT id FROM purchase_line WHERE batch_id=%s ORDER BY id",(batch_id,))}
    scope=hashlib.sha256(_canonical(hashes).encode()).hexdigest()
    conn.execute("UPDATE category_confirmation SET active=false,invalidated_at=now(),invalidated_reason='새 확정 기록' WHERE batch_id=%s AND active",(batch_id,))
    cid=conn.execute("INSERT INTO category_confirmation (batch_id,confirmed_by,scope_hash,line_hashes) VALUES (%s,%s,%s,%s) RETURNING id",(batch_id,user.strip(),scope,Jsonb(hashes))).fetchone()[0]
    for lid,h in hashes.items(): _evidence(conn,int(lid),"confirm",{"confirmation_id":cid,"line_hash":h,"scope_hash":scope,"user":user.strip()})
    return {"id":cid,"batch_id":batch_id,"confirmed":True,"scope_hash":scope,"line_hashes":hashes}


def check_confirmation(conn,batch_id):
    saved=_active(conn,batch_id)
    if not saved: return {"confirmed":False,"changed_line_ids":[],"reason":"활성 확정 기록이 없습니다."}
    old=saved[2]
    current={str(r[0]):line_hash(conn,r[0]) for r in conn.execute("SELECT id FROM purchase_line WHERE batch_id=%s ORDER BY id",(batch_id,))}
    changed=sorted(int(k) for k in set(old)|set(current) if old.get(k)!=current.get(k))
    if changed:
        reason="입력 해시 변경: "+", ".join(map(str,changed))
        conn.execute("UPDATE category_confirmation SET active=false,invalidated_at=now(),invalidated_reason=%s WHERE id=%s",(reason,saved[0]))
        return {"confirmed":False,"changed_line_ids":changed,"reason":reason}
    return {"confirmed":True,"changed_line_ids":[],"scope_hash":saved[1]}
