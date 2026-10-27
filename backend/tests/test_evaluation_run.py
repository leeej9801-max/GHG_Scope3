import csv
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from app.db.connection import conninfo
from app.db.migrate import MIGRATIONS, load_migrations, migrate
from app.evaluation.run import _outside_repo, evaluate
from app.matching.embedder import DIM
from app.matching.indexer import index

FIXTURES = Path(__file__).resolve().parent / "fixtures"
REPO_ROOT = Path(__file__).resolve().parents[2]


class FixedEmbedder:
    model_name = "evaluation:test"

    def embed(self, texts):
        vector = [0.0] * DIM
        vector[0] = 1.0
        return [vector[:] for _ in texts]


def test_out_directory_must_be_outside_repository(tmp_path):
    with pytest.raises(ValueError, match="저장소 밖"):
        _outside_repo(REPO_ROOT / "backend" / "evaluation-output")
    assert _outside_repo(tmp_path / "evaluation-output") == (tmp_path / "evaluation-output").resolve()


def test_evaluate_end_to_end_in_temporary_database_schema(tmp_path):
    try:
        base_dsn = conninfo()
        with psycopg.connect(base_dsn):
            pass
    except (RuntimeError, psycopg.OperationalError) as exc:
        pytest.skip(f"DB 연결 불가: {exc}")

    schema = f"test_evaluation_{uuid.uuid4().hex}"
    with psycopg.connect(base_dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    isolated_dsn = make_conninfo(base_dsn, options=f"-csearch_path={schema},public")
    try:
        migrations = load_migrations(MIGRATIONS)
        assert migrate(isolated_dsn) == (len(migrations), 0)
        with psycopg.connect(isolated_dsn) as conn:
            with (FIXTURES / "matching_factors.csv").open(encoding="utf-8", newline="") as handle:
                records = list(csv.DictReader(line for line in handle if not line.startswith("#")))
            for row in records:
                conn.execute(
                    "INSERT INTO factor (source, version, name, category_major, category_minor, unit, kgco2e, scope, raw) "
                    "VALUES (%s, 'fixture', %s, '원료 및 에너지 생산', %s, %s, %s, 'product', '{}')",
                    (row["source"], row["name"], row["category_minor"], row["unit"], float(row["kgco2e"])),
                )
            embedder = FixedEmbedder()
            assert index(conn, embedder) == len(records)
            result = evaluate(conn, embedder, FIXTURES / "evaluation_smoke")
            assert set(result) == {"b1", "b5", "priority"}
            assert result["b1"]["eligible_factor_rows"] == 1
            assert result["priority"]["valid_line_count"] == 1
    finally:
        with psycopg.connect(base_dsn, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))
