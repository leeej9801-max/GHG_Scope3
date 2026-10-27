"""연도별 원/달러 환율 적재와 조회."""

import csv
from datetime import date
from math import isfinite

import psycopg

from app.db.connection import conninfo

FRED_SOURCE = "FRED AEXKOUS"


def parse_csv(path: str) -> list[dict]:
    by_year: dict[int, float] = {}
    with open(path, encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if not {"observation_date", "AEXKOUS"}.issubset(reader.fieldnames or []):
            raise ValueError("CSV 필수 열이 없습니다: observation_date, AEXKOUS")
        for line, row in enumerate(reader, 2):
            try:
                year = date.fromisoformat(row["observation_date"].strip()).year
                rate = float(row["AEXKOUS"])
            except (ValueError, TypeError, AttributeError) as exc:
                raise ValueError(f"잘못된 환율 행({line}행)") from exc
            if not isfinite(rate) or rate <= 0:
                raise ValueError(f"환율은 0보다 큰 유한한 값이어야 합니다({line}행)")
            if year in by_year:
                raise ValueError(f"중복 연도 환율({year}): 연평균 CSV를 기대합니다")
            by_year[year] = rate
    return [{"year": year, "currency": "USD", "krw_per_unit": rate, "source": FRED_SOURCE,
             "note": "FRED AEXKOUS 연평균", "is_override": False} for year, rate in sorted(by_year.items())]


def load(path: str, dsn: str | None = None) -> int:
    rows = parse_csv(path)
    with psycopg.connect(dsn or conninfo()) as conn:
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO fx_rate (year, currency, krw_per_unit, source, note, is_override) "
                "VALUES (%(year)s, %(currency)s, %(krw_per_unit)s, %(source)s, %(note)s, false) "
                "ON CONFLICT (year, currency, source) DO UPDATE SET krw_per_unit = EXCLUDED.krw_per_unit, note = EXCLUDED.note, is_override = false",
                rows,
            )
    return len(rows)


def set_override(conn, year: int, currency: str, krw_per_unit: float, source: str, note: str | None = None) -> None:
    rate = float(krw_per_unit)
    if not isfinite(rate) or rate <= 0:
        raise ValueError("환율은 0보다 큰 유한한 값이어야 합니다")
    if not isinstance(source, str) or not source.strip():
        raise ValueError("환율 출처가 필요합니다")
    currency = currency.strip().upper()
    if not currency:
        raise ValueError("통화가 비어 있습니다")
    conn.execute(
        "INSERT INTO fx_rate (year, currency, krw_per_unit, source, note, is_override) VALUES (%s, %s, %s, %s, %s, true) "
        "ON CONFLICT (year, currency, source) DO UPDATE SET krw_per_unit = EXCLUDED.krw_per_unit, note = EXCLUDED.note, is_override = true",
        (year, currency, rate, source.strip(), note),
    )


def fx_for(conn, year: int, currency: str) -> tuple[float, str]:
    currency = currency.strip().upper()
    row = conn.execute(
        "SELECT krw_per_unit, source FROM fx_rate WHERE year = %s AND currency = %s "
        "ORDER BY is_override DESC, id DESC LIMIT 1", (year, currency),
    ).fetchone()
    if row is None:
        raise ValueError(f"환율이 없습니다: {year} {currency}")
    return float(row[0]), row[1]
