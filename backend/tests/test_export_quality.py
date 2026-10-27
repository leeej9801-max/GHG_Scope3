import json
from pathlib import Path

from app.export.quality_table import explanation_text, improvement_list, quality_table


def test_quality_table_counts_and_empty_denominator():
    rows = json.loads((Path(__file__).parent / "fixtures/export_quality.json").read_text(encoding="utf-8"))
    assert len({row["id"] for row in rows}) == 5 and all(row["kgco2e"] >= 0 for row in rows)
    table = quality_table(rows)
    assert table["cells"]["시간"]["매우 좋음"] == {"count": 1, "ratio": 0.2}
    assert table["cells"]["신뢰성"]["정보 필요"] == {"count": 5, "ratio": 1.0}
    empty = quality_table([])
    assert empty["row_count"] == 0
    assert all(empty["cells"][dimension][grade]["ratio"] is None
               for dimension in empty["dimensions"] for grade in empty["grades"])


def test_explanation_template_and_information_needed():
    rows = json.loads((Path(__file__).parent / "fixtures/export_quality.json").read_text(encoding="utf-8"))
    table = quality_table(rows)
    text = explanation_text(table, {"average_data": 2, "supplier_specific": 1, "hybrid": 1, "spend_based": 1}, 50.0, "Cat.1")
    assert "Cat.1의 계산 5행 중 시간 대표성이 '좋음' 이상인 행은 40.0%입니다." in text
    assert "완전성·신뢰성 정보는 정보 필요입니다." in text
    assert text.endswith("자동 생성 초안입니다. 보고 전 담당자가 검토해야 합니다.")


def test_improvement_list_only_bad_grade_rows_and_includes_path():
    rows = [
        {"id": 1, "method": "average_data", "quantity": 2, "factor_source": "domestic", "dqi": {"시간": {"grade": "나쁨", "reason": "오래됨"}}},
        {"id": 2, "method": "average_data", "dqi": {"시간": {"grade": "좋음", "reason": "양호"}}},
    ]
    result = improvement_list(rows)
    assert [row["행 ID"] for row in result] == [1]
    assert result[0]["다음 방법"] == "hybrid"
