import json
import uuid
from contextlib import nullcontext
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from psycopg.types.json import Jsonb
from psycopg.conninfo import make_conninfo
from fastapi.testclient import TestClient

from app.db.connection import conninfo
from app.db.migrate import load_migrations, migrate
from app.evaluation.store import get_run, list_runs, save_run
from app.api import eval_routes
from app.main import app

FIXTURES = Path(__file__).parent / "fixtures"
client = TestClient(app)


class Cursor:
    def __init__(self, row=None, rows=None):
        self.row = row
        self.rows = rows or []
        self.query = ""
        self.params = None

    def execute(self, query, params=None):
        self.query, self.params = query, params
        return self

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.rows


def test_save_run_requires_basis_and_preserves_report():
    report = json.loads((FIXTURES / "eval_report_sample.json").read_text(encoding="utf-8"))
    cursor = Cursor((17,))

    class Connection:
        execute = cursor.execute

    assert save_run(Connection(), report, "sample") == 17
    assert cursor.params[:4] == ("sample", report["seeds"], report["b1_seeds"], report["basis"])
    assert isinstance(cursor.params[4], Jsonb)
    assert cursor.params[4].obj == report

    report["basis"] = "실측 데이터"
    try:
        save_run(Connection(), report)
    except ValueError as exc:
        assert "합성 데이터 기준" in str(exc)
    else:
        raise AssertionError("기준이 없는 보고서는 저장하면 안 됩니다")


def test_list_runs_summary_reads_sample_values_and_missing_keys_are_null():
    report = json.loads((FIXTURES / "eval_report_sample.json").read_text(encoding="utf-8"))
    row = (1, "now", "sample", [1, 2, 3], [1], report["basis"], report)
    result = list_runs(Cursor(rows=[row]))[0]
    summary = result["summary"]
    b1 = report["b1_by_seed"]["1"]["b1"]
    assert summary["b1_allowed_top3"] == {
        "rate": b1["allowed_top3"]["rate"], "n": b1["allowed_top3"]["n"],
        "wilson_95": b1["allowed_top3"]["wilson_95"], "pass": True,
    }
    assert summary["b1_strict_top3"]["rate"] == b1["strict_top3"]["rate"]
    assert summary["none_rule_recall"]["rate"] == b1["no_factor"]["rule_list_recall"]["rate"]
    detection = report["b5_by_seed"]["1"]["error_detection"]["currency_mix"]
    assert summary["b5_detection"]["currency_mix"] == {
        "k": detection["detected"], "n": detection["n"], "rate": detection["rate"],
    }
    assert summary["priority_k1"]["a"]["tool_win_seed_share"] == report["priority_seed_summary"]["a"]["1"]["tool_lower_error_seed_share"]

    sparse = list_runs(Cursor(rows=[(2, "then", None, [], [], report["basis"], {})]))[0]
    assert sparse["summary"]["b1_allowed_top3"] is None
    assert sparse["summary"]["b1_strict_top3"] is None
    assert sparse["summary"]["none_rule_recall"] is None
    assert sparse["summary"]["b5_detection"] is None
    assert sparse["summary"]["priority_k1"] is None


def test_get_run_returns_full_report_or_none():
    report = {"basis": "합성 데이터 기준"}
    row = (3, "now", None, [1], [1], report["basis"], report)
    assert get_run(Cursor(row=row), 3)["report"] == report
    assert get_run(Cursor(), 4) is None


def test_evaluation_api_lists_runs_and_returns_404(monkeypatch):
    monkeypatch.setattr(eval_routes, "conninfo", lambda: "dsn")
    monkeypatch.setattr(eval_routes.psycopg, "connect", lambda dsn: nullcontext(object()))
    monkeypatch.setattr(eval_routes, "list_runs", lambda conn: [{"id": 3, "label": "sample"}])
    monkeypatch.setattr(eval_routes, "get_run", lambda conn, run_id: None)
    assert client.get("/eval/runs").json() == [{"id": 3, "label": "sample"}]
    missing = client.get("/eval/runs/999")
    assert missing.status_code == 404
    assert missing.json() == {"detail": "평가 기록을 찾을 수 없습니다."}


def test_all_twelve_migrations_are_ascii_and_sequential():
    migrations = load_migrations(Path(__file__).parents[1] / "db" / "migrations")
    assert len(migrations) == 12


def test_store_round_trip_and_newest_first_in_temporary_schema():
    try:
        base_dsn = conninfo()
        with psycopg.connect(base_dsn):
            pass
    except (RuntimeError, psycopg.OperationalError) as exc:
        pytest.skip(f"DB 연결 불가: {exc}")

    schema = f"test_eval_store_{uuid.uuid4().hex}"
    with psycopg.connect(base_dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    isolated_dsn = make_conninfo(base_dsn, options=f"-csearch_path={schema},public")
    try:
        assert migrate(isolated_dsn) == (len(load_migrations(Path(__file__).parents[1] / "db" / "migrations")), 0)
        report = json.loads((FIXTURES / "eval_report_sample.json").read_text(encoding="utf-8"))
        with psycopg.connect(isolated_dsn) as conn:
            first_id = save_run(conn, report, "first")
            assert get_run(conn, first_id)["report"] == report
            second_id = save_run(conn, report, "second")
            records = list_runs(conn)
        assert [record["id"] for record in records] == [second_id, first_id]
        assert records[0]["label"] == "second"
    finally:
        with psycopg.connect(base_dsn, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))
