"""E4 arm A, shared by the application and evaluation (keywords frozen)."""

KEYWORDS = {
    "cat4": ("운송", "화물", "보관"),
    "cat5": ("폐기물",),
    "cat6": ("출장", "승차권"),
    "cat7": ("통근",),
}


def decide(case, item_type):
    if case["transport_party"] == "own":
        return "scope12"
    if item_type == "cat4":
        return "cat4" if case["transport_party"] else "undecided"
    if item_type != "goods":
        return item_type
    return {"Y": "cat2", "N": "cat1"}.get(case["fixed_asset"], "undecided")


def classify(case):
    kind, keyword = "goods", None
    for label, words in KEYWORDS.items():
        keyword = next((word for word in words if word in case["item"]), None)
        if keyword:
            kind = label
            break
    category = decide(case, kind)
    if case["transport_party"] == "own":
        reason = "운송 주체: 자사 차량"
    elif kind == "cat4":
        reason = f"키워드: {keyword}; 운송 주체: {case['transport_party'] or '정보 필요'}"
    elif kind != "goods":
        reason = f"키워드: {keyword}"
    else:
        reason = f"특수 유형 키워드 없음; 고정자산 여부: {case['fixed_asset'] or '정보 필요'}"
    # shortcut: E4 A ignores cost_payer, revisit only after a separately approved rule revision.
    return {"category": category, "reason": reason, "keyword": keyword, "inputs": dict(case)}


def arm_a(case):
    return classify(case)["category"]
