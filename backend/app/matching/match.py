"""Shared B1 matcher: deterministic rules plus dense search and lexical evidence."""
import csv
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer

from app.matching.indexer import search_text, vector_literal
from app.matching.lexicon import expand

RULES_PATH = Path(__file__).with_name("no_factor_rules.csv")
CONFIDENCE_TAU = 0.55
SOURCE_PRIORITY = {"keiti_2021": 0, "kr_lci": 1}


def normalize(text):
    return " ".join(unicodedata.normalize("NFKC", text or "").casefold().split())


def _rules():
    with RULES_PATH.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _rule_match(query):
    normalized = normalize(query)
    tokens = set(re.split(r"[^\w]+", normalized))
    for rule in _rules():
        for alias in rule["aliases"].split("|"):
            key = normalize(alias)
            if len(key) <= 2:  # 짧은 별칭(은, 인, si 등)은 토큰 전체가 같을 때만
                found = key in tokens
            elif key.isascii():
                pattern = rf"(?<![a-z0-9]){re.escape(key)}(?![a-z0-9])"
                found = re.search(pattern, normalized) is not None
            else:
                found = key in normalized
            if found:
                return rule
    return None


@dataclass
class MatchResult:
    judgment: str
    path: str
    rule_item_key: str | None = None
    rule_group: str | None = None
    candidates: list[dict] = field(default_factory=list)
    confidence: str = "낮음"
    note: str = ""


def _rank_tfidf(rows, query):
    if not rows:
        return {}
    names = [row["text"] for row in rows]
    vectorizer = TfidfVectorizer(analyzer="char", ngram_range=(2, 4), lowercase=False)
    try:
        matrix = vectorizer.fit_transform(names)
        scores = (matrix @ vectorizer.transform([query]).T).toarray().ravel()
    except ValueError:  # 전체가 단일 글자 등인 경우 검색 근거가 없음
        return {}
    ordered = sorted(((row["factor_id"], float(score)) for row, score in zip(rows, scores) if score > 0),
                     key=lambda item: (-item[1], item[0]))
    return {factor_id: (rank, score) for rank, (factor_id, score) in enumerate(ordered, 1)}


def _confidence(rank_tfidf, rank_dense, score_dense):
    if rank_tfidf is None or rank_dense is None:
        return "낮음"
    if rank_tfidf == rank_dense == 1:
        return "높음" if score_dense >= CONFIDENCE_TAU else "보통"
    if rank_tfidf <= 3 and rank_dense <= 3 or rank_tfidf == 1 or rank_dense == 1:
        return "보통"
    return "낮음"


def _no_result(path="confidence", note="검색 후보가 없습니다"):
    return MatchResult("none", path, confidence="낮음", note=note)


def match_item(item_name, *, conn, embedder, top_n=10):
    query = normalize(item_name)
    rule = _rule_match(query)
    if rule:
        return MatchResult("none", "rule", rule["item_key"], rule["group"], note="국내 계수 없음 규칙에 해당")
    if not query:
        return _no_result(note="품목명이 비어 있습니다")

    expanded, _ = expand(query)
    vector = embedder.embed([expanded])[0]
    model_name = embedder.model_name
    rows = list(conn.execute(
        "SELECT f.id, f.name, f.source, f.unit, f.kgco2e, f.category_minor, "
        "1 - (e.embedding <=> %s::vector) AS similarity "
        "FROM factor f JOIN factor_embedding e ON e.factor_id = f.id "
        "WHERE f.scope = 'product' AND f.kgco2e IS NOT NULL "
        "AND f.source IN ('keiti_2021', 'kr_lci') AND e.model_name = %s "
        "ORDER BY e.embedding <=> %s::vector",
        (vector_literal(vector), model_name, vector_literal(vector)),
    ))  # psycopg 커서와 시험용 목록 모두 반복 가능
    if not rows:
        return _no_result()
    candidates = [dict(factor_id=row[0], name=row[1], source=row[2], unit=row[3], kgco2e=row[4],
                       category_minor=row[5], text=search_text(row[1], row[5]), score_dense=float(row[6])) for row in rows]

    # Dense ordering is the retrieval base. TF-IDF supplies independent lexical ranking evidence.
    lexical = _rank_tfidf(candidates, expanded)
    dense_rank = {candidate["factor_id"]: rank for rank, candidate in enumerate(candidates, 1)}
    dense_scores = {candidate["factor_id"]: candidate["score_dense"] for candidate in candidates}

    # Collapse identical normalized names, preferring evaluation factors as decided in ADR 0004.
    folded = {}
    for candidate in candidates:
        key = normalize(candidate["name"])
        previous = folded.get(key)
        if previous is None or SOURCE_PRIORITY.get(candidate["source"], 99) < SOURCE_PRIORITY.get(previous["source"], 99):
            folded[key] = candidate
    ordered = sorted(folded.values(), key=lambda candidate: (
        0 if normalize(candidate["name"]) == query else 1,
        SOURCE_PRIORITY.get(candidate["source"], 99) if normalize(candidate["name"]) == query else 0,
        dense_rank[candidate["factor_id"]],
    ))[:top_n]
    if not ordered:
        return _no_result()

    output = []
    for rank, candidate in enumerate(ordered, 1):
        fid = candidate["factor_id"]
        t_rank, _ = lexical.get(fid, (None, None))
        d_rank = dense_rank.get(fid)
        score = dense_scores.get(fid)
        public_candidate = {key: value for key, value in candidate.items() if key != "text"}
        output.append({**public_candidate, "rank": rank,
                       "rank_tfidf": t_rank,
                       "confidence": _confidence(t_rank, d_rank, score if score is not None else 0)})
    confidence = output[0]["confidence"]
    if confidence == "낮음":
        return MatchResult("none", "confidence", candidates=output, confidence=confidence,
                           note="1순위 후보 신뢰도가 낮음")
    return MatchResult("matched", "matched", candidates=output, confidence=confidence, note="")


def match_lines(lines, *, conn, embedder, top_n=10):
    """Match each line, computing a repeated normalized query only once."""
    cache = {}
    results = []
    for line in lines:
        key = normalize(line)
        if key not in cache:
            cache[key] = match_item(line, conn=conn, embedder=embedder, top_n=top_n)
        results.append(cache[key])
    return results
