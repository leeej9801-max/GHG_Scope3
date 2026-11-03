import csv
from datetime import date, datetime
from io import BytesIO
import tempfile
from pathlib import Path
from typing import Any, Literal

import httpx
import psycopg
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.db.connection import conninfo
from app.pipeline import confirm, review, run, classification, capital, transport, travel, waste
from app.pipeline.forms import form_check
from app.matching.embedder import OllamaEmbedder
from app.matching.naics_search import search_naics as find_naics
from openpyxl import load_workbook

router = APIRouter()
MAX_UPLOAD_BYTES = 5 * 1024 * 1024


class FormBody(BaseModel):
    factor_id: int | None = None
    free_text: str | None = None

class NaicsBody(BaseModel):
    naics_code: str

class SupplierBody(BaseModel):
    kind: str
    payload: dict[str, Any]

class CapitalBody(BaseModel):
    method: Literal['auto','supplier_specific','average_data','spend_based'] = 'auto'
    acquisition_year: int = Field(ge=1, le=9999)
    user: str = Field(min_length=1)
    period_reason: str = ''
    source: str = ''
    boundary: Literal['','cradle_to_gate','full_lifecycle','unknown'] = ''
    factor_id: int | None = Field(default=None, gt=0)

class TransportBody(BaseModel):
    method: Literal['auto','distance_based','spend_based'] = 'auto'
    user: str = Field(min_length=1)
    mass_t: float | None = None
    distance_km: float | None = None
    factor_id: int | None = Field(default=None, gt=0)

class WasteBody(BaseModel):
    method: Literal['auto','average_data','spend_based'] = 'auto'
    user: str = Field(min_length=1)
    quantity: float | None = None
    unit: Literal['kg','ton','m3'] | None = None
    factor_id: int | None = Field(default=None, gt=0)


class TravelBody(BaseModel):
    kind: Literal['transport','hotel'] = 'transport'
    method: Literal['auto','distance_based','average_data','spend_based'] = 'auto'
    user: str = Field(min_length=1)
    distance_km: float | None = None
    persons: float | None = None
    rf: bool = False
    nights: float | None = None
    rooms: float | None = None
    factor_id: int | None = Field(default=None, gt=0)

class UserBody(BaseModel):
    user: str

class ClassificationBody(BaseModel):
    category: str
    reason: str
    user: str

class ReviewBulkBody(BaseModel):
    line_ids: list[int]
    user: str

class AckBody(BaseModel):
    rule_id: str
    reason: str
    user: str


def _call(fn,*args,**kwargs):
    try:
        with psycopg.connect(conninfo()) as conn:
            return fn(conn,*args,**kwargs)
    except ValueError as exc:
        raise HTTPException(status_code=400,detail=str(exc)) from exc


@router.post("/batches/import")
def import_batch(file_path: str, category: str, report_year: int):
    return _call(run.import_lines,file_path,category,report_year)


@router.post("/batches/upload")
async def upload_batch(file: UploadFile = File(...), category: str = Form(...), report_year: int = Form(...)):
    if not file.filename:
        raise HTTPException(status_code=400, detail="CSV 파일이 필요합니다")
    try:
        with tempfile.TemporaryDirectory() as directory:
            suffix=Path(file.filename).suffix.lower()
            if suffix not in {".csv",".xlsx"}:
                raise HTTPException(status_code=400, detail="CSV 또는 XLSX 파일만 업로드할 수 있습니다")
            source_path = Path(directory) / Path(file.filename).name
            path = source_path if suffix == ".csv" else Path(directory) / (Path(file.filename).stem + ".csv")
            size = 0
            with source_path.open("wb") as handle:
                while chunk := await file.read(64 * 1024):
                    size += len(chunk)
                    if size > MAX_UPLOAD_BYTES:
                        raise HTTPException(status_code=413, detail="업로드 파일은 5MB 이하여야 합니다")
                    handle.write(chunk)
            if suffix == ".xlsx":
                workbook=load_workbook(source_path, data_only=True, read_only=True)
                try:
                    sheet=workbook.worksheets[0]
                    with path.open("w",encoding="utf-8-sig",newline="") as handle:
                        writer=csv.writer(handle)
                        for row in sheet.iter_rows(values_only=True):
                            writer.writerow([v.isoformat() if isinstance(v,(date,datetime)) else ("" if v is None else str(v)) for v in row])
                finally:
                    workbook.close()
            try:
                with path.open(encoding="utf-8-sig", newline="") as handle:
                    reader = csv.DictReader(handle)
                    line_count = sum(1 for _ in reader)
            except (UnicodeDecodeError, csv.Error) as exc:
                raise HTTPException(status_code=400, detail="CSV 파일을 읽을 수 없습니다") from exc
            if not line_count:
                raise HTTPException(status_code=400, detail="CSV 파일이 비어 있습니다")

            def do_import(conn):
                batch_id = run.import_lines(conn, path, category, report_year)
                return {"batch_id": batch_id, "line_count": line_count}

            return _call(do_import)
    finally:
        await file.close()


