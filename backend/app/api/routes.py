from typing import Any

import psycopg
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.db.connection import conninfo
from app.pipeline import confirm, review, run
from app.pipeline.forms import form_check
from app.matching.embedder import OllamaEmbedder

router = APIRouter()


class FormBody(BaseModel):
    factor_id: int | None = None
    free_text: str | None = None

class NaicsBody(BaseModel):
    naics_code: str

class SupplierBody(BaseModel):
    kind: str
    payload: dict[str, Any]

class UserBody(BaseModel):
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


@router.post("/batches/{batch_id}/run")
def run_batch(batch_id: int):
    try:
        with psycopg.connect(conninfo()) as conn:
            result=run.run_pipeline(conn,batch_id,OllamaEmbedder())
            result["confirmed"]=confirm.check_confirmation(conn,batch_id)["confirmed"]
            return result
    except ValueError as exc:
        raise HTTPException(status_code=400,detail=str(exc)) from exc


@router.get("/batches/{batch_id}/lines")
def list_lines(batch_id: int, status: str | None = None):
    def query(conn):
        rows=conn.execute("SELECT p.id,p.line_ref,p.item_name,p.quantity,p.unit,p.amount,p.currency,r.status,r.selected_factor_id,r.form_text,r.naics_code FROM purchase_line p JOIN line_review r ON r.purchase_line_id=p.id WHERE p.batch_id=%s AND (%s IS NULL OR r.status=%s) ORDER BY p.id",(batch_id,status,status)).fetchall()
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
            output.append({"id":lid,"line_ref":row[1],"item_name":row[2],"quantity":row[3],"unit":row[4],"amount":row[5],"currency":row[6],"status":row[7],"selected_factor_id":row[8],"form_text":row[9],"naics_code":row[10],"candidates":folded,"calculation":calc,"findings":findings})
        output_state=confirm.check_confirmation(conn,batch_id)
        return {"confirmed":output_state["confirmed"],"lines":output}
    return _call(query)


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


@router.post("/lines/{line_id}/form")
def select_form(line_id: int, body: FormBody): return _call(review.choose_form,line_id,body.factor_id,body.free_text)
@router.post("/lines/{line_id}/naics")
def select_naics(line_id: int, body: NaicsBody): return _call(review.choose_naics,line_id,body.naics_code)

@router.get("/naics/search")
def search_naics(q: str):
    return _call(lambda conn: [{"naics_code":r[0],"title":r[1]} for r in conn.execute("SELECT naics_code,title FROM spend_factor WHERE title ILIKE %s ORDER BY title LIMIT 20",(f"%{q}%",))])

@router.post("/lines/{line_id}/supplier-input")
def supplier_input(line_id: int, body: SupplierBody): return _call(review.input_supplier,line_id,body.kind,body.payload)
@router.post("/lines/{line_id}/review")
def mark_reviewed(line_id: int, body: UserBody): return _call(review.mark_reviewed,line_id,body.user)
@router.post("/lines/{line_id}/ack")
def acknowledge(line_id: int, body: AckBody): return _call(review.ack_finding,line_id,body.rule_id,body.reason,body.user)
@router.get("/batches/{batch_id}/blockers")
def get_blockers(batch_id: int): return _call(confirm.blockers,batch_id)
@router.post("/batches/{batch_id}/confirm")
def confirm_batch(batch_id: int, body: UserBody): return _call(confirm.confirm_category,batch_id,body.user)
@router.get("/batches/{batch_id}/confirmation")
def get_confirmation(batch_id: int): return _call(confirm.check_confirmation,batch_id)
