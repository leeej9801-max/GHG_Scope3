from io import BytesIO
from zipfile import ZipFile

from fastapi.testclient import TestClient

from app.api import export_routes
from app.main import app
from app.export.collect import BatchData


class FakeConnection:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_export_validation_not_found_and_xlsx(monkeypatch):
    monkeypatch.setattr(export_routes.psycopg, "connect", lambda _: FakeConnection())
    monkeypatch.setattr(export_routes, "conninfo", lambda: "unused")
    monkeypatch.setattr(export_routes, "collect_batch", lambda conn, batch_id: None)
    client = TestClient(app)
    assert client.get("/batches/9/export?package=unknown&format=xlsx").status_code == 422
    assert client.get("/batches/9/export?package=report&format=other").status_code == 422
    assert client.get("/batches/9/export?package=report&format=json").status_code == 404

    monkeypatch.setattr(export_routes, "collect_batch", lambda conn, batch_id: BatchData({"id":9}, [], [], [], [], []))
    monkeypatch.setattr(export_routes, "BUILDERS", {"report": lambda data: {"요약": [{"배치": 9}]}})
    response = client.get("/batches/9/export?package=report&format=xlsx")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    csv_response = client.get("/batches/9/export?package=report&format=csv")
    with ZipFile(BytesIO(csv_response.content)) as archive:
        assert archive.namelist() == ["report_요약.csv"]
        assert archive.read(archive.namelist()[0]).startswith(b"\xef\xbb\xbf")


def test_export_category_rows_only_in_verifier(monkeypatch):
    data = BatchData({}, [{"id":1,"status":"reviewed"}, {"id":2,"status":"excluded_category"}], [], [], [], [])
    monkeypatch.setattr(export_routes.psycopg, "connect", lambda _: FakeConnection())
    monkeypatch.setattr(export_routes, "conninfo", lambda: "unused")
    monkeypatch.setattr(export_routes, "collect_batch", lambda *_: data)
    monkeypatch.setattr(export_routes, "BUILDERS", {key: lambda d: {"rows":d.rows} for key in ("report","next","verifier")})
    client = TestClient(app)
    for package in ("report", "next", "verifier"):
        result = client.get(f"/batches/1/export?package={package}&format=json")
        assert [row["id"] for row in result.json()["rows"]] == ([1,2] if package == "verifier" else [1])
    assert len(data.rows) == 2
