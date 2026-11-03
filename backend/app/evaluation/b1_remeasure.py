"""Frozen B1 benchmark; run only after the AGENTS.md metric-understanding gate."""
import argparse
import csv
import hashlib
import json
import os
import re
from collections import Counter, defaultdict
from pathlib import Path

import httpx
import psycopg

from app.db.connection import conninfo
from app.evaluation.b1 import evaluate_b1
from app.evaluation.e1_official import dense_candidates
from app.evaluation.jev_select import request_body, request_hash, select
from app.evaluation.metrics import wilson
from app.evaluation.run import _outside_repo
from app.matching.lexicon import expand
from app.matching.match import match_item, match_lines, normalize

HERE = Path(__file__).parent
SET = HERE / "b1_notations.csv"
TRUTH = HERE / "b1_truth.json"
ABBREVIATIONS = HERE / "b1_abbreviations.csv"
KS = (30, 15, 10)


def read_csv(path):
    with Path(path).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def expand_abbreviations(query):
    additions = [row["expansion"] for row in read_csv(ABBREVIATIONS)
                 if re.search(rf"(?<![A-Za-z0-9]){re.escape(row['abbreviation'])}(?![A-Za-z0-9])",
                              query, re.IGNORECASE)]
    return " ".join([query, *additions])


def load_set():
    rows = read_csv(SET)
    truths = json.loads(TRUTH.read_text(encoding="utf-8"))
    assert len(rows) >= 100
    item_counts = Counter(row["truth_id"] for row in rows)
    assert len(item_counts) >= 40
    assert all(2 <= count <= 4 for count in item_counts.values())
    assert set(item_counts) == set(truths)
    assert len({row["case_id"] for row in rows}) == len(rows)
    assert len({normalize(row["query"]) for row in rows}) == len(rows)
    assert all(row["truth_id"] in truths for row in rows)
    # Membership means an existing expansion key actually fires, not shared material truth.
    for row in rows:
        expected = "in" if expand(normalize(row["query"]))[1] else "out"
        if row["dictionary"] != expected:
            raise ValueError(f"사전 안/밖 표기 오류: {row['case_id']}")
    return rows, truths


def summarize(rows, truths, predictions):
    output = {}
    for group in ("all", "in", "out"):
        selected = [row for row in rows if group == "all" or row["dictionary"] == group]
        factor_rows = [row for row in selected if truths[row["truth_id"]]["names"]]
        result = {"rows": len(selected)}
        for k in (1, 3):
            hits = sum(bool(set(predictions[row["case_id"]]["names"][:k]) &
                            set(truths[row["truth_id"]]["names"])) for row in factor_rows)
            result[f"top{k}"] = {"hits": hits, "n": len(factor_rows), "wilson": wilson(hits, len(factor_rows))}
        false_none = sum(predictions[row["case_id"]]["none"] and bool(truths[row["truth_id"]]["names"])
                         for row in selected)
        false_match = sum(not predictions[row["case_id"]]["none"] and not truths[row["truth_id"]]["names"]
                          for row in selected)
        result["false_none"] = false_none
        result["false_match"] = false_match
        result["absence_error"] = {"hits": false_none + false_match, "n": len(selected),
                                   "wilson": wilson(false_none + false_match, len(selected))}
        items = defaultdict(list)
        for row in selected:
            items[row["truth_id"]].append(row)
        factor_items = {key: variants for key, variants in items.items() if truths[key]["names"]}
        item_result = {"items": len(items)}
        for k in (1, 3):
            hits = sum(all(set(predictions[row["case_id"]]["names"][:k]) & set(truths[key]["names"])
                           for row in variants) for key, variants in factor_items.items())
            item_result[f"top{k}"] = {"hits": hits, "n": len(factor_items), "wilson": wilson(hits, len(factor_items))}
        item_result["false_none"] = sum(any(predictions[row["case_id"]]["none"] for row in variants)
                                        for variants in factor_items.values())
        item_result["false_match"] = sum(any(not predictions[row["case_id"]]["none"] for row in variants)
                                         for key, variants in items.items() if not truths[key]["names"])
        errors = item_result["false_none"] + item_result["false_match"]
        item_result["absence_error"] = {"hits": errors, "n": len(items), "wilson": wilson(errors, len(items))}
        result["by_item"] = item_result
        output[group] = result
    return output


def plan_requests(rows, predictions):
    planned = {}
    bodies = {}
    for k in KS:
        for row in rows:
            baseline = predictions[row["case_id"]]
            names = baseline["names"][:k]
            # Preserve the B absence gate; Jev only reorders available B candidates.
            if baseline["none"] or not names:
                continue
            body = request_body(row["query"], names)
            digest = request_hash(body)
            bodies[digest] = body
            planned[k, row["case_id"]] = digest
    return planned, bodies


