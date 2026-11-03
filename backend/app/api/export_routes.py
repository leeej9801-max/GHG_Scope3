"""Thin HTTP layer for read-only export packages."""

from typing import Literal
from dataclasses import replace

import psycopg
from fastapi import APIRouter, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from app.db.connection import conninfo
from app.export.collect import collect_batch
from app.export.package_next import build_next
from app.export.package_report import build_report
from app.export.package_verifier import build_verifier
from app.export.writers import csv_zip, write_xlsx

router = APIRouter()
BUILDERS = {"report": build_report, "verifier": build_verifier, "next": build_next}


@router.get("/batches/{batch_id}/export")
def export_batch(batch_id: int, package: Literal["report", "verifier", "next"],
                 format: Literal["xlsx", "csv", "json"] = "xlsx"):
    try:
        with psycopg.connect(conninfo()) as conn:
            data = collect_batch(conn, batch_id)
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc
    if data is None:
        raise HTTPException(status_code=404, detail="batch not found")
    if package != "verifier":
        data = replace(data, rows=[row for row in data.rows if row["status"] != "excluded_category" and (row.get("classification") or {}).get("category", "cat1") in {"cat1","cat2","cat4","cat5","cat6"}])
    sheets = jsonable_encoder(BUILDERS[package](data))
    if format == "json":
        return sheets
    if format == "csv":
        return StreamingResponse(csv_zip(package, sheets), media_type="application/zip",
                                 headers={"Content-Disposition": f'attachment; filename="{package}.zip"'})
    from io import BytesIO
    output = BytesIO()
    write_xlsx(output, sheets)
    output.seek(0)
    return StreamingResponse(output, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="{package}.xlsx"'})
