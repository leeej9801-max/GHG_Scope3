from collections import Counter

from app.classification import THEORY_KEYWORDS
from app.evaluation import e4_category as e4


def test_cases_follow_domain_rules():
    cases = e4.load_cases()
    assert {c["expected"] for c in cases} <= e4.LABELS
    assert {c["split"] for c in cases} == {"dev", "eval"}
    for c in cases:
        if c["expected"] == "undecided":
            assert not c["fixed_asset"] or not c["transport_party"]
        if c["expected"] == "scope12":
            assert c["transport_party"] == "own"
        if c["expected"] == "cat4":
            assert c["transport_party"] == "third" and c["cost_payer"] == "self"
        if c["expected"] == "cat2":
            assert c["fixed_asset"] == "Y"
    assert all(c["basis"] for c in cases)
    assert Counter(c["split"] for c in cases) == {"dev": 16, "eval": 15}


def test_decide_does_not_guess_when_fields_missing():
    base = {"fixed_asset": "", "transport_party": "", "cost_payer": ""}
    assert e4.decide(base, "goods") == "undecided"
    assert e4.decide(base, "cat4") == "undecided"
    assert e4.decide({**base, "fixed_asset": "Y"}, "goods") == "cat2"
    assert e4.decide({**base, "fixed_asset": "N"}, "goods") == "cat1"
    assert e4.decide({**base, "transport_party": "own"}, "goods") == "undecided"
    assert e4.decide({**base, "transport_party": "third"}, "cat4") == "cat4"


def test_arm_a_keywords_come_from_dev_or_cited_theory():
    dev_items = " ".join(c["item"] for c in e4.load_cases() if c["split"] == "dev")
    for label, words in e4.KEYWORDS.items():
        assert all(word in dev_items or word in THEORY_KEYWORDS.get(label, ()) for word in words)


def test_arms_run_with_fake_embedder():
    class Fake:
        def embed(self, texts):
            return [[1.0 if i == len(t) % 3 else 0.0 for i in range(3)] for t in texts]
    report = e4.run(Fake())
    assert set(report["eval"]) == {"A_규칙", "B_임베딩만", "C_임베딩+필드", "D_임베딩+dev사례"}
    assert report["eval"]["A_규칙"]["n"] == 15


def test_arm_d_support_excludes_self_and_eval():
    class Echo:  # 같은 글자수면 같은 벡터: 자기 자신이 지지 집합에 있으면 항상 자기 유형을 맞힌다
        def embed(self, texts):
            return [[1.0 if i == len(t) % 7 else 0.0 for i in range(7)] for t in texts]
    cases = e4.load_cases()
    dev = [c for c in cases if c["split"] == "dev"]
    support_ids = {c["id"] for c in dev if e4._support_type(c)}
    assert all(c["split"] == "dev" for c in dev)
    assert "23" not in support_ids  # scope12는 지지 집합에서 제외
    assert len(e4.arm_d(dev, Echo(), dev)) == len(dev)
