import csv
import json
from pathlib import Path

from openpyxl import load_workbook

from app.export.writers import write_csv, write_json, write_xlsx


def test_writers_round_trip_and_formula_defense(tmp_path):
    sheets = {"요약": [{"품목": "=HYPERLINK(\"x\")", "배출량": 1.25, "빈값": None, "한글": "배출"}]}
    xlsx = tmp_path / "report.xlsx"
    write_xlsx(xlsx, sheets)
    workbook = load_workbook(xlsx, data_only=False)
    assert workbook.sheetnames == ["요약"]
    assert workbook["요약"]["A2"].value == "'=HYPERLINK(\"x\")"
    assert workbook["요약"]["B2"].value == 1.25
    assert workbook["요약"]["C2"].value is None
    path = write_csv(tmp_path / "csv", sheets, "report")[0]
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        assert next(csv.DictReader(stream))["품목"].startswith("'=")
    json_path = tmp_path / "report.json"
    write_json(json_path, sheets)
    decoded = json.loads(json_path.read_text(encoding="utf-8"))
    assert decoded["요약"][0]["한글"] == "배출"
    assert decoded["요약"][0]["배출량"] == 1.25


def test_xlsx_accepts_timezone_aware_datetime(tmp_path):
    from datetime import datetime, timezone
    write_xlsx(tmp_path / "t.xlsx", {"시각": [{"at": datetime(2026, 10, 27, tzinfo=timezone.utc)}]})
    assert load_workbook(tmp_path / "t.xlsx")["시각"]["A2"].value == datetime(2026, 10, 27)