@router.get("/batches")
def list_batches():
    def query(conn):
        rows = conn.execute(
            "SELECT b.id,b.category,b.report_year,b.source_name,b.created_at,count(p.id),"
            "count(p.id) FILTER (WHERE r.status='needs_form'),"
            "count(p.id) FILTER (WHERE r.status='needs_naics'),"
            "count(p.id) FILTER (WHERE r.status='needs_review'),"
            "count(p.id) FILTER (WHERE r.status='reviewed'),"
            "count(p.id) FILTER (WHERE r.status='excluded_error'),"
            "EXISTS (SELECT 1 FROM category_confirmation c WHERE c.batch_id=b.id AND c.active) "
            "FROM import_batch b LEFT JOIN purchase_line p ON p.batch_id=b.id "
            "LEFT JOIN line_review r ON r.purchase_line_id=p.id "
            "GROUP BY b.id ORDER BY b.created_at DESC,b.id DESC"
        ).fetchall()
        return [
            {"id": row[0], "category": row[1], "report_year": row[2], "source_name": row[3],
             "created_at": row[4], "line_count": row[5],
             "status_counts": dict(zip(("needs_form", "needs_naics", "needs_review", "reviewed", "excluded_error"), row[6:11])),
             "confirmed": row[11]}
            for row in rows
        ]
    return _call(query)


@router.post("/batches/{batch_id}/run")
def run_batch(batch_id: int):
    try:
        with psycopg.connect(conninfo()) as conn:
            result=run.run_pipeline(conn,batch_id,OllamaEmbedder())
            result["confirmed"]=confirm.check_confirmation(conn,batch_id)["confirmed"]
            return result
    except ValueError as exc:
        raise HTTPException(status_code=400,detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail='임베딩 서버 요청에 실패했습니다. 서버 상태와 모델 설정을 확인한 뒤 다시 시도하세요.') from exc


