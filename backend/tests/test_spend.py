import csv
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from app.db.connection import conninfo
from app.db.migrate import MIGRATIONS, load_migrations, migrate
from app.factors.fx import FRED_SOURCE, fx_for, load as load_fx, parse_csv as parse_fx, set_override
from app.factors.useeio import SOURCE, VERSION, load as load_useeio, parse_csv as parse_useeio
from app.methods.spend import calc_spend_based

FIXTURES = Path(__file__).resolve().parent / "fixtures"
USEEIO_FIXTURE = FIXTURES / "synthetic_useeio_sample.csv"
FX_FIXTURE = FIXTURES / "synthetic_fx_sample.csv"


def test_spend_calculation_matches_hand_expression():
    result = calc_spend_based(100_000_000, "KRW", 2024, 0.5, 2024, 1363.4381, "FRED AEXKOUS")
    expected = (100_000_000 / 1363.4381) * 0.5
    assert result.kgco2e == pytest.approx(expected)
    assert "100000000 KRW" in result.formula
    assert "1363.4381 KRW/USD" in result.formula  # 증빙 식은 환율을 자르지 않는다
    assert "0.5 kgCO2e/USD" in result.formula
    assert "FRED AEXKOUS" in result.assumptions[0]


def test_usd_and_currency_validation():
    assert calc_spend_based(20, "usd", 2024, 0.5, 2024, 1300, "FRED").kgco2e == 10
    with pytest.raises(ValueError, match="지원하지 않는 통화"):
        calc_spend_based(1, "JPY", 2024, 1, 2024, 1300, "FRED")


def test_price_adjustment_is_required_and_applied():
    with pytest.raises(ValueError, match="물가 지수 필요"):
        calc_spend_based(100, "USD", 2025, 0.5, 2024, 1300, "FRED")
    with pytest.raises(ValueError, match="물가 지수 필요"):
        calc_spend_based(100, "USD", 2025, 0.5, 2024, 1300, "FRED", {2024: 100})
    result = calc_spend_based(100, "USD", 2025, 0.5, 2024, 1300, "FRED", {2024: 120, 2025: 100})
    assert result.kgco2e == 60
    assert result.inputs["price_adjustment_ratio"] == 1.2


@pytest.mark.parametrize("args", [
    (-1, "USD", 2024, 1, 2024, 1, "FRED"),
    (1, "USD", 2024, -1, 2024, 1, "FRED"),
    (1, "USD", 2024, 1, 2024, 0, "FRED"),
    (float("inf"), "USD", 2024, 1, 2024, 1, "FRED"),
])
def test_invalid_amount_factor_and_exchange_rate_fail(args):
    with pytest.raises(ValueError):
        calc_spend_based(*args)


def test_useeio_fixture_parses_usd_year_and_with_margins():
    rows = parse_useeio(str(USEEIO_FIXTURE))
    assert len(rows) == 6
    assert rows[0]["usd_year"] == 2024
    assert rows[0]["kgco2e_per_usd"] == 0.6
    assert rows[0]["price_basis"] == "purchaser"
    assert all(row["kgco2e_per_usd"] >= 0 for row in rows)


def test_useeio_missing_unit_year_fails(tmp_path):
    with open(USEEIO_FIXTURE, encoding="utf-8", newline="") as source:
        reader = csv.DictReader(source)
        fields, rows = reader.fieldnames, list(reader)
    rows[0]["Unit"] = "kg CO2e/USD"
    path = tmp_path / "missing-year.csv"
    with open(path, "w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows[:1])
    with pytest.raises(ValueError, match="기준연도"):
        parse_useeio(str(path))


def test_fred_fixture_parsing():
    rows = parse_fx(str(FX_FIXTURE))
    assert rows == [{"year": 2024, "currency": "USD", "krw_per_unit": 1363.4381,
                     "source": FRED_SOURCE, "note": "FRED AEXKOUS 연평균", "is_override": False}]


def test_database_load_lookup_override_and_repeatability_in_isolated_schema():
    try:
        base_dsn = conninfo()
        with psycopg.connect(base_dsn):
            pass
    except (RuntimeError, psycopg.OperationalError) as exc:
        pytest.skip(f"DB 연결 불가: {exc}")

    schema = f"test_spend_{uuid.uuid4().hex}"
    with psycopg.connect(base_dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    isolated_dsn = make_conninfo(base_dsn, options=f"-csearch_path={schema},public")
    try:
        assert migrate(isolated_dsn) == (len(load_migrations(MIGRATIONS)), 0)
        first = load_useeio(str(USEEIO_FIXTURE), isolated_dsn)
        second = load_useeio(str(USEEIO_FIXTURE), isolated_dsn)
        assert first == second == 6
        assert load_fx(str(FX_FIXTURE), isolated_dsn) == 1
        with psycopg.connect(isolated_dsn) as conn:
            count = conn.execute("SELECT count(*) FROM spend_factor WHERE source = %s AND version = %s", (SOURCE, VERSION)).fetchone()[0]
            assert count == 6
            assert fx_for(conn, 2024, "USD") == (1363.4381, FRED_SOURCE)
            set_override(conn, 2024, "USD", 1400, "ECOS 사용자 입력", "검증값")
            assert fx_for(conn, 2024, "USD") == (1400.0, "ECOS 사용자 입력")
            with pytest.raises(ValueError, match="환율이 없습니다"):
                fx_for(conn, 2023, "USD")
            with pytest.raises(ValueError, match="출처"):
                set_override(conn, 2025, "USD", 1400, " ")
    finally:
        with psycopg.connect(base_dsn, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))
