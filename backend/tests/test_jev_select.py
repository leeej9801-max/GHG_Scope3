import json

import httpx
import pytest

from app.evaluation.jev_select import request_body, select


def test_request_response_retry_and_cache(tmp_path):
    calls, delays = [], []
    body = request_body("Cu 구매", ["구리", "알루미늄"])

    def handle(request):
        calls.append(request)
        assert request.headers["Authorization"] == "Bearer test-key"
        assert json.loads(request.content) == body
        assert body["model"] == "jev-latest" and body["state"] == "Cu 구매"
        assert body["questions"]["m"]["type"] == "choice"
        assert body["questions"]["m"]["criteria"] == {"0": "구리", "1": "알루미늄"}
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "0.5"})
        return httpx.Response(200, json={"model": "jev-test", "answers": {"m": {
            "choice": "0", "confidence": 0.9, "probabilities": {"0": 0.9, "1": 0.1}}},
            "usage": {"input_tokens": 42}})

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        result = select(body, client=client, api_key="test-key", cache_dir=tmp_path, sleep=delays.append)
        assert result["choice"] == "0" and result["input_tokens"] == 42
        assert result["model"] == "jev-test" and delays == [0.5]
        assert select(body, client=client, api_key="test-key", cache_dir=tmp_path) == result
    assert len(calls) == 2
    assert "test-key" not in next(tmp_path.glob("*.json")).read_text(encoding="utf-8")


@pytest.mark.parametrize("count", [0, 256])
def test_criteria_limit(count):
    with pytest.raises(ValueError):
        request_body("item", [str(i) for i in range(count)])


def test_retry_exhaustion_and_invalid_choice(tmp_path):
    body = request_body("item", ["factor"])
    calls = []

    def limited(request):
        calls.append(request)
        return httpx.Response(429)

    with httpx.Client(transport=httpx.MockTransport(limited)) as client:
        with pytest.raises(httpx.HTTPStatusError):
            select(body, client=client, api_key="test", cache_dir=tmp_path, sleep=lambda _: None)
    assert len(calls) == 4
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(
            200, json={"answers": {"m": {"choice": "99"}}}))) as client:
        with pytest.raises(ValueError, match="choice"):
            select(body, client=client, api_key="test", cache_dir=tmp_path)
