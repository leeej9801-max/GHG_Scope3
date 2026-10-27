"""B1 and domestic-factor-absence evaluation against harness-only truth."""
import csv
import hashlib
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from app.evaluation.metrics import small_sample, wilson
from app.matching.match import normalize

FAMILIES = Path(__file__).resolve().parents[1] / "matching" / "material_families.csv"
CATALOG = Path(__file__).resolve().parents[1] / "synthetic" / "catalog.csv"


def _csv(path):
    with Path(path).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _rate(hits, total):
    p, low, high = wilson(hits, total)
    return {"hits": hits, "n": total, "rate": p, "wilson_95": [low, high], "small_sample": small_sample(total)}


def evaluate_b1(lines, truths, results, *, families_path=FAMILIES, catalog_path=CATALOG):
    truth_by_id = {str(row["line_id"]): row for row in truths}
    catalog = {row["item_key"]: row for row in _csv(catalog_path)}
    families = defaultdict(list)
    family_meta = defaultdict(list)
    factor_family = {}
    for row in _csv(families_path):
        key = f'{row["factor_source"]}:{row["factor_name"]}'
        families[row["family"]].append(key)
        family_meta[row["family"]].append(float(row["kgco2e"]))
        factor_family[key] = row["family"]
    family_bytes = Path(families_path).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(family_bytes).hexdigest().startswith("657d522487d9bc3f"), "고정 소재 목록 해시 변경"

    eligible, excluded, strict_hits, allowed_hits, top1 = [], 0, 0, 0, 0
    item_counts = defaultdict(lambda: [0, 0])
    family_diffs = defaultdict(list)
    allowed_only = 0
    for line, result in zip(lines, results):
        truth = truth_by_id[str(line["line_id"])]
        if truth["error_type"]:
            excluded += 1
            continue
        if truth["expected_factor"] == "none":
            continue
        eligible.append((line, truth, result))
        expected = truth["expected_factor"]
        candidates = result.candidates[:3]
        keys = [f'{candidate["source"]}:{candidate["name"]}' for candidate in candidates]
        strict = expected in keys
        key_entry = next((key for key, item in catalog.items() if f'{item["factor_source"]}:{item["factor_name"]}' == expected), None)
        family = factor_family.get(expected)
        allowed_keys = families.get(family, []) if family else []
        allowed = any(key in allowed_keys for key in keys) if allowed_keys else strict
        strict_hits += strict
        allowed_hits += allowed
        top1 += bool(keys and keys[0] == expected)
        allowed_only += bool(allowed and not strict)
        item_name = catalog.get(truth["item_key"], {}).get("item_name_ko", line["item_name"])
        item_counts[item_name][1] += 1
        item_counts[item_name][0] += int(allowed)
        if allowed and not strict:
            best = next((candidate for candidate, key in zip(candidates, keys) if key in allowed_keys), None)
            target = float(truth["expected_factor_kgco2e"]) if "expected_factor_kgco2e" in truth else None
            if target is None:
                # Recover the reference value from the immutable synthetic catalog.
                target = float(catalog[key_entry]["factor_kgco2e"].replace(",", ""))
            if best is not None and target:
                family_diffs[family].append(abs(float(best["kgco2e"]) - target) / target)

    strict_rate, allowed_rate = _rate(strict_hits, len(eligible)), _rate(allowed_hits, len(eligible))
    family_summary = {}
    for family in sorted(set(families) | set(family_diffs)):
        values = family_diffs[family]
        family_summary[family] = {
            "allowed_factor_count": len(families[family]),
            "factor_value_range_kgco2e": [min(family_meta[family]), max(family_meta[family])] if family_meta[family] else None,
            "allowed_only_error": {"n": len(values), "mean": sum(values) / len(values) if values else None,
                                   "median": median(values) if values else None,
                                   "max": max(values) if values else None, "small_sample": small_sample(len(values))},
        }

    no_factor_rows = [(line, truth, result) for line, truth, result in zip(lines, truths, results) if not truth["error_type"]]
    none_by_group = defaultdict(lambda: {"none": 0, "n": 0})
    rule_misses, false_none, no_factor_tp, predicted_none = [], [], 0, 0
    paths = Counter()
    for line, truth, result in no_factor_rows:
        item = catalog.get(truth["item_key"], {})
        if item.get("rule_list") == "1": group = "rule_list"
        elif item.get("out_of_list_test") == "1": group = "out_of_list_test"
        elif truth["expected_factor"] == "none": group = "other_no_factor"
        else: group = None
        if group:
            none_by_group[group]["n"] += 1
            none_by_group[group]["none"] += result.judgment == "none"
        paths[result.path] += 1
        if result.judgment == "none": predicted_none += 1
        if truth["expected_factor"] == "none":
            no_factor_tp += result.judgment == "none"
            if group == "rule_list" and result.judgment != "none":
                rule_misses.append({"item_name": line["item_name"], "notation": line["item_name"], "path": result.path})
        elif result.judgment == "none":
            false_none.append({"item_name": line["item_name"], "line_id": line["line_id"], "expected_factor": truth["expected_factor"]})

    rule = none_by_group["rule_list"]
    overall_actual = sum(truth["expected_factor"] == "none" for _, truth, _ in no_factor_rows)
    none_precision = _rate(no_factor_tp, predicted_none)
    none_recall = _rate(no_factor_tp, overall_actual)
    return {
        "eligible_factor_rows": len(eligible), "excluded_error_rows": excluded,
        "strict_top3": strict_rate, "allowed_top3": {**allowed_rate, "threshold": 0.85,
                                                        "status": "pass" if allowed_rate["rate"] is not None and allowed_rate["rate"] >= .85 else "fail"},
        "strict_top1": _rate(top1, len(eligible)), "allowed_only_rows": allowed_only,
        "allowed_only_factor_error_by_family": family_summary,
        "allowed_top3_by_item": {name: _rate(hits, n) for name, (hits, n) in sorted(item_counts.items())},
        "no_factor": {
            "rule_list_recall": {**_rate(rule["none"], rule["n"]), "threshold": 1.0,
                                 "status": "pass" if rule["n"] > 0 and rule["n"] == rule["none"] else "fail", "misses": rule_misses},
            "overall_recall": none_recall, "overall_precision": none_precision,
            "out_of_list_item_counts": {
                key: {"item_name": item["item_name_ko"],
                      "none": sum(result.judgment == "none" for _, truth, result in no_factor_rows if truth["item_key"] == key),
                      "n": sum(1 for _, truth, _ in no_factor_rows if truth["item_key"] == key)}
                for key, item in sorted(catalog.items()) if item.get("out_of_list_test") == "1"},
            "other_no_factor": _rate(none_by_group["other_no_factor"]["none"], none_by_group["other_no_factor"]["n"]),
            "judgment_path_counts": dict(paths), "false_none_count": len(false_none), "false_none_rows": false_none,
        },
    }
