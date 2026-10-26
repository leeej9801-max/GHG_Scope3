import csv
import pytest
from app.factors.keiti import SCOPE_BY_MAJOR, parse_csv

FIXTURE = "tests/fixtures/keiti_sample.csv"

def test_cp949_parse_and_domain_assertions(tmp_path):
    path = tmp_path / "sample.csv"
    with open(FIXTURE, encoding="utf-8", newline="") as source, open(path, "w", encoding="cp949", newline="") as target:
        target.write(source.read())
    rows = parse_csv(str(path))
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

def test_migration_filename_convention(tmp_path):
    from app.db.migrate import load_migrations
    (tmp_path / "bad.sql").write_text("SELECT 1;", encoding="ascii")
    with pytest.raises(SystemExit, match="0001_이름.sql"):
        load_migrations(tmp_path)
