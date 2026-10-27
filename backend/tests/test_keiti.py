import csv
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg import sql

from app.db.connection import conninfo
from app.db.migrate import MIGRATIONS, load_migrations, migrate
from app.factors.keiti import SCOPE_BY_MAJOR, load, parse_csv

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "keiti_sample.csv"


def test_conninfo_has_configurable_connect_timeout(monkeypatch):
    monkeypatch.setenv("POSTGRES_PASSWORD", "test-password")
    monkeypatch.delenv("POSTGRES_CONNECT_TIMEOUT", raising=False)
    assert conninfo_to_dict(conninfo())["connect_timeout"] == "5"

    monkeypatch.setenv("POSTGRES_CONNECT_TIMEOUT", "3")
    assert conninfo_to_dict(conninfo())["connect_timeout"] == "3"


def test_cp949_parse_and_domain_assertions():
    rows = parse_csv(str(FIXTURE))
    assert len(rows) == 5
    assert [row["scope"] for row in rows] == list(SCOPE_BY_MAJOR.values())
    assert rows[1]["kgco2e"] is None and rows[4]["kgco2e"] is None
    assert rows[2]["kgco2e"] == 0
    assert all(row["unit"] and row["name"] and (row["kgco2e"] is None or row["kgco2e"] >= 0) for row in rows)


def test_unknown_major_fails(tmp_path):
    path = tmp_path / "unknown.csv"
    with open(path, "w", encoding="cp949", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=["대분류", "구분", "원료_에너지", "단위", "탄소발자국(kg CO2 eq)"])
        writer.writeheader()
        writer.writerow({"대분류": "미지의 분류", "구분": "x", "원료_에너지": "가짜", "단위": "kg", "탄소발자국(kg CO2 eq)": "1"})
    with pytest.raises(ValueError, match="알 수 없는 대분류"):
        parse_csv(str(path))


def test_non_numeric_factor_reports_row(tmp_path):
    path = tmp_path / "nonnumeric.csv"
    with open(path, "w", encoding="cp949", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=["대분류", "구분", "원료_에너지", "단위", "탄소발자국(kg CO2 eq)"])
        writer.writeheader()
        writer.writerow({"대분류": "수송", "구분": "운송", "원료_에너지": "가짜", "단위": "kg", "탄소발자국(kg CO2 eq)": "미정"})
    with pytest.raises(ValueError, match=r"2행"):
        parse_csv(str(path))


def test_migration_filename_convention(tmp_path):
    (tmp_path / "bad.sql").write_text("SELECT 1;", encoding="ascii")
    with pytest.raises(SystemExit, match="0001_이름.sql"):
        load_migrations(tmp_path)


def test_repository_migrations_follow_filename_convention():
    migrations = load_migrations(MIGRATIONS)
    assert migrations
    assert [name for name, _ in migrations] == sorted(p.name for p in MIGRATIONS.glob("*.sql"))


def test_database_load_is_repeatable_in_isolated_schema():
    try:
        base_dsn = conninfo()
        with psycopg.connect(base_dsn):
            pass
    except (RuntimeError, psycopg.OperationalError) as exc:
        pytest.skip(f"DB 연결 불가: {exc}")

    schema = f"test_keiti_{uuid.uuid4().hex}"
    with psycopg.connect(base_dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    isolated_dsn = make_conninfo(base_dsn, options=f"-csearch_path={schema},public")
    try:
        assert migrate(isolated_dsn) == (len(load_migrations(MIGRATIONS)), 0)
        first = load(str(FIXTURE), isolated_dsn)
        second = load(str(FIXTURE), isolated_dsn)
        with psycopg.connect(isolated_dsn) as conn:
            count = conn.execute("SELECT count(*) FROM factor").fetchone()[0]
        assert first == second == 5
        assert count == 5
    finally:
        with psycopg.connect(base_dsn, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))
