"""Import and calculate purchase rows using the shared deterministic modules."""
import csv
from dataclasses import replace
from pathlib import Path

from psycopg.types.json import Jsonb
from app.classification import classify, with_manual

from app.factors.fx import fx_for
from app.matching.match import match_item, normalize
from app.methods.calc import Activity, UnitMismatch, calc_average_data, calc_hybrid, calc_supplier_specific
from app.methods.decide import Available, decide
from app.methods.spend import calc_spend_based
from app.quality.dqi import score_dqi
from app.quality.rules import run_rules
from app.pipeline.forms import form_check
from app.pipeline.states import StatusInput, decide_status

IMPORT_COLUMNS = {"line_id", "item_name", "quantity", "unit", "amount", "currency", "supplier_id", "period"}


def _evidence(conn, line_id, kind, payload):
    conn.execute("INSERT INTO evidence (purchase_line_id, kind, payload) VALUES (%s,%s,%s)", (line_id, kind, Jsonb(payload)))


def import_lines(conn, csv_path, category, report_year):
    path = Path(csv_path)
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = set(reader.fieldnames or ())
        missing = IMPORT_COLUMNS - fields
        if missing:
            raise ValueError(f"CSV 필수 열이 없습니다: {', '.join(sorted(missing))}")
        if "item_key" in fields:
            raise ValueError("item_key는 입력 CSV에 허용되지 않습니다")
        records = list(reader)
    for record in records:
        fixed = (record.get("fixed_asset") or record.get("고정자산 여부") or "").strip()
        if fixed not in {"", "Y", "N"}:
            raise ValueError("고정자산 여부는 Y/N 또는 빈 값이어야 합니다")
        record["fixed_asset"] = fixed
    batch = conn.execute("INSERT INTO import_batch (category, report_year, source_name) VALUES (%s,%s,%s) RETURNING id", (category, int(report_year), path.name)).fetchone()[0]
    for record in records:
        def number(key):
            return float(record[key]) if record.get(key, "").strip() else None
        cur = conn.execute(
            "INSERT INTO purchase_line (item_name,quantity,unit,amount,currency,supplier,period,raw,batch_id,line_ref) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
            (record["item_name"], number("quantity"), record.get("unit") or None, number("amount"), record.get("currency") or None,
             record.get("supplier_id") or None, record.get("period") or None, Jsonb(record), batch, record.get("line_id") or None),
        )
        line_id = cur.fetchone()[0]
        conn.execute("INSERT INTO line_review (purchase_line_id,status) VALUES (%s,'needs_review')", (line_id,))
    return batch


def _factor(conn, factor_id):
    if factor_id is None:
        return None
    row = conn.execute("SELECT id,name,source,version,unit,kgco2e,reference_year,geography,scope FROM factor WHERE id=%s", (factor_id,)).fetchone()
    return None if row is None else dict(zip(("id","name","source","version","unit","kgco2e","reference_year","geography","scope"), row))


