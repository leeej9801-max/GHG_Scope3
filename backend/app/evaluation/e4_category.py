"""E4: 구매 행의 Scope 3 카테고리 판정. 팔 A(키워드 규칙), B(품목명 임베딩만), C(임베딩으로 품목 유형 + 필드 규칙).

A·C는 협력사 모달(운송 주체)과 구매 행 열(고정자산 여부)을 쓴다(ADR 0009). B는 품목명만 본다.
키워드는 dev 사례에서만 뽑았다. 필드가 비면 추측하지 않고 undecided를 낸다.
"""
import csv
from collections import Counter
from pathlib import Path

CASES = Path(__file__).with_name("e4_cases.csv")
LABELS = {"cat1", "cat2", "cat4", "cat5", "cat6", "cat7", "scope12", "undecided"}

# S001 표5.4 / S002 p.36의 정의 문장. 사례 품목명에서 가져오지 않았다.
DEFINITIONS = {
    "cat1": "구매한 상품·서비스의 요람에서 출고까지의 배출. 다른 카테고리에 속하지 않는 모든 구매",
    "cat2": "구매한 자본재(장비, 기계, 건물, 시설, 차량)의 요람에서 출고까지의 배출",
    "cat4": "상류 운송·유통: 공급사에서 자사로 오는 운송과 자사가 비용을 낸 운송·보관",
    "cat5": "사업장에서 발생한 폐기물의 처리",
    "cat6": "회사 소유가 아닌 교통수단을 이용한 업무 이동(출장)",
    "cat7": "집과 근무지 사이의 직원 통근 이동",
}
# dev 사례(운송·보관·화물, 폐기물, 출장·승차권, 통근)에서만 뽑은 키워드
KEYWORDS = {
    "cat4": ("운송", "화물", "보관"),
    "cat5": ("폐기물",),
    "cat6": ("출장", "승차권"),
    "cat7": ("통근",),
}


def load_cases(path=CASES):
    with Path(path).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def decide(case, item_type):
    """item_type: 'cat4'|'cat5'|'cat6'|'cat7'|'goods'. 필드 규칙은 A·C가 같다."""
    if case["transport_party"] == "own":
        return "scope12"
    if item_type == "cat4":
        return "cat4" if case["transport_party"] else "undecided"
    if item_type != "goods":
        return item_type
    return {"Y": "cat2", "N": "cat1"}.get(case["fixed_asset"], "undecided")


def arm_a(case):
    item = case["item"]
    for label, words in KEYWORDS.items():
        if any(word in item for word in words):
            return decide(case, label)
    return decide(case, "goods")


def _nearest(embedder, texts, labels):
    prototypes = embedder.embed([DEFINITIONS[label] for label in labels])
    vectors = embedder.embed(texts)
    return [labels[max(range(len(labels)), key=lambda i: sum(a * b for a, b in zip(vec, prototypes[i])))]
            for vec in vectors]


def arm_b(cases, embedder):
    return _nearest(embedder, [case["item"] for case in cases], ["cat1", "cat2", "cat4", "cat5", "cat6", "cat7"])


def arm_c(cases, embedder):
    types = _nearest(embedder, [case["item"] for case in cases], ["cat1", "cat4", "cat5", "cat6", "cat7"])
    return [decide(case, "goods" if kind == "cat1" else kind) for case, kind in zip(cases, types)]


# 정의 문장을 유형마다 여러 개로 늘린다(S001 표5.4·본문 표현). 사례 품목명에서 가져오지 않았다.
TYPE_SENTENCES = {
    "goods": (DEFINITIONS["cat1"], DEFINITIONS["cat2"], "원재료, 부품, 소모품, 설비 같은 물품과 용역의 구매"),
    "cat4": (DEFINITIONS["cat4"], "물품을 옮기거나 보관하는 물류 서비스 이용"),
    "cat5": (DEFINITIONS["cat5"], "발생한 폐기물과 폐수를 수거해 처리하는 서비스"),
    "cat6": (DEFINITIONS["cat6"], "임직원이 업무로 교통수단을 이용한 비용"),
    "cat7": (DEFINITIONS["cat7"], "직원이 출퇴근하는 교통수단 제공"),
}


def _support_type(case):
    """dev 사례를 품목 유형으로 바꾼다. 자사 차량 연료(scope12)는 유형이 모호해 지지 집합에서 뺀다."""
    if case["expected"] == "scope12":
        return None
    return case["expected"] if case["expected"] in ("cat4", "cat5", "cat6", "cat7") else "goods"


def arm_d(cases, embedder, support):
    """정의 문장 여러 개 + dev 사례 품목명을 지지 집합으로 삼아 가장 가까운 항목의 유형을 고른다.
    규칙(A)이 dev 키워드를 쓰는 것과 같은 정보량이다. 자기 자신은 지지 집합에서 뺀다(dev 평가용)."""
    texts, types, ids = [], [], []
    for kind, sentences in TYPE_SENTENCES.items():
        for sentence in sentences:
            texts.append(sentence); types.append(kind); ids.append(None)
    for item in support:
        kind = _support_type(item)
        if kind:
            texts.append(item["item"]); types.append(kind); ids.append(item["id"])
    vectors = embedder.embed(texts)
    queries = embedder.embed([case["item"] for case in cases])
    out = []
    for case, query in zip(cases, queries):
        scores = [(sum(a * b for a, b in zip(query, vec)), kind)
                  for vec, kind, sid in zip(vectors, types, ids) if sid != case["id"]]
        out.append(decide(case, max(scores)[1]))
    return out


def summarize(cases, predicted):
    wrong = [(c["id"], c["item"], c["expected"], p) for c, p in zip(cases, predicted) if c["expected"] != p]
    return {"n": len(cases), "correct": len(cases) - len(wrong),
            "undecided": sum(1 for p in predicted if p == "undecided"),
            "confusions": Counter((e, p) for _, _, e, p in wrong), "wrong": wrong}


def run(embedder, cases=None):
    cases = cases or load_cases()
    report = {}
    for split in ("dev", "eval"):
        part = [c for c in cases if c["split"] == split]
        preds = {"A_규칙": [arm_a(c) for c in part], "B_임베딩만": arm_b(part, embedder), "C_임베딩+필드": arm_c(part, embedder),
                 "D_임베딩+dev사례": arm_d(part, embedder, [c for c in cases if c["split"] == "dev"])}
        report[split] = {arm: summarize(part, p) for arm, p in preds.items()}
    return report
