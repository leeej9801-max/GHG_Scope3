from fastapi.testclient import TestClient
from fastapi import HTTPException

from app.api import routes
from app.main import app

client = TestClient(app)


class ImportConnection:
    def __init__(self):
        self.next_id = 41

    def execute(self, query, params=None):
        if "INSERT INTO import_batch" in query:
            self.batch = params
            return self
        return self

    def fetchone(self):
        return (self.next_id,)


def fake_call(fn, *args, **kwargs):
    try:
        return fn(ImportConnection(), *args, **kwargs)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def test_upload_imports_csv_and_cleans_up_temp_file(monkeypatch):
    monkeypatch.setattr(routes, "_call", fake_call)
    captured = {}
    original = routes.run.import_lines

    def track_file(conn, path, category, report_year):
        captured["path"] = path
        return original(conn, path, category, report_year)

    monkeypatch.setattr(routes.run, "import_lines", track_file)
    response = client.post(
        "/batches/upload", data={"category": "cat1", "report_year": "2024"},
        files={"file": ("purchases.csv", "line_id,item_name,quantity,unit,amount,currency,supplier_id,period\n1,질소,2,kg,10,KRW,A,2024-01\n", "text/csv")},
    )
    assert response.status_code == 200
    assert response.json() == {"batch_id": 41, "line_count": 1}
    assert not captured["path"].exists()


def test_upload_rejects_item_key_and_non_csv_and_empty(monkeypatch):
    monkeypatch.setattr(routes, "_call", fake_call)
    required = "line_id,item_name,quantity,unit,amount,currency,supplier_id,period"
    item_key = client.post("/batches/upload", data={"category": "cat1", "report_year": "2024"},
                           files={"file": ("x.csv", required + ",item_key\n1,N,1,kg,1,KRW,A,2024-01,key\n")})
    non_csv = client.post("/batches/upload", data={"category": "cat1", "report_year": "2024"},
                          files={"file": ("x.csv", "not a csv")})
    empty = client.post("/batches/upload", data={"category": "cat1", "report_year": "2024"},
                        files={"file": ("x.csv", "")})
    assert item_key.status_code == 400 and "item_key" in item_key.json()["detail"]
    assert non_csv.status_code == 400
    assert empty.status_code == 400


def test_upload_rejects_files_over_five_mb(monkeypatch):
    monkeypatch.setattr(routes, "_call", fake_call)
    response = client.post("/batches/upload", data={"category": "cat1", "report_year": "2024"},
                           files={"file": ("large.csv", b"x" * (5 * 1024 * 1024 + 1))})
    assert response.status_code == 413


def test_batch_list_reports_active_confirmation_without_checking_hash(monkeypatch):
    row = (1, "cat1", 2024, "x.csv", "now", 5, 1, 1, 1, 1, 1, True)

    class BatchConnection:
        def execute(self, query, params=None):
            assert "EXISTS (SELECT 1 FROM category_confirmation" in query
            return self

        def fetchall(self):
            return [row]

    monkeypatch.setattr(routes, "_call", lambda fn, *args, **kwargs: fn(BatchConnection(), *args, **kwargs))
    monkeypatch.setattr(routes.confirm, "check_confirmation", lambda *args: (_ for _ in ()).throw(AssertionError()))
    response = client.get("/batches")
    assert response.status_code == 200
    batch = response.json()[0]
    assert batch["status_counts"] == {
        "needs_form": 1, "needs_naics": 1, "needs_review": 1, "reviewed": 1, "excluded_error": 1,
    }
    assert batch["confirmed"] is True