@router.get("/batches/{batch_id}/lines")
def list_lines(batch_id: int, status: str | None = None):
    def query(conn):
        rows=conn.execute("SELECT p.id,p.line_ref,p.item_name,p.quantity,p.unit,p.amount,p.currency,r.status,r.selected_factor_id,r.form_text,r.naics_code,p.supplier FROM purchase_line p JOIN line_review r ON r.purchase_line_id=p.id WHERE p.batch_id=%s AND (%s::text IS NULL OR r.status=%s) ORDER BY p.id",(batch_id,status,status)).fetchall()
        output=[]
        for row in rows:
            lid=row[0]
            candidates=conn.execute("SELECT f.id,f.name,f.source,f.unit,f.kgco2e,mc.rank FROM match_candidate mc JOIN factor f ON f.id=mc.factor_id WHERE mc.purchase_line_id=%s ORDER BY mc.rank",(lid,)).fetchall()
            folded=[]
            seen_families=set()
            for c in candidates:
                check=form_check(row[2],c[1])
                if check.family:
                    if check.family in seen_families: continue
                    seen_families.add(check.family)
                    entry={"factor_id":c[0],"name":f"{check.family} (형태 {len(check.options)}개)","source":c[2],"unit":c[3],"kgco2e":c[4],"rank":c[5],"needs_form":check.needs_form,"price_range":check.price_range,"variants":[{"name":x["factor_name"],"source":x["factor_source"],"unit":x["factor_unit"],"kgco2e":float(x["kgco2e"])} for x in check.options]}
                else:
                    entry={"factor_id":c[0],"name":c[1],"source":c[2],"unit":c[3],"kgco2e":c[4],"rank":c[5],"variants":[]}
                folded.append(entry)
            calc=conn.execute("SELECT method,kgco2e,assumptions FROM calc_line WHERE purchase_line_id=%s ORDER BY id DESC LIMIT 1",(lid,)).fetchone()
            findings=[r[0] for r in conn.execute("SELECT payload FROM evidence WHERE purchase_line_id=%s AND kind='finding' ORDER BY id",(lid,))]
            link=conn.execute("SELECT l.supplier_data_id,l.basis,d.kind,l.hybrid_blocked,d.missing_reason FROM supplier_link l JOIN supplier_data d ON d.id=l.supplier_data_id WHERE l.purchase_line_id=%s",(lid,)).fetchone()
            supplier_link={"supplier_data_id":link[0],"basis":link[1],"kind":link[2],"hybrid_blocked":link[3],"missing_reason":link[4]} if link else None
            classification=conn.execute("SELECT classification FROM purchase_line WHERE id=%s", (lid,)).fetchone()
            output.append({"id":lid,"line_ref":row[1],"item_name":row[2],"quantity":row[3],"unit":row[4],"amount":row[5],"currency":row[6],"status":row[7],"selected_factor_id":row[8],"form_text":row[9],"naics_code":row[10],"supplier":row[11],"candidates":folded,"calculation":calc,"findings":findings,"supplier_link":supplier_link})
            output[-1]["classification"] = classification[0] if classification else None
            if (classification[0] or {}).get('category') == 'cat2':
                output[-1]['capital'] = capital.state(conn, lid)
            if (classification[0] or {}).get('category') == 'cat4':
                output[-1]['transport'] = {**transport.state(conn, lid), 'storage': transport.is_storage(row[2])}
            if (classification[0] or {}).get('category') == 'cat5':
                output[-1]['waste'] = waste.state(conn, lid)
            if (classification[0] or {}).get('category') == 'cat6':
                output[-1]['travel'] = travel.state(conn, lid)
            output[-1]['period'] = conn.execute('SELECT period FROM purchase_line WHERE id=%s', (lid,)).fetchone()[0]
            output[-1]['calculation_errors'] = [r[0]['error'] for r in conn.execute("SELECT payload FROM evidence WHERE purchase_line_id=%s AND kind='calc' AND payload ? 'error' ORDER BY id", (lid,))]
        output_state=confirm.check_confirmation(conn,batch_id)
        return {"confirmed":output_state["confirmed"],"lines":output}
    return _call(query)


@router.get('/factors/search')
def search_product_factors(q: str = '', scope: Literal['product','transport','travel','hotel','waste'] = 'product'):
    def query(conn):
        # 출장 교통은 국내 pkm 계수(transport)를 먼저, 그다음 DESNZ(travel)를 보인다.
        scopes = ['transport', 'travel'] if scope == 'travel' else [scope]
        rows = conn.execute("SELECT id,name,source,version,unit,kgco2e,scope,geography,(raw->>'kgco2e_rf_included')::double precision FROM factor WHERE scope=ANY(%s) AND name ILIKE %s ORDER BY (scope IN ('travel','hotel')), id DESC LIMIT 200", (scopes, '%' + q + '%'))
        found = [dict(zip(('id','name','source','version','unit','kgco2e','scope','geography','kgco2e_rf_included'), row)) for row in rows]
        if scope == 'waste':
            return [{**f, 'treatment': waste.treatment(f)} for f in found if f['kgco2e'] is not None]
        if scope in {'travel', 'hotel'}:
            kind = 'transport' if scope == 'travel' else 'hotel'
            ok = lambda f: f['kgco2e'] is not None and f['unit'] and travel._unit(f['unit']) in (travel._PKM if kind == 'transport' else travel._NIGHT)
            return [f for f in found if ok(f)]
        # 운송 계수는 사용 가능한 t·km 계수만 보인다(값 없음·kg.km·pkm 제외).
        return [f for f in found if f['kgco2e'] is not None and transport.normalize_unit(f['unit']) == 't.km'] if scope == 'transport' else found
    return _call(query)


