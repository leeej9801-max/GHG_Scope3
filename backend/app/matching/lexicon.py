"""반도체용 표준 화학식·표준 물질명 확장 사전. 값은 합성 평가 행에서 가져오지 않았다."""
import re

# 키는 표준 기호, 값은 대응하는 한국어 표준 물질명이다.
# SYNONYMS: 표준 표기 → 한국어 표준명. ORIGIN: std(화학식·표준명), db(실제 계수명).
SYNONYMS = {
    "Ar": "아르곤",       # 원소 기호 Ar와 원소명 아르곤
    "N2": "질소",         # 분자식 N₂와 표준 물질명 질소
    "NH3": "암모니아",    # 분자식 NH₃와 표준 물질명 암모니아
    "O2": "산소",         # 분자식 O₂와 표준 물질명 산소
    "H2": "수소",         # 분자식 H₂와 표준 물질명 수소
    "Cl2": "염소",        # 분자식 Cl₂와 표준 물질명 염소
    "HDPE": "고밀도 폴리에틸렌",  # 플라스틱 표준 약어와 표준 수지명
    "SUS": "스테인리스",  # JIS 계열 스테인리스 강재 기호와 통용 표준명
    "STS": "스테인리스",  # KS 계열 스테인리스 강재 기호와 통용 표준명
}
ORIGIN = {key: "std" for key in SYNONYMS}
ORIGIN["HDPE"] = "std"


def expand(text):
    expanded = []
    hits = []
    for key, value in SYNONYMS.items():
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(key)}(?![A-Za-z0-9])", text, re.IGNORECASE):
            if value.casefold() not in text.casefold() and value not in expanded:
                expanded.append(value)
                hits.append(key)
    return " ".join([text, *expanded]), hits


def origin_counts():
    return {origin: sum(value == origin for value in ORIGIN.values()) for origin in ("std", "db")}
