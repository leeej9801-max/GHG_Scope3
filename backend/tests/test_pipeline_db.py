"""Optional PostgreSQL migration smoke test; set PIPELINE_TEST_DSN to enable."""
import os
from pathlib import Path
import uuid

import psycopg
import pytest


@pytest.fixture
def pipeline_db():
    dsn=os.environ.get("PIPELINE_TEST_DSN")
    if not dsn:
        pytest.skip("PIPELINE_TEST_DSN이 없어 PostgreSQL 흐름 시험을 건너뜁니다")
    schema="pipeline_test_"+uuid.uuid4().hex
    with psycopg.connect(dsn,autocommit=True) as conn:
        conn.execute(f'CREATE SCHEMA "{schema}"')
    try:
        with psycopg.connect(dsn,options=f"-csearch_path={schema},public") as conn:
            migrations=sorted((Path(__file__).parents[1]/"db/migrations").glob("*.sql"))
            for migration in migrations:
                conn.execute(migration.read_text(encoding="utf-8"))
            yield conn,len(migrations)
    finally:
        with psycopg.connect(dsn,autocommit=True) as conn:
            conn.execute(f'DROP SCHEMA "{schema}" CASCADE')


def test_all_migrations_create_pipeline_tables(pipeline_db):
    conn,migration_count=pipeline_db
    assert migration_count == len(list((Path(__file__).parents[1]/"db/migrations").glob("*.sql")))
    names={row[0] for row in conn.execute("SELECT table_name FROM information_schema.tables WHERE table_schema=current_schema()")}
    assert {"import_batch","purchase_line","line_review","line_input","line_ack","category_confirmation"} <= names
    assert conn.execute("SELECT count(*) FROM purchase_line").fetchone()[0]==0


def test_import_calculate_review_confirm_and_invalidate(pipeline_db):
    from app.matching.embedder import FakeEmbedder
    from app.matching.indexer import search_text, text_hash, vector_literal
    from app.matching.lexicon import expand
    from app.pipeline.confirm import check_confirmation, confirm_category
    from app.pipeline.review import mark_reviewed
    from app.pipeline.run import import_lines, run_pipeline

    conn,_=pipeline_db
    embedder=FakeEmbedder()
    factor_id=conn.execute(
        "INSERT INTO factor (source,version,name,category_major,category_minor,unit,kgco2e,scope,reference_year,geography,raw) "
        "VALUES ('keiti_2021','test','염소','Cat.1','기타','kg',0.4,'product',2021,'KR','{}'::jsonb) RETURNING id"
    ).fetchone()[0]
    expanded,_=expand("염소")
    indexed=search_text("염소","기타")
    conn.execute(
        "INSERT INTO factor_embedding (factor_id,model_name,text_hash,embedding) VALUES (%s,%s,%s,%s::vector)",
        (factor_id,embedder.model_name,text_hash(indexed),vector_literal(embedder.embed([expanded])[0])),
    )
    csv_path=Path(__file__).parent/"fixtures/pipeline_flow.csv"
    batch=import_lines(conn,csv_path,"cat1",2024)
    result=run_pipeline(conn,batch,embedder)
    assert result["line_count"]==1
    line_id=conn.execute("SELECT id FROM purchase_line WHERE batch_id=%s",(batch,)).fetchone()[0]
    assert conn.execute("SELECT method FROM calc_line WHERE purchase_line_id=%s",(line_id,)).fetchone()[0]=="average_data"
    assert conn.execute("SELECT status FROM line_review WHERE purchase_line_id=%s",(line_id,)).fetchone()[0]=="needs_review"
    mark_reviewed(conn,line_id,"test-user")
    confirm_category(conn,batch,"approver")
    assert check_confirmation(conn,batch)["confirmed"]
    conn.execute("UPDATE purchase_line SET amount=amount+1 WHERE id=%s",(line_id,))
    changed=check_confirmation(conn,batch)
    assert changed["confirmed"] is False and changed["changed_line_ids"]==[line_id]
