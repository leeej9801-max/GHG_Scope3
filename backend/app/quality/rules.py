"""구매 행의 품질 점검 규칙.

context는 report_year와 선택적으로 line_id 키의 행별 메타데이터를 담는다.
행별 메타데이터에는 group_key, factor(또는 factor_meta), method, similar를 둔다.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass
from math import log10
import re
from typing import Any, Callable, Mapping, Sequence

from app.methods.calc import UnitMismatch, calc_supplier_specific


@dataclass(frozen=True)
class Finding:
    line_id: str
    rule_id: str
    severity: str
    message: str
    evidence: dict


@dataclass(frozen=True)
class Rule:
    rule_id: str
    title: str
    severity: str
    basis: str
    check: Callable[..., list[Finding]]


def _metadata(line: Mapping[str, Any], context: Mapping[str, Any]) -> Mapping[str, Any]:
    per_line = context.get("by_line_id", context)
    return per_line.get(str(line.get("line_id", "")), {}) or {}


def _factor(meta: Mapping[str, Any]) -> Mapping[str, Any]:
    return meta.get("factor") or meta.get("factor_meta") or {}


def _period_year(value: Any) -> int | None:
    match = re.match(r"^\s*(\d{4})(?:-|$)", str(value or ""))
    return int(match.group(1)) if match else None


def _find(rule_id: str, severity: str, line: Mapping[str, Any], message: str, **evidence: Any) -> Finding:
    return Finding(str(line.get("line_id", "")), rule_id, severity, message, evidence)


def _missing_quantity(lines, context):
    findings = []
    for line in lines:
        # Cat.4·6은 장부 수량 열이 아니라 별도 입력(t·km, km·인원, 박·객실)이나 금액으로 계산하므로 제외한다.
        if line.get("category") in {"cat4", "cat5", "cat6"}:
            continue
        value = line.get("quantity")
        try:
            missing = value is None or (isinstance(value, str) and not value.strip()) or float(value) == 0
        except (TypeError, ValueError):
            missing = False
        if missing:
            findings.append(_find("Q01_missing_quantity", "error", line, "수량이 비었거나 0입니다", quantity=value))
    return findings


def _period_out_of_year(lines, context):
    year = context.get("report_year")
    return [_find("Q02_period_out_of_year", "warning", x, "기간 연도가 보고 연도와 다릅니다",
                  period=x.get("period"), report_year=year)
            for x in lines if year is not None and _period_year(x.get("period")) != int(year)]


def _duplicate(lines, context):
    groups = defaultdict(list)
    fields = ("item_name", "quantity", "amount", "supplier_id", "period")
    for line in lines:
        groups[tuple(line.get(k) for k in fields)].append(line)
    return [_find("Q03_duplicate_line", "warning", line, "앞선 구매 행과 중복됩니다",
                  duplicate_of=str(rows[0].get("line_id", "")))
            for rows in groups.values() for line in rows[1:]]


def _supplier_key(value: Any) -> str:
    value = str(value or "").casefold().replace("주식회사", "").replace("(주)", "")
    return re.sub(r"[\s\-_]", "", value)


def _supplier_variant(lines, context):
    groups = defaultdict(list)
    for line in lines:
        raw = line.get("supplier_id")
        if raw not in (None, ""):
            groups[_supplier_key(raw)].append(line)
    findings = []
    for rows in groups.values():
        counts = Counter(str(x.get("supplier_id")) for x in rows)
        if len(counts) > 1:
            canonical = counts.most_common(1)[0][0]  # 가장 많이 쓰인 표기를 기준으로, 다른 표기만 표시
            for line in rows:
                if str(line.get("supplier_id")) != canonical:
                    findings.append(_find("Q04_supplier_name_variant", "warning", line,
                                          "정규화하면 같은 공급사의 표기가 다릅니다", variants=list(counts), canonical=canonical))
    return findings


def _unit_price(lines, context):
    grouped = defaultdict(list)
    for line in lines:
        meta = _metadata(line, context)
        key = meta.get("group_key", line.get("group_key"))
        try:
            qty, amount = float(line.get("quantity")), float(line.get("amount"))
            price = amount / qty
        except (TypeError, ValueError, ZeroDivisionError):
            continue
        if key in (None, "") or price <= 0:
            continue
        grouped[key].append((line, price))
    findings = []
    for rows in grouped.values():
        if len(rows) < 3:
            continue
        ordered = sorted(price for _, price in rows)
        n = len(ordered)
        median = ordered[n // 2] if n % 2 else (ordered[n // 2 - 1] + ordered[n // 2]) / 2
        for line, price in rows:
            if median > 0 and log10(price / median) <= -2:
                findings.append(_find("Q05_unit_price_outlier", "warning", line, "통화 의심: 그룹 중앙값보다 단가가 100배 이상 낮습니다",
                                      unit_price=price, median_unit_price=median, suspicion="통화 의심"))
            elif median > 0 and log10(price / median) >= 2:
                findings.append(_find("Q05_unit_price_outlier", "warning", line, "수량 단위 의심: 그룹 중앙값보다 단가가 100배 이상 높습니다",
                                      unit_price=price, median_unit_price=median, suspicion="수량 단위 의심"))
    return findings


def _factor_scope(lines, context):
    findings = []
    for line in lines:
        factor = _factor(_metadata(line, context))
        scope = factor.get("scope")
        if scope and scope != "product":
            findings.append(_find("Q06_factor_scope_not_product", "error", line,
                                  "Cat.1 구매품 계수는 제품 범위여야 합니다", scope=scope))
    return findings


def _unit_dimension(lines, context):
    findings = []
    for line in lines:
        factor = _factor(_metadata(line, context))
        factor_unit = factor.get("unit")
        if not factor_unit or line.get("quantity") in (None, "") or not line.get("unit"):
            continue
        try:
            calc_supplier_specific(1.0, str(line["unit"]), 1.0, str(factor_unit))
        except (UnitMismatch, TypeError, ValueError) as exc:
            findings.append(_find("Q07_unit_dimension", "error", line,
                                  "활동 단위와 계수 분모 단위를 환산할 수 없습니다",
                                  activity_unit=line.get("unit"), factor_unit=factor_unit, reason=str(exc)))
    return findings


def _factor_source_mixed(lines, context):
    grouped = defaultdict(list)
    for line in lines:
        meta = _metadata(line, context)
        key = meta.get("group_key", line.get("group_key"))
        factor = _factor(meta)
        if key not in (None, "") and factor:
            grouped[key].append((line, (factor.get("source"), factor.get("version"))))
    findings = []
    for rows in grouped.values():
        pairs = list(dict.fromkeys(pair for _, pair in rows))
        if len(pairs) > 1:
            for line, pair in rows:
                findings.append(_find("Q08_factor_source_mixed", "warning", line,
                                      "같은 품목 그룹에 계수 출처 또는 버전이 여러 개입니다",
                                      source_version=list(pair), group_combinations=[list(x) for x in pairs]))
    return findings


RULES = (
    Rule("Q01_missing_quantity", "수량 누락", "error", "수량이 없거나 0이면 활동량 계산을 할 수 없습니다. Cat.4·6은 별도 입력(거리·중량, 출장 입력)으로 계산하므로 제외합니다.", _missing_quantity),
    Rule("Q02_period_out_of_year", "보고 연도 밖", "warning", "보고 기간은 보고 연도에 속해야 합니다.", _period_out_of_year),
    Rule("Q03_duplicate_line", "중복 행", "warning", "동일 구매 내역의 반복 계상은 총량을 부풀릴 수 있습니다.", _duplicate),
    Rule("Q04_supplier_name_variant", "공급사 표기 변형", "warning", "같은 공급사의 표기 변형은 공급사별 집계를 나눌 수 있습니다.", _supplier_variant),
    Rule("Q05_unit_price_outlier", "단가 이상치", "warning", "같은 품목의 극단 단가는 통화 또는 수량 단위 오류일 수 있습니다.", _unit_price),
    Rule("Q06_factor_scope_not_product", "제품 범위 외 계수", "error", "Cat.1 구매품에는 제품 범위 계수를 연결합니다.", _factor_scope),
    Rule("Q07_unit_dimension", "단위 차원 불일치", "error", "계산 모듈이 환산할 수 있는 단위만 계산할 수 있습니다.", _unit_dimension),
    Rule("Q08_factor_source_mixed", "계수 출처 혼합", "warning", "같은 품목 그룹의 출처와 버전은 일관되어야 합니다.", _factor_source_mixed),
)


def run_rules(lines: Sequence[Mapping[str, Any]], context: Mapping[str, Any]) -> list[Finding]:
    """모든 규칙을 실행하고 행별 발견 사항을 반환한다."""
    return [finding for rule in RULES for finding in rule.check(lines, context)]


def summarize_rules(lines: Sequence[Mapping[str, Any]], context: Mapping[str, Any], findings: Sequence[Finding]) -> dict:
    """규칙별 발견 건수와 판단을 건너뛴 행 수를 요약한다."""
    counts = Counter(item.rule_id for item in findings)
    groups = Counter()
    skipped = 0
    for line in lines:
        meta = _metadata(line, context)
        key = meta.get("group_key", line.get("group_key"))
        try:
            price = float(line.get("amount")) / float(line.get("quantity"))
        except (TypeError, ValueError, ZeroDivisionError):
            skipped += 1
            continue
        if key in (None, "") or price <= 0:
            skipped += 1
        else:
            groups[key] += 1
    skipped += sum(size for size in groups.values() if size < 3)
    skipped = {"Q05_unit_price_outlier": skipped}
    return {"rule_counts": {rule.rule_id: counts.get(rule.rule_id, 0) for rule in RULES},
            "skipped_counts": skipped}