@router.post('/lines/{line_id}/capital-input')
def capital_input(line_id: int, body: CapitalBody):
    return _call(capital.save, line_id, body.model_dump())

@router.post('/lines/{line_id}/transport-input')
def transport_input(line_id: int, body: TransportBody):
    return _call(transport.save, line_id, body.model_dump())

@router.post('/lines/{line_id}/waste-input')
def waste_input(line_id: int, body: WasteBody):
    return _call(waste.save, line_id, body.model_dump())

@router.post('/lines/{line_id}/travel-input')
def travel_input(line_id: int, body: TravelBody):
    return _call(travel.save, line_id, body.model_dump())

@router.get('/lines/{line_id}/capital-factor-confirmation')
def capital_factor_confirmation(line_id: int, factor_id: int):
    return _call(capital.reusable_average, line_id, factor_id)


@router.get("/lines/{line_id}/form-options")
def form_options(line_id: int):
    def query(conn):
        item=conn.execute("SELECT item_name FROM purchase_line WHERE id=%s",(line_id,)).fetchone()
        match=conn.execute("SELECT payload FROM evidence WHERE purchase_line_id=%s AND kind='match' ORDER BY id DESC LIMIT 1",(line_id,)).fetchone()
        if not item or not match or not match[0].get("candidates"): raise ValueError("형태 후보를 찾을 수 없습니다")
        check=form_check(item[0],match[0]["candidates"][0]["name"])
        options=[]
        for x in check.options:
            found=conn.execute("SELECT id FROM factor WHERE source=%s AND name=%s ORDER BY id DESC LIMIT 1",(x["factor_source"],x["factor_name"])).fetchone()
            if found: options.append({**x,"factor_id":found[0]})
        return {"needs_form":check.needs_form,"family":check.family,"options":options,"price_range":check.price_range,"reason":check.reason}
    return _call(query)


@router.post("/lines/{line_id}/classification")
def set_classification(line_id: int, body: ClassificationBody):
    return _call(classification.set_manual, line_id, body.category, body.reason, body.user)


@router.post("/lines/{line_id}/form")
def select_form(line_id: int, body: FormBody): return _call(review.choose_form,line_id,body.factor_id,body.free_text)
@router.post("/lines/{line_id}/naics")
def select_naics(line_id: int, body: NaicsBody): return _call(review.choose_naics,line_id,body.naics_code)

@router.get("/naics/search")
def search_naics(q: str):
    try:
        return _call(lambda conn: find_naics(conn,OllamaEmbedder(),q))
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503,detail="한글 검색에 쓰는 임베딩 서버에 연결하지 못했습니다. 영어로 검색하거나 잠시 뒤 다시 시도하세요.") from exc

@router.post("/lines/{line_id}/supplier-input")
def supplier_input(line_id: int, body: SupplierBody): return _call(review.input_supplier,line_id,body.kind,body.payload)
@router.post("/lines/{line_id}/review")
def mark_reviewed(line_id: int, body: UserBody): return _call(review.mark_reviewed,line_id,body.user)
@router.post("/lines/review-bulk")
def mark_reviewed_bulk(body: ReviewBulkBody): return _call(review.mark_reviewed_bulk,body.line_ids,body.user)
@router.post("/lines/{line_id}/ack")
def acknowledge(line_id: int, body: AckBody): return _call(review.ack_finding,line_id,body.rule_id,body.reason,body.user)
@router.get("/batches/{batch_id}/blockers")
def get_blockers(batch_id: int): return _call(confirm.blockers,batch_id)
@router.post("/batches/{batch_id}/confirm")
def confirm_batch(batch_id: int, body: UserBody): return _call(confirm.confirm_category,batch_id,body.user)
@router.get("/batches/{batch_id}/confirmation")
def get_confirmation(batch_id: int): return _call(confirm.check_confirmation,batch_id)
