"""Generate synthetic purchases and their ground truth using standard-library CSV."""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
from collections import Counter
from pathlib import Path
from typing import Any

CATALOG = Path(__file__).with_name("catalog.csv")
TARGET_KG = 1_604_881_000
REPORT_YEAR = 2024
ERROR_TYPES = (
    "unit_mass_swap",
    "currency_mix",
    "duplicate_line",
    "missing_quantity",
    "period_out_of_year",
    "supplier_name_variant",
)


def read_csv(path: Path, encoding: str = "utf-8") -> list[dict[str, str]]:
    with path.open(encoding=encoding, newline="") as file:
        return list(csv.DictReader(file))


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields, lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def source_rows(keiti_path: Path, lci_path: Path, useeio_path: Path, fx_path: Path):
    keiti = read_csv(keiti_path, "cp949")
    lci = read_csv(lci_path)
    useeio = read_csv(useeio_path)
    fx_rows = read_csv(fx_path)
    return keiti, lci, useeio, fx_rows


def validate_catalog(catalog: list[dict[str, str]], keiti: list[dict[str, str]], lci: list[dict[str, str]], useeio: list[dict[str, str]]) -> None:
    keiti_keys = {(r["원료_에너지"], r["단위"], r["탄소발자국(kg CO2 eq)"]) for r in keiti if r["대분류"] == "원료 및 에너지 생산"}
    lci_keys = {(r["name_ko"], r["ref_flow_unit"], r["gwp_total"]) for r in lci if r["gwp_total"]}
    codes = {r["2017 NAICS Code"] for r in useeio}
    seen: set[str] = set()
    for item in catalog:
        key = item["item_key"]
        assert key and key not in seen, f"중복/빈 item_key: {key}"
        seen.add(key)
        assert item["group"] in {"gas", "wafer", "metal", "special", "plastic"}, key
        assert item["rule_list"] in {"0", "1"} and item["out_of_list_test"] in {"0", "1"}, key
        assert item["price_basis"] == "가정", key
        assert "가정" in item["naics_basis"] and item["unit"] and 3 <= len(item["name_variants"].split("|")) <= 6, key
        assert 0 < float(item["price_krw_min"]) < float(item["price_krw_max"]), key
        assert 0 < float(item["qty_min"]) < float(item["qty_max"]), key
        assert item["naics_code"] in codes, f"USEEIO에 없는 NAICS: {key} / {item['naics_code']}"
        source, name, unit, value = (item["factor_source"], item["factor_name"], item["factor_unit"], item["factor_kgco2e"])
        if not any((source, name, unit, value)):
            continue
        assert all((source, name, unit, value)), f"계수 필드 일부 누락: {key}"
        numeric = float(value.replace(",", ""))
        if source == "keiti_2021":
            assert (name, unit, value) in keiti_keys or any(n == name and u == unit and float(v.replace(",", "")) == numeric for n, u, v in keiti_keys), key
        elif source == "kr_lci":
            assert (name, unit, value) in lci_keys or any(n == name and u == unit and float(v.replace(",", "")) == numeric for n, u, v in lci_keys), key
        else:
            raise AssertionError(f"알 수 없는 계수 출처: {source}")


def fx_2024(rows: list[dict[str, str]]) -> float:
    for row in rows:
        if row.get("observation_date", "").startswith("2024-"):
            return float(row["AEXKOUS"])
    raise ValueError("환율 CSV에 2024년 값이 없습니다")


def _float(item: dict[str, str], key: str) -> float:
    return float(item[key])