def run(conn, embedder, *, out, max_calls=400, client=None):
    rows, truths = load_set()
    hashes = {path.name: sha256(path) for path in (SET, TRUTH, ABBREVIATIONS)}
    out = _outside_repo(out)
    out.mkdir(parents=True, exist_ok=True)
    predictions = {arm: {} for arm in ("A", "B", "B+")}
    for row in rows:
        query, case = row["query"], row["case_id"]
        names = dense_candidates(conn, embedder, query, limit=30)
        predictions["A"][case] = {"names": names, "none": not bool(names)}
        for arm, text in (("B", query), ("B+", expand_abbreviations(query))):
            matched = match_item(text, conn=conn, embedder=embedder, top_n=30)
            predictions[arm][case] = {"names": [c["name"] for c in matched.candidates],
                                      "none": matched.judgment == "none", "path": matched.path}
        print(f"검색 {case}: {query}", flush=True)
    planned, bodies = plan_requests(rows, predictions["B"])
    cache = out / "jev_cache"
    missing = [digest for digest in bodies if not (cache / f"{digest}.json").exists()]
    print(f"Jev 예상 요청: {len(bodies)}, 저장본 제외 신규 호출: {len(missing)}; 최대 {max_calls}", flush=True)
    report = {"hashes": hashes, "basis": "합성 표기 변형; S019 공식 연결 계수 또는 S048 제품 계수명",
              "a_absence_policy": "후보가 비면 none; 임베딩 단독에는 없음 판정기가 없다",
              "c_policy": "B의 none 판정을 유지하고 Jev 선택을 1위로 이동; 나머지 B 순서를 유지",
              "arms": {}, "ceilings": {}, "expected_requests": len(bodies), "new_calls": len(missing)}
    api_key = os.getenv("TYPESAFE_API_KEY")
    if api_key and len(missing) > max_calls:
        raise ValueError(f"예상 신규 호출 {len(missing)} > --max-calls {max_calls}; API 호출 전 중단")
    calls = 0

    class BudgetClient:
        def post(self, *args, **kwargs):
            nonlocal calls
            if calls >= max_calls:
                raise ValueError("--max-calls 초과: 429 재시도도 호출 수에 포함")
            calls += 1
            return client.post(*args, **kwargs)

    for k in KS:
        report["ceilings"][str(k)] = {}
        for group in ("all", "in", "out"):
            eligible = [r for r in rows if truths[r["truth_id"]]["names"] and
                        (group == "all" or r["dictionary"] == group)]
            for gated in (False, True):
                hits = sum(bool(set(predictions["B"][r["case_id"]]["names"][:k]) &
                                set(truths[r["truth_id"]]["names"])) and
                           (not gated or not predictions["B"][r["case_id"]]["none"]) for r in eligible)
                report["ceilings"][str(k)][f"{group}_{'gate' if gated else 'retrieval'}"] = {
                    "hits": hits, "n": len(eligible), "wilson": wilson(hits, len(eligible))}
                items = defaultdict(list)
                for row in eligible:
                    items[row["truth_id"]].append(row)
                item_hits = sum(all(
                    set(predictions["B"][row["case_id"]]["names"][:k]) & set(truths[key]["names"])
                    and (not gated or not predictions["B"][row["case_id"]]["none"])
                    for row in variants) for key, variants in items.items())
                report["ceilings"][str(k)][f"{group}_{'gate' if gated else 'retrieval'}"]["by_item"] = {
                    "hits": item_hits, "n": len(items), "wilson": wilson(item_hits, len(items))}
        arm = f"C-{k}"
        if not api_key:
            report["arms"][arm] = {"status": "미실행: TYPESAFE_API_KEY 없음"}
            continue
        predictions[arm] = {}
        for row in rows:
            case = row["case_id"]
            base = predictions["B"][case]
            digest = planned.get((k, case))
            if digest is None:
                predictions[arm][case] = dict(base)
                continue
            selected = select(bodies[digest], client=BudgetClient(), api_key=api_key, cache_dir=cache)
            index = int(selected["choice"])
            names = base["names"][:k]
            predictions[arm][case] = {"names": [names[index], *[name for i, name in enumerate(names) if i != index]],
                                      "none": False, "request_hash": digest}
    for arm, values in predictions.items():
        report["arms"][arm] = summarize(rows, truths, values)
    report["actual_http_calls"] = calls
    report["errors"] = []
    for row in rows:
        expected = set(truths[row["truth_id"]]["names"])
        for arm, values in predictions.items():
            prediction = values[row["case_id"]]
            if (expected and not expected.intersection(prediction["names"][:3]) or
                    prediction["none"] != (not bool(expected))):
                report["errors"].append({**row, "arm": arm, "expected": sorted(expected), **prediction})
    if hashes != {path.name: sha256(path) for path in (SET, TRUTH, ABBREVIATIONS)}:
        raise RuntimeError("측정 중 고정 파일 변경")
    (out / "predictions.json").write_text(json.dumps(predictions, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--max-calls", type=int, default=400)
    parser.add_argument("--legacy-data", type=Path, help="기존 purchase_lines.csv/truth.csv로 B1 재평가")
    args = parser.parse_args()
    if args.max_calls < 0:
        parser.error("--max-calls는 0 이상이어야 합니다")
    if os.getenv("POSTGRES_DB") != "ghg_test" or os.getenv("POSTGRES_USER") != "ghg_test":
        parser.error("시험 DB/역할 ghg_test만 허용합니다")
    from app.matching.embedder import OllamaEmbedder
    embedder = OllamaEmbedder()
    try:
        with psycopg.connect(conninfo()) as conn, httpx.Client(timeout=60) as client:
            conn.execute("SET TRANSACTION READ ONLY")
            if args.legacy_data:
                lines = read_csv(args.legacy_data / "purchase_lines.csv")
                truths = read_csv(args.legacy_data / "truth.csv")
                if [r["line_id"] for r in lines] != [r["line_id"] for r in truths]:
                    raise ValueError("기존 입력과 정답 line_id 불일치")
                results = match_lines([r["item_name"] for r in lines], conn=conn, embedder=embedder)
                legacy = {"input_hashes": {name: sha256(args.legacy_data / name) for name in
                                          ("purchase_lines.csv", "truth.csv")},
                          "b1": evaluate_b1(lines, truths, results)}
                out = _outside_repo(args.out)
                out.mkdir(parents=True, exist_ok=True)
                (out / "legacy_b1.json").write_text(json.dumps(legacy, ensure_ascii=False, indent=2), encoding="utf-8")
            else:
                run(conn, embedder, out=args.out, max_calls=args.max_calls, client=client)
    finally:
        embedder.client.close()


if __name__ == "__main__":
    main()
