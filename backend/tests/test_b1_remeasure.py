import json
import httpx
from types import SimpleNamespace

import pytest

from app.evaluation import b1_remeasure as benchmark


def test_frozen_set_truth_and_dictionary_separation():
    rows, truths = benchmark.load_set()
    assert len(rows) == 108 and len(truths) == 12
    assert {r["query"] for r in rows} >= {"PCB", "Cu"}
    assert all(r["dictionary"] == "out" for r in rows if r["query"] in {"PCB", "Cu"})
    assert "인쇄회로기판" in benchmark.expand_abbreviations("PCB 구매")
    assert "구리" not in benchmark.expand_abbreviations("CuO 구매")
    assert "구리" in benchmark.expand_abbreviations("Cu 구매")


def test_metrics_denominators_and_absence_errors():
    rows = [{"case_id": "1", "truth_id": "yes", "dictionary": "out"},
            {"case_id": "2", "truth_id": "no", "dictionary": "in"}]
    truth = {"yes": {"names": ["correct"]}, "no": {"names": []}}
    predictions = {"1": {"names": ["wrong", "correct"], "none": True},
                   "2": {"names": ["wrong"], "none": False}}
    summary = benchmark.summarize(rows, truth, predictions)
    assert summary["all"]["top1"]["hits"] == 0
    assert summary["all"]["top3"]["hits"] == 1
    assert summary["all"]["top3"]["n"] == 1
    assert summary["all"]["absence_error"]["hits"] == 2
    assert summary["in"]["top1"]["wilson"] == (None, None, None)


def fake_search(monkeypatch):
    monkeypatch.setattr(benchmark, "dense_candidates", lambda *a, **kw: ["산소"])
    monkeypatch.setattr(benchmark, "match_item", lambda *a, **kw: SimpleNamespace(
        candidates=[{"name": "산소"}], judgment="matched", path="matched"))


def test_no_key_finishes_all_local_arms(tmp_path, monkeypatch, capsys):
    fake_search(monkeypatch)
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    result = benchmark.run(None, None, out=tmp_path)
    assert set(result["arms"]) == {"A", "B", "B+", "C-30", "C-15", "C-10"}
    assert result["arms"]["B"]["all"]["rows"] == 108
    assert "미실행" in result["arms"]["C-10"]["status"]
    assert result["actual_http_calls"] == 0
    assert "예상 요청" in capsys.readouterr().out
    assert json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))["hashes"]


def test_call_limit_rejects_before_http(tmp_path, monkeypatch):
    fake_search(monkeypatch)
    monkeypatch.setenv("TYPESAFE_API_KEY", "mock-only")
    with pytest.raises(ValueError, match="API 호출 전 중단"):
        benchmark.run(None, None, out=tmp_path, max_calls=0)


def test_plan_deduplicates_requests_and_keeps_absence_gate():
    rows = [{"case_id": "1", "query": "a"}, {"case_id": "2", "query": "b"}]
    planned, bodies = benchmark.plan_requests(rows, {
        "1": {"names": ["x"], "none": False}, "2": {"names": ["x"], "none": True}})
    assert len(planned) == 3 and len(bodies) == 1
    assert all(case == "1" for _, case in planned)


def test_mock_c_selection_and_reuse_between_k(tmp_path, monkeypatch):
    fake_search(monkeypatch)
    monkeypatch.setenv("TYPESAFE_API_KEY", "mock-only")
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(200, json={"answers": {"m": {"choice": "0", "confidence": 1,
            "probabilities": {"0": 1}}}, "usage": {"input_tokens": 10}})

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        result = benchmark.run(None, None, out=tmp_path, client=client)
    assert result["actual_http_calls"] == 108 == len(calls)
    assert result["arms"]["C-10"]["all"]["top1"]["hits"] == 9
    assert result["arms"]["C-30"] == result["arms"]["C-15"] == result["arms"]["C-10"]
