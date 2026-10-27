"""B5 detection evaluation, with duplicate errors judged as source/duplicate pairs."""
import re
from collections import Counter, defaultdict

from app.evaluation.metrics import small_sample, wilson
from app.matching.match import normalize
from app.quality.rules import run_rules, summarize_rules

ERROR_RULE = {
    "missing_quantity": "Q01_missing_quantity", "period_out_of_year": "Q02_period_out_of_year",
    "duplicate_line": "Q03_duplicate_line", "supplier_name_variant": "Q04_supplier_name_variant",
    "unit_mass_swap": "Q05_unit_price_outlier", "currency_mix": "Q05_unit_price_outlier",
}


def make_group_key(line, result):
    """Mirror the pipeline grouping plan: matched canonical factor name, otherwise normalized label."""
    if result.judgment == "matched" and result.candidates:
        return normalize(result.candidates[0]["name"])
    return normalize(line.get("item_name", ""))


def evaluate_b5(lines, truths, match_results, *, report_year=2024):
    truth_by_id = {str(row["line_id"]): row for row in truths}
    context = {"report_year": report_year, "by_line_id": {}}
    for line, result in zip(lines, match_results):
        context["by_line_id"][str(line["line_id"])] = {"group_key": make_group_key(line, result)}
    findings = run_rules(lines, context)
    by_line = defaultdict(set)
    by_line_findings = defaultdict(list)
    for finding in findings:
        by_line[str(finding.line_id)].add(finding.rule_id)
        by_line_findings[str(finding.line_id)].append(finding)

    denominators, detections = Counter(), Counter()
    cross = defaultdict(Counter)
    for truth in truths:
        kind = truth["error_type"]
        if not kind:
            continue
        denominators[kind] += 1
        expected_rule = ERROR_RULE.get(kind)
        target_ids = {str(truth["line_id"])}
        if kind == "duplicate_line":
            source = re.search(r"\bline_\d+\b", truth.get("error_detail", ""))
            if source:
                target_ids.add(source.group())
        hit = False
        for line_id in target_ids:
            expected_findings = [item for item in by_line_findings[line_id] if item.rule_id == expected_rule]
            if kind == "currency_mix":
                hit |= any(item.evidence.get("suspicion") == "통화 의심" for item in expected_findings)
            elif kind == "unit_mass_swap":
                hit |= any(item.evidence.get("suspicion") == "수량 단위 의심" for item in expected_findings)
            else:
                hit |= bool(expected_findings)
        detections[kind] += hit
        for rule_id in set().union(*(by_line[line_id] for line_id in target_ids)):
            cross[kind][rule_id] += 1

    false_positives = {}
    clean_rows = [line for line in lines if not truth_by_id[str(line["line_id"])]["error_type"]]
    findings_by_rule = Counter(f.rule_id for f in findings if not truth_by_id[str(f.line_id)]["error_type"])
    for rule_id in sorted(set(ERROR_RULE.values())):
        count = findings_by_rule[rule_id]
        false_positives[rule_id] = {"findings": count, "clean_row_count": len(clean_rows),
                                    "rate_per_clean_row": count / len(clean_rows) if clean_rows else None,
                                    "small_sample": small_sample(len(clean_rows))}
    summary = summarize_rules(lines, context, findings)
    q05_skipped = summary["skipped_counts"].get("Q05_unit_price_outlier", 0)
    q05_error_skips = 0
    # A row was skipped when its grouping cohort had fewer than three usable price points.
    usable_groups = Counter()
    usable = {}
    for line in lines:
        try:
            price = float(line["amount"]) / float(line["quantity"])
            key = context["by_line_id"][str(line["line_id"])]["group_key"]
            valid = bool(key) and price > 0
        except (TypeError, ValueError, ZeroDivisionError, KeyError):
            valid, key = False, None
        usable[str(line["line_id"])] = (valid, key)
        if valid:
            usable_groups[key] += 1
    for line in lines:
        valid, key = usable[str(line["line_id"])]
        skipped = not valid or usable_groups[key] < 3
        if skipped and truth_by_id[str(line["line_id"])]["error_type"]:
            q05_error_skips += 1
    return {
        "error_detection": {kind: {"detected": detections[kind], "n": n,
                                    "rate": wilson(detections[kind], n)[0],
                                    "wilson_95": list(wilson(detections[kind], n)[1:]),
                                    "small_sample": small_sample(n)} for kind, n in sorted(denominators.items())},
        "false_positives": false_positives,
        "q05_skipped_rows": q05_skipped, "q05_skipped_error_rows": q05_error_skips,
        "cross_detection": {kind: dict(counts) for kind, counts in sorted(cross.items())},
        "unmeasured_rules": ["Q06_factor_scope_not_product", "Q07_unit_dimension", "Q08_factor_source_mixed"],
        "group_key_rule": "matched이면 1순위 계수명 정규화, none이면 품목명 정규화",
    }
