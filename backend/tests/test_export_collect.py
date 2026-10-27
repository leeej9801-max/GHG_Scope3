import csv
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.types.json import Jsonb

from app.db.connection import conninfo
from app.db.migrate import migrate
from app.export.collect import collect_batch


def test_collect_pipeline_batch_read_only(monkeypatch):
    try:
        base_dsn = conninfo()
        with psycopg.connect(base_dsn):
            pass
    except (RuntimeError, psycopg.OperationalError) as exc:
        pytest.skip(f"DB 연결 불가: {exc}")
    schema = "export_" + uuid.uuid4().hex
    with psycopg.connect(base_dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    isolated_dsn = make_conninfo(base_dsn, options=f"-csearch_path={schema},public")
    try:
        migrate(isolated_dsn)
        from app.matching.embedder import DIM
        from app.matching.indexer import index
        from app.pipeline import confirm
        from app.pipeline.run import import_lines, run_pipeline

        class FixedEmbedder:
            model_name = "export:fixed"

            def embed(self, texts):
                vector = [0.0] * DIM
                vector[0] = 1.0
                return [vector[:] for _ in texts]

        embedder = FixedEmbedder()
        with psycopg.connect(isolated_dsn) as conn:
            catalog_path = Path(__file__).parents[1] / "app/matching/material_families.csv"
            with catalog_path.open(encoding="utf-8", newline="") as stream:
                catalog = list(csv.DictReader(stream))
            inserted = set()
            for item in catalog:
                key = (item["factor_source"], item["factor_name"])
                if key in inserted:
                    continue
                inserted.add(key)
                conn.execute(
                    "INSERT INTO factor (source,version,name,category_major,category_minor,unit,kgco2e,scope,reference_year,geography,raw) "
                    "VALUES (%s,'test',%s,'Cat.1','기타',%s,%s,'product',2024,'KR',%s)",
                    (item["factor_source"], item["factor_name"], item["factor_unit"], float(item["kgco2e"]), Jsonb(item)),
                )
            index(conn, embedder)
            scenario = Path(__file__).parent / "fixtures/pipeline_scenarios.csv"
            batch_id = import_lines(conn, scenario, "cat1", 2024)
            run_pipeline(conn, batch_id, embedder)
            saved_hashes = {str(line_id): confirm.line_hash(conn, line_id)
                            for (line_id,) in conn.execute("SELECT id FROM purchase_line WHERE batch_id=%s", (batch_id,))}
            scope = "test-scope"
            conn.execute("INSERT INTO category_confirmation (batch_id,confirmed_by,scope_hash,line_hashes) VALUES (%s,'reviewer',%s,%s)",
                         (batch_id, scope, Jsonb(saved_hashes)))
            monkeypatch.setattr(confirm, "check_confirmation", lambda *_: (_ for _ in ()).throw(AssertionError("must not be called")))
            result = collect_batch(conn, batch_id)
            assert result is not None
            assert len(result.rows) == conn.execute("SELECT count(*) FROM purchase_line WHERE batch_id=%s", (batch_id,)).fetchone()[0]
            stored = conn.execute("SELECT id,kgco2e FROM calc_line WHERE purchase_line_id IN (SELECT id FROM purchase_line WHERE batch_id=%s)", (batch_id,)).fetchall()
            values = {row["id"]: row["kgco2e"] for row in result.rows}
            for line_id, kgco2e in stored:
                assert values[line_id] == kgco2e
            assert result.batch["confirmed"] is True
            assert conn.execute("SELECT active FROM category_confirmation WHERE batch_id=%s", (batch_id,)).fetchone()[0] is True
    finally:
        with psycopg.connect(base_dsn, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))