def generate(
    *, seed: int = 42, out: Path, rows: int = 1000, supplier_count: int = 60,
    error_per_type: int = 25, response_count: int | None = None,
    pcf_rate: float = 0.35, hybrid_rate: float = 0.45,
    supplier_revenue_min: int = 1_000_000_000, supplier_revenue_max: int = 100_000_000_000,
    scope12_min: int = 100_000, scope12_max: int = 10_000_000,
    target_total_kg: float = TARGET_KG, keiti_csv: Path, lci_csv: Path,
    useeio_csv: Path, fx_csv: Path, catalog_path: Path = CATALOG,
) -> dict[str, Any]:
    rng = random.Random(seed)
    catalog = read_csv(catalog_path)
    keiti, lci, useeio, fx_rows = source_rows(keiti_csv, lci_csv, useeio_csv, fx_csv)
    validate_catalog(catalog, keiti, lci, useeio)
    fx = fx_2024(fx_rows)
    by_code = {r["2017 NAICS Code"]: float(r["Supply Chain Emission Factors with Margins"]) for r in useeio}
    if error_per_type < 0 or rows < len(ERROR_TYPES) * error_per_type or supplier_count < 1 or target_total_kg <= 0:
        raise ValueError("행 수가 오류 개수보다 작거나 공급사 수가 0입니다")
    response_count = response_count if response_count is not None else round(supplier_count * 0.84)
    if not 0 <= response_count <= supplier_count or not 0 <= pcf_rate <= 1 or not 0 <= hybrid_rate <= 1:
        raise ValueError("응답 수 및 제공 비율 범위가 잘못되었습니다")

    supplier_ids = [f"supplier_{i:03d}" for i in range(1, supplier_count + 1)]
    responded = set(rng.sample(supplier_ids, response_count))
    suppliers = []
    for sid in supplier_ids:
        replies = sid in responded
        suppliers.append({
            "supplier_id": sid,
            "responded": int(replies),
            "pcf_provided": int(replies and rng.random() < pcf_rate),
            "hybrid_data_provided": int(replies and rng.random() < hybrid_rate),
            "revenue_krw": rng.randint(supplier_revenue_min, supplier_revenue_max),
            "scope12_kgco2e": rng.randint(scope12_min, scope12_max),
        })

    rule_items = [x for x in catalog if x["rule_list"] == "1"]
    out_items = [x for x in catalog if x["out_of_list_test"] == "1"]
    if rows < len(rule_items) + 2 * len(out_items):
        raise ValueError("필수 품목 출현 수보다 요청 행 수가 작습니다")
    selected = list(rule_items)
    for item in out_items:
        selected.extend([item, item])
    selected.extend(rng.choice(catalog) for _ in range(rows - len(selected)))
    rng.shuffle(selected)

    lines: list[dict[str, Any]] = []
    truths: list[dict[str, Any]] = []
    item_by_key = {x["item_key"]: x for x in catalog}
    for index, item in enumerate(selected, 1):
        qty = rng.uniform(_float(item, "qty_min"), _float(item, "qty_max"))
        price = rng.uniform(_float(item, "price_krw_min"), _float(item, "price_krw_max"))
        amount = qty * price
        lines.append({
            "line_id": f"line_{index:04d}", "item_key": item["item_key"],
            "item_name": rng.choice(item["name_variants"].split("|")), "quantity": qty,
            "unit": item["unit"], "amount": amount, "currency": "KRW",
            "supplier_id": rng.choice(supplier_ids), "period": f"2024-{rng.randint(1, 12):02d}",
        })

    def expected_for(item: dict[str, str]) -> tuple[str, float | None]:
        if item["factor_source"]:
            return f"{item['factor_source']}:{item['factor_name']}", float(item["factor_kgco2e"].replace(",", ""))
        return "none", None

    def compute_truth(line: dict[str, Any], item: dict[str, str]) -> dict[str, Any]:
        expected, factor = expected_for(item)
        spend = float(line["amount"]) / fx * by_code[item["naics_code"]]
        if factor is not None:
            a = b = float(line["quantity"]) * factor
            multipliers = (1.0, 1.0)
        else:
            a_mult = rng.uniform(0.5, 2.0)
            b_mult = rng.uniform(2.0, 5.0) if item["group"] in {"gas", "special"} else rng.uniform(0.5, 2.0)
            a, b = spend * a_mult, spend * b_mult
            multipliers = (a_mult, b_mult)
        return {"line_id": line["line_id"], "item_key": item["item_key"], "expected_factor": expected, "spend_estimate_kg": spend,
                "true_kg_a": a, "true_kg_b": b, "scenario_a_multiplier": multipliers[0],
                "scenario_b_multiplier": multipliers[1], "error_type": "", "error_detail": ""}

    base_total = 0.0
    for line in lines:
        item = item_by_key[line["item_key"]]
        truth = compute_truth(line, item)
        truths.append(truth)
        base_total += truth["true_kg_a"] if truth["expected_factor"] != "none" else truth["spend_estimate_kg"]
    scale = target_total_kg / base_total
    for line, truth in zip(lines, truths):
        line["quantity"] *= scale
        line["amount"] *= scale
        truth["spend_estimate_kg"] *= scale
        truth["true_kg_a"] *= scale
        truth["true_kg_b"] *= scale

    if error_per_type:
        available = list(range(rows))
        rng.shuffle(available)
        if rows <= len(ERROR_TYPES) * error_per_type:
            raise ValueError("중복 원천으로 쓸 정상 행이 필요합니다")
        duplicate_candidates = available
        present_before_duplicates = Counter(line["item_key"] for line in lines)
        safe_duplicate_targets = []
        for candidate in duplicate_candidates:
            key = lines[candidate]["item_key"]
            minimum = 1 if item_by_key[key]["rule_list"] == "1" else 2 if item_by_key[key]["out_of_list_test"] == "1" else 0
            if present_before_duplicates[key] > minimum:
                safe_duplicate_targets.append(candidate)
                present_before_duplicates[key] -= 1
                if len(safe_duplicate_targets) == error_per_type:
                    break
        if len(safe_duplicate_targets) != error_per_type:
            raise ValueError("필수 품목 커버리지를 유지할 중복 오류 행을 찾지 못했습니다")
        duplicate_target_set = set(safe_duplicate_targets)
        remaining = [i for i in available if i not in duplicate_target_set]
        assignments = {"duplicate_line": safe_duplicate_targets}
        for index, kind in enumerate(kind for kind in ERROR_TYPES if kind != "duplicate_line"):
            start = index * error_per_type
            assignments[kind] = remaining[start:start + error_per_type]
        all_error_indices = {i for indices in assignments.values() for i in indices}
        source_candidates = [i for i in range(rows) if i not in all_error_indices]
        if not source_candidates:
            raise ValueError("중복 원천으로 쓸 정상 행이 필요합니다")

        # Duplicate inputs are removed during correct processing, so exclude
        # their underlying rows when scaling the ground truth to the target.
        for i in safe_duplicate_targets:
            truths[i]["spend_estimate_kg"] = 0.0
            truths[i]["true_kg_a"] = 0.0
            truths[i]["true_kg_b"] = 0.0
        surviving_total = sum(
            float(t["true_kg_a"]) if t["expected_factor"] != "none" else float(t["spend_estimate_kg"])
            for i, t in enumerate(truths) if i not in duplicate_target_set
        )
        correction = target_total_kg / surviving_total
        for line, truth in zip(lines, truths):
            line["quantity"] *= correction
            line["amount"] *= correction
            truth["spend_estimate_kg"] *= correction
            truth["true_kg_a"] *= correction
            truth["true_kg_b"] *= correction
        scale *= correction

        for kind, indices in assignments.items():
            for i in indices:
                line = lines[i]
                if kind == "unit_mass_swap":
                    line["quantity"] = float(line["quantity"]) / 1000
                    line["unit"] = "kg"
                    detail = "수량은 tonne 값인데 단위가 kg로 기록됨"
                elif kind == "currency_mix":
                    line["amount"] = float(line["amount"]) / fx
                    line["currency"] = "KRW"
                    detail = "금액은 USD 값인데 통화가 KRW로 기록됨"
                elif kind == "duplicate_line":
                    source_index = rng.choice(source_candidates)
                    source = lines[source_index]
                    for field in ("item_key", "item_name", "quantity", "unit", "amount", "currency", "supplier_id", "period"):
                        line[field] = source[field]
                    source_truth = truths[source_index]
                    truths[i].update({
                        "item_key": source_truth["item_key"],
                        "expected_factor": source_truth["expected_factor"],
                        "spend_estimate_kg": 0.0,
                        "true_kg_a": 0.0,
                        "true_kg_b": 0.0,
                        "scenario_a_multiplier": source_truth["scenario_a_multiplier"],
                        "scenario_b_multiplier": source_truth["scenario_b_multiplier"],
                    })
                    detail = f"{source['line_id']}와 동일한 품목·수량·금액·공급사·기간; 중복 제거 대상"
                elif kind == "missing_quantity":
                    line["quantity"] = ""
                    detail = "수량 누락"
                elif kind == "period_out_of_year":
                    line["period"] = "2023-12"
                    detail = "보고 연도 밖 기간"
                else:
                    sid = str(line["supplier_id"])
                    line["supplier_id"] = f"(주){sid}" if i % 2 == 0 else sid.replace("_", "-")
                    detail = "공급사 식별자 표기 변형"
                truths[i]["error_type"] = kind
                truths[i]["error_detail"] = detail

    # Truth is linked by line_id; duplicate rows represent zero after deduplication.
    target_basis = sum((float(t["true_kg_a"]) if t["expected_factor"] != "none" else float(t["spend_estimate_kg"])) for t in truths)
    # A small generated test can target another total; it uses the same ±1% rule.
    assert len(lines) == rows
    assert len(suppliers) == supplier_count
    assert sum(x["responded"] for x in suppliers) == response_count
    counts = Counter(t["error_type"] for t in truths if t["error_type"])
    assert counts == Counter({kind: error_per_type for kind in ERROR_TYPES})
    present = Counter(line["item_key"] for line in lines)
    assert all(present[x["item_key"]] >= 1 for x in rule_items)
    assert all(present[x["item_key"]] >= 2 for x in out_items)
    assert len(truths) == len(lines)
    assert abs(target_basis - target_total_kg) / target_total_kg <= 0.01, "규모 맞춤 ±1% 실패"
    assert all(float(line["amount"]) > 0 and (truth["error_type"] == "missing_quantity" or float(line["quantity"]) > 0)
               for line, truth in zip(lines, truths) if not truth["error_type"])
    assert all(0.5 <= float(t["scenario_a_multiplier"]) <= 2 for t in truths if t["expected_factor"] == "none")
    assert all((2 <= float(t["scenario_b_multiplier"]) <= 5 if item_by_key[t["item_key"]]["group"] in {"gas", "special"} else 0.5 <= float(t["scenario_b_multiplier"]) <= 2)
               for t in truths if t["expected_factor"] == "none")

    # item_key는 정답이라 구매 데이터에 쓰지 않는다(truth.csv에만). 매칭이 정답을 보지 못하게 한다
    purchase_fields = ["line_id", "item_name", "quantity", "unit", "amount", "currency", "supplier_id", "period"]
    truth_fields = ["line_id", "item_key", "expected_factor", "spend_estimate_kg", "true_kg_a", "true_kg_b", "scenario_a_multiplier", "scenario_b_multiplier", "error_type", "error_detail"]
    write_csv(out / "purchase_lines.csv", lines, purchase_fields)
    write_csv(out / "truth.csv", truths, truth_fields)
    write_csv(out / "suppliers.csv", suppliers, ["supplier_id", "responded", "pcf_provided", "hybrid_data_provided", "revenue_krw", "scope12_kgco2e"])
    params = {
        "seed": seed, "row_count": rows, "supplier_count": supplier_count, "supplier_response_count": response_count,
        "response_rate": response_count / supplier_count, "error_per_type": error_per_type,
        "error_counts": dict(counts), "report_year": REPORT_YEAR, "target_total_kg": target_total_kg,
        "baseline_total_kg": target_basis, "scale_factor": scale, "fx_krw_per_usd": fx,
        "fx_source": str(fx_csv), "useeio_source": str(useeio_csv), "catalog_source": str(catalog_path),
        "keiti_source": str(keiti_csv), "lci_source": str(lci_csv),
        "useeio_column": "Supply Chain Emission Factors with Margins",
        "assumptions": {
            "price_and_quantity_ranges": "catalog.csv의 가정값",
            "supplier_pcf_rate": pcf_rate, "supplier_hybrid_rate": hybrid_rate,
            "supplier_revenue_krw_range": [supplier_revenue_min, supplier_revenue_max],
            "supplier_scope12_kgco2e_range": [scope12_min, scope12_max],
            "uncatalogued_scenario_a_multiplier": [0.5, 2.0],
            "uncatalogued_scenario_b_multiplier": {"gas_special": [2.0, 5.0], "other": [0.5, 2.0]},
            "factor_covered_true_emissions": "두 시나리오 모두 구매 수량 × 제품 계수",
            "duplicate_error_truth": "오류 없는 source 행의 품목·계수를 연결하고 배출량 truth는 0으로 둔다. 중복 제거로 처리한다",
            "supplier_response_rate_reference": "84% (S046); 소수점 반올림",
        },
    }
    (out / "params.json").write_text(json.dumps(params, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return params


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--rows", type=int, default=1000)
    parser.add_argument("--suppliers", type=int, default=60)
    parser.add_argument("--errors-per-type", type=int, default=25)
    parser.add_argument("--responses", type=int)
    parser.add_argument("--pcf-rate", type=float, default=0.35)
    parser.add_argument("--hybrid-rate", type=float, default=0.45)
    parser.add_argument("--supplier-revenue-min", type=int, default=1_000_000_000)
    parser.add_argument("--supplier-revenue-max", type=int, default=100_000_000_000)
    parser.add_argument("--scope12-min", type=int, default=100_000)
    parser.add_argument("--scope12-max", type=int, default=10_000_000)
    parser.add_argument("--keiti", type=Path, default=os.getenv("KEITI_CSV"))
    parser.add_argument("--lci", type=Path, default=os.getenv("KR_LCI_CSV"))
    parser.add_argument("--useeio", type=Path, default=os.getenv("USEEIO_CSV"))
    parser.add_argument("--fx", type=Path, default=os.getenv("FX_CSV"))
    parser.add_argument("--catalog", type=Path, default=CATALOG)
    args = parser.parse_args()
    sources = {"--keiti": args.keiti, "--lci": args.lci, "--useeio": args.useeio, "--fx": args.fx}
    missing = [name for name, path in sources.items() if path is None]
    if missing:
        parser.error(f"원천 CSV 경로가 필요합니다: {', '.join(missing)} (인자 또는 환경변수)")
    params = generate(seed=args.seed, out=args.out, rows=args.rows, supplier_count=args.suppliers,
                      error_per_type=args.errors_per_type, response_count=args.responses,
                      pcf_rate=args.pcf_rate, hybrid_rate=args.hybrid_rate,
                      supplier_revenue_min=args.supplier_revenue_min, supplier_revenue_max=args.supplier_revenue_max,
                      scope12_min=args.scope12_min, scope12_max=args.scope12_max,
                      keiti_csv=args.keiti, lci_csv=args.lci, useeio_csv=args.useeio,
                      fx_csv=args.fx, catalog_path=args.catalog)
    print(f"구매행 {params['row_count']}, 공급사 {params['supplier_count']}, 오류 {sum(params['error_counts'].values())}")


if __name__ == "__main__":
    main()