def _calculate(conn, line, review, decision, factor, report_year, price_index=None):
    method = decision.method
    if line.get("category") in {"cat5", "cat6"} and method in {"distance_based", "average_data"}:
        if line["category"] == "cat5":
            from app.pipeline.waste import calculate
        else:
            from app.pipeline.travel import calculate
        result = calculate(conn, line, method, report_year)
        _evidence(conn, line["id"], "calc", {"method":method,"formula":result.formula,"inputs":result.inputs,"assumptions":result.assumptions,"complete":result.complete,"missing":result.missing})
        return result
    if method == "supplier_specific":
        data = conn.execute("SELECT payload FROM line_input WHERE purchase_line_id=%s AND kind='pcf'", (line["id"],)).fetchone()[0]
        result = calc_supplier_specific(float(line["quantity"]), line["unit"], float(data["kgco2e"]), data["unit"])
        factor = {**data, "id": None}
    elif method == "average_data":
        result = calc_average_data(float(line["quantity"]), line["unit"], float(factor["kgco2e"]), factor["unit"])
    elif method == "distance_based":
        from app.pipeline.transport import state as transport_state
        record = transport_state(conn, line["id"])["input"]
        tkm = float(record["mass_t"]) * float(record["distance_km"])
        result = replace(calc_average_data(tkm, "t.km", float(factor["kgco2e"]), "t.km"), method="distance_based")
    elif method == "hybrid":
        payload = conn.execute("SELECT payload FROM line_input WHERE purchase_line_id=%s AND kind='hybrid'", (line["id"],)).fetchone()[0]
        materials = [Activity(**x) for x in payload.get("materials", [])]
        upstream = [Activity(**x) for x in payload.get("other_upstream", [])]
        result = calc_hybrid(payload.get("scope12_allocated_kgco2e"), materials, upstream)
        factor = None
    elif method == "spend_based":
        if not review["naics_code"]:
            return None
        spend = conn.execute("SELECT id,kgco2e_per_usd,usd_year,source,version FROM spend_factor WHERE naics_code=%s ORDER BY id DESC LIMIT 1", (review["naics_code"],)).fetchone()
        if not spend:
            raise ValueError(f"지출 계수가 없습니다: {review['naics_code']}")
        rate, source = fx_for(conn, report_year, "USD")
        result = calc_spend_based(line["amount"], line["currency"], report_year, spend[1], spend[2], rate, source, price_index)
        factor = {"id": None, "name": review["naics_code"], "source": spend[3], "version": spend[4], "unit": "USD", "kgco2e": spend[1]}
    else:
        return None
    dqi = score_dqi(factor, method, False if method in {"average_data", "distance_based"} else None, report_year,
                    completeness="좋음" if result.complete else "정보 필요")
    conn.execute("INSERT INTO calc_line (purchase_line_id,method,activity_value,activity_unit,factor_id,kgco2e,dqi,assumptions) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                 (line["id"], method, result.inputs["quantity"] if method == "distance_based" else line.get("quantity") if method in {"average_data", "supplier_specific"} else line.get("amount"), "t.km" if method == "distance_based" else line.get("unit"), factor.get("id") if factor else None, result.kgco2e, Jsonb(dqi), Jsonb({"inputs":result.inputs,"assumptions":result.assumptions,"complete":result.complete,"missing":result.missing,"formula":result.formula})))
    _evidence(conn, line["id"], "calc", {"method":method,"formula":result.formula,"inputs":result.inputs,"assumptions":result.assumptions,"complete":result.complete,"missing":result.missing})
    return result


def run_pipeline(conn, batch_id, embedder, price_index=None):
    batch = conn.execute("SELECT report_year FROM import_batch WHERE id=%s", (batch_id,)).fetchone()
    if not batch:
        raise ValueError(f"배치를 찾을 수 없습니다: {batch_id}")
    from app.pipeline.classification import manual_for
    from app.pipeline.supplier import auto_link
    auto_link(conn, batch_id)
    year = batch[0]
    lines = [dict(zip(("id","item_name","quantity","unit","amount","currency","supplier_id","period","raw","transport_party","cost_payer"), row)) for row in conn.execute(
        "SELECT p.id,p.item_name,p.quantity,p.unit,p.amount,p.currency,p.supplier,p.period,p.raw,COALESCE(t.transport_party,''),COALESCE(t.cost_payer,'') "
        "FROM purchase_line p LEFT JOIN supplier_transport t ON t.report_year=%s AND t.supplier_id=p.supplier WHERE p.batch_id=%s ORDER BY p.id", (year,batch_id,))]
    conn.execute("DELETE FROM match_candidate WHERE purchase_line_id IN (SELECT id FROM purchase_line WHERE batch_id=%s)", (batch_id,))
    conn.execute("DELETE FROM calc_line WHERE purchase_line_id IN (SELECT id FROM purchase_line WHERE batch_id=%s)", (batch_id,))
    conn.execute("DELETE FROM evidence WHERE purchase_line_id IN (SELECT id FROM purchase_line WHERE batch_id=%s) AND kind IN ('match','method','calc','finding')", (batch_id,))
    group_keys = {}
    factor_meta = {}
    category_lines = []
    for line in lines:
        classification = classify({"item":line["item_name"], "fixed_asset":(line["raw"] or {}).get("fixed_asset", ""),
                                   "transport_party":line["transport_party"], "cost_payer":line["cost_payer"]})
        classification = with_manual(classification, manual_for(conn, line["id"]))
        conn.execute("UPDATE purchase_line SET classification=%s WHERE id=%s", (Jsonb(classification),line["id"]))
        if classification["category"] not in {"cat1", "cat2", "cat4", "cat5", "cat6"}:
            conn.execute("UPDATE line_review SET status='excluded_category',reviewed_by=NULL,reviewed_at=NULL,updated_at=now() WHERE purchase_line_id=%s", (line["id"],))
            continue
        line["category"] = classification["category"]
        category_lines.append(line)
        review = conn.execute("SELECT status,selected_factor_id,form_text,naics_code,reviewed_by,reviewed_at FROM line_review WHERE purchase_line_id=%s", (line["id"],)).fetchone()
        review = dict(zip(("status","selected_factor_id","form_text","naics_code","reviewed_by","reviewed_at"), review))
        try:
            if classification['category'] == 'cat2':
                from app.pipeline.capital import state, suitable, factor_snapshot, year_ready
                from app.methods.decide import Decision
                capital = state(conn, line['id'])
                record = capital['input']
                factor = factor_snapshot(conn, record.get('factor_id'))
                pcf_ok = suitable(capital['shared'] or record, capital['pcf'], line['item_name'], line['unit'])
                average_ok = suitable(record, factor, line['item_name'], line['unit']) and factor['scope'] == 'product' if factor else False
                preference = record.get('method', 'auto')
                method = ('supplier_specific' if pcf_ok else 'average_data' if average_ok else 'spend_based') if preference == 'auto' else preference
                if method == 'supplier_specific' and not pcf_ok:
                    raise ValueError('제품 PCF의 생산단계 경계·단위·출처 미확인: 평균 제품 또는 지출 기반 대안을 선택하세요')
                if method == 'average_data' and not average_ok:
                    raise ValueError('평균 제품 계수의 생산단계 경계·단위·출처 미확인: 적합 계수를 확인하거나 지출 기반을 선택하세요')
                if method not in {'supplier_specific','average_data','spend_based'}:
                    raise ValueError('Cat.2 hybrid 미지원: 제품 PCF·평균 제품·지출 기반을 사용하세요')
                decision = Decision(method, 'Cat.2: 확인된 제품 자료 또는 지출 대안. Hybrid 미지원', [])
                _evidence(conn, line['id'], 'method', {'method': method, 'reason': decision.reason, 'capital': capital})
                result = _calculate(conn, line, review, decision, factor, year, price_index)
                status = 'needs_naics' if method == 'spend_based' and not review['naics_code'] else 'needs_review'
                if not year_ready(line['period'], year, record):
                    status = 'excluded_error'
                    _evidence(conn, line['id'], 'calc', {'error': '취득연도 확인 필요: 보고연도 전액 계상, 감가상각 없음. 원장 기간 불일치·확인불가는 사유 필요'})
                if year_ready(line['period'], year, record) and (result is None or not result.complete):
                    status = 'needs_naics' if not review['naics_code'] and method == 'spend_based' else 'excluded_error'
                if review['status'] == 'reviewed' and status == 'needs_review':
                    status = 'reviewed'
                conn.execute("UPDATE line_review SET status=%s,reviewed_by=CASE WHEN %s='reviewed' THEN reviewed_by ELSE NULL END,reviewed_at=CASE WHEN %s='reviewed' THEN reviewed_at ELSE NULL END WHERE purchase_line_id=%s", (status,status,status,line['id']))
                factor_meta[str(line['id'])] = factor if method == 'average_data' else {}
                continue
            if classification['category'] == 'cat4':
                from app.pipeline.transport import distance_ready, is_storage, state as transport_state
                from app.methods.decide import Decision
                record = transport_state(conn, line['id'])['input']
                preference = record.get('method', 'auto')
                factor = distance_ready(conn, record)
                if is_storage(line['item_name']):
                    method = 'spend_based'
                elif preference == 'distance_based':
                    if not factor:
                        raise ValueError('거리 기반 입력(질량·거리·t·km 운송수단 계수)이 불완전합니다: 입력을 고치거나 지출 기반을 선택하세요')
                    method = preference
                else:
                    method = 'distance_based' if preference == 'auto' and factor else 'spend_based'
                decision = Decision(method, 'Cat.4: 거리 기반 또는 지출 기반만 지원. 연료·하이브리드·공급사 특정 미지원', [])
                _evidence(conn, line['id'], 'method', {'method': method, 'reason': decision.reason, 'transport': record})
                result = _calculate(conn, line, review, decision, factor, year, price_index)
                status = 'needs_naics' if result is None else 'needs_review'
                if review['status'] == 'reviewed' and status == 'needs_review':
                    status = 'reviewed'
                conn.execute("UPDATE line_review SET status=%s,updated_at=now(),reviewed_by=CASE WHEN %s='reviewed' THEN reviewed_by ELSE NULL END,reviewed_at=CASE WHEN %s='reviewed' THEN reviewed_at ELSE NULL END WHERE purchase_line_id=%s", (status,status,status,line['id']))
                factor_meta[str(line['id'])] = {}  # Q06/Q07 are Cat.1 product-factor rules
                continue
            if classification['category'] == 'cat5':
                from app.pipeline.waste import ready, state as waste_state
                from app.methods.decide import Decision
                record = waste_state(conn, line['id'])['input']
                preference = record.get('method', 'auto')
                factor = ready(conn, record)
                if preference == 'average_data' and not factor:
                    raise ValueError('폐기물 입력(처리량·단위·종류별 처리 계수)이 불완전합니다: 입력을 고치거나 지출 기반을 선택하세요')
                method = 'average_data' if preference in {'auto', 'average_data'} and factor else 'spend_based'
                decision = Decision(method, 'Cat.5: 폐기물 종류·처리별 계수(평균 데이터)와 지출 기반만 지원', [])
                _evidence(conn, line['id'], 'method', {'method': method, 'reason': decision.reason, 'waste': record})
                result = _calculate(conn, line, review, decision, factor, year, price_index)
                status = 'needs_naics' if result is None else 'needs_review'
                if review['status'] == 'reviewed' and status == 'needs_review':
                    status = 'reviewed'
                conn.execute("UPDATE line_review SET status=%s,updated_at=now(),reviewed_by=CASE WHEN %s='reviewed' THEN reviewed_by ELSE NULL END,reviewed_at=CASE WHEN %s='reviewed' THEN reviewed_at ELSE NULL END WHERE purchase_line_id=%s", (status,status,status,line['id']))
                factor_meta[str(line['id'])] = {}
                continue
            if classification['category'] == 'cat6':
                from app.pipeline.travel import ready, state as travel_state
                from app.methods.decide import Decision
                record = travel_state(conn, line['id'])['input']
                preference = record.get('method', 'auto')
                factor = ready(conn, record)
                if preference in {'distance_based', 'average_data'}:
                    if not factor:
                        raise ValueError('출장 입력(교통: 거리·인원·pkm 계수, 숙박: 박수·객실·객실박 계수)이 불완전합니다: 입력을 고치거나 지출 기반을 선택하세요')
                    method = 'average_data' if record.get('kind') == 'hotel' else 'distance_based'
                else:
                    method = ('average_data' if record.get('kind') == 'hotel' else 'distance_based') if preference == 'auto' and factor else 'spend_based'
                decision = Decision(method, 'Cat.6: 거리 기반(교통)·객실박(숙박)·지출 기반만 지원. 연료 기반 미지원', [])
                _evidence(conn, line['id'], 'method', {'method': method, 'reason': decision.reason, 'travel': record})
                result = _calculate(conn, line, review, decision, factor, year, price_index)
                status = 'needs_naics' if result is None else 'needs_review'
                if review['status'] == 'reviewed' and status == 'needs_review':
                    status = 'reviewed'
                conn.execute("UPDATE line_review SET status=%s,updated_at=now(),reviewed_by=CASE WHEN %s='reviewed' THEN reviewed_by ELSE NULL END,reviewed_at=CASE WHEN %s='reviewed' THEN reviewed_at ELSE NULL END WHERE purchase_line_id=%s", (status,status,status,line['id']))
                factor_meta[str(line['id'])] = {}
                continue
            matched = match_item(line["item_name"], conn=conn, embedder=embedder)
            for candidate in matched.candidates:
                conn.execute("INSERT INTO match_candidate (purchase_line_id,factor_id,rank,score_tfidf,score_dense,confidence,note) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                    (line["id"],candidate["factor_id"],candidate["rank"],None,None,candidate.get("confidence"),matched.note))
            _evidence(conn,line["id"],"match",{"judgment":matched.judgment,"path":matched.path,"confidence":matched.confidence,"note":matched.note,"candidates":matched.candidates})
            top = matched.candidates[0] if matched.candidates else None
            group_keys[str(line["id"])] = top["name"] if matched.judgment == "matched" and top else normalize(line["item_name"])
            form = form_check(line["item_name"], top["name"]) if top and matched.judgment == "matched" and not review["selected_factor_id"] and not review["form_text"] else None
            is_matched = matched.judgment == "matched" and not review["form_text"]
            chosen_id = (review["selected_factor_id"] or (top["factor_id"] if top and not (form and form.needs_form) else None)) if is_matched else None
            factor = _factor(conn, chosen_id)
            factor_meta[str(line["id"])] = ({"name":factor["name"],"source":factor["source"],"version":factor["version"],"unit":factor["unit"],"scope":factor["scope"]} if factor else {})
            pcf = conn.execute("SELECT 1 FROM line_input WHERE purchase_line_id=%s AND kind='pcf'",(line["id"],)).fetchone() is not None
            hybrid = conn.execute("SELECT 1 FROM line_input WHERE purchase_line_id=%s AND kind='hybrid'",(line["id"],)).fetchone() is not None
            decision = decide(Available(pcf,hybrid,line["quantity"] is not None, is_matched and factor is not None,line["amount"] is not None))
            _evidence(conn,line["id"],"method",{"method":decision.method,"reason":decision.reason,"path":decision.path})
            if form and form.needs_form and not review["selected_factor_id"]:
                decision_method = "none"
            else:
                decision_method = decision.method
                if form and form.needs_form:
                    # Preserve prompt status while allowing independent supplier input methods.
                    pass
                else:
                    _calculate(conn,line,review,decision,factor,year,price_index)
            effective_judgment = "none" if review["form_text"] else matched.judgment
            status = decide_status(StatusInput(effective_judgment, bool(form and form.needs_form and not review["selected_factor_id"]), review["naics_code"], line["quantity"], line["amount"], decision_method))
        except (UnitMismatch, ValueError, TypeError, KeyError, IndexError) as exc:
            error = str(exc)
            status = "excluded_error"
            _evidence(conn,line["id"],"calc",{"error":error})
        if review["status"] == "reviewed" and status == "needs_review":
            status = "reviewed"
        conn.execute("UPDATE line_review SET status=%s,updated_at=now(), reviewed_by=CASE WHEN %s='reviewed' THEN reviewed_by ELSE NULL END, reviewed_at=CASE WHEN %s='reviewed' THEN reviewed_at ELSE NULL END WHERE purchase_line_id=%s", (status,status,status,line["id"]))
    quality_lines = [{**line,"line_id":str(line["id"])} for line in category_lines]
    context = {"report_year":year,"by_line_id":{
        str(line["id"]):{"group_key":group_keys.get(str(line["id"]),normalize(line["item_name"])),"factor":factor_meta.get(str(line["id"]),{})}
        for line in lines
    }}
    findings = run_rules(quality_lines, context)
    for finding in findings:
        payload = {"rule_id":finding.rule_id,"severity":finding.severity,"message":finding.message,"evidence":finding.evidence}
        _evidence(conn,int(finding.line_id),"finding",payload)
    return {"batch_id":batch_id,"line_count":len(lines),"finding_count":len(findings)}
