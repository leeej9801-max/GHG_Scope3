"""USEEIO 지출 기반 계수를 읽고 적재한다."""

import csv
import json
import math
import os
import re
import sys

import psycopg

from app.db.connection import conninfo

SOURCE, VERSION = "USEEIO", "1.4.0"
REQUIRED = (
    "2017 NAICS Code", "2017 NAICS Title", "Unit",
    "Supply Chain Emission Factors with Margins",
)


def parse_csv(path: str) -> list[dict]:
    rows = []
    with open(path, encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if not set(REQUIRED).issubset(reader.fieldnames or []):
            raise ValueError(f"CSV 필수 열이 없습니다: {REQUIRED}")
        for line, raw in enumerate(reader, 2):
            unit = (raw.get("Unit") or "").strip()
            match = re.search(r"/(\d{4})\s+USD\b", unit)
            if not match:
                raise ValueError(f"Unit에서 USD 기준연도를 읽을 수 없습니다({line}행): {unit!r}")
            try:
                factor = float(raw["Supply Chain Emission Factors with Margins"])
            except (TypeError, ValueError) as exc:
                raise ValueError(f"숫자가 아닌 계수({line}행)") from exc
            if not math.isfinite(factor) or factor < 0:
                raise ValueError(f"유효하지 않은 계수({line}행): {factor!r}")
            code, title = (raw.get("2017 NAICS Code") or "").strip(), (raw.get("2017 NAICS Title") or "").strip()
            if not code or not title:
                raise ValueError(f"NAICS 코드 또는 업종명이 비어 있습니다({line}행)")
            rows.append({"source": SOURCE, "version": VERSION, "naics_code": code, "title": title,
                         "kgco2e_per_usd": factor, "usd_year": int(match[1]), "price_basis": "purchaser",
                         "raw": raw})
    return rows


def load(path: str, dsn: str | None = None) -> int:
    rows = parse_csv(path)
    with psycopg.connect(dsn or conninfo()) as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM spend_factor WHERE source = %s AND version = %s", (SOURCE, VERSION))
            cur.executemany(
                "INSERT INTO spend_factor (source, version, naics_code, title, kgco2e_per_usd, usd_year, price_basis, raw) "
                "VALUES (%(source)s, %(version)s, %(naics_code)s, %(title)s, %(kgco2e_per_usd)s, %(usd_year)s, %(price_basis)s, %(raw)s::jsonb)",
                [{**row, "raw": json.dumps(row["raw"], ensure_ascii=False)} for row in rows],
            )
    return len(rows)


def main(argv: list[str]) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    path = argv[0] if argv else os.environ.get("USEEIO_CSV")
    if not path:
        raise SystemExit("CSV 경로 인자 또는 USEEIO_CSV가 필요합니다")
    print(f"적재 {load(path)}행")


if __name__ == "__main__":
    main(sys.argv[1:])
