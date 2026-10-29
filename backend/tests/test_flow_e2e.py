"""HTTP workflow against ghg_test, with only embedding replaced by the test embedder."""
import csv
import json
import uuid
from io import BytesIO, StringIO
from pathlib import Path
from zipfile import ZipFile

import psycopg
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.types.json import Jsonb

from app.api import export_routes, routes
from app.db.connection import conninfo
from app.db.migrate import migrate
from app.main import app
from app.matching.embedder import FakeEmbedder
from app.matching.indexer import index
from app.pipeline.supplier import DATA_COLUMNS
from app.synthetic.generate import read_csv

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def flow(monkeypatch):
    base = conninfo()
    config = conninfo_to_dict(base)
    assert config["dbname"] == config["user"] == "ghg_test", "ghg_test 전용 시험"
    schema = "flow_" + uuid.uuid4().hex
    with psycopg.connect(base, autocommit=True) as admin:
        assert admin.execute("SELECT current_database(),current_user").fetchone() == ("ghg_test", "ghg_test")
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    dsn = make_conninfo(base, options=f"-csearch_path={schema},public")
    try:
        migrate(dsn)
        with psycopg.connect(dsn) as conn:
            with (FIXTURES / "matching_factors.csv").open(encoding="utf-8") as handle:
                next(handle)
                for row in csv.DictReader(handle):
                    conn.execute(
                        "INSERT INTO factor(source,version,name,category_major,category_minor,unit,kgco2e,scope,reference_year,geography,raw) "
                        "VALUES (%s,'flow',%s,'Cat.1',%s,%s,%s,'product',2024,'KR',%s)",
                        (row["source"], row["name"], row["category_minor"], row["unit"], float(row["kgco2e"]), Jsonb(row)),
                    )
            index(conn, FakeEmbedder())
            conn.execute("INSERT INTO spend_factor(source,version,naics_code,title,kgco2e_per_usd,usd_year,price_basis,raw) "
                         "VALUES ('test','flow','334413','Semiconductor',0.5,2024,'with_margins','{}')")
            conn.execute("INSERT INTO fx_rate(year,currency,krw_per_unit,source,is_override) VALUES (2024,'USD',1300,'test',true)")
        monkeypatch.setattr(routes, "conninfo", lambda: dsn)
        monkeypatch.setattr(export_routes, "conninfo", lambda: dsn)
        monkeypatch.setattr(routes, "OllamaEmbedder", FakeEmbedder)
        with TestClient(app) as client:
            yield client
    finally:
        with psycopg.connect(base, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def request(client, method, path, **kwargs):
    response = client.request(method, path, **kwargs)
    assert response.status_code == 200, response.text
    return response


def csv_bytes(rows, fields):
    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode("utf-8-sig")


def purchase(client, rows):
    data = request(client, "POST", "/batches/upload", data={"category": "cat1", "report_year": 2024},
                   files={"file": ("purchases.csv", csv_bytes(rows, list(rows[0])), "text/csv")}).json()
    assert data["line_count"] == len(rows)
    return data["batch_id"]


def supplier_upload(client, rows):
    result = request(client, "POST", "/supplier-data/upload", data={"report_year": 2024},
                     files={"file": ("supplier.csv", csv_bytes(rows, list(DATA_COLUMNS.values())), "text/csv")}).json()
    assert result["errors"] == []
    return result


def lines(client, batch):
    return request(client, "GET", f"/batches/{batch}/lines").json()["lines"]


def run(client, batch):
    return request(client, "POST", f"/batches/{batch}/run").json()


def same_cell(actual, expected):
    if expected is None or expected == "":
        assert actual in (None, "")
    elif isinstance(expected, bool):
        assert actual == expected or actual == str(expected)
    elif isinstance(expected, (int, float)):
        assert float(actual) == pytest.approx(expected)
    elif isinstance(expected, (dict, list)):
        assert json.loads(actual) == expected
    else:
        assert actual == expected


def assert_exports(client, batch):
    for package in ("report", "verifier", "next"):
        url = f"/batches/{batch}/export"
        expected = request(client, "GET", url, params={"package": package, "format": "json"}).json()
        xlsx = request(client, "GET", url, params={"package": package, "format": "xlsx"})
        zipped = request(client, "GET", url, params={"package": package, "format": "csv"})
        assert "spreadsheetml" in xlsx.headers["content-type"]
        assert zipped.headers["content-type"] == "application/zip"
        with ZipFile(BytesIO(zipped.content)) as archive:
            book = load_workbook(BytesIO(xlsx.content), read_only=True, data_only=True)
            try:
                assert book.sheetnames == list(expected)
                assert set(archive.namelist()) == {f"{package}_{name}.csv" for name in expected}
                for name, rows in expected.items():
                    assert not any("알림" in row for row in rows)
                    content = archive.read(f"{package}_{name}.csv")
                    assert content.startswith(b"\xef\xbb\xbf")
                    csv_rows = list(csv.DictReader(StringIO(content.decode("utf-8-sig"))))
                    values = list(book[name].values)
                    xlsx_rows = [dict(zip(values[0], row)) for row in values[1:]]
                    assert len(csv_rows) == len(xlsx_rows) == len(rows)
                    for expected_row, csv_row, xlsx_row in zip(rows, csv_rows, xlsx_rows):
                        for column in csv_row:
                            same_cell(csv_row[column], expected_row.get(column))
                            same_cell(xlsx_row[column], expected_row.get(column))
            finally:
                book.close()


def test_upload_link_review_confirm_export_and_invalidation(flow):
    client = flow
    base = read_csv(FIXTURES / "supplier_purchases.csv")[0]
    rows = [{**base, "line_id": f"P-{i}", "item_name": item, "supplier_id": sid,
             "supplier_part_no": part, "quantity": str(i + 1), "amount": str((i + 1) * 20)}
            for i, (item, sid, part) in enumerate([
                ("아르곤", "S-1", "PN-1"), ("아르곤", "S-1", ""),
                ("가상 소재", "S-1", "PN-3"), ("아르곤", "S-2", ""),
                ("아르곤", "S-3", ""), ("아르곤", "S-4", ""),
            ])]
    assert len({row["line_id"] for row in rows}) == len(rows)
    assert all(float(row["quantity"]) > 0 and row["period"].startswith("2024") for row in rows)
    batch = purchase(client, rows)
    run(client, batch)
    before = lines(client, batch)
    assert all(row["status"] == "needs_review" and row["calculation"] for row in before)
    assert client.post(f"/batches/{batch}/confirm", json={"user": "책임자"}).status_code == 400

    supplier_upload(client, [
        {"supplier_id": "S-1", "part_no": "PN-1", "item_name": "다른 품목", "pcf_kgco2e": 3, "pcf_unit": "kg"},
        {"supplier_id": "S-1", "item_name": "아르곤", "pcf_kgco2e": 4, "pcf_unit": "kg"},
        {"supplier_id": "S-1", "scope1_tco2e": 1, "scope2_tco2e": 2, "revenue": 1000, "revenue_currency": "KRW"},
        {"supplier_id": "S-2", "item_name": "수동 별칭", "pcf_kgco2e": 5, "pcf_unit": "kg"},
    ])
    linked = lines(client, batch)
    assert [row["supplier_link"]["basis"] for row in linked[:3]] == ["part_no", "item_name", "company"]
    assert linked[2]["supplier_link"]["hybrid_blocked"] == ["투입 소재 자료 없음"]
    unlinked = request(client, "GET", "/supplier-data/unlinked", params={"report_year": 2024}).json()
    manual = next(row for row in unlinked if row["supplier_id"] == "S-2")
    request(client, "POST", f"/supplier-data/{manual['id']}/link", json={"line_ids": [linked[3]["id"]], "user": "담당자"})
    run(client, batch)
    linked = lines(client, batch)
    assert linked[3]["supplier_link"]["basis"] == "manual"
    assert [row["calculation"][0] for row in linked] == [
        "supplier_specific", "supplier_specific", "average_data", "supplier_specific", "average_data", "average_data"]
    assert linked[2]["calculation"][1] == before[2]["calculation"][1]
    for position, pcf in ((0, 3), (1, 4), (3, 5)):
        assert linked[position]["calculation"][1] == float(rows[position]["quantity"]) * pcf
    for row in linked[:4]:
        request(client, "POST", f"/lines/{row['id']}/review", json={"user": "담당자"})
    reason = "협력사 산정 자료 미보유"
    request(client, "POST", "/suppliers/S-3/missing-reason", json={"report_year": 2024, "reason": reason, "user": "담당자"})
    missing = request(client, "GET", f"/batches/{batch}/suppliers-without-data").json()
    reasoned = {row["supplier_id"] for row in missing if row["missing_reason"]}
    targets = [row["id"] for row in lines(client, batch) if row["status"] == "needs_review" and row["supplier"] in reasoned]
    assert targets == [linked[4]["id"]] and linked[5]["id"] not in targets
    result = request(client, "POST", "/lines/review-bulk", json={"line_ids": targets, "user": "담당자"}).json()
    assert result == {"reviewed": targets, "skipped": []}
    blocked = request(client, "GET", f"/batches/{batch}/blockers").json()
    assert blocked["line_ids"]["needs_review"] == [linked[5]["id"]]
    request(client, "POST", f"/lines/{linked[5]['id']}/review", json={"user": "담당자"})
    confirmed = request(client, "POST", f"/batches/{batch}/confirm", json={"user": "책임자"}).json()
    assert confirmed["confirmed"]
    assert request(client, "GET", f"/batches/{batch}/confirmation").json()["confirmed"]
    assert_exports(client, batch)
    verifier = request(client, "GET", f"/batches/{batch}/export", params={"package": "verifier", "format": "json"}).json()
    assert reason in json.dumps(verifier, ensure_ascii=False)
    assert verifier["행명세"][4]["미제출 사유"] == reason
    assert verifier["행명세"][4]["사유 기록자"] == "담당자"
    assert verifier["행명세"][4]["사유 출처"] == "user"
    report = request(client, "GET", f"/batches/{batch}/export", params={"package": "report", "format": "json"}).json()
    total = next(row["값"] for row in report["필수보고항목"] if row["항목"] == 2)
    assert total == pytest.approx(sum(row["calculation"][1] for row in linked) / 1000)
    for position, pcf in ((0, 3), (1, 4), (3, 5)):
        detail = verifier["행명세"][position]
        recalc = verifier["재계산입력"][position]
        assert detail["계수값"] == pcf
        assert detail["활동량"] == float(rows[position]["quantity"])
        assert recalc["수량"] * recalc["계수값"] == recalc["저장 결과 (kgCO2e)"]

    supplier_upload(client, [{"supplier_id": "S-1", "part_no": "PN-1", "item_name": "새 자료", "pcf_kgco2e": 6, "pcf_unit": "kg"}])
    state = request(client, "GET", f"/batches/{batch}/confirmation").json()
    assert not state["confirmed"] and state["changed_line_ids"] == [linked[0]["id"]]
    run(client, batch)
    assert lines(client, batch)[0]["calculation"][1] == float(rows[0]["quantity"]) * 6
    assert client.post(f"/batches/{batch}/confirm", json={"user": "책임자"}).status_code == 400
    draft = request(client, "GET", f"/batches/{batch}/export", params={"package": "report", "format": "json"}).json()
    assert all(sheet[0]["알림"].startswith("미확정") for sheet in draft.values())


def test_naics_search_http(flow):
    client = flow
    found = request(client, "GET", "/naics/search", params={"q": "334413"}).json()
    assert found[0]["naics_code"] == "334413"
    batch = purchase(client, [{**read_csv(FIXTURES / "supplier_purchases.csv")[0], "item_name": "NF3"}])
    run(client, batch)
    row = lines(client, batch)[0]
    assert row["status"] == "needs_naics"
    request(client, "POST", f"/lines/{row['id']}/naics", json={"naics_code": found[0]["naics_code"]})
    run(client, batch)
    calculated = lines(client, batch)[0]
    assert calculated["status"] == "needs_review" and calculated["calculation"][0] == "spend_based"
    request(client, "POST", f"/lines/{row['id']}/review", json={"user": "담당자"})
    assert request(client, "POST", f"/batches/{batch}/confirm", json={"user": "책임자"}).json()["confirmed"]


def test_supplier_pcf_without_domestic_factor_can_be_reviewed(flow):
    client = flow
    row = {**read_csv(FIXTURES / "supplier_purchases.csv")[0], "item_name": "NF3"}
    batch = purchase(client, [row])
    run(client, batch)
    assert lines(client, batch)[0]["status"] == "needs_naics"
    supplier_upload(client, [{"supplier_id": "S-1", "part_no": "PN-1", "item_name": "NF3", "pcf_kgco2e": 3, "pcf_unit": "kg"}])
    run(client, batch)
    row = lines(client, batch)[0]
    assert row["calculation"][0] == "supplier_specific"
    assert row["status"] == "needs_review"
    request(client, "POST", f"/lines/{row['id']}/review", json={"user": "담당자"})
