from app.evaluation.e1_official import load_table, score, summarize, truth_by_query


def test_official_table_rows():
    rows = load_table()
    # 표 23행 = 제품 계수 18행 + 단위 불일치 5행(암모니아 1, SF6 1, 탄화규소 3). 탄화규소 3행은 질문 하나로 묶어 3행으로 적었다
    assert len(rows) == 21
    assert sum(r["role"] == "product" for r in rows) == 18
    assert sum(r["role"] == "unit_mismatch" for r in rows) == 3
    assert len({r["factor_name"] for r in rows if r["role"] == "product"}) == 18


def test_truth_groups_multiple_factors_per_query():
    truth = truth_by_query(load_table())["scc"]
    assert len(truth["알루미늄"]) == 6
    assert truth["산소"] == {"산소"}


def test_score_top3_and_inclusion_by_k():
    result = score(["a", "b", "c", "d", "x"], {"x"})
    assert not result["top1"] and not result["top3"]
    assert result["in5"] and result["in10"]


def test_summarize_counts():
    rows = [score(["x"], {"x"}), score(["y"], {"x"})]
    assert summarize(rows)["top1"] == (1, 2)
