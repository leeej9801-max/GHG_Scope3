from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from app.api.routes import MAX_UPLOAD_BYTES, _call
from app.pipeline import supplier
from app.pipeline import classification

router=APIRouter()


class LinkBody(BaseModel):
    line_ids: list[int]
    user: str


class MissingBody(BaseModel):
    report_year: int
    reason: str
    user: str


class TransportInput(BaseModel):
    supplier_id: str
    transport_party: str = ""
    cost_payer: str = ""


class TransportBody(BaseModel):
    suppliers: list[TransportInput]


@router.get("/batches/{batch_id}/supplier-transport")
def get_transport(batch_id: int):
    return _call(classification.list_transport, batch_id)


@router.post("/batches/{batch_id}/supplier-transport")
def set_transport(batch_id: int, body: TransportBody):
    return _call(classification.save_transport, batch_id, [row.model_dump() for row in body.suppliers])


@router.post("/supplier-data/upload")
async def upload_supplier_data(file: UploadFile=File(...), report_year: int=Form(...)):
    if not file.filename: raise HTTPException(status_code=400,detail="업로드 파일이 필요합니다")
    suffix=Path(file.filename).suffix.lower()
    if suffix not in {".csv",".xlsx"}: raise HTTPException(status_code=400,detail="CSV 또는 XLSX 파일만 업로드할 수 있습니다")
    try:
        content=bytearray()
        while chunk:=await file.read(64*1024):
            content.extend(chunk)
            if len(content)>MAX_UPLOAD_BYTES: raise HTTPException(status_code=413,detail="업로드 파일은 5MB 이하여야 합니다")
        def save(conn):
            result=supplier.upload(conn,bytes(content),Path(file.filename).name,report_year)
            batches=[r[0] for r in conn.execute("SELECT id FROM import_batch WHERE report_year=%s ORDER BY id",(report_year,))]
            changed=[]
            for bid in batches: changed.extend(supplier.auto_link(conn,bid)["changed_line_ids"])
            return {**result,"changed_line_ids":changed,"batch_ids":batches}
        return _call(save)
    finally: await file.close()


@router.get("/supplier-data")
def get_supplier_data(report_year: int): return _call(supplier.list_supplier_data,report_year)


@router.get("/supplier-data/unlinked")
def get_unlinked_supplier_data(report_year: int): return _call(supplier.list_unlinked,report_year)


@router.post("/supplier-data/{supplier_data_id}/link")
def link_supplier_data(supplier_data_id: int,body: LinkBody): return _call(supplier.link_manual,supplier_data_id,body.line_ids,body.user)


@router.delete("/lines/{line_id}/supplier-link")
def unlink_supplier_data(line_id: int,user: str): return _call(supplier.unlink,line_id,user)


@router.get("/batches/{batch_id}/suppliers-without-data")
def get_suppliers_without_data(batch_id: int): return _call(supplier.suppliers_without_data,batch_id)


@router.post("/suppliers/{supplier_id}/missing-reason")
def set_missing_reason(supplier_id: str,body: MissingBody): return _call(supplier.record_missing_reason,body.report_year,supplier_id,body.reason,body.user)


@router.get("/supplier-data/template")
def get_supplier_template(format: str="xlsx"):
    data=_call(supplier.template,format)
    return Response(data,media_type="text/csv; charset=utf-8" if format=="csv" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition":f'attachment; filename="supplier-template.{format}"'})
