"""Compare supplier support order with purchase-spend order."""
from collections import defaultdict

from app.evaluation.metrics import describe
from app.escalation.priority import rank_by_spend, rank_suppliers
from app.methods.calc import calc_average_data


def _number(value):
    return float(value) if value not in (None, "") else None


def evaluate_priority(lines, truths, results, suppliers):
    truth_by_id = {str(row["line_id"]): row for row in truths}
    prepared, source_lines = [], []
    for line, result in zip(lines, results):
        truth = truth_by_id[str(line["line_id"])]
        if truth["error_type"]:
            continue
        if result.judgment == "matched" and result.candidates:
            candidate = result.candidates[0]
            quantity = _number(line.get("quantity"))
            if quantity is None:
                continue
            estimate = calc_average_data(quantity, str(line["unit"]), float(candidate["kgco2e"]), str(candidate["unit"])).kgco2e
            method = "average_data"
        else:
            estimate = float(truth["spend_estimate_kg"])
            method = "spend_based"
        prepared.append({"line_id": str(line["line_id"]), "supplier_id": str(line["supplier_id"]),
                         "amount_krw": float(line["amount"]), "current_estimate_kg": estimate,
                         "current_method": method, "hybrid_complete": False,
                         "has_domestic_factor": result.judgment == "matched",
                         "has_quantity": _number(line.get("quantity")) is not None,
                         "rule_list_group": result.rule_group})
        source_lines.append((line, truth))

    supplier_rows = [{**row, "supplier_id": str(row["supplier_id"]), "responded": int(row["responded"])} for row in suppliers]
    eligible = [row["supplier_id"] for row in supplier_rows if row["responded"] == 0]
    tool_order = [rank.supplier_id for rank in rank_suppliers(prepared, supplier_rows, eligible)]
    spend_order = [rank.supplier_id for rank in rank_by_spend(prepared, supplier_rows, eligible)]
    response_by_id = {row["supplier_id"]: row["responded"] for row in supplier_rows}
    rows = []
    for (line, truth), modeled in zip(source_lines, prepared):
        rows.append({"supplier_id": modeled["supplier_id"], "estimate": modeled["current_estimate_kg"],
                     "amount": modeled["amount_krw"], "responded": response_by_id[modeled["supplier_id"]],
                     "truth_a": float(truth["true_kg_a"]), "truth_b": float(truth["true_kg_b"])})

    def score(order, k, scenario):
        supported = set(order[:k])
        truth_key = "truth_" + scenario
        estimate_total, truth_total, row_error = 0.0, 0.0, 0.0
        for row in rows:
            true = row[truth_key]
            estimate = true if row["responded"] or row["supplier_id"] in supported else row["estimate"]
            estimate_total += estimate
            truth_total += true
            row_error += abs(estimate - true)
        return {"net_error_rate": abs(estimate_total - truth_total) / truth_total if truth_total else None,
                "row_absolute_error_rate": row_error / truth_total if truth_total else None}

    scenarios = {}
    for scenario in ("a", "b"):
        curves = []
        for k in range(1, len(eligible) + 1):
            tool, spend = score(tool_order, k, scenario), score(spend_order, k, scenario)
            curves.append({"k": k, "tool": tool, "spend_baseline": spend,
                           "tool_lower_net_error": tool["net_error_rate"] < spend["net_error_rate"]})
        scenarios[scenario] = {"k_curve": curves, "tool_order": tool_order, "spend_order": spend_order,
                               }
    return {"eligible_unresponded_supplier_count": len(eligible), "valid_line_count": len(rows),
            "assumptions": ["응답 공급사 행은 진짜 값", "지원받은 공급사 행은 지원 후 진짜 값", "오류가 심긴 행 제외"],
            "scenarios": scenarios}


def summarize_seeds(seed_results):
    """Pool seed-level net error distributions and tool win fraction for each k."""
    out = {}
    for scenario in ("a", "b"):
        by_k = defaultdict(lambda: {"tool": [], "spend": [], "tool_absolute": [], "spend_absolute": [], "wins": []})
        for result in seed_results:
            for row in result["scenarios"][scenario]["k_curve"]:
                bucket = by_k[row["k"]]
                bucket["tool"].append(row["tool"]["net_error_rate"])
                bucket["spend"].append(row["spend_baseline"]["net_error_rate"])
                bucket["tool_absolute"].append(row["tool"]["row_absolute_error_rate"])
                bucket["spend_absolute"].append(row["spend_baseline"]["row_absolute_error_rate"])
                bucket["wins"].append(row["tool_lower_net_error"])
        out[scenario] = {str(k): {"tool_net_error_distribution": describe(values["tool"]),
                                  "spend_net_error_distribution": describe(values["spend"]),
                                  "tool_row_absolute_error_distribution": describe(values["tool_absolute"]),
                                  "spend_row_absolute_error_distribution": describe(values["spend_absolute"]),
                                  "tool_lower_error_seed_share": sum(values["wins"]) / len(values["wins"]) if values["wins"] else None,
                                  "seed_count": len(values["wins"]), "small_sample": len(values["wins"]) < 10}
                         for k, values in sorted(by_k.items())}
    return out
