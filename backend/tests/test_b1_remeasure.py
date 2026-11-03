import json
import httpx
from collections import Counter
from types import SimpleNamespace

import pytest

from app.evaluation import b1_remeasure as benchmark


def test_frozen_set_truth_and_dictionary_separation():
    rows, truths = benchmark.load_set()
    counts = Counter(row["truth_id"] for row in rows)
    assert len(rows) >= 100 and len(counts) >= 40
    assert all(2 <= count <= 4 for count in counts.values())
    assert set(counts) == set(truths)
    factor_truths = [tuple(sorted(truth["names"])) for truth in truths.values() if truth["names"]]
    assert len(factor_truths) == len(set(factor_truths))
    assert {r["query"] for r in rows} >= {"PCB", "Cu"}
    assert all(r["dictionary"] == "out" for r in rows if r["query"] in {"PCB", "Cu"})
    assert "인쇄회로기판" in benchmark.expand_abbreviations("PCB 구매")
    assert "구리" not in benchmark.expand_abbreviations("CuO 구매")
    assert "구리" in benchmark.expand_abbreviations("Cu 구매")


def test_set_rejects_fewer_than_40_items(tmp_path, monkeypatch):
    rows, truths = benchmark.load_set()
    removed = rows[-1]["truth_id"]
    rows = [row for row in rows if row["truth_id"] != removed]
    path = tmp_path / "truth.json"
    path.write_text(json.dumps({key: value for key, value in truths.items() if key != removed}), encoding="utf-8")
    monkeypatch.setattr(benchmark, "read_csv", lambda _: rows)
    monkeypatch.setattr(benchmark, "TRUTH", path)
    assert len(rows) >= 100
    with pytest.raises(AssertionError):
        benchmark.load_set()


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


def test_item_metrics_require_every_notation_and_use_item_wilson():
    rows = [{"case_id": str(i), "truth_id": key, "dictionary": group} for i, (key, group) in enumerate(
        [("yes", "in"), ("yes", "out"), ("other", "out"), ("other", "out"), ("no", "out"), ("no", "out")])]
    truths = {"yes": {"names": ["x"]}, "other": {"names": ["y"]}, "no": {"names": []}}
    predictions = {
        "0": {"names": ["x"], "none": False}, "1": {"names": ["wrong", "x"], "none": True},
        "2": {"names": ["y"], "none": False}, "3": {"names": ["y"], "none": False},
        "4": {"names": [], "none": True}, "5": {"names": ["wrong"], "none": False},
    }
    summary = benchmark.summarize(rows, truths, predictions)
    items = summary["all"]["by_item"]
    assert items["top1"] == {"hits": 1, "n": 2, "wilson": benchmark.wilson(1, 2)}
    assert items["top3"] == {"hits": 2, "n": 2, "wilson": benchmark.wilson(2, 2)}
    assert items["false_none"] == items["false_match"] == 1
    assert items["absence_error"] == {"hits": 2, "n": 3, "wilson": benchmark.wilson(2, 3)}
    assert summary["in"]["by_item"]["top1"]["hits"] == 1
    assert summary["out"]["by_item"]["top1"]["hits"] == 1
    assert summary["in"]["by_item"]["absence_error"]["n"] == 1


def fake_search(monkeypatch):
    monkeypatch.setattr(benchmark, "dense_candidates", lambda *a, **kw: ["산소"])
    monkeypatch.setattr(benchmark, "match_item", lambda *a, **kw: SimpleNamespace(
        candidates=[{"name": "산소"}], judgment="matched", path="matched"))


def test_no_key_finishes_all_local_arms(tmp_path, monkeypatch, capsys):
    fake_search(monkeypatch)
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    result = benchmark.run(None, None, out=tmp_path)
    assert set(result["arms"]) == {"A", "B", "B+", "C-30", "C-15", "C-10"}
    assert result["arms"]["B"]["all"]["rows"] == len(benchmark.load_set()[0])
    assert result["arms"]["B"]["all"]["by_item"]["items"] >= 40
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
    assert result["actual_http_calls"] == len(benchmark.load_set()[0]) == len(calls)
    assert result["arms"]["C-10"]["all"]["top1"]["hits"] == 3
    assert result["arms"]["C-10"]["all"]["by_item"]["top1"]["hits"] == 1
    assert result["arms"]["C-30"] == result["arms"]["C-15"] == result["arms"]["C-10"]
