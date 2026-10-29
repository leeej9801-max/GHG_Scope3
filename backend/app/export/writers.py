"""Write export tables while preventing spreadsheet formula injection."""

import csv
import json
import zipfile
from datetime import date, datetime
from io import BytesIO, StringIO
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import PatternFill
from openpyxl.utils import get_column_letter

def _safe(value, formulas=True):
    if value is None:
        return ""
    if isinstance(value, (dict, list, tuple)):
        value = json.dumps(value, ensure_ascii=False, default=_json_default, sort_keys=True)
    if isinstance(value, datetime) and value.tzinfo is not None:
        value = value.replace(tzinfo=None)  # openpyxl는 시간대가 있는 시각을 저장하지 못한다
    if formulas and isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def _json_default(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError(f"{type(value).__name__} is not JSON serializable")


def write_xlsx(path_or_buffer, sheets):
    workbook = Workbook()
    workbook.remove(workbook.active)
    for name, rows in sheets.items():
        sheet = workbook.create_sheet(name[:31])
        columns = list(dict.fromkeys(key for row in rows for key in row))
        if not columns:
            columns = ["결과"]
        sheet.append(columns)
        for cell in sheet[1]:
            cell.font = cell.font.copy(bold=True)
        for row in rows:
            sheet.append([_safe(row.get(column)) for column in columns])
            if "판단 불가" in row.get("분류 상태", ""):
                for cell in sheet[sheet.max_row]:
                    cell.fill = PatternFill(fill_type="solid", fgColor="FFFF0000")
        for column in sheet.columns:
            letter = get_column_letter(column[0].column)
            width = min(60, max(10, max(len(str(cell.value or "")) for cell in column) + 2))
            sheet.column_dimensions[letter].width = width
    workbook.save(path_or_buffer)


def write_csv(directory, sheets, package="report"):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, rows in sheets.items():
        columns = list(dict.fromkeys(key for row in rows for key in row)) or ["결과"]
        path = directory / f"{package}_{name}.csv"
        with path.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=columns, extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                writer.writerow({key: _safe(row.get(key)) for key in columns})
        paths.append(path)
    return paths


def write_json(path, sheets):
    with open(path, "w", encoding="utf-8") as stream:
        json.dump(sheets, stream, ensure_ascii=False, default=_json_default, allow_nan=False)


def csv_zip(package, sheets):
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, rows in sheets.items():
            columns = list(dict.fromkeys(key for row in rows for key in row)) or ["결과"]
            output = StringIO(newline="")
            writer = csv.DictWriter(output, fieldnames=columns, extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                writer.writerow({key: _safe(row.get(key)) for key in columns})
            archive.writestr(f"{package}_{name}.csv", "\ufeff" + output.getvalue())
    buffer.seek(0)
    return buffer
