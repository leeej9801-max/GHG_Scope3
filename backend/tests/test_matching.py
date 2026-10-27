import csv
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from app.db.connection import conninfo
from app.db.migrate import MIGRATIONS, load_migrations, migrate
from app.matching.embedder import DIM
from app.matching.indexer import index
from app.matching.lexicon import ORIGIN, SYNONYMS, expand, origin_counts
from app.matching.match import match_item, match_lines, normalize

FIXTURES = Path(__file__).resolve().parent / "fixtures"
RULES = Path(__file__).resolve().parents[1] / "app" / "matching" / "no_factor_rules.csv"


class FixedEmbedder:
    model_name = "test:fixed"

    def embed(self, texts):
        vector = [0.0] * DIM
        vector[0] = 1.0
        return [vector[:] for _ in texts]


def test_exact_name_and_lexicon_expansion():
    expanded, hits = expand("Ar 가스")
    assert "아르곤" in expanded and "Ar" in hits

    class Conn:
        def execute(self, query, params):
            if "SELECT f.id, f.name" in query:
                return [(1, "아르곤", "keiti_2021", "kg", 1.0, "기체", 1.0)]
            raise AssertionError("예상하지 않은 질의")

    result = match_item("아르곤", conn=Conn(), embedder=FixedEmbedder())
    assert result.judgment == "matched" and result.confidence == "높음"


def test_no_factor_rules_short_alias_and_pvc():
    with RULES.open(encoding="utf-8", newline="") as handle:
        rules = list(csv.DictReader(handle))
    assert len({row["item_key"] for row in rules}) == 42
    assert any(row["item_key"] == "PVC" for row in rules)
    assert {row["group"] for row in rules} <= {"gas", "wafer", "metal", "special", "plastic"}

    class NoCandidatesConn:
        def execute(self, *_args):
            return []

    result = match_item("WF6 실린더", conn=NoCandidatesConn(), embedder=FixedEmbedder())
    assert result.judgment == "none" and result.path == "rule"
    assert match_item("텅스텐 헥사플루오라이드", conn=NoCandidatesConn(), embedder=FixedEmbedder()).path == "confidence"
    for name in ("은박지", "실리콘"):
        assert match_item(name, conn=NoCandidatesConn(), embedder=FixedEmbedder()).path == "confidence"


def test_source_priority_low_confidence_and_query_deduplication():
    class Conn:
        calls = 0

        def execute(self, query, params):
            if "SELECT f.id, f.name" in query:
                return [(2, "아르곤", "kr_lci", "kg", 1.0, "기체", 0.7),
                        (1, "아르곤", "keiti_2021", "kg", 1.0, "기체", 0.8)]
            raise AssertionError("예상하지 않은 질의")

    result = match_item("아르곤", conn=Conn(), embedder=FixedEmbedder())
    assert result.judgment == "matched"
    assert len(result.candidates) == 1 and result.candidates[0]["source"] == "keiti_2021"

    class LowConn:
        def execute(self, query, params):
            if "SELECT f.id, f.name" in query:
                return [(9, "상관없는 재료", "kr_lci", "kg", 2.0, "테스트", 0.2)]
            raise AssertionError("예상하지 않은 질의")

    assert match_item("미지의 품목명", conn=LowConn(), embedder=FixedEmbedder()).judgment == "none"

    conn = Conn()
    outputs = match_lines(["Ar", "Ａｒ"], conn=conn, embedder=FixedEmbedder())
    assert outputs[0] is outputs[1]


def test_lexicon_provenance_and_matching_does_not_import_synthetic():
    counts = origin_counts()
    assert len(SYNONYMS) == len(ORIGIN)
    assert counts == {"std": len(SYNONYMS), "db": 0}
    source = "\n".join(path.read_text(encoding="utf-8") for path in Path(__file__).parents[1].glob("app/matching/*.py"))
    assert "app.synthetic" not in source


def test_database_migrations_index_and_search_in_isolated_schema():
    try:
        base_dsn = conninfo()
        with psycopg.connect(base_dsn):
            pass
    except (RuntimeError, psycopg.OperationalError) as exc:
        pytest.skip(f"DB 연결 불가: {exc}")

    schema = f"test_matching_{uuid.uuid4().hex}"
    with psycopg.connect(base_dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    isolated_dsn = make_conninfo(base_dsn, options=f"-csearch_path={schema}")
    try:
        migrations = load_migrations(MIGRATIONS)
        assert [name for name, _ in migrations] == [
            "0001_init.sql", "0002_factor_metadata.sql", "0003_factor_embedding.sql"
        ]
        assert migrate(isolated_dsn) == (len(migrations), 0)
        with psycopg.connect(isolated_dsn) as conn:
            with (FIXTURES / "matching_factors.csv").open(encoding="utf-8", newline="") as handle:
                records = list(csv.DictReader(line for line in handle if not line.startswith("#")))
            for record in records:
                conn.execute(
                    "INSERT INTO factor (source, version, name, category_major, category_minor, unit, kgco2e, scope, raw) "
                    "VALUES (%s, 'test', %s, '원료 및 에너지 생산', %s, %s, %s, 'product', '{}')",
                    (record["source"], record["name"], record["category_minor"], record["unit"], float(record["kgco2e"])),
                )
            assert index(conn, FixedEmbedder()) == 2
            assert index(conn, FixedEmbedder()) == 0
            result = match_item("아르곤", conn=conn, embedder=FixedEmbedder())
        assert result.judgment == "matched" and result.candidates[0]["source"] == "keiti_2021"
    finally:
        with psycopg.connect(base_dsn, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))
