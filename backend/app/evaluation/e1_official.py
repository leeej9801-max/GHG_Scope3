"""E1: 반도체 안내서 [참고 8] 공식 매칭표(S019, 23행)로 매칭 방식을 비교한다.

정답은 문서가 SCC 예시 품목에 연결해 둔 평가계수 이름들이다. 한 품목에 계수가 여럿인 경우(알루미늄 6종 등)
"문서가 연결한 계수 중 하나가 후보 안에 있으면" 맞은 것으로 센다(같은 소재 허용의 문서 기준).
"""
import csv
from collections import defaultdict
from pathlib import Path

TABLE = Path(__file__).with_name("e1_official_table.csv")
KS = (5, 10, 15, 30)


def load_table(path=TABLE):
    with Path(path).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def truth_by_query(rows, role="product"):
    """{집합: {질문: 정답 계수 이름 집합}} 중 role이 같은 행만."""
    out = defaultdict(lambda: defaultdict(set))
    for row in rows:
        if row["role"] == role:
            out[row["set"]][row["query"]].add(row["factor_name"])
    return out


def score(candidate_names, truth):
    """후보 이름 목록(순서대로)에 대한 top1·top3 적중과 k별 포함 여부."""
    names = list(candidate_names)
    hit = lambda k: any(name in truth for name in names[:k])  # noqa: E731
    return {"top1": hit(1), "top3": hit(3), **{f"in{k}": hit(k) for k in KS}}


def summarize(per_query):
    """질문별 score 목록을 지표별 (맞은 수, 전체)로 줄인다."""
    keys = ["top1", "top3", *[f"in{k}" for k in KS]]
    return {key: (sum(1 for item in per_query if item[key]), len(per_query)) for key in keys}


def dense_candidates(conn, embedder, query, limit=30):
    from app.matching.indexer import vector_literal
    from app.matching.match import normalize
    vector = vector_literal(embedder.embed([normalize(query)])[0])
    rows = conn.execute(
        "SELECT f.name FROM factor f JOIN factor_embedding e ON e.factor_id = f.id "
        "WHERE f.scope = 'product' AND f.kgco2e IS NOT NULL AND f.source IN ('keiti_2021', 'kr_lci') "
        "AND e.model_name = %s ORDER BY e.embedding <=> %s::vector LIMIT %s",
        (embedder.model_name, vector, limit))
    return [row[0] for row in rows]


def current_candidates(conn, embedder, query, limit=30):
    from app.matching.match import match_item
    result = match_item(query, conn=conn, embedder=embedder, top_n=limit)
    return [c["name"] for c in result.candidates], result


def run(conn, embedder):
    rows = load_table()
    report = {}
    for set_name, queries in truth_by_query(rows).items():
        arms = {"A_임베딩만": [], "B_현재방식": []}
        for query, truth in queries.items():
            arms["A_임베딩만"].append(score(dense_candidates(conn, embedder, query), truth))
            names, _ = current_candidates(conn, embedder, query)
            arms["B_현재방식"].append(score(names, truth))
        report[set_name] = {arm: summarize(items) for arm, items in arms.items()}
    return report
