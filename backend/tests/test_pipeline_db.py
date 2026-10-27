"""PostgreSQL pipeline checks using a temporary schema and the project DB config."""
import csv
from pathlib import Path
import uuid

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.types.json import Jsonb

from app.db.connection import conninfo
from app.db.migrate import MIGRATIONS, load_migrations, migrate

@pytest.fixture
def pipeline_db():
    try:
        base_dsn=conninfo()
        with psycopg.connect(base_dsn):
            pass
    except (RuntimeError,psycopg.OperationalError) as exc:
        pytest.skip(f"DB 연결 불가: {exc}")
    schema="pipeline_"+uuid.uuid4().hex
    with psycopg.connect(base_dsn,autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    isolated_dsn=make_conninfo(base_dsn,options=f"-csearch_path={schema},public")
    try:
        applied,skipped=migrate(isolated_dsn)
        assert applied+skipped==len(load_migrations(MIGRATIONS))
        with psycopg.connect(isolated_dsn) as conn:
            yield conn,len(load_migrations(MIGRATIONS))
    finally:
        with psycopg.connect(base_dsn,autocommit=True) as admin:
            admin.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))


def test_all_migrations_create_pipeline_tables(pipeline_db):
    conn,migration_count=pipeline_db
    assert migration_count == len(list((Path(__file__).parents[1]/"db/migrations").glob("*.sql")))
    names={row[0] for row in conn.execute("SELECT table_name FROM information_schema.tables WHERE table_schema=current_schema()")}
    assert {"import_batch","purchase_line","line_review","line_input","line_ack","category_confirmation"} <= names
    assert conn.execute("SELECT count(*) FROM purchase_line").fetchone()[0]==0


