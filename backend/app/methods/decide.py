"""구매 행의 보유 데이터만으로 가장 구체적인 산정 방법을 고른다.

방법 선택 나무의 첫 질문인 중요도 판정은 여기서 다루지 않는다(T-10 수집 대상 선정).
"""

from dataclasses import dataclass
from typing import Literal


Method = Literal["supplier_specific", "hybrid", "average_data", "spend_based", "none"]


@dataclass(frozen=True)
class Available:
    supplier_pcf: bool
    supplier_hybrid: bool
    quantity: bool
    domestic_factor: bool
    amount: bool


@dataclass(frozen=True)
class Decision:
    method: Method
    reason: str
    path: list[str]


def decide(available: Available) -> Decision:
    """데이터 조합에 정해진 우선순위를 적용해 방법을 판정한다."""
    path = ["공급사 특정 데이터 확인"]
    if available.supplier_pcf and available.quantity:
        return Decision("supplier_specific", "공급사 제품 배출계수와 구매량이 있어 공급사 특정 방법을 선택합니다.", path)

    path.append("하이브리드 데이터 확인")
    if available.supplier_hybrid:
        return Decision("hybrid", "공급사 Scope 1·2 할당분과 투입 소재 데이터가 있어 하이브리드 방법을 선택합니다.", path)

    path.append("물량과 국내 계수 확인")
    if available.quantity and available.domestic_factor:
        return Decision("average_data", "물량과 국내 평균 계수가 있어 평균 데이터 방법을 선택합니다.", path)

    path.append("금액 확인")
    if available.amount:
        return Decision("spend_based", "앞선 방법에 필요한 데이터가 부족하고 금액이 있어 지출 기반 방법을 선택합니다.", path)

    path.append("사용 가능한 방법 없음")
    return Decision("none", "사용 가능한 산정 방법에 필요한 데이터가 없습니다.", path)
