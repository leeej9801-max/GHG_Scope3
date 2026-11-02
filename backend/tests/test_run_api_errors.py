import httpx
import pytest
from fastapi.testclient import TestClient

from app.api import routes
from app.main import app


@pytest.mark.parametrize('status_error', [False, True])
def test_run_batch_embedding_failure_is_503_without_fallback(monkeypatch, status_error):
    calls, exited = [], []
    class Connection:
        def __enter__(self): return self
        def __exit__(self, kind, error, traceback): exited.append(error)
    monkeypatch.setattr(routes, 'conninfo', lambda: 'unused')
    monkeypatch.setattr(routes.psycopg, 'connect', lambda _: Connection())
    def fail(conn, batch, embedder):
        calls.append(batch)
        request = httpx.Request('POST', 'http://embedding.invalid/api/embed')
        if status_error:
            response = httpx.Response(400, request=request)
            raise httpx.HTTPStatusError('upstream model error', request=request, response=response)
        raise httpx.ConnectError('upstream unavailable', request=request)
    monkeypatch.setattr(routes.run, 'run_pipeline', fail)
    response = TestClient(app).post('/batches/123/run')
    assert response.status_code == 503
    assert '임베딩 서버' in response.json()['detail']
    assert calls == [123]  # Never rerun with a substitute embedder.
    assert len(exited) == 1 and isinstance(exited[0], httpx.HTTPError)
