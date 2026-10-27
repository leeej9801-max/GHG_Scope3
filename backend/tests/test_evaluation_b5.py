from app.evaluation.b5 import evaluate_b5, make_group_key
from app.matching.match import MatchResult


def test_duplicate_pair_detection_and_group_key_fallback():
    source = {"line_id": "line_0001", "item_name": "아르곤", "quantity": "2", "unit": "kg", "amount": "20",
              "currency": "KRW", "supplier_id": "s1", "period": "2024-01"}
    duplicate = {**source, "line_id": "line_0002"}
    result = MatchResult("none", "confidence")
    assert make_group_key(source, result) == "아르곤"
    output = evaluate_b5([source, duplicate], [
        {"line_id": "line_0001", "error_type": "", "error_detail": ""},
        {"line_id": "line_0002", "error_type": "duplicate_line", "error_detail": "line_0001와 동일"},
    ], [result, result])
    assert output["error_detection"]["duplicate_line"]["detected"] == 1
    assert output["error_detection"]["duplicate_line"]["n"] == 1
    assert output["group_key_rule"].startswith("matched이면")
    assert "Q06_factor_scope_not_product" in output["unmeasured_rules"]


def test_error_detection_false_positives_q05_skips_and_suspicion_types():
    lines, truths, results = [], [], []

    def add(name, *, quantity="1", amount="100", supplier="s", period="2024-01", error="", detail=""):
        line_id = f"line_{len(lines) + 1:04d}"
        lines.append({"line_id": line_id, "item_name": name, "quantity": quantity, "unit": "kg", "amount": amount,
                      "currency": "KRW", "supplier_id": supplier, "period": period})
        truths.append({"line_id": line_id, "error_type": error, "error_detail": detail})
        results.append(MatchResult("matched", "matched", candidates=[{"name": name}]))
        return line_id

    add("missing", quantity="", error="missing_quantity")
    add("period", period="2023-12", error="period_out_of_year")
    add("duplicate", supplier="dupe")
    source_id = lines[-1]["line_id"]
    add("duplicate", supplier="dupe", error="duplicate_line", detail=f"{source_id} 중복")
    add("variant", supplier="ACME")
    add("variant", supplier="ACME")
    add("variant", supplier="(주)acme", error="supplier_name_variant")
    for index in range(3):
        add("mass-group", supplier=f"mass-clean-{index}")
    add("mass-group", quantity="0.001", supplier="mass-error", error="unit_mass_swap")
    for index in range(3):
        add("currency-group", supplier=f"currency-clean-{index}")
    add("currency-group", amount="0.01", supplier="currency-error", error="currency_mix")
    add("small-group", supplier="small-clean")
    add("small-group", quantity="0.001", supplier="small-error", error="unit_mass_swap")
    add("false-period", period="2023-01")  # 오류가 없는 행의 Q02 오탐

    output = evaluate_b5(lines, truths, results)
    for kind in ("missing_quantity", "period_out_of_year", "duplicate_line", "supplier_name_variant", "currency_mix"):
        assert output["error_detection"][kind]["detected"] == 1
        assert output["error_detection"][kind]["n"] == 1
    assert output["error_detection"]["unit_mass_swap"]["detected"] == 1
    assert output["error_detection"]["unit_mass_swap"]["n"] == 2
    assert output["false_positives"]["Q02_period_out_of_year"]["findings"] == 1
    assert output["q05_skipped_rows"] >= 2
    assert output["q05_skipped_error_rows"] >= 3
