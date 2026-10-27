import csv
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg.conninfo import make_conninfo
from psycopg import sql

from app.db.connection import conninfo
from app.db.migrate import MIGRATIONS, load_migrations, migrate
from app.factors.kr_lci import SCOPE_BY_ROLE, load, parse_csv

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "kr_lci_sample.csv"


def test_fixture_parsing_and_domain_assertions():
    rows, skipped = parse_csv(str(FIXTURE))
    assert [row["scope"] for row in rows] == ["product", "product", "product", "process", "transport", "waste"]
    assert set(SCOPE_BY_ROLE) == {"material", "utility", "combined", "process", "transport", "waste"}
    assert rows[1]["kgco2e"] is None
    assert all(row["kgco2e"] is None or row["kgco2e"] >= 0 for row in rows)
    assert skipped == ["fake-7"]


def _write_csv(path: Path, row: dict) -> None:
    with open(FIXTURE, encoding="utf-8", newline="") as source:
        fieldnames = next(csv.reader(source))
    with open(path, "w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerow(row)


def _base_row(**changes) -> dict:
    with open(FIXTURE, encoding="utf-8", newline="") as source:
        row = next(csv.DictReader(source))
    row.update(changes)
    return row


def test_unknown_role_fails(tmp_path):
    path = tmp_path / "unknown.csv"
    _write_csv(path, _base_row(role="mystery"))
    with pytest.raises(ValueError, match="알 수 없는 role"):
        parse_csv(str(path))


def test_empty_name_fails(tmp_path):
    path = tmp_path / "empty-name.csv"
    _write_csv(path, _base_row(name_ko=" "))
    with pytest.raises(ValueError, match="name_ko"):
        parse_csv(str(path))


def test_database_load_is_repeatable_in_isolated_schema():
    try:
        base_dsn = conninfo()
        with psycopg.connect(base_dsn):
            pass
    except (RuntimeError, psycopg.OperationalError) as exc:
        pytest.skip(f"DB 연결 불가: {exc}")

    schema = f"test_kr_lci_{uuid.uuid4().hex}"
    with psycopg.connect(base_dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    isolated_dsn = make_conninfo(base_dsn, options=f"-csearch_path={schema},public")
    try:
        assert migrate(isolated_dsn) == (len(load_migrations(MIGRATIONS)), 0)
        first_count, first_skipped = load(str(FIXTURE), isolated_dsn)
        second_count, second_skipped = load(str(FIXTURE), isolated_dsn)
        with psycopg.connect(isolated_dsn) as conn:
            count = conn.execute("SELECT count(*) FROM factor").fetchone()[0]
        assert first_count == second_count == count == 6
        assert first_skipped == second_skipped == ["fake-7"]
    finally:
        with psycopg.connect(base_dsn, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))
