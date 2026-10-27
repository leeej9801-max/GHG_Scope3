from types import SimpleNamespace

from app.export.package_next import build_next
from app.export.package_report import build_report
from app.export.package_verifier import build_verifier


def test_report_totals_unknown_fields_and_draft_marker():
    data = SimpleNamespace(batch={"id": 1, "category": "cat1", "report_year": 2024, "confirmed": False,
                                  "confirmed_by": None, "confirmed_at": None, "scope_hash": None},
                           rows=[{"id": 1, "method": "average_data", "kgco2e": 1200, "factor_source": "factor-db",
                                  "factor_version": "v1", "dqi": {}, "assumptions": {"assumptions": ["단위 변환"]}},
                                 {"id": 2, "method": "supplier_specific", "kgco2e": 200, "dqi": {}, "assumptions": {}},
                                 {"id": 3, "method": "hybrid", "kgco2e": 100, "dqi": {}, "assumptions": {}},
                                 {"id": 4, "method": "spend_based", "kgco2e": 0, "dqi": {}, "assumptions": {}},
                                 {"id": 5, "status": "excluded_error", "item_name": "오류 품목"}],
                           evidence=[{"line_id": 5, "kind": "calc", "payload": {"error": "단위 오류"}}])
    sheets = build_report(data)
    assert all(rows[0]["알림"] == "미확정: 확정 전 결과입니다" for rows in sheets.values())
    values = {row.get("항목"): row.get("값") for row in sheets["필수보고항목"]}
    assert values[2] == 1.5
    assert values[8] == "품질등급표·설명문초안 시트"
    assert values[10] == 20.0
    assert sheets["방법별"][1]["행 수"] == 1
    assert {row["출처"] for row in sheets["필수보고항목"][8]["근거/비고"]} == {"factor-db", "정보 필요"}
    assert sheets["필수보고항목"][9]["근거/비고"] == [{"가정": "단위 변환", "빈도": 1}]
    assert sheets["제외오류"][0]["알림"] == "미확정: 확정 전 결과입니다"
    assert sheets["제외오류"][1]["사유"] == "단위 오류"
    assert [values[key] for key in (3, 5, 7)] == ["정보 필요"] * 3


def test_verifier_recalc_and_evidence_and_next_pending_statuses():
    data = SimpleNamespace(batch={"confirmed": True}, rows=[
        {"id": 1, "line_ref": "A", "item_name": "품목", "quantity": 3, "unit": "kg", "amount": 10, "currency": "KRW",
         "supplier": "S", "match_judgment": "matched", "match_path": "matched", "match_confidence": "높음",
         "match_candidates": [{"name": "후보"}], "factor_source": "domestic", "factor_version": "1",
         "factor_name": "계수", "factor_unit": "kg", "factor_kgco2e": 2, "factor_reference_year": 2024, "method": "average_data",
         "activity_value": 3, "activity_unit": "kg", "kgco2e": 6, "status": "needs_review", "line_hash": "hash",
         "reviewed_by": None, "reviewed_at": None, "supplier_input": False, "dqi": {}, "assumptions": {"inputs": {}}},
        {"id": 2, "line_ref": "B", "item_name": "다른 품목", "quantity": 1, "unit": "kg", "amount": 1, "currency": "KRW",
         "supplier": "S", "match_judgment": None, "match_path": None, "match_confidence": None, "match_candidates": [],
         "factor_source": None, "factor_version": None, "factor_name": None, "factor_unit": None, "factor_kgco2e": None,
         "factor_reference_year": None, "method": "hybrid", "activity_value": None, "activity_unit": None, "kgco2e": 1, "status": "needs_form", "line_hash": "hash2", "reviewed_by": None, "reviewed_at": None,
         "supplier_input": False, "dqi": {}, "assumptions": {"complete": False}},
        {"id": 3, "line_ref": "C", "item_name": "세 번째", "quantity": None, "unit": None, "amount": 1, "currency": "KRW",
         "supplier": "S", "match_judgment": None, "match_path": None, "match_confidence": None, "match_candidates": [],
         "factor_source": None, "factor_version": None, "factor_name": None, "factor_unit": None, "factor_kgco2e": None,
         "factor_reference_year": None, "method": None, "activity_value": None, "activity_unit": None, "kgco2e": None,
         "status": "needs_naics", "line_hash": "hash3", "reviewed_by": None, "reviewed_at": None,
         "supplier_input": False, "dqi": {}, "assumptions": {}},
    ], evidence=[{"line_id": 1, "kind": "calc", "created_at": None, "payload": {"kgco2e": 6}}],
       findings=[], acknowledgements=[], confirmations=[])
    verifier = build_verifier(data)
    assert verifier["재계산입력"][0]["수량"] == 3
    assert verifier["재계산입력"][0]["수량"] * verifier["재계산입력"][0]["계수값"] == verifier["재계산입력"][0]["저장 결과 (kgCO2e)"]
    assert verifier["재계산입력"][1]["수량"] is None
    assert verifier["행명세"][0]["입력 해시"] == "hash"
    assert verifier["증빙이력"][0]["행 ID"] == 1
    assert len(verifier["증빙이력"]) == len(data.evidence)
    next_tables = build_next(data)
    assert {row.get("상태") for row in next_tables["미결행"]} == {"needs_form", "needs_review", "needs_naics"}
    assert next_tables["상향경로"][0]["다음 방법"] == "hybrid"
    assert isinstance(next_tables["공급사요청목록"][0]["점수"], (int, float))
    import inspect
    source = inspect.getsource(build_next)
    assert "truth" not in source and "item_key" not in source


def test_unconfirmed_banner_not_inside_required_item_9():
    data = SimpleNamespace(batch={"id": 1, "category": "cat1", "report_year": 2024, "confirmed": False,
                                  "confirmed_by": None, "confirmed_at": None, "scope_hash": None},
                           rows=[{"id": 1, "method": "average_data", "kgco2e": 1000, "dqi": {}, "assumptions": {}}],
                           evidence=[])
    sheets = build_report(data)
    item9 = next(r for r in sheets["필수보고항목"] if r.get("항목") == 9)["값"]
    assert all("알림" not in row for row in item9)
