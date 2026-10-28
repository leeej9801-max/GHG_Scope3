import psycopg
from fastapi import APIRouter, HTTPException

from app.db.connection import conninfo
from app.evaluation.store import get_run, list_runs

router = APIRouter(prefix="/eval", tags=["evaluation"])


@router.get("/runs")
def evaluation_runs():
    with psycopg.connect(conninfo()) as conn:
        return list_runs(conn)


@router.get("/runs/{run_id}")
def evaluation_run(run_id: int):
    with psycopg.connect(conninfo()) as conn:
        result = get_run(conn, run_id)
    if result is None:
        raise HTTPException(status_code=404, detail="평가 기록을 찾을 수 없습니다.")
    return result
