from types import SimpleNamespace

from app.evaluation.b1 import evaluate_b1
from app.synthetic.generate import CATALOG
import csv
from pathlib import Path
import hashlib


def result(*candidates, judgment="matched", path="matched"):
    return SimpleNamespace(judgment=judgment, path=path, candidates=list(candidates))


def candidate(source, name, value=1.0):
    return {"source": source, "name": name, "kgco2e": value}


def test_strict_allowed_misses_and_family_outside_list():
    catalog = list(csv.DictReader(CATALOG.open(encoding="utf-8", newline="")))
    by_key = {row["item_key"]: row for row in catalog}
    rows = [
        ("a", "argon", "keiti_2021:아르곤", [candidate("keiti_2021", "아르곤", .072359376)]),
        ("b", "aluminum", "keiti_2021:알루미늄 판", [candidate("keiti_2021", "알루미늄주괴(재활용원료)", .484981239)]),
        ("c", "argon", "keiti_2021:아르곤", []),
        ("d", "glass", "keiti_2021:판유리", [candidate("keiti_2021", "판유리", .789049506)]),
    ]
    lines, truths, results = [], [], []
    for line_id, item_key, expected, candidates in rows:
        lines.append({"line_id": line_id, "item_name": by_key[item_key]["item_name_ko"]})
        truths.append({"line_id": line_id, "item_key": item_key, "expected_factor": expected, "error_type": ""})
        results.append(result(*candidates, judgment="matched" if candidates else "none"))
    output = evaluate_b1(lines, truths, results)
    assert output["strict_top3"]["hits"] == 2
    assert output["allowed_top3"]["hits"] == 3
    assert output["allowed_only_rows"] == 1
    aluminum = output["allowed_only_factor_error_by_family"]["aluminum"]["allowed_only_error"]
    expected_diff = abs(.484981239 - float(by_key["aluminum"]["factor_kgco2e"])) / float(by_key["aluminum"]["factor_kgco2e"])
    assert aluminum["mean"] == expected_diff
    assert output["allowed_top3"]["threshold"] == .85
    assert output["allowed_top3"]["status"] == "fail"
    passing = evaluate_b1(
        [lines[1], lines[3]], [truths[1], truths[3]], [results[1], results[3]],
    )
    assert passing["allowed_top3"]["status"] == "pass"
    assert "status" not in passing["strict_top3"]


def test_rule_list_miss_fails_and_lists_all_six_out_of_list_items():
    catalog = list(csv.DictReader(CATALOG.open(encoding="utf-8", newline="")))
    rule = next(row for row in catalog if row["rule_list"] == "1")
    out_item = next(row for row in catalog if row["out_of_list_test"] == "1")
    lines = [{"line_id": "1", "item_name": rule["name_variants"].split("|")[0]},
             {"line_id": "2", "item_name": out_item["name_variants"].split("|")[0]},
             {"line_id": "3", "item_name": "아르곤"}]
    truths = [{"line_id": "1", "item_key": rule["item_key"], "expected_factor": "none", "error_type": ""},
              {"line_id": "2", "item_key": out_item["item_key"], "expected_factor": "none", "error_type": ""},
              {"line_id": "3", "item_key": "argon", "expected_factor": "keiti_2021:아르곤", "error_type": ""}]
    results = [result(candidate("keiti_2021", "아르곤")), result(judgment="none", path="confidence"), result(judgment="none", path="confidence")]
    output = evaluate_b1(lines, truths, results)
    assert output["no_factor"]["rule_list_recall"]["status"] == "fail"
    assert output["no_factor"]["rule_list_recall"]["misses"][0]["notation"] == lines[0]["item_name"]
    assert len(output["no_factor"]["out_of_list_item_counts"]) == 6
    assert set(output["no_factor"]["out_of_list_item_counts"][out_item["item_key"]]) == {"item_name", "none", "n"}
    assert output["no_factor"]["false_none_count"] == 1


def test_material_family_allowlist_is_pinned():
    path = Path(__file__).resolve().parents[1] / "app" / "matching" / "material_families.csv"
    normalized = path.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(normalized).hexdigest().startswith("657d522487d9bc3f")
