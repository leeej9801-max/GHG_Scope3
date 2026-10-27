from io import BytesIO
from zipfile import ZipFile

from fastapi.testclient import TestClient

from app.api import export_routes
from app.main import app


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

    monkeypatch.setattr(export_routes, "collect_batch", lambda conn, batch_id: type("Data", (), {"batch": {"id": 9}, "rows": []})())
    monkeypatch.setattr(export_routes, "BUILDERS", {"report": lambda data: {"요약": [{"배치": 9}]}})
    response = client.get("/batches/9/export?package=report&format=xlsx")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    csv_response = client.get("/batches/9/export?package=report&format=csv")
    with ZipFile(BytesIO(csv_response.content)) as archive:
        assert archive.namelist() == ["report_요약.csv"]
        assert archive.read(archive.namelist()[0]).startswith(b"\xef\xbb\xbf")
