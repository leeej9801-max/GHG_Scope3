"""가정한 배수로 데이터 수집 지원 순서를 계산한다."""

from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from .path import upgrade_path


# 전부 가정이며 매개변수로 덮어쓰기 가능하다.
DEFAULT_METHOD_WEIGHTS = {
    "supplier_specific": 0.0,
    "hybrid_complete": 0.2,
    "hybrid_incomplete": 0.5,
    "average_data": 0.5,
    "distance_based": 0.5,  # Cat.4 거리 기반: average_data와 같은 가정
    "spend_based": 1.0,
}
DEFAULT_MATERIAL_WEIGHTS = {"gas": 2.0, "special": 2.0}
_NEED_ORDER = {
    "구매 물량": 0,
    "공급사 Scope 1·2 총량": 1,
    "매출(할당 기준)": 1,
    "투입 소재 목록과 물량": 1,
    "기타 상류 데이터": 1,
    "제품 탄소발자국(PCF)": 2,
}


@dataclass(frozen=True)
class SupplierRank:
    supplier_id: str
    score: float
    top_contributing_lines: list[dict[str, Any]]
    reason: str


@dataclass(frozen=True)
class RequestList:
    supplier_id: str
    needs: list[str]
    target_line_count: int
    next_methods: dict[str, int]
    reason: str


def _method_weight(line: Mapping[str, Any], weights: Mapping[str, float]) -> float:
    method = line["current_method"]
    if method == "none":
        return 0.0
    key = method
    if method == "hybrid":
        key = "hybrid_complete" if line["hybrid_complete"] else "hybrid_incomplete"
    return float(weights[key])


def _row_score(
    line: Mapping[str, Any],
    method_weights: Mapping[str, float],
    material_weights: Mapping[str, float],
) -> float:
    material_weight = float(material_weights.get(line["rule_list_group"], 1.0))
    return float(line["current_estimate_kg"]) * _method_weight(line, method_weights) * material_weight


def _eligible_ids(suppliers: Iterable[Mapping[str, Any]], eligible: Iterable[str] | None) -> set[str]:
    allowed = None if eligible is None else set(eligible)
    return {
        str(supplier["supplier_id"])
        for supplier in suppliers
        if (allowed is None or supplier["supplier_id"] in allowed)
        and (allowed is not None or int(supplier["responded"]) == 0)
    }


def _rank(
    lines: Iterable[Mapping[str, Any]],
    suppliers: Iterable[Mapping[str, Any]],
    eligible: Iterable[str] | None,
    method_weights: Mapping[str, float],
    material_weights: Mapping[str, float],
    by_spend: bool = False,
) -> list[SupplierRank]:
    supplier_rows = list(suppliers)
    allowed = _eligible_ids(supplier_rows, eligible)
    grouped: dict[str, list[Mapping[str, Any]]] = {sid: [] for sid in allowed}
    for line in lines:
        sid = str(line["supplier_id"])
        if sid in grouped:
            grouped[sid].append(line)

    ranked = []
    for sid, rows in grouped.items():
        if by_spend:
            score = sum(float(row["amount_krw"]) for row in rows)
            contributions = sorted(rows, key=lambda row: (-float(row["amount_krw"]), str(row["line_id"])))[:3]
            reason = f"구매 금액 합계 {score:g}원 기준입니다."
        else:
            score = sum(_row_score(row, method_weights, material_weights) for row in rows)
            contributions = sorted(
                rows,
                key=lambda row: (-_row_score(row, method_weights, material_weights), str(row["line_id"])),
            )[:3]
            tags = [f"{row['line_id']} ({row['rule_list_group'] or '일반'})" for row in contributions]
            reason = f"우선순위 점수 {score:g}; 상위 기여 행: {', '.join(tags) if tags else '없음'}."
        top = [
            {
                "line_id": row["line_id"],
                "score": float(row["amount_krw"]) if by_spend else _row_score(row, method_weights, material_weights),
                "rule_list_group": row["rule_list_group"],
            }
            for row in contributions
        ]
        ranked.append(SupplierRank(sid, score, top, reason))
    return sorted(ranked, key=lambda result: (-result.score, result.supplier_id))


def rank_suppliers(
    lines: Iterable[Mapping[str, Any]],
    suppliers: Iterable[Mapping[str, Any]],
    eligible: Iterable[str] | None = None,
    *,
    method_weights: Mapping[str, float] | None = None,
    material_weights: Mapping[str, float] | None = None,
) -> list[SupplierRank]:
    """공급사별 우선순위를 계산한다. 기본 배수는 근거가 아닌 가정이다."""
    return _rank(
        lines,
        suppliers,
        eligible,
        {**DEFAULT_METHOD_WEIGHTS, **(method_weights or {})},
        {**DEFAULT_MATERIAL_WEIGHTS, **(material_weights or {})},
    )


def rank_by_spend(
    lines: Iterable[Mapping[str, Any]],
    suppliers: Iterable[Mapping[str, Any]],
    eligible: Iterable[str] | None = None,
) -> list[SupplierRank]:
    """실무 비교 기준선인 공급사별 구매 금액 합계를 내림차순 정렬한다."""
    return _rank(lines, suppliers, eligible, DEFAULT_METHOD_WEIGHTS, DEFAULT_MATERIAL_WEIGHTS, by_spend=True)


def request_list(
    lines: Iterable[Mapping[str, Any]],
    suppliers: Iterable[Mapping[str, Any]],
    top_n: int,
    *,
    method_weights: Mapping[str, float] | None = None,
    material_weights: Mapping[str, float] | None = None,
) -> list[RequestList]:
    """미응답 공급사 중 점수가 높은 곳의 요청 데이터를 상향 경로에서 모은다."""
    if top_n < 0:
        raise ValueError("top_n은 0 이상이어야 합니다")
    rows = list(lines)
    ranks = rank_suppliers(
        rows,
        suppliers,
        method_weights=method_weights,
        material_weights=material_weights,
    )
    by_supplier: dict[str, list[Mapping[str, Any]]] = {rank.supplier_id: [] for rank in ranks}
    for line in rows:
        sid = str(line["supplier_id"])
        # 회사 내부 데이터(구매 물량)는 공급사에게 요청하지 않는다
        if sid in by_supplier and upgrade_path(line).who == "공급사":
            by_supplier[sid].append(line)

    actionable = [rank for rank in ranks if by_supplier[rank.supplier_id]]
    results = []
    for rank in actionable[:top_n]:
        supplier_lines = by_supplier[rank.supplier_id]
        needs: list[str] = []
        next_methods: dict[str, int] = {}
        for line in supplier_lines:
            path = upgrade_path(line)
            for need in path.needs:
                if need not in needs:
                    needs.append(need)
            method = str(path.next_method)
            next_methods[method] = next_methods.get(method, 0) + 1
        needs.sort(key=lambda need: _NEED_ORDER.get(need, 1))
        results.append(
            RequestList(
                supplier_id=rank.supplier_id,
                needs=needs,
                target_line_count=len(supplier_lines),
                next_methods=next_methods,
                reason=rank.reason,
            )
        )
    return results
