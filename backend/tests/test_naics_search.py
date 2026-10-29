import uuid

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from app.db.connection import conninfo
from app.db.migrate import migrate
from app.matching.embedder import DIM
from app.matching.naics_search import index_naics, search_naics


class KeywordEmbedder:
    """'반도체'와 'semiconductor'가 같은 축, 나머지는 다른 축이 되는 시험용 임베더."""
    model_name = "test:keyword"

    def embed(self, texts):
        out = []
        for text in texts:
            vector = [0.0] * DIM
            vector[0 if ("반도체" in text or "emiconductor" in text) else 1] = 1.0
            out.append(vector)
        return out


def test_korean_query_finds_english_title_and_exact_match_skips_embedding():
    try:
        base_dsn = conninfo()
        with psycopg.connect(base_dsn):
            pass
    except (RuntimeError, psycopg.OperationalError) as exc:
        pytest.skip(f"DB 연결 불가: {exc}")
    schema = f"test_naics_{uuid.uuid4().hex}"
    with psycopg.connect(base_dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    dsn = make_conninfo(base_dsn, options=f"-csearch_path={schema},public")
    try:
        migrate(dsn)
        with psycopg.connect(dsn) as conn:
            for code, title in (("334413", "Semiconductor and Related Device Manufacturing"),
                                ("111339", "Other Noncitrus Fruit Farming")):
                conn.execute(
                    "INSERT INTO spend_factor (source, version, naics_code, title, kgco2e_per_usd, usd_year, price_basis, raw) "
                    "VALUES ('t', 'v', %s, %s, 0.1, 2022, 'purchaser', '{}')", (code, title))
            assert index_naics(conn, KeywordEmbedder()) == 2
            assert index_naics(conn, KeywordEmbedder()) == 0
            assert search_naics(conn, KeywordEmbedder(), "반도체", limit=1)[0]["naics_code"] == "334413"
            assert [r["naics_code"] for r in search_naics(conn, None, "Fruit")] == ["111339"]  # 임베더 불필요
            assert search_naics(conn, None, "3344")[0]["naics_code"] == "334413"
    finally:
        with psycopg.connect(base_dsn, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))
