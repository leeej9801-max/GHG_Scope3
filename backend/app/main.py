from fastapi import FastAPI, HTTPException
import psycopg
from app.db.connection import conninfo
from app.api.routes import router as pipeline_router
from app.api.export_routes import router as export_router
from app.api.eval_routes import router as eval_router
from app.api.supplier_routes import router as supplier_router

app = FastAPI(title="GHG Scope 3")
app.include_router(pipeline_router)
app.include_router(export_router)
app.include_router(eval_router)
app.include_router(supplier_router)

@app.get("/health")
def health():
    try:
        with psycopg.connect(conninfo()) as conn:
            conn.execute("SELECT 1")
    except (psycopg.Error, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc
    return {"status": "ok", "database": "ok"}

@app.get("/factors/summary")
def factors_summary():
    try:
        with psycopg.connect(conninfo()) as conn:
            rows = conn.execute("SELECT source, scope, count(*) FROM factor GROUP BY source, scope ORDER BY source, scope").fetchall()
    except (psycopg.Error, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc
    return [{"source": source, "scope": scope, "count": count} for source, scope, count in rows]
