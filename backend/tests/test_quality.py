from app.quality.dqi import GRADES, aggregate_dqi, score_dqi
from app.quality.rules import RULES, run_rules, summarize_rules


def _line(line_id="1", **changes):
    row = {"line_id": line_id, "item_name": "웨이퍼", "quantity": 10, "unit": "kg",
           "amount": 100, "currency": "KRW", "supplier_id": "에이비씨", "period": "2024-01"}
    row.update(changes)
    return row


def _rule_ids(lines, context=None):
    return {item.rule_id for item in run_rules(lines, context or {"report_year": 2024})}


def test_rule_table_has_eight_declared_rules():
    assert len(RULES) == 8
    assert {rule.rule_id for rule in RULES} == {f"Q{i:02d}_" + suffix for i, suffix in enumerate(
        ["missing_quantity", "period_out_of_year", "duplicate_line", "supplier_name_variant",
         "unit_price_outlier", "factor_scope_not_product", "unit_dimension", "factor_source_mixed"], 1)}
    assert all(rule.severity in {"error", "warning"} and rule.basis and callable(rule.check) for rule in RULES)


def test_q01_missing_quantity_detects_empty_and_zero_only():
    assert "Q01_missing_quantity" in _rule_ids([_line(quantity="")])
    assert "Q01_missing_quantity" in _rule_ids([_line(quantity=0)])
    assert "Q01_missing_quantity" not in _rule_ids([_line(quantity=1)])


def test_q01_skips_cat4_cat6_but_not_cat1():
    for cat in ("cat4", "cat6"):
        assert "Q01_missing_quantity" not in _rule_ids([_line(quantity="", category=cat)])
    assert "Q01_missing_quantity" in _rule_ids([_line(quantity="", category="cat1")])


def test_q02_period_year():
    assert "Q02_period_out_of_year" in _rule_ids([_line(period="2023-12")])
    assert "Q02_period_out_of_year" not in _rule_ids([_line(period="2024-12")])


def test_q03_marks_only_second_and_later_duplicates():
    lines = [_line(str(i)) for i in range(1, 4)]
    findings = [f for f in run_rules(lines, {"report_year": 2024}) if f.rule_id == "Q03_duplicate_line"]
    assert [f.line_id for f in findings] == ["2", "3"]
    assert all(f.evidence["duplicate_of"] == "1" for f in findings)
    assert not [f for f in run_rules([_line(), _line("2", amount=99)], {"report_year": 2024}) if f.rule_id == "Q03_duplicate_line"]


def test_q04_supplier_normalization():
    lines = [_line("1", supplier_id="(주) 에이-비_씨"), _line("2", supplier_id="주식회사에이비씨")]
    assert "Q04_supplier_name_variant" in _rule_ids(lines)
    # 지시문: 대소문자도 무시해 정규화한다. 표기만 다른 같은 공급사는 잡고, 다른 공급사는 잡지 않는다
    assert "Q04_supplier_name_variant" in _rule_ids([_line(supplier_id="ABC"), _line("2", supplier_id="abc")])
    assert "Q04_supplier_name_variant" not in _rule_ids([_line(supplier_id="ABC"), _line("2", supplier_id="XYZ")])


def test_q04_flags_only_minority_spelling():
    rows = [_line("1", supplier_id="s_001"), _line("2", supplier_id="s_001"), _line("3", supplier_id="(주)s_001")]
    flagged = [f.line_id for f in run_rules(rows, {"report_year": 2024}) if f.rule_id == "Q04_supplier_name_variant"]
    assert flagged == ["3"]


def test_q05_detects_100_fold_low_and_high_prices_and_skips_small_groups():
    rows = [_line(str(i), amount=1363, quantity=1, group_key="g") for i in range(3)]
    rows.extend([_line("low", amount=1, quantity=1, group_key="g"),
                 _line("high", amount=1363, quantity=0.001, group_key="g")])
    two = [_line("x", group_key="small"), _line("y", group_key="small")]
    context = {"report_year": 2024}
    findings = [f for f in run_rules(rows + two, context) if f.rule_id == "Q05_unit_price_outlier"]
    assert {f.line_id: f.evidence["suspicion"] for f in findings} == {"low": "통화 의심", "high": "수량 단위 의심"}
    summary = summarize_rules(rows + two, context, findings)
    assert summary["skipped_counts"]["Q05_unit_price_outlier"] == 2


