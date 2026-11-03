from app.escalation.path import upgrade_path
from app.escalation.priority import rank_by_spend, rank_suppliers, request_list


def line(line_id, supplier_id, method="spend_based", **overrides):
    values = {
        "line_id": line_id,
        "supplier_id": supplier_id,
        "amount_krw": 100,
        "current_method": method,
        "hybrid_complete": False,
        "current_estimate_kg": 100,
        "has_domestic_factor": False,
        "has_quantity": False,
        "rule_list_group": None,
    }
    values.update(overrides)
    return values


def supplier(supplier_id, responded=0):
    return {
        "supplier_id": supplier_id,
        "responded": responded,
        "pcf_provided": 0,
        "hybrid_data_provided": 0,
    }


def test_upgrade_path_all_six_rules():
    cases = [
        (line("1", "s", has_domestic_factor=True), "average_data", ["구매 물량"], "회사 내부"),
        (
            line("2", "s"),
            "hybrid",
            ["공급사 Scope 1·2 총량", "매출(할당 기준)", "투입 소재 목록과 물량"],
            "공급사",
        ),
        (
            line("3", "s", "average_data"),
            "hybrid",
            ["공급사 Scope 1·2 총량", "매출(할당 기준)", "투입 소재 목록과 물량"],
            "공급사",
        ),
        (
            line("4", "s", "hybrid", hybrid_complete=False),
            "hybrid",
            ["투입 소재 목록과 물량", "기타 상류 데이터"],
            "공급사",
        ),
        (line("5", "s", "hybrid", hybrid_complete=True), "supplier_specific", ["제품 탄소발자국(PCF)"], "공급사"),
        (line("6", "s", "supplier_specific"), None, [], None),
    ]
    for row, method, needs, who in cases:
        result = upgrade_path(row)
        assert (result.next_method, result.needs, result.who) == (method, needs, who)
        if who == "공급사":
            assert "ADR 0005 결정 15" in result.note


def test_domestic_factor_and_existing_quantity_need_no_internal_data():
    result = upgrade_path(line("1", "s", has_domestic_factor=True, has_quantity=True))
    assert result.next_method == "average_data"
    assert result.needs == []


def test_priority_can_put_low_spend_gas_supplier_first_and_weights_change_order():
    lines = [
        line(
            "gas",
            "a",
            "hybrid",
            amount_krw=10,
            current_estimate_kg=200,
            rule_list_group="gas",
            hybrid_complete=False,
        ),
        line("large", "b", amount_krw=1000, current_estimate_kg=150),
    ]
    suppliers = [supplier("a"), supplier("b")]
    assert [x.supplier_id for x in rank_suppliers(lines, suppliers)] == ["a", "b"]

    weights = {"hybrid_incomplete": 0.1}
    assert [x.supplier_id for x in rank_suppliers(lines, suppliers, method_weights=weights)] == ["b", "a"]


def test_default_eligibility_excludes_responders_and_ties_sort_by_supplier_id():
    lines = [line("z-line", "z"), line("a-line", "a"), line("done-line", "done")]
    suppliers = [supplier("z"), supplier("a"), supplier("done", responded=1)]
    assert [x.supplier_id for x in rank_suppliers(lines, suppliers)] == ["a", "z"]


def test_rank_by_spend_sorts_by_supplier_purchase_total():
    lines = [line("a1", "a", amount_krw=40), line("a2", "a", amount_krw=50), line("b1", "b", amount_krw=120)]
    result = rank_by_spend(lines, [supplier("a"), supplier("b")])
    assert [(x.supplier_id, x.score) for x in result] == [("b", 120), ("a", 90)]


def test_request_list_deduplicates_needs_and_limits_top_n():
    lines = [
        line("a1", "a", "spend_based", has_domestic_factor=True, current_estimate_kg=10),
        line("a2", "a", "average_data", current_estimate_kg=10),
        line("b1", "b", "hybrid", hybrid_complete=True, current_estimate_kg=200),
    ]
    result = request_list(lines, [supplier("a"), supplier("b")], top_n=1)
    assert len(result) == 1
    assert result[0].supplier_id == "b"
    assert result[0].needs == ["제품 탄소발자국(PCF)"]
    assert result[0].target_line_count == 1
    assert result[0].next_methods == {"supplier_specific": 1}

    combined = request_list(lines[:2], [supplier("a")], top_n=1)[0]
    assert combined.needs == [  # 구매 물량은 회사 내부 데이터라 공급사 요청에 넣지 않는다
        "공급사 Scope 1·2 총량",
        "매출(할당 기준)",
        "투입 소재 목록과 물량",
    ]
    assert combined.target_line_count == 1


def test_cat4_storage_spend_has_no_distance_upgrade():
    base = {"current_method": "spend_based", "category": "cat4"}
    assert upgrade_path({**base, "item_name": "냉동 창고 보관"}).next_method is None
    assert upgrade_path({**base, "item_name": "트럭 운송"}).next_method == "distance_based"


def test_rank_suppliers_accepts_distance_based():
    rows = [line(1, "a", "distance_based")]
    assert rank_suppliers(rows, [supplier("a")])[0].score == 50
