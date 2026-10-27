import pytest

from app.methods.calc import (
    Activity,
    UnitMismatch,
    allocate_scope12,
    calc_average_data,
    calc_hybrid,
    calc_supplier_specific,
)
from app.methods.decide import Available, decide


@pytest.mark.parametrize(
    ("available", "expected"),
    [
        (Available(True, True, True, True, True), "supplier_specific"),
        (Available(True, False, True, False, False), "supplier_specific"),
        (Available(True, False, False, False, True), "spend_based"),  # 공급사 계수만 있고 구매량이 없으면 계산할 수 없다
        (Available(False, True, False, False, False), "hybrid"),
        (Available(False, False, True, True, False), "average_data"),
        (Available(False, False, True, False, True), "spend_based"),
        (Available(False, False, False, False, False), "none"),
    ],
)
def test_decision_precedence(available, expected):
    assert decide(available).method == expected


def test_supplier_specific_calculation_and_mass_conversion():
    result = calc_supplier_specific(2, " t ", 0.5, "KG")
    assert result.kgco2e == 1000
    assert "2000 kg × 0.5" in result.formula
    assert result.complete and result.inputs["converted_quantity"] == 2000


def test_average_data_calculation():
    result = calc_average_data(3, "kg", 2, "kg")
    assert result.kgco2e == 6
    assert "3 kg × 2" in result.formula


def test_kg_to_t_conversion():
    assert calc_average_data(500, "kg", 2, "t").kgco2e == 1.0


def test_unrelated_units_mismatch():
    with pytest.raises(UnitMismatch):
        calc_average_data(1, "L", 2, "kg")


def test_hybrid_all_terms_and_missing_materials_are_not_filled():
    complete = calc_hybrid(10, [Activity(2, "kg", 3, "kg")], [Activity(4, "g", 1000, "g")])
    assert complete.kgco2e == 4016
    assert complete.complete and complete.missing == []

    incomplete = calc_hybrid(10, [], [Activity(4, "kg", 2, "kg")])
    assert incomplete.kgco2e == 18
    assert not incomplete.complete
    assert incomplete.missing == ["투입 소재 상류"]
    assert incomplete.inputs["materials"] == []


def test_hybrid_reports_all_absent_terms():
    result = calc_hybrid(None, None, None)
    assert result.kgco2e == 0
    assert result.missing == ["공급사 Scope 1·2 할당분", "투입 소재 상류", "기타 상류"]


def test_allocate_scope12():
    assert allocate_scope12(100, 20, 100, "KRW", "krw") == 20
    with pytest.raises(ValueError, match="보다 큽니다"):
        allocate_scope12(100, 101, 100, "KRW", "KRW")
    with pytest.raises(ValueError, match="통화"):
        allocate_scope12(100, 20, 100, "KRW", "USD")


@pytest.mark.parametrize(
    "call",
    [
        lambda: calc_supplier_specific(-1, "kg", 1, "kg"),
        lambda: calc_average_data(1, "kg", -1, "kg"),
        lambda: calc_hybrid(-1, [], []),
        lambda: allocate_scope12(-1, 1, 2, "KRW", "KRW"),
    ],
)
def test_negative_inputs_fail(call):
    with pytest.raises(ValueError):
        call()
