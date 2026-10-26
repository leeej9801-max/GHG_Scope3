import csv
import json
import os
import sys
import psycopg
from app.db.connection import conninfo

SOURCE, VERSION = "keiti_2021", "2021-08-02"
SCOPE_BY_MAJOR = {"원료 및 에너지 생산": "product", "화학반응공정": "process", "연료원별 사용": "fuel_use", "수송": "transport", "폐기물 처리": "waste"}
REQUIRED = ("대분류", "구분", "원료_에너지", "단위", "탄소발자국(kg CO2 eq)")

def parse_csv(path: str) -> list[dict]:
    rows = []
    with open(path, encoding="cp949", newline="") as file:
        reader = csv.DictReader(file)
        if not set(REQUIRED).issubset(reader.fieldnames or []):
            raise ValueError(f"CSV 필수 열이 없습니다: {REQUIRED}")
        for line, row in enumerate(reader, 2):
            major = (row["대분류"] or "").strip()
            if major not in SCOPE_BY_MAJOR:
                raise ValueError(f"알 수 없는 대분류({line}행): {major!r}")
            name, unit = (row["원료_에너지"] or "").strip(), (row["단위"] or "").strip()
            if not name or not unit:
                raise ValueError(f"이름 또는 단위가 비어 있습니다({line}행)")
            value = (row["탄소발자국(kg CO2 eq)"] or "").strip()
            if not value or value == "해당없음":
                kgco2e = None
            else:
                try:
                    kgco2e = float(value.replace(",", ""))
                except ValueError as exc:
                    raise ValueError(f"숫자가 아닌 kgco2e 값({line}행): {value!r}") from exc
            if kgco2e is not None and kgco2e < 0:
                raise ValueError(f"음수 kgco2e({line}행)")
            rows.append({"source": SOURCE, "version": VERSION, "name": name, "category_major": major, "category_minor": (row["구분"] or "").strip(), "unit": unit, "kgco2e": kgco2e, "scope": SCOPE_BY_MAJOR[major], "raw": row})
    return rows

def load(path: str, dsn: str | None = None) -> int:
    rows = parse_csv(path)
    with psycopg.connect(dsn or conninfo()) as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM factor WHERE source = %s AND version = %s", (SOURCE, VERSION))
            cur.executemany("INSERT INTO factor (source, version, name, category_major, category_minor, unit, kgco2e, scope, raw) VALUES (%(source)s, %(version)s, %(name)s, %(category_major)s, %(category_minor)s, %(unit)s, %(kgco2e)s, %(scope)s, %(raw)s::jsonb)", [{**row, "raw": json.dumps(row["raw"], ensure_ascii=False)} for row in rows])
    return len(rows)

def main(argv: list[str]) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    path = argv[0] if argv else os.environ.get("KEITI_CSV")
    if not path:
        raise SystemExit("CSV 경로 인자 또는 KEITI_CSV가 필요합니다")
    print(f"적재 {load(path)}행")

if __name__ == "__main__":
    main(sys.argv[1:])
