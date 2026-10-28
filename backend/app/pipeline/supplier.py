"""Supplier data ingestion, matching, and review helpers."""
import csv
from math import isfinite
from io import BytesIO, StringIO
from pathlib import Path

from openpyxl import load_workbook
from psycopg.types.json import Jsonb

from app.matching.match import normalize
from app.methods.calc import allocate_scope12
from app.pipeline import review

DATA_COLUMNS = {
    "협력사 번호":"supplier_id", "협력사명":"supplier_name", "협력사 품번":"part_no", "품목명":"item_name",
    "제품 배출량 (kg CO2e)":"pcf_kgco2e", "제품 배출량 단위 (예: kg)":"pcf_unit",
    "직접 배출량 (t CO2e)":"scope1_tco2e", "간접 배출량 (t CO2e)":"scope2_tco2e",
    "매출":"revenue", "매출 통화":"revenue_currency", "자료 연도":"data_year", "못 채운 칸의 사유":"missing_reason",
}
MATERIAL_COLUMNS = {"협력사 번호":"supplier_id", "협력사 품번":"part_no", "품목명":"item_name", "구분 (소재 / 기타 상류)":"kind",
    "소재·항목명":"name", "제품 1단위당 투입량":"qty_per_unit", "투입량 단위":"qty_unit", "제품 단위 (예: kg)":"product_unit",
    "소재 배출계수 (kg CO2e)":"factor_kgco2e", "배출계수 단위":"factor_unit", "계수 출처":"factor_source"}
_ALIASES = {**{v:v for v in DATA_COLUMNS.values()}, **{v:v for v in MATERIAL_COLUMNS.values()}, **DATA_COLUMNS, **MATERIAL_COLUMNS}


def _rows(file_bytes, filename):
    if Path(filename).suffix.lower() == ".csv":
        reader = csv.DictReader(StringIO(file_bytes.decode("utf-8-sig")))
        return {"자료": (reader.fieldnames or [], list(reader))}
    workbook = load_workbook(BytesIO(file_bytes), data_only=True, read_only=True)
    result = {}
    try:
        for sheet in workbook.worksheets[:2]:
            rows = sheet.iter_rows(values_only=True)
            headers = [str(v).strip() if v is not None else "" for v in next(rows, ())]
            result[sheet.title] = (headers, [dict(zip(headers, row)) for row in rows])
    finally:
        workbook.close()
    return result


def _mapped(headers, row):
    return {_ALIASES.get(h, h): ("" if row.get(h) is None else str(row[h]).strip()) for h in headers}


def _num(row, key, required=False, integer=False):
    value = row.get(key, "")
    if value == "":
        if required: raise ValueError(f"{key}가 빠짐")
        return None
    try: number = int(value) if integer else float(value)
    except (TypeError, ValueError): raise ValueError(f"{key}은(는) 숫자여야 합니다")
    if not isfinite(number) or number < 0: raise ValueError(f"{key}은(는) 0 이상의 유한한 숫자여야 합니다")
    return number


def _parse_data(row):
    sid = row.get("supplier_id", "")
    if not sid: raise ValueError("협력사 번호가 빠짐")
    product_keys = ("pcf_kgco2e", "pcf_unit", "item_name")
    company_keys = ("scope1_tco2e", "scope2_tco2e", "revenue", "revenue_currency")
    pvals = [row.get(k, "") != "" for k in product_keys]
    cvals = [row.get(k, "") != "" for k in company_keys]
    out=[]
    for label, keys, present in (("product",product_keys,pvals),("company",company_keys,cvals)):
        if any(present) and not all(present):
            missing=next(k for k,p in zip(keys,present) if not p)
            raise ValueError(f"{label} 자료의 {missing}가 빠짐")
        if all(present):
            record={k:row.get(k) or None for k in ("supplier_id","supplier_name","part_no","item_name","pcf_unit","revenue_currency","missing_reason")}
            record["kind"]=label
            for k in ("pcf_kgco2e","scope1_tco2e","scope2_tco2e","revenue","data_year"): record[k]=_num(row,k,required=k in keys,integer=k=="data_year")
            record["item_key"]=normalize(record.get("item_name") or "") or None
            out.append(record)
    if not out:
        if row.get("missing_reason"):
            return [], (sid,row["missing_reason"])
        raise ValueError("제품 자료 또는 회사 자료가 없고 미제출 사유도 없음")
    return out,None


