"""영국 DESNZ 2026 온실가스 환산계수 중 출장 시트(항공·육상 pkm·숙박)를 factor 테이블에 적재한다."""
import json
import sys

import psycopg
from openpyxl import load_workbook

from app.db.connection import conninfo

SOURCE, VERSION = "desnz", "2026"
GEOGRAPHY = "GB"  # 영국 계수. 국내 계수(KR)와 지리 DQI가 달라진다.
AIR, LAND, HOTEL = "Business travel- air", "Business travel- land", "Hotel stay"


def _num(value):
    if isinstance(value, (int, float)):
        if value < 0:
            raise ValueError(f"음수 계수: {value}")
        return float(value)
    return None


def _row(name, major, minor, unit, scope, kg, raw):
    return {"source": SOURCE, "version": VERSION, "name": name, "category_major": major, "category_minor": minor, "unit": unit,
            "kgco2e": kg, "scope": scope, "reference_year": 2026, "geography": GEOGRAPHY, "tech_description": None, "raw": raw}


def parse_xlsx(path: str) -> list[dict]:
    wb = load_workbook(path, read_only=True, data_only=True)
    rows = []
    # 항공: 병합 셀이라 Haul·Class가 빈칸이면 위 값을 이어받는다. 한 행에 RF 제외(kgco2e)와 RF 포함(raw)을 함께 둔다.
    haul = ""
    for sheet_row, r in enumerate(wb[AIR].iter_rows(min_row=23, values_only=True), 23):
        if r[0] is None and r[1] is None and r[2] is None:
            break
        haul = r[1] or haul
        excl, incl = _num(r[8]), _num(r[4])
        if r[3] != "passenger.km" or excl is None or incl is None:
            continue
        raw = {"sheet": AIR, "row": sheet_row, "haul": haul, "class": r[2], "kgco2e_rf_included": incl, "kgco2e_rf_excluded": excl}
        rows.append(_row(f"항공 {haul} {r[2]}", "air", haul, "passenger.km", "travel", excl, raw))
    # 육상: passenger.km 행만. km·miles(차량 기준) 행은 인원 곱셈이 맞지 않아 제외한다.
    activity = ""
    for sheet_row, r in enumerate(wb[LAND].iter_rows(min_row=25, values_only=True), 25):
        activity = r[0] or activity
        kg = _num(r[3])
        if r[2] != "passenger.km" or kg is None or not r[1]:
            continue
        rows.append(_row(f"{activity} {r[1]}", "land", activity, "passenger.km", "travel", kg,
                         {"sheet": LAND, "row": sheet_row, "activity": activity, "type": r[1], "kgco2e": kg}))
    for sheet_row, r in enumerate(wb[HOTEL].iter_rows(min_row=22, values_only=True), 22):
        kg = _num(r[3])
        if r[2] != "Room per night" or kg is None or not r[1]:
            continue
        rows.append(_row(f"숙박 {r[1]}", "hotel", r[1], "room.night", "hotel", kg, {"sheet": HOTEL, "row": sheet_row, "country": r[1], "kgco2e": kg}))
    return rows


def load(path: str, dsn: str | None = None) -> int:
    rows = parse_xlsx(path)
    with psycopg.connect(dsn or conninfo()) as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM factor WHERE source = %s AND version = %s", (SOURCE, VERSION))
            cur.executemany(
                "INSERT INTO factor (source, version, name, category_major, category_minor, unit, kgco2e, scope, reference_year, geography, tech_description, raw) "
                "VALUES (%(source)s, %(version)s, %(name)s, %(category_major)s, %(category_minor)s, %(unit)s, %(kgco2e)s, %(scope)s, %(reference_year)s, %(geography)s, %(tech_description)s, %(raw)s::jsonb)",
                [{**row, "raw": json.dumps(row["raw"], ensure_ascii=False)} for row in rows],
            )
    return len(rows)


def main(argv: list[str]) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    if not argv:
        raise SystemExit("DESNZ xlsx 경로 인자가 필요합니다")
    print(f"적재 {load(argv[0])}행")


if __name__ == "__main__":
    main(sys.argv[1:])
