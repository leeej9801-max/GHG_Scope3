import csv
import json
import os
import sys

import psycopg

from app.db.connection import conninfo

SOURCE, VERSION = "kr_lci", "lcimatch-export-20261027"
SCOPE_BY_ROLE = {
    "material": "product",
    "utility": "product",
    "combined": "product",
    "process": "process",
    "transport": "transport",
    "waste": "waste",
}
REQUIRED = (
    "dataset_id", "list_sn", "ilcd_uuid", "name_ko", "name_en", "category", "role",
    "ref_flow_name", "ref_flow_unit", "ref_flow_amount", "reference_year", "geography",
    "tech_description", "dataset_type", "developer", "dev_year", "version", "license_type",
    "has_xml", "gwp_total", "gwp_fossil", "gwp_biogenic", "gwp_luluc", "gwp_method",
)


def parse_csv(path: str) -> tuple[list[dict], list[str]]:
    rows = []
    skipped_ids = []
    with open(path, encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if not set(REQUIRED).issubset(reader.fieldnames or []):
            raise ValueError(f"CSV 필수 열이 없습니다: {REQUIRED}")
        for line, raw in enumerate(reader, 2):
            row = {key: value or "" for key, value in raw.items() if key is not None}
            dataset_id = row["dataset_id"].strip()
            role = row["role"].strip()
            name = row["name_ko"].strip()
            unit = row["ref_flow_unit"].strip()
            if role not in SCOPE_BY_ROLE:
                raise ValueError(f"알 수 없는 role({line}행): {role!r}")
            if not name:
                raise ValueError(f"name_ko가 비어 있습니다({line}행)")
            if not unit:
                skipped_ids.append(dataset_id)
                continue
            raw_value = row["gwp_total"].strip()
            try:
                kgco2e = float(raw_value) if raw_value else None
            except ValueError as exc:
                raise ValueError(f"숫자가 아닌 gwp_total({line}행): {raw_value!r}") from exc
            if kgco2e is not None and kgco2e < 0:
                raise ValueError(f"음수 kgco2e({line}행)")
            year = row["reference_year"].strip()
            try:
                reference_year = int(year) if year else None
            except ValueError as exc:
                raise ValueError(f"정수가 아닌 reference_year({line}행): {year!r}") from exc
            rows.append({
                "source": SOURCE, "version": VERSION, "name": name,
                "category_major": role, "category_minor": row["category"].strip(),
                "unit": unit, "kgco2e": kgco2e, "scope": SCOPE_BY_ROLE[role],
                "reference_year": reference_year, "geography": row["geography"].strip() or None,
                "tech_description": row["tech_description"].strip() or None,
                "raw": row,
            })
    return rows, skipped_ids


def load(path: str, dsn: str | None = None) -> tuple[int, list[str]]:
    rows, skipped_ids = parse_csv(path)
    with psycopg.connect(dsn or conninfo()) as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM factor WHERE source = %s AND version = %s", (SOURCE, VERSION))
            cur.executemany(
                "INSERT INTO factor (source, version, name, category_major, category_minor, unit, kgco2e, scope, reference_year, geography, tech_description, raw) "
                "VALUES (%(source)s, %(version)s, %(name)s, %(category_major)s, %(category_minor)s, %(unit)s, %(kgco2e)s, %(scope)s, %(reference_year)s, %(geography)s, %(tech_description)s, %(raw)s::jsonb)",
                [{**row, "raw": json.dumps(row["raw"], ensure_ascii=False)} for row in rows],
            )
    return len(rows), skipped_ids


def main(argv: list[str]) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    path = argv[0] if argv else os.environ.get("KR_LCI_CSV")
    if not path:
        raise SystemExit("CSV 경로 인자 또는 KR_LCI_CSV가 필요합니다")
    count, skipped_ids = load(path)
    print(f"적재 {count}행, 단위 누락 건너뜀 {len(skipped_ids)}행: {skipped_ids}")


if __name__ == "__main__":
    main(sys.argv[1:])
