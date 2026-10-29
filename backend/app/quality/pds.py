"""1차 데이터 비율(Primary Data Share, PDS) 집계.

Catena-X PCF Rulebook v4 7.2.4절(S042): 기여분마다 PDS_i를 두고 PCF 기여도의 절댓값으로
가중평균한다. 음수 배출(생물기원 흡수 등)이 있어도 비율이 0~100%를 벗어나지 않게 하려는 규칙이다.
부품 PCF 규칙이라 기업 Scope 3 경계와 같다고 보지 않는다. 식의 형태는 원문 표 5 예시로 확인했다.
"""

from typing import Sequence


def primary_data_share(contributions: Sequence[tuple[float, float]]) -> float | None:
    """(PDS_i, PCF_i) 쌍으로 총 PDS를 낸다. PDS_i는 0~1, PCF_i 단위는 kgCO2e.

    PCF 절댓값 합이 0이면 가중치가 없으므로 None을 돌려준다.
    """
    total = 0.0
    weighted = 0.0
    for pds, pcf in contributions:
        if not 0 <= pds <= 1:
            raise ValueError(f"PDS는 0~1이어야 합니다: {pds}")
        weight = abs(pcf)
        total += weight
        weighted += pds * weight
    return weighted / total if total else None