def _parse_material(row):
    if not row.get("supplier_id"): raise ValueError("협력사 번호가 빠짐")
    if not (row.get("part_no") or row.get("item_name")): raise ValueError("협력사 품번 또는 품목명이 빠짐")
    kind={"소재":"material","기타 상류":"other_upstream"}.get(row.get("kind"),row.get("kind"))
    if kind not in {"material","other_upstream"}: raise ValueError("구분은 소재 또는 기타 상류여야 합니다")
    for key in ("name","qty_unit","product_unit"):
        if not row.get(key): raise ValueError(f"{key}가 빠짐")
    factor=_num(row,"factor_kgco2e")
    if factor is not None and not row.get("factor_unit"): raise ValueError("factor_unit가 빠짐")
    return {**row,"kind":kind,"qty_per_unit":_num(row,"qty_per_unit",True),"factor_kgco2e":factor,
            "item_key":normalize(row.get("item_name") or "") or None}


def upload(conn, file_bytes, filename, report_year):
    added={"product":0,"company":0,"material":0,"missing_reason":0}; errors=[]
    try: sheets=_rows(file_bytes,filename)
    except Exception as exc: raise ValueError(f"업로드 파일을 읽을 수 없습니다: {exc}") from exc
    data=sheets.get("자료")
    if not data: raise ValueError("자료 시트를 찾을 수 없습니다")
    for sheet,(headers,rows) in sheets.items():
        if sheet not in {"자료","투입 소재"}: continue
        for rowno,raw in enumerate(rows,2):
            row=_mapped(headers,raw)
            try:
                if sheet=="자료":
                    records,missing=_parse_data(row)
                    for record in records:
                        conn.execute("INSERT INTO supplier_data(report_year,supplier_id,supplier_name,kind,part_no,item_name,item_key,pcf_kgco2e,pcf_unit,scope1_tco2e,scope2_tco2e,revenue,revenue_currency,data_year,source_file,raw,missing_reason) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                          (report_year,record["supplier_id"],record["supplier_name"],record["kind"],record["part_no"],record["item_name"],record["item_key"],record["pcf_kgco2e"],record["pcf_unit"],record["scope1_tco2e"],record["scope2_tco2e"],record["revenue"],record["revenue_currency"],record["data_year"],filename,Jsonb(raw),record["missing_reason"]))
                        added[record["kind"]]+=1
                    if missing:
                        _missing_file(conn,report_year,*missing); added["missing_reason"]+=1
                else:
                    record=_parse_material(row)
                    keys=("supplier_id","part_no","item_name","item_key","kind","name","qty_per_unit","qty_unit","product_unit","factor_kgco2e","factor_unit","factor_source")
                    conn.execute("INSERT INTO supplier_material(report_year,supplier_id,part_no,item_name,item_key,kind,name,qty_per_unit,qty_unit,product_unit,factor_kgco2e,factor_unit,factor_source,source_file,raw) VALUES (%s,"+",".join(["%s"]*14)+")", (report_year,*[record.get(k) for k in keys],filename,Jsonb(raw)))
                    added["material"]+=1
            except (ValueError,TypeError) as exc: errors.append({"sheet":sheet,"row":rowno,"reason":str(exc)})
    return {"added":added,"errors":errors}


def _missing_file(conn, year, sid, reason):
    conn.execute("INSERT INTO supplier_missing_reason(report_year,supplier_id,reason,recorded_by,source) VALUES (%s,%s,%s,'file','file') ON CONFLICT(report_year,supplier_id) DO UPDATE SET reason=EXCLUDED.reason,recorded_by='file',source='file',recorded_at=now()",(year,sid,reason.strip()))


def _line_data(conn, line_id):
    return conn.execute("SELECT p.id,b.report_year,p.supplier,p.item_name,p.quantity,p.unit,p.amount,p.currency,p.raw FROM purchase_line p JOIN import_batch b ON b.id=p.batch_id WHERE p.id=%s",(line_id,)).fetchone()


def _clean(value): return (value or "").strip().casefold()


def _remove_input(conn,line_id,data_id):
    conn.execute("DELETE FROM line_input WHERE purchase_line_id=%s AND payload->>'supplier_data_id'=%s",(line_id,str(data_id)))


def _apply_link(conn,line,data,basis,user=None):
    line_id,year,sid,item,quantity,unit,amount,currency,raw=line
    old=conn.execute("SELECT supplier_data_id,basis FROM supplier_link WHERE purchase_line_id=%s",(line_id,)).fetchone()
    if old and old[1]=="manual" and user is None: return False
    same=old and old[0]==data["id"] and old[1]==basis
    if old and not same: _remove_input(conn,line_id,old[0])
    blocked=None
    if data["kind"]=="product":
        payload={"kgco2e":data["pcf_kgco2e"],"unit":data["pcf_unit"],"supplier_data_id":data["id"]}
        conn.execute("INSERT INTO line_input(purchase_line_id,kind,payload) VALUES (%s,'pcf',%s) ON CONFLICT(purchase_line_id,kind) DO UPDATE SET payload=EXCLUDED.payload,updated_at=now()",(line_id,Jsonb(payload)))
    else:
        payload,blocked=_hybrid_payload(conn,line,data)
        if payload:
            conn.execute("INSERT INTO line_input(purchase_line_id,kind,payload) VALUES (%s,'hybrid',%s) ON CONFLICT(purchase_line_id,kind) DO UPDATE SET payload=EXCLUDED.payload,updated_at=now()",(line_id,Jsonb(payload)))
        elif same:
            _remove_input(conn,line_id,data["id"])
    conn.execute("INSERT INTO supplier_link(purchase_line_id,supplier_data_id,basis,linked_by,hybrid_blocked) VALUES (%s,%s,%s,%s,%s) ON CONFLICT(purchase_line_id) DO UPDATE SET supplier_data_id=EXCLUDED.supplier_data_id,basis=EXCLUDED.basis,linked_by=EXCLUDED.linked_by,linked_at=now(),hybrid_blocked=EXCLUDED.hybrid_blocked",(line_id,data["id"],basis,user,Jsonb(blocked) if blocked else None))
    if not same:
        review._invalidate_line(conn,line_id,"needs_review")
        review._evidence(conn,line_id,"supplier_link",{"supplier_data_id":data["id"],"basis":basis})
    return not same


def _hybrid_payload(conn,line,data):
    reasons=[]
    _,year,sid,item,quantity,unit,amount,currency,*_=line
    try: allocated=allocate_scope12((data["scope1_tco2e"]+data["scope2_tco2e"])*1000,amount,data["revenue"],currency,data["revenue_currency"])
    except (ValueError,TypeError) as exc:
        reasons.append("매출 통화와 구매 통화가 다름" if "통화가 다릅니다" in str(exc) else str(exc)); allocated=None
    key=normalize(item or "")
    part=(line[8] or {}).get("supplier_part_no") or data["part_no"]
    if part:
        mats=conn.execute("SELECT kind,name,qty_per_unit,qty_unit,product_unit,factor_kgco2e,factor_unit FROM supplier_material WHERE report_year=%s AND supplier_id=%s AND lower(btrim(part_no))=lower(btrim(%s)) ORDER BY id",(year,sid,part)).fetchall()
    else:
        mats=conn.execute("SELECT kind,name,qty_per_unit,qty_unit,product_unit,factor_kgco2e,factor_unit FROM supplier_material WHERE report_year=%s AND supplier_id=%s AND item_key=%s ORDER BY id",(year,sid,key)).fetchall()
    if not mats: reasons.append("투입 소재 자료 없음")
    materials=[]; upstream=[]
    for kind,name,qty,qty_unit,product_unit,factor,factor_unit in mats:
        if kind=="material" and factor is None: reasons.append(f"소재 '{name}' 배출계수 없음")
        elif factor is None: continue
        if _clean(product_unit)!=_clean(unit): reasons.append(f"제품 단위 {product_unit}가 구매 단위 {unit}와 다름")
        activity={"quantity":qty*float(quantity or 0),"unit":qty_unit,"factor":factor,"factor_unit":factor_unit}
        (materials if kind=="material" else upstream).append(activity)
    if not any(x[0]=="material" for x in mats) and "투입 소재 자료 없음" not in reasons: reasons.append("투입 소재 자료 없음")
    if reasons: return None,list(dict.fromkeys(reasons))
    return {"scope12_allocated_kgco2e":allocated,"materials":materials,"other_upstream":upstream,"supplier_data_id":data["id"]},None


def auto_link(conn,batch_id):
    batch=conn.execute("SELECT report_year FROM import_batch WHERE id=%s",(batch_id,)).fetchone()
    if not batch: raise ValueError(f"배치를 찾을 수 없습니다: {batch_id}")
    lines=conn.execute("SELECT p.id,b.report_year,p.supplier,p.item_name,p.quantity,p.unit,p.amount,p.currency,p.raw FROM purchase_line p JOIN import_batch b ON b.id=p.batch_id WHERE p.batch_id=%s ORDER BY p.id",(batch_id,)).fetchall()
    linked=[]; changed=[]
    for line in lines:
        line_id,year,sid,item,*_=line; raw=line[8] or {}; part=raw.get("supplier_part_no")
        candidates=conn.execute("SELECT id,supplier_id,kind,part_no,item_key,uploaded_at,pcf_kgco2e,pcf_unit,scope1_tco2e,scope2_tco2e,revenue,revenue_currency,missing_reason FROM supplier_data WHERE report_year=%s AND supplier_id=%s ORDER BY uploaded_at DESC,id DESC",(year,sid)).fetchall()
        selected=None; basis=None
        for predicate,kind in ((lambda d:d["kind"]=="product" and part and _clean(d["part_no"])==_clean(part),"part_no"),(lambda d:d["kind"]=="product" and d["item_key"]==normalize(item or ""),"item_name"),(lambda d:d["kind"]=="company","company")):
            selected=next((dict(zip(("id","supplier_id","kind","part_no","item_key","uploaded_at","pcf_kgco2e","pcf_unit","scope1_tco2e","scope2_tco2e","revenue","revenue_currency","missing_reason"),r)) for r in candidates if predicate(dict(zip(("id","supplier_id","kind","part_no","item_key","uploaded_at","pcf_kgco2e","pcf_unit","scope1_tco2e","scope2_tco2e","revenue","revenue_currency","missing_reason"),r)))),None)
            if selected: basis=kind; break
        old=conn.execute("SELECT supplier_data_id,basis FROM supplier_link WHERE purchase_line_id=%s",(line_id,)).fetchone()
        orphaned=conn.execute("SELECT kind,payload->>'supplier_data_id' FROM line_input WHERE purchase_line_id=%s AND payload ? 'supplier_data_id'",(line_id,)).fetchall()
        if not selected:
            if old and old[1]!="manual":
                _remove_input(conn,line_id,old[0]); conn.execute("DELETE FROM supplier_link WHERE purchase_line_id=%s",(line_id,)); review._invalidate_line(conn,line_id,"needs_review"); review._evidence(conn,line_id,"supplier_link",{"removed":True}); changed.append(line_id)
            elif not old and orphaned:
                for _,data_id in orphaned: _remove_input(conn,line_id,data_id)
                review._invalidate_line(conn,line_id,"needs_review"); review._evidence(conn,line_id,"supplier_link",{"removed":True}); changed.append(line_id)
            continue
        if not old and orphaned:
            for _,data_id in orphaned: _remove_input(conn,line_id,data_id)
            review._invalidate_line(conn,line_id,"needs_review")
        if _apply_link(conn,line,selected,basis): changed.append(line_id)
        linked.append(line_id)
    return {"linked":len(linked),"changed_line_ids":changed}


def link_manual(conn,supplier_data_id,line_ids,user):
    if not user or not user.strip(): raise ValueError("사용자가 필요합니다")
    data=conn.execute("SELECT id,report_year,supplier_id,kind,part_no,item_key,uploaded_at,pcf_kgco2e,pcf_unit,scope1_tco2e,scope2_tco2e,revenue,revenue_currency,missing_reason FROM supplier_data WHERE id=%s",(supplier_data_id,)).fetchone()
    if not data: raise ValueError("공급사 자료를 찾을 수 없습니다")
    keys=("id","report_year","supplier_id","kind","part_no","item_key","uploaded_at","pcf_kgco2e","pcf_unit","scope1_tco2e","scope2_tco2e","revenue","revenue_currency","missing_reason")
    data=dict(zip(keys,data)); changed=[]
    for lid in line_ids:
        line=_line_data(conn,lid)
        if not line or line[1]!=data["report_year"] or line[2]!=data["supplier_id"]: raise ValueError(f"구매 행 {lid}의 협력사 번호 또는 자료 연도가 다릅니다")
        if _apply_link(conn,line,data,"manual",user): changed.append(lid)
    return {"linked":changed}


def unlink(conn,line_id,user):
    if not user or not user.strip(): raise ValueError("사용자가 필요합니다")
    row=conn.execute("SELECT supplier_data_id FROM supplier_link WHERE purchase_line_id=%s",(line_id,)).fetchone()
    if not row: raise ValueError("공급사 연결을 찾을 수 없습니다")
    _remove_input(conn,line_id,row[0]); conn.execute("DELETE FROM supplier_link WHERE purchase_line_id=%s",(line_id,)); review._invalidate_line(conn,line_id,"needs_review"); review._evidence(conn,line_id,"supplier_link",{"removed":True,"user":user.strip()}); return True


def list_supplier_data(conn,year):
    return [dict(zip(("id","supplier_id","supplier_name","kind","part_no","item_name","data_year","source_file","uploaded_at","linked_lines"),r)) for r in conn.execute("SELECT d.id,d.supplier_id,d.supplier_name,d.kind,d.part_no,d.item_name,d.data_year,d.source_file,d.uploaded_at,count(l.purchase_line_id) FROM supplier_data d LEFT JOIN supplier_link l ON d.id=l.supplier_data_id WHERE d.report_year=%s GROUP BY d.id ORDER BY d.uploaded_at DESC,d.id DESC",(year,))]


def list_unlinked(conn,year):
    out=[]
    for r in conn.execute("SELECT d.id,d.supplier_id,d.kind,d.part_no,d.item_name FROM supplier_data d WHERE d.report_year=%s AND NOT EXISTS(SELECT 1 FROM supplier_link l WHERE l.supplier_data_id=d.id) ORDER BY d.uploaded_at DESC",(year,)):
        did,sid,kind,part,item=r
        if not conn.execute("SELECT 1 FROM purchase_line p JOIN import_batch b ON b.id=p.batch_id WHERE b.report_year=%s AND p.supplier=%s LIMIT 1",(year,sid)).fetchone(): reason=f"협력사 번호 {sid}가 구매 내역에 없음"
        elif kind=="product" and part and not conn.execute("SELECT 1 FROM purchase_line p JOIN import_batch b ON b.id=p.batch_id WHERE b.report_year=%s AND p.supplier=%s AND lower(btrim(p.raw->>'supplier_part_no'))=lower(btrim(%s)) LIMIT 1",(year,sid,part)).fetchone(): reason=f"품번 {part}가 구매 내역에 없음"
        else: reason=f"품목명 '{item}'이 구매 품목명과 다름"
        out.append({"id":did,"supplier_id":sid,"kind":kind,"part_no":part,"item_name":item,"reason":reason})
    return out


def suppliers_without_data(conn,batch_id):
    rows=conn.execute("SELECT p.supplier,b.report_year,p.amount,p.currency,p.id FROM purchase_line p JOIN import_batch b ON b.id=p.batch_id WHERE p.batch_id=%s",(batch_id,)).fetchall(); groups={}
    for sid,year,amount,currency,lid in rows:
        link=conn.execute("SELECT l.hybrid_blocked,d.kind FROM supplier_link l JOIN supplier_data d ON d.id=l.supplier_data_id WHERE l.purchase_line_id=%s",(lid,)).fetchone()
        if link and (link[1]!="company" or not link[0]): continue
        key=(sid,currency); g=groups.setdefault(key,{"supplier_id":sid,"status":"blocked" if link else "none","blocked_reasons":[],"line_count":0,"amount_sum":0,"currency":currency,"missing_reason":None})
        g["line_count"]+=1;g["amount_sum"]+=float(amount or 0)
        if link: g["blocked_reasons"].extend(link[0] or [])
        mr=conn.execute("SELECT reason FROM supplier_missing_reason WHERE report_year=%s AND supplier_id=%s",(year,sid)).fetchone(); g["missing_reason"]=mr[0] if mr else None
    return sorted(({**g,"blocked_reasons":list(dict.fromkeys(g["blocked_reasons"]))} for g in groups.values()),key=lambda x:-x["amount_sum"])


def record_missing_reason(conn,year,sid,reason,user):
    if not reason or not reason.strip(): raise ValueError("미제출 사유가 필요합니다")
    if not user or not user.strip(): raise ValueError("담당자가 필요합니다")
    conn.execute("INSERT INTO supplier_missing_reason(report_year,supplier_id,reason,recorded_by,source) VALUES (%s,%s,%s,%s,'user') ON CONFLICT(report_year,supplier_id) DO UPDATE SET reason=EXCLUDED.reason,recorded_by=EXCLUDED.recorded_by,source='user',recorded_at=now()",(year,sid,reason.strip(),user.strip()));return True


def template(fmt):
    if fmt=="csv":
        out=StringIO(); w=csv.writer(out);w.writerow(list(DATA_COLUMNS));return out.getvalue().encode("utf-8-sig")
    if fmt!="xlsx": raise ValueError("format은 xlsx 또는 csv여야 합니다")
    from openpyxl import Workbook
    wb=Workbook(); ws=wb.active;ws.title="자료";ws.append(list(DATA_COLUMNS));ws2=wb.create_sheet("투입 소재");ws2.append(list(MATERIAL_COLUMNS));buf=BytesIO();wb.save(buf);return buf.getvalue()