def test_full_review_and_confirmation_flow(pipeline_db,monkeypatch):
    from app.matching.embedder import DIM
    from app.matching.indexer import index
    from app.matching.match import MatchResult
    from app.pipeline import run as pipeline_run
    from app.pipeline.confirm import blockers,check_confirmation,confirm_category
    from app.pipeline.forms import form_check
    from app.pipeline.review import ack_finding,choose_form,choose_naics,mark_reviewed
    from app.pipeline.run import import_lines

    conn,_=pipeline_db
    class FixedEmbedder:
        model_name="pipeline:fixed"
        def embed(self,texts):
            vector=[0.0]*DIM
            vector[0]=1.0
            return [vector[:] for _ in texts]
    embedder=FixedEmbedder()
    family_path=Path(__file__).parents[1]/"app/matching/material_families.csv"
    with family_path.open(encoding="utf-8",newline="") as f:
        catalog=list(csv.DictReader(f))
    inserted=set()
    for item in catalog:
        key=(item["factor_source"],item["factor_name"])
        if key in inserted: continue
        inserted.add(key)
        conn.execute(
            "INSERT INTO factor (source,version,name,category_major,category_minor,unit,kgco2e,scope,reference_year,geography,raw) "
            "VALUES (%s,'test',%s,'Cat.1','기타',%s,%s,'product',2024,'KR',%s)",
            (item["factor_source"],item["factor_name"],item["factor_unit"],float(item["kgco2e"]),Jsonb(item)),
        )
    index(conn,embedder)
    conn.execute("INSERT INTO spend_factor (source,version,naics_code,title,kgco2e_per_usd,usd_year,price_basis,raw) VALUES ('test','1','311','Test industry',0.5,2024,'with_margins','{}'::jsonb)")
    conn.execute("INSERT INTO fx_rate (year,currency,krw_per_unit,source,is_override) VALUES (2024,'USD',1300,'test',true)")
    # The low-confidence matcher still returns a candidate; that candidate must not become a domestic factor.
    regular_match=pipeline_run.match_item
    low_candidate=conn.execute("SELECT id,name,source,unit,kgco2e FROM factor WHERE name LIKE '알루미늄%' ORDER BY id LIMIT 1").fetchone()
    def controlled_match(name,*,conn,embedder,top_n=10):
        if name=="저신뢰 품목":
            return MatchResult("none","confidence",candidates=[{"factor_id":low_candidate[0],"name":low_candidate[1],"source":low_candidate[2],"unit":low_candidate[3],"kgco2e":low_candidate[4],"rank":1,"confidence":"낮음"}])
        if name=="알루미늄 구매":
            return MatchResult("matched","matched",candidates=[{"factor_id":low_candidate[0],"name":low_candidate[1],"source":low_candidate[2],"unit":low_candidate[3],"kgco2e":low_candidate[4],"rank":1,"confidence":"높음"}])
        return regular_match(name,conn=conn,embedder=embedder,top_n=top_n)
    monkeypatch.setattr(pipeline_run,"match_item",controlled_match)
    scenario_path=Path(__file__).parent/"fixtures/pipeline_scenarios.csv"
    with scenario_path.open(encoding="utf-8",newline="") as f:
        records=list(csv.DictReader(f))
    scenario_batch=import_lines(conn,scenario_path,"cat1",2024)
    initial=pipeline_run.run_pipeline(conn,scenario_batch,embedder)
    assert initial["line_count"]==len(records)
    ids={ref:line_id for ref,line_id in conn.execute("SELECT line_ref,id FROM purchase_line WHERE batch_id=%s",(scenario_batch,))}
    def state(ref): return conn.execute("SELECT status FROM line_review WHERE purchase_line_id=%s",(ids[ref],)).fetchone()[0]
    assert state("AL-FORM")=="needs_form"
    form= form_check("알루미늄 구매",low_candidate[1])
    assert form.needs_form and form.price_range["min"]<form.price_range["max"]
    selected=conn.execute("SELECT id FROM factor WHERE source=%s AND name=%s ORDER BY id LIMIT 1",(form.options[0]["factor_source"],form.options[0]["factor_name"])).fetchone()[0]
    choose_form(conn,ids["AL-FORM"],factor_id=selected)
    assert state("AL-FORM")=="needs_review"
    assert state("AL-DIRECT")=="needs_form"
    choose_form(conn,ids["AL-DIRECT"],free_text="주물")
    assert state("AL-DIRECT")=="needs_naics"
    assert state("NO-FACTOR")=="needs_naics"
    assert state("NO-AMOUNT")=="excluded_error"
    assert state("UNIT-ERROR")=="excluded_error"
    assert state("LOW-CANDIDATE")=="needs_naics"
    assert conn.execute("SELECT count(*) FROM calc_line WHERE purchase_line_id=%s",(ids["LOW-CANDIDATE"],)).fetchone()[0]==0
    with pytest.raises(ValueError): confirm_category(conn,scenario_batch,"approver")

    choose_naics(conn,ids["AL-DIRECT"],"311")
    choose_naics(conn,ids["NO-FACTOR"],"311")
    choose_naics(conn,ids["LOW-CANDIDATE"],"311")
    conn.execute("UPDATE purchase_line SET amount=1000 WHERE id=%s",(ids["NO-AMOUNT"],))
    pipeline_run.run_pipeline(conn,scenario_batch,embedder)
    assert state("AL-FORM")=="needs_review"
    assert state("AL-DIRECT")=="needs_review"
    assert state("NO-FACTOR")=="needs_review"
    assert state("NO-AMOUNT")=="needs_naics"
    assert state("LOW-CANDIDATE")=="needs_review"
    assert conn.execute("SELECT method FROM calc_line WHERE purchase_line_id=%s",(ids["AL-DIRECT"],)).fetchone()[0]=="spend_based"
    assert conn.execute("SELECT method FROM calc_line WHERE purchase_line_id=%s",(ids["NO-FACTOR"],)).fetchone()[0]=="spend_based"
    assert conn.execute("SELECT method FROM calc_line WHERE purchase_line_id=%s",(ids["LOW-CANDIDATE"],)).fetchone()[0]=="spend_based"
    choose_naics(conn,ids["NO-AMOUNT"],"311")
    conn.execute("UPDATE purchase_line SET unit='kg' WHERE id=%s",(ids["UNIT-ERROR"],))
    pipeline_run.run_pipeline(conn,scenario_batch,embedder)
    assert state("NO-AMOUNT")=="needs_review"
    assert state("UNIT-ERROR")=="needs_review"
    assert conn.execute("SELECT method FROM calc_line WHERE purchase_line_id=%s",(ids["AL-FORM"],)).fetchone()[0]=="average_data"
    assert conn.execute("SELECT method FROM calc_line WHERE purchase_line_id=%s",(ids["NO-AMOUNT"],)).fetchone()[0]=="spend_based"

    no_qty_finding=conn.execute("SELECT payload->>'rule_id' FROM evidence WHERE purchase_line_id=%s AND kind='finding' AND payload->>'rule_id'='Q01_missing_quantity' ORDER BY id DESC LIMIT 1",(ids["NO-AMOUNT"],)).fetchone()
    assert no_qty_finding
    ack_finding(conn,ids["NO-AMOUNT"],no_qty_finding[0],"원본 자료 확인 완료","reviewer")
    assert not any(row["line_id"]==ids["NO-AMOUNT"] for row in blockers(conn,scenario_batch)["unresolved_errors"])
    for ref,line_id in ids.items():
        if state(ref)=="needs_review": mark_reviewed(conn,line_id,"reviewer")
    before=conn.execute("SELECT count(*) FROM calc_line WHERE purchase_line_id IN (SELECT id FROM purchase_line WHERE batch_id=%s)",(scenario_batch,)).fetchone()[0]
    pipeline_run.run_pipeline(conn,scenario_batch,embedder)
    after=conn.execute("SELECT count(*) FROM calc_line WHERE purchase_line_id IN (SELECT id FROM purchase_line WHERE batch_id=%s)",(scenario_batch,)).fetchone()[0]
    assert before==after
    assert conn.execute("SELECT selected_factor_id,form_text,naics_code FROM line_review WHERE purchase_line_id=%s",(ids["AL-FORM"],)).fetchone()==(selected,None,None)
    assert conn.execute("SELECT form_text,naics_code FROM line_review WHERE purchase_line_id=%s",(ids["AL-DIRECT"],)).fetchone()==("주물","311")
    assert conn.execute("SELECT naics_code FROM line_review WHERE purchase_line_id=%s",(ids["LOW-CANDIDATE"],)).fetchone()[0]=="311"
    assert state("AL-FORM")=="reviewed"
    for ref,line_id in ids.items():
        if state(ref)=="needs_review": mark_reviewed(conn,line_id,"reviewer")
    confirm_category(conn,scenario_batch,"approver")
    assert check_confirmation(conn,scenario_batch)["confirmed"]
    conn.execute("UPDATE purchase_line SET amount=amount+1 WHERE id=%s",(ids["AL-FORM"],))
    invalidated=check_confirmation(conn,scenario_batch)
    assert invalidated["confirmed"] is False and invalidated["changed_line_ids"]==[ids["AL-FORM"]]
