"""Generate synthetic evaluation datasets and run B1, B5, and priority KPIs."""
import argparse
import csv
import json
import os
from pathlib import Path

import psycopg

from app.db.connection import conninfo
from app.evaluation.b1 import evaluate_b1
from app.evaluation.b5 import evaluate_b5
from app.evaluation.priority_kpi import evaluate_priority, summarize_seeds
from app.evaluation.report import write_report
from app.evaluation.store import save_run
from app.matching.embedder import OllamaEmbedder
from app.matching.match import match_lines
from app.synthetic.generate import CATALOG, generate

REPO_ROOT = Path(__file__).resolve().parents[3]


def _read(path):
    with Path(path).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def evaluate(conn, embedder, data_dir, *, with_b1=True, with_b5=True, with_priority=True):
    data_dir = Path(data_dir)
    lines = _read(data_dir / "purchase_lines.csv")
    truths = _read(data_dir / "truth.csv")
    suppliers = _read(data_dir / "suppliers.csv")
    if len(lines) != len(truths) or [row["line_id"] for row in lines] != [row["line_id"] for row in truths]:
        raise ValueError("purchase_lines.csv와 truth.csv의 행 및 line_id가 일치해야 합니다")
    results = match_lines([row["item_name"] for row in lines], conn=conn, embedder=embedder, top_n=10)
    output = {}
    if with_b1:
        output["b1"] = evaluate_b1(lines, truths, results)
    if with_b5:
        output["b5"] = evaluate_b5(lines, truths, results)
    if with_priority:
        output["priority"] = evaluate_priority(lines, truths, results, suppliers)
    return output


def _seed_list(value):
    try:
        if "-" in value:
            start, end = (int(part) for part in value.split("-", 1))
            if start < 0 or end < start:
                raise ValueError
            return list(range(start, end + 1))
        return [int(item) for item in value.split(",") if item]
    except ValueError as exc:
        raise argparse.ArgumentTypeError("seed는 N-M 또는 N,N 형식이어야 합니다") from exc


def _outside_repo(path):
    resolved = Path(path).expanduser().resolve()
    try:
        resolved.relative_to(REPO_ROOT.resolve())
    except ValueError:
        return resolved
    raise ValueError(f"--out은 저장소 밖 경로여야 합니다: {resolved}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=_seed_list, default=_seed_list("1-20"))
    parser.add_argument("--b1-seeds", type=_seed_list, default=[1])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--save", action="store_true", help="평가 결과를 DB에 저장합니다")
    parser.add_argument("--label", help="저장할 평가의 선택적 이름")
    parser.add_argument("--keiti", type=Path, default=os.getenv("KEITI_CSV"), required=os.getenv("KEITI_CSV") is None)
    parser.add_argument("--lci", type=Path, default=os.getenv("KR_LCI_CSV"), required=os.getenv("KR_LCI_CSV") is None)
    parser.add_argument("--useeio", type=Path, default=os.getenv("USEEIO_CSV"), required=os.getenv("USEEIO_CSV") is None)
    parser.add_argument("--fx", type=Path, default=os.getenv("FX_CSV"), required=os.getenv("FX_CSV") is None)
    parser.add_argument("--catalog", type=Path, default=CATALOG)
    args = parser.parse_args(argv)
    try:
        out = _outside_repo(args.out)
    except ValueError as exc:
        parser.error(str(exc))
    if (not args.seeds or len(set(args.seeds)) != len(args.seeds) or not args.b1_seeds
            or len(set(args.b1_seeds)) != len(args.b1_seeds) or not set(args.b1_seeds) <= set(args.seeds)):
        parser.error("--b1-seeds는 --seeds에 포함되어야 합니다")
    out.mkdir(parents=True, exist_ok=True)
    generated = {}
    for seed in args.seeds:
        directory = out / f"seed_{seed}"
        generate(seed=seed, out=directory, keiti_csv=args.keiti, lci_csv=args.lci,
                 useeio_csv=args.useeio, fx_csv=args.fx, catalog_path=args.catalog)
        generated[seed] = directory

    embedder = OllamaEmbedder()
    try:
        with psycopg.connect(conninfo()) as conn:
            priority_results, b1_results, b5_results = [], {}, {}
            for seed, directory in generated.items():
                selected = seed in args.b1_seeds
                result = evaluate(conn, embedder, directory, with_b1=selected, with_b5=selected, with_priority=True)
                priority_results.append(result["priority"])
                if selected:
                    b1_results[str(seed)] = {"b1": result["b1"]}
                    b5_results[str(seed)] = result["b5"]
    finally:
        embedder.client.close()

    report = {"basis": "합성 데이터 기준", "seeds": args.seeds, "b1_seeds": args.b1_seeds,
              "b1_by_seed": b1_results, "b5_by_seed": b5_results,
              "priority_by_seed": {str(seed): result for seed, result in zip(args.seeds, priority_results)},
              "priority_seed_summary": summarize_seeds(priority_results),
              "assumptions": json.loads((generated[args.seeds[0]] / "params.json").read_text(encoding="utf-8"))["assumptions"]}
    write_report(report, out)
    print(f"평가 보고서 작성: {out / 'report.md'}")
    if args.save:
        with psycopg.connect(conninfo()) as conn:
            run_id = save_run(conn, report, args.label)
        print(f"평가 기록 ID: {run_id}")


if __name__ == "__main__":
    main()
