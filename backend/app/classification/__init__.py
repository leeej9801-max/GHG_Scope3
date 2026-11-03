"""Deterministic category rules shared by the application and E4."""

CATEGORIES = {"cat1", "cat2", "cat3", "cat4", "cat5", "cat6", "cat7", "scope12", "undecided"}
# S002 Cat.4 p.49: purchased transport services (택배: Korean synonym).
# S002 Cat.5 p.72: solid waste AND wastewater treatment.
THEORY_KEYWORDS = {"cat4": ("택배",), "cat5": ("폐수 처리", "소각", "매립", "폐수", "위탁처리")}  # cat5 소각·매립: 폐기물 처리 방법(S001 Cat.5 처리 활동)
KEYWORDS = {
    "cat4": ("운송", "화물", "보관", *THEORY_KEYWORDS["cat4"]),
    "cat5": ("폐기물", *THEORY_KEYWORDS["cat5"]),
    "cat6": ("출장", "승차권"),  # S001 table 5.4 / S002 Cat.6
    "cat7": ("통근",),  # S001 table 5.4 / S002 Cat.7
}


def decide(case, item_type):
    if item_type == "cat4":
        if case["transport_party"] == "own":
            return "scope12"  # S002 table 4.1: company transport only
        return "cat4" if case["transport_party"] else "undecided"
    if item_type != "goods":
        return item_type
    # S002 Cat.2 p.36: financial accounting decides capital goods.
    return {"Y": "cat2", "N": "cat1"}.get(case["fixed_asset"], "undecided")


def classify(case):
    kind, keyword = "goods", None
    for label, words in KEYWORDS.items():
        keyword = next((word for word in words if word in case["item"]), None)
        if keyword:
            kind = label
            break
    category = decide(case, kind)
    source = "S001 표5.4; S002 Cat.2 p.36"
    if kind == "cat4":
        reason = f"키워드: {keyword}; 운송 주체: {case['transport_party'] or '정보 필요'}"
        source = "S001 표5.4; S002 표4.1"
    elif kind != "goods":
        reason = f"키워드: {keyword}"
        source = f"S001 표5.4; S002 {kind} 설명"
    else:
        reason = f"특수 유형 키워드 없음; 고정자산 여부: {case['fixed_asset'] or '정보 필요'}"
        # S002 table 4.1 + dev 23: fuel USE in company trucks is Scope 1.
        if "연료" in case["item"] and any(w in case["item"] for w in ("트럭", "차량")) and case["transport_party"] == "own":
            category, reason, source = "scope12", "자사 차량 운행 연료 (연료 상류는 별도 정보 필요)", "S002 표4.1; E4 dev 23"
        # S001 table 5.4: energy split / organizational boundary / sales stage
        # cannot be established from purchase text alone.
        elif any(w in case["item"] for w in ("연료", "전력", "전기요금", "스팀", "임차 자산", "임차자산", "리스료", "리스 계약", "판매 제품", "판매제품", "하류", "출고")):
            category, reason = "undecided", "정보 필요: 에너지 상류·조직 경계·판매 단계 확인"
            source = "S001 표5.4 Cat.3·8~15"
    # S001 table 5.4: explicit upstream components can be separated from combustion.
    if any(w in case["item"] for w in ("연료 상류", "전력 상류", "송배전 손실")):
        category, reason, source = "cat3", "연료·에너지의 상류 또는 송배전 손실", "S001 표5.4 Cat.3; S002 표3.1"
    elif kind == "goods" and any(w in case["item"] for w in ("임차", "임대")):
        category, reason, source = "undecided", "정보 필요: 임차 자산의 조직 경계와 Scope 1·2 포함 여부", "S001 표5.4 Cat.8"
    warnings = [] if case.get("cost_payer") else ["운송비 부담자 정보 필요"]
    return {"category": category, "reason": reason, "keyword": keyword, "inputs": dict(case),
            "sources": source, "warnings": warnings}


def with_manual(automatic, manual):
    if not manual:
        return automatic
    return {**automatic, "automatic": automatic, "manual": manual,
            "category": manual["category"], "reason": "수동 수정: " + manual["reason"]}


def status_text(result):
    if not result:
        return "정보 필요: 분류 전"
    label = "판단 불가" if result["category"] == "undecided" else result["category"]
    return "; ".join([label, *result.get("warnings", [])])


def arm_a(case):
    return classify(case)["category"]
