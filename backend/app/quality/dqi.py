"""데이터 품질 지표(Data Quality Indicator, DQI) 채점 및 집계."""

from collections import Counter
from typing import Any, Mapping, Sequence

GRADES = ("매우 좋음", "좋음", "보통", "나쁨", "정보 필요")
DIMENSIONS = ("시간", "지리", "기술", "완전성", "신뢰성")


def _score(grade: str, reason: str) -> dict[str, str]:
    return {"grade": grade, "reason": reason}


def score_dqi(
    factor_meta: Mapping[str, Any] | None,
    method: str | None,
    similar: bool | None,
    report_year: int,
    completeness: str | None = None,
    reliability: str | None = None,
) -> dict[str, dict[str, str]]:
    """다섯 DQI 칸을 채운다.

    시간·지리 구간과 기술 방법별 등급은 GHGP 상자 7.2 및 반도체 안내서
    [참고 9]를 단순화해 옮긴 가정이다. 실무 검증이나 정식 GHGP 채점식이 아니다.
    """
    factor = factor_meta or {}
    reference_year = factor.get("reference_year")
    time_assumption = False
    if reference_year in (None, ""):
        if factor.get("source") == "keiti_2021":
            reference_year = 2021
            time_assumption = True
        else:
            time_grade = "나쁨"
            time_reason = "계수 기준연도를 모릅니다."
    if reference_year not in (None, ""):
        try:
            gap = abs(int(report_year) - int(reference_year))
            time_grade = "매우 좋음" if gap < 3 else "좋음" if gap < 6 else "보통" if gap < 10 else "나쁨"
            time_reason = f"보고 연도와 계수 기준연도 차이는 {gap}년입니다."
            if time_assumption:
                time_reason += " 가정: 파일 발행 연도(2021)를 기준연도로 사용했습니다."
        except (TypeError, ValueError):
            time_grade, time_reason = "나쁨", "계수 기준연도를 해석할 수 없습니다."

    geography = factor.get("geography")
    geo_key = str(geography).strip().upper() if geography not in (None, "") else ""
    if not geo_key and factor.get("source") == "keiti_2021":
        geography_result = _score("매우 좋음", "평가계수(국내 환경성적표지)는 KR로 봅니다.")
    elif not geo_key:
        geography_result = _score("나쁨", "계수의 적용 지역 정보가 없습니다.")
    elif geo_key == "KR":
        geography_result = _score("매우 좋음", "계수의 적용 지역이 KR입니다.")
    else:
        geography_result = _score("보통", f"계수 적용 지역은 {geography}이며 KR과 다릅니다.")

    method_key = str(method or "").strip().casefold()
    if method_key in {"supplier_specific", "supplier-specific", "공급사 특정"}:
        technology = _score("매우 좋음", "공급사 특정 방법을 사용했습니다.")
    elif method_key in {"average_data", "distance_based", "average-data", "평균 데이터", "평균데이터"}:
        if similar is True:
            technology = _score("보통", "평균 데이터 계수에 유사 매칭을 사용했습니다.")
        else:
            technology = _score("좋음", "평균 데이터 계수가 정확 매칭되었습니다.")
    elif method_key in {"hybrid", "하이브리드"}:
        technology = _score("좋음", "가정: 하이브리드는 공급사 1차 데이터를 일부 씁니다.")
    elif method_key in {"spend_based", "spend-based", "지출 기반"}:
        technology = _score("보통", "지출 기반 방법을 사용했습니다.")
    else:
        technology = _score("나쁨", "산정 방법을 알 수 없습니다.")

    return {
        "시간": _score(time_grade, time_reason),
        "지리": geography_result,
        "기술": technology,
        "완전성": _score(completeness, "입력된 완전성 등급입니다.") if completeness in GRADES else _score("정보 필요", "완전성 정보는 도구가 판단할 수 없습니다."),
        "신뢰성": _score(reliability, "입력된 신뢰성 등급입니다.") if reliability in GRADES else _score("정보 필요", "신뢰성 정보는 도구가 판단할 수 없습니다."),
    }


def aggregate_dqi(rows: Sequence[Mapping[str, Mapping[str, str]]]) -> dict[str, dict[str, float]]:
    """행별 DQI를 칸별 등급 비율로 집계한다. 각 칸의 비율 합은 행이 있을 때 1이다."""
    result = {}
    for dimension in DIMENSIONS:
        counts = Counter(row.get(dimension, {}).get("grade", "정보 필요") for row in rows)
        denominator = len(rows)
        result[dimension] = {grade: counts.get(grade, 0) / denominator if denominator else 0.0 for grade in GRADES}
    return result
