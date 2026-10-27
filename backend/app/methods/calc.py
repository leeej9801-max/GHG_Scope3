"""산정 방법별 순수 계산 함수와 질량 단위 변환을 제공한다."""

from dataclasses import dataclass
from math import isfinite
from typing import Sequence


class UnitMismatch(ValueError):
    """활동량 단위와 계수 분모 단위를 맞출 수 없을 때 발생한다."""


@dataclass(frozen=True)
class CalcResult:
    method: str
    kgco2e: float
    formula: str
    inputs: dict
    complete: bool
    missing: list[str]
    assumptions: list[str]


@dataclass(frozen=True)
class Activity:
    quantity: float
    unit: str
    factor: float
    factor_unit: str


_MASS_TO_KG = {"g": 0.001, "kg": 1.0, "t": 1000.0}


def _number(value: float, label: str) -> float:
    value = float(value)
    if not isfinite(value) or value < 0:
        raise ValueError(f"{label}은(는) 0 이상의 유한한 숫자여야 합니다")
    return value


def _unit(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise UnitMismatch("단위가 비어 있습니다")
    return value.strip().casefold()


def _product(quantity: float, unit: str, factor: float, factor_unit: str) -> tuple[float, str, float]:
    quantity = _number(quantity, "활동량")
    factor = _number(factor, "배출계수")
    unit, factor_unit = _unit(unit), _unit(factor_unit)
    if unit == factor_unit:
        converted = quantity
        shown_unit = unit
    elif unit in _MASS_TO_KG and factor_unit in _MASS_TO_KG:
        converted = quantity * _MASS_TO_KG[unit] / _MASS_TO_KG[factor_unit]
        shown_unit = factor_unit
    else:
        raise UnitMismatch(f"활동량 단위 {unit!r}와 계수 분모 단위 {factor_unit!r}가 다릅니다")
    emissions = converted * factor
    assert emissions >= 0
    return emissions, f"{converted:g} {shown_unit} × {factor:g} kgCO2e/{factor_unit}", converted


def _product_result(method: str, quantity: float, unit: str, factor: float, factor_unit: str) -> CalcResult:
    emissions, expression, converted = _product(quantity, unit, factor, factor_unit)
    return CalcResult(
        method=method,
        kgco2e=emissions,
        formula=f"{expression} = {emissions:g} kgCO2e",
        inputs={"quantity": quantity, "unit": unit.strip(), "factor": factor, "factor_unit": factor_unit.strip(), "converted_quantity": converted},
        complete=True,
        missing=[],
        assumptions=[],
    )


def calc_supplier_specific(quantity: float, unit: str, factor: float, factor_unit: str) -> CalcResult:
    """구매량에 공급사 제품 배출계수를 곱한다."""
    return _product_result("supplier_specific", quantity, unit, factor, factor_unit)


def calc_average_data(quantity: float, unit: str, factor: float, factor_unit: str) -> CalcResult:
    """구매량에 평균 배출계수를 곱한다."""
    return _product_result("average_data", quantity, unit, factor, factor_unit)


def _activity_sum(items: Sequence[Activity]) -> tuple[float, list[str], list[dict]]:
    total = 0.0
    formulas, values = [], []
    for item in items:
        emissions, expression, converted = _product(item.quantity, item.unit, item.factor, item.factor_unit)
        total += emissions
        formulas.append(expression)
        values.append({"quantity": item.quantity, "unit": item.unit.strip(), "factor": item.factor, "factor_unit": item.factor_unit.strip(), "kgco2e": emissions, "converted_quantity": converted})
    assert total >= 0
    return total, formulas, values


def calc_hybrid(
    scope12_allocated_kgco2e: float | None,
    materials: Sequence[Activity] | None,
    other_upstream: Sequence[Activity] | None,
) -> CalcResult:
    """공급사 할당분, 투입 소재, 기타 상류의 입력된 항만 합산한다."""
    missing: list[str] = []
    if scope12_allocated_kgco2e is None:
        scope12 = 0.0
        missing.append("공급사 Scope 1·2 할당분")
    else:
        scope12 = _number(scope12_allocated_kgco2e, "공급사 Scope 1·2 할당분")

    materials = materials or []
    other_upstream = other_upstream or []
    if not materials:
        missing.append("투입 소재 상류")
    if not other_upstream:
        missing.append("기타 상류")

    materials_total, materials_formula, material_inputs = _activity_sum(materials)
    other_total, other_formula, other_inputs = _activity_sum(other_upstream)
    total = scope12 + materials_total + other_total
    assert total >= 0
    return CalcResult(
        method="hybrid",
        kgco2e=total,
        formula=f"공급사 Scope 1·2 {scope12:g} + 투입 소재 ({' + '.join(materials_formula) if materials_formula else '0 (입력 없음)'}) + 기타 상류 ({' + '.join(other_formula) if other_formula else '0 (입력 없음)'}) = {total:g} kgCO2e",
        inputs={"scope12_allocated_kgco2e": scope12_allocated_kgco2e, "materials": material_inputs, "other_upstream": other_inputs},
        complete=not missing,
        missing=missing,
        assumptions=[],
    )


def allocate_scope12(supplier_scope12_kgco2e: float, purchase_amount: float, supplier_revenue: float, purchase_currency: str, revenue_currency: str) -> float:
    """같은 통화의 공급사 매출 비율로 Scope 1·2 총량을 할당한다."""
    total = _number(supplier_scope12_kgco2e, "공급사 Scope 1·2 총량")
    amount = _number(purchase_amount, "우리 구매 금액")
    revenue = _number(supplier_revenue, "공급사 매출")
    if _unit(purchase_currency) != _unit(revenue_currency):
        raise ValueError("우리 구매 금액과 공급사 매출의 통화가 다릅니다")
    if revenue <= 0:
        raise ValueError("공급사 매출은 0보다 커야 합니다")
    if amount > revenue:
        raise ValueError("우리 구매 금액이 공급사 매출보다 큽니다")
    allocated = total * (amount / revenue)
    assert allocated >= 0
    return allocated
