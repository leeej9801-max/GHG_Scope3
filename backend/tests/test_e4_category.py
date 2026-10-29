from collections import Counter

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
    assert e4.decide({**base, "transport_party": "own"}, "goods") == "scope12"
    assert e4.decide({**base, "transport_party": "third"}, "cat4") == "cat4"


def test_arm_a_keywords_come_from_dev_only():
    dev_items = " ".join(c["item"] for c in e4.load_cases() if c["split"] == "dev")
    for words in e4.KEYWORDS.values():
        assert all(word in dev_items for word in words)


def test_arms_run_with_fake_embedder():
    class Fake:
        def embed(self, texts):
            return [[1.0 if i == len(t) % 3 else 0.0 for i in range(3)] for t in texts]
    report = e4.run(Fake())
    assert set(report["eval"]) == {"A_규칙", "B_임베딩만", "C_임베딩+필드"}
    assert report["eval"]["A_규칙"]["n"] == 15