def test_q06_factor_scope_product_only():
    context = {"report_year": 2024, "by_line_id": {"1": {"factor": {"scope": "process"}}, "2": {"factor": {"scope": "product"}}}}
    assert "Q06_factor_scope_not_product" in _rule_ids([_line("1"), _line("2")], context)
    assert "Q06_factor_scope_not_product" not in _rule_ids([_line("2")], context)


def test_q07_uses_calculation_unit_rules():
    context = {"report_year": 2024, "by_line_id": {"1": {"factor": {"unit": "kg"}},
             "2": {"factor": {"unit": "kg C"}}, "3": {"factor": {"unit": "kg SF6"}},
             "4": {"factor": {"unit": "Item(s)"}}, "5": {"factor": {"unit": "MJ"}}}}
    lines = [_line("1"), _line("2"), _line("3"), _line("4", unit="Item(s)"), _line("5")]
    findings = [f for f in run_rules(lines, context) if f.rule_id == "Q07_unit_dimension"]
    assert {f.line_id for f in findings} == {"2", "3", "5"}
    assert "Q07_unit_dimension" not in _rule_ids([_line("4", unit="Item(s)")], context)


def test_q08_factor_source_and_version_mixed_within_group():
    context = {"report_year": 2024, "by_line_id": {
        "1": {"group_key": "g", "factor": {"source": "keiti", "version": "2021"}},
        "2": {"group_key": "g", "factor": {"source": "lci", "version": "2024"}},
    }}
    assert "Q08_factor_source_mixed" in _rule_ids([_line("1"), _line("2")], context)
    context["by_line_id"]["2"]["factor"] = {"source": "keiti", "version": "2021"}
    assert "Q08_factor_source_mixed" not in _rule_ids([_line("1"), _line("2")], context)


def test_dqi_time_boundaries_and_keiti_year_assumption():
    expected = {2: "매우 좋음", 3: "좋음", 5: "좋음", 6: "보통", 9: "보통", 10: "나쁨"}
    for gap, grade in expected.items():
        assert score_dqi({"reference_year": 2024 - gap}, None, None, 2024)["시간"]["grade"] == grade
    keiti = score_dqi({"source": "keiti_2021"}, None, None, 2022)
    assert keiti["시간"]["grade"] == "매우 좋음"
    assert "가정: 파일 발행 연도" in keiti["시간"]["reason"]
    assert score_dqi({"source": "other"}, None, None, 2024)["시간"]["grade"] == "나쁨"


def test_dqi_geography_technology_and_manual_dimensions():
    assert score_dqi({"geography": "KR"}, "supplier_specific", False, 2024)["지리"]["grade"] == "매우 좋음"
    assert score_dqi({"geography": "US"}, "average_data", False, 2024)["지리"]["grade"] == "보통"
    assert score_dqi({}, "spend_based", False, 2024)["지리"]["grade"] == "나쁨"
    assert score_dqi({}, "supplier_specific", False, 2024)["기술"]["grade"] == "매우 좋음"
    assert score_dqi({}, "average_data", False, 2024)["기술"]["grade"] == "좋음"
    assert score_dqi({}, "average_data", True, 2024)["기술"]["grade"] == "보통"
    assert score_dqi({}, "spend_based", False, 2024)["기술"]["grade"] == "보통"
    assert score_dqi({}, None, None, 2024)["기술"]["grade"] == "나쁨"
    dqi = score_dqi({}, None, None, 2024)
    assert dqi["완전성"] == {"grade": "정보 필요", "reason": "완전성 정보는 도구가 판단할 수 없습니다."}
    assert dqi["신뢰성"]["grade"] == "정보 필요"
    assert score_dqi({}, None, None, 2024, "좋음", "보통")["완전성"]["grade"] == "좋음"


def test_dqi_aggregate_proportions_sum_to_one_per_dimension():
    rows = [score_dqi({}, "average_data", False, 2024), score_dqi({}, "supplier_specific", False, 2024)]
    summary = aggregate_dqi(rows)
    assert all(set(values) == set(GRADES) and sum(values.values()) == 1 for values in summary.values())


def test_dqi_keiti_geography_and_hybrid_technology():
    from app.quality.dqi import score_dqi
    keiti = score_dqi({"source": "keiti_2021"}, "hybrid", False, 2024)
    assert keiti["지리"]["grade"] == "매우 좋음"
    assert keiti["기술"]["grade"] == "좋음"
