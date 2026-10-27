import csv
import json
from collections import Counter
from pathlib import Path

from app.synthetic.generate import ERROR_TYPES, generate

FIXTURES = Path(__file__).resolve().parent / "fixtures"
SOURCES = {
    "keiti_csv": FIXTURES / "synthetic_keiti_sample.csv",
    "lci_csv": FIXTURES / "synthetic_lci_sample.csv",
    "useeio_csv": FIXTURES / "synthetic_useeio_sample.csv",
    "fx_csv": FIXTURES / "synthetic_fx_sample.csv",
    "catalog_path": FIXTURES / "synthetic_catalog.csv",
}


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def run(out, seed=42):
    return generate(seed=seed, out=out, rows=100, supplier_count=10,
                    error_per_type=2, response_count=8, target_total_kg=1_000_000,
                    **SOURCES)


def test_seed_repeats_output_and_other_seed_changes_it(tmp_path):
    first, repeat, other = tmp_path / "first", tmp_path / "repeat", tmp_path / "other"
    run(first)
    run(repeat)
    run(other, seed=43)
    for name in ("purchase_lines.csv", "truth.csv", "suppliers.csv", "params.json"):
        assert (first / name).read_bytes() == (repeat / name).read_bytes()
    assert (first / "purchase_lines.csv").read_bytes() != (other / "purchase_lines.csv").read_bytes()


def test_domains_and_scenario_ranges(tmp_path):
    out = tmp_path / "generated"
    params = run(out)
    lines, truth = read_csv(out / "purchase_lines.csv"), read_csv(out / "truth.csv")
    suppliers = read_csv(out / "suppliers.csv")
    assert len(lines) == len(truth) == 100
    assert len(suppliers) == 10
    assert sum(int(row["responded"]) for row in suppliers) == 8
    assert Counter(row["error_type"] for row in truth if row["error_type"]) == Counter({kind: 2 for kind in ERROR_TYPES})
    catalog = {row["item_key"]: row for row in read_csv(SOURCES["catalog_path"])}
    assert all(sum(row["item_key"] == key for row in truth) >= 1
               for key, item in catalog.items() if item["rule_list"] == "1")
    assert all(sum(row["item_key"] == key for row in truth) >= 2
               for key, item in catalog.items() if item["out_of_list_test"] == "1")
    assert abs(params["baseline_total_kg"] - 1_000_000) / 1_000_000 <= 0.01
    assert all(float(row["scenario_a_multiplier"]) == 1 and float(row["scenario_b_multiplier"]) == 1
               for row in truth if row["expected_factor"] != "none")
    useeio = {row["2017 NAICS Code"]: float(row["Supply Chain Emission Factors with Margins"])
              for row in read_csv(SOURCES["useeio_csv"])}
    for line, expected in zip(lines, truth):
        if not expected["error_type"] and expected["expected_factor"] != "none":
            factor = float(catalog[expected["item_key"]]["factor_kgco2e"])
            assert abs(float(expected["true_kg_a"]) - float(line["quantity"]) * factor) < 1e-8
            assert abs(float(expected["true_kg_b"]) - float(line["quantity"]) * factor) < 1e-8
        if expected["expected_factor"] == "none":
            assert 0.5 <= float(expected["scenario_a_multiplier"]) <= 2
            limits = (2, 5) if catalog[expected["item_key"]]["group"] in {"gas", "special"} else (0.5, 2)
            assert limits[0] <= float(expected["scenario_b_multiplier"]) <= limits[1]
            if expected["error_type"] != "duplicate_line":  # 중복 행은 진짜 배출량 0
                assert abs(float(expected["true_kg_b"]) / float(expected["spend_estimate_kg"])
                           - float(expected["scenario_b_multiplier"])) < 1e-8
            if not expected["error_type"]:
                code = catalog[expected["item_key"]]["naics_code"]
                spend = float(line["amount"]) / 1363.4381 * useeio[code]
                assert abs(float(expected["spend_estimate_kg"]) - spend) < 1e-8
    assert json.loads((out / "params.json").read_text(encoding="utf-8"))["seed"] == 42


def test_production_catalog_has_60_items_and_42_rule_items():
    catalog = read_csv(Path(__file__).resolve().parents[1] / "app" / "synthetic" / "catalog.csv")
    assert len(catalog) == 60
    assert len({row["item_key"] for row in catalog}) == 60
    assert sum(row["rule_list"] == "1" for row in catalog) == 42  # 2026-10-27 PVC 추가
    pvc = next(row for row in catalog if row["item_key"] == "pvc")
    assert pvc["rule_list"] == "1" and not pvc["factor_name"]
    assert sum(row["out_of_list_test"] == "1" for row in catalog) == 6
    assert all(3 <= len(row["name_variants"].split("|")) <= 6 for row in catalog)


def test_rule_items_always_present_and_duplicates_match_source(tmp_path):
    catalog = read_csv(SOURCES["catalog_path"])
    rule_keys = {row["item_key"] for row in catalog if row["rule_list"] == "1"}
    for seed in range(1, 6):
        out = tmp_path / str(seed)
        run(out, seed=seed)
        lines, truth = read_csv(out / "purchase_lines.csv"), read_csv(out / "truth.csv")
        assert rule_keys <= {row["item_key"] for row in truth}
        assert "item_key" not in lines[0]  # 정답 누출 방지
        for line, expected in zip(lines, truth):
            if expected["error_type"] == "duplicate_line":
                source_id = expected["error_detail"].split("와 동일한")[0]
                assert expected["item_key"] == next(t["item_key"] for t in truth if t["line_id"] == source_id)
                assert float(expected["true_kg_a"]) == float(expected["true_kg_b"]) == 0
