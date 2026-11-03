"""행마다 한 단계 상향할 때 필요한 데이터와 담당자를 판정한다."""

from dataclasses import dataclass
from typing import Literal, Mapping, Any

from app.methods.decide import Method
from app.pipeline.transport import is_storage


Who = Literal["회사 내부", "공급사"]


@dataclass(frozen=True)
class Upgrade:
    next_method: Method | None
    needs: list[str]
    who: Who | None
    note: str


_HYBRID_NOTE = "ADR 0005 결정 15: Scope 1·2만으로는 하이브리드가 완성되지 않는다(이중 계상)."


def upgrade_path(line: Mapping[str, Any]) -> Upgrade:
    """상향 경로를 돌려준다. 불완전 하이브리드는 두 상류 입력이 필요하다."""
    method = line["current_method"]
    if line.get('category') == 'cat2' and method in {'spend_based','average_data','hybrid'}:
        return Upgrade('supplier_specific', ['해당 제품 생산단계 PCF·단위·문서 출처 확인'], '공급사',
                       'Cat.2 hybrid 미지원. 사람이 확인한 평균 제품 계수 또는 제품 PCF를 사용하세요.')
    if line.get('category') == 'cat4':
        if is_storage(line.get('item_name')):
            return Upgrade(None, [], None, 'Cat.4 보관·창고는 지출 기반만 지원합니다(거리 기반 상향 없음).')
        if method == 'spend_based':
            return Upgrade('distance_based', ['화물 질량(t)', '운송 거리(km)', '운송수단 계수'], '회사 내부', 'Cat.4 거리 기반으로 상향합니다. 연료·하이브리드·공급사 특정은 미지원입니다.')
        return Upgrade(None, [], None, 'Cat.4는 거리 기반·지출 기반만 지원합니다.')
    if line.get('category') == 'cat5':
        if method == 'spend_based':
            return Upgrade('average_data', ['폐기물 종류별 처리량(kg·ton·m3)', '처리 방법(재활용·소각·매립)', '종류·처리별 계수'], '처리업체 인계서', 'Cat.5 폐기물 종류·처리별 계수(평균 데이터)로 상향합니다.')
        return Upgrade(None, [], None, 'Cat.5는 폐기물 종류·처리별 계수와 지출 기반만 지원합니다.')
    if line.get('category') == 'cat6':
        if method == 'spend_based':
            return Upgrade('distance_based', ['이동 거리(km)', '인원', '교통 계수(pkm) 또는 숙박 박수·객실·숙박 계수'], '회사 내부', 'Cat.6 거리(교통)·객실박(숙박) 기반으로 상향합니다. 연료 기반은 미지원입니다.')
        return Upgrade(None, [], None, 'Cat.6은 거리·객실박 기반과 지출 기반만 지원합니다.')
    if method == "spend_based":
        if line["has_domestic_factor"]:
            needs = [] if line["has_quantity"] else ["구매 물량"]
            return Upgrade("average_data", needs, "회사 내부", "국내 평균 계수와 구매 물량으로 상향합니다.")
        return Upgrade(
            "hybrid",
            ["공급사 Scope 1·2 총량", "매출(할당 기준)", "투입 소재 목록과 물량"],
            "공급사",
            _HYBRID_NOTE,
        )
    if method == "average_data":
        return Upgrade(
            "hybrid",
            ["공급사 Scope 1·2 총량", "매출(할당 기준)", "투입 소재 목록과 물량"],
            "공급사",
            _HYBRID_NOTE,
        )
    if method == "hybrid":
        if line["hybrid_complete"]:
            return Upgrade("supplier_specific", ["제품 탄소발자국(PCF)"], "공급사", _HYBRID_NOTE)
        return Upgrade(
            "hybrid",
            ["투입 소재 목록과 물량", "기타 상류 데이터"],
            "공급사",
            _HYBRID_NOTE,
        )
    if method == "supplier_specific":
        return Upgrade(None, [], None, "이미 가장 구체적인 산정 방법입니다.")
    if method == "none":
        return Upgrade(None, [], None, "현재 산정 방법이 없어 상향 경로를 정할 수 없습니다.")
    raise ValueError(f"지원하지 않는 산정 방법입니다: {method!r}")
