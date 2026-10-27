from types import SimpleNamespace

import pytest

from app.evaluation.priority_kpi import evaluate_priority, summarize_seeds


def test_priority_order_k1_k2_errors_and_responders():
    lines, truths, results = [], [], []
    specs = [
        ("a", 10, 100, 200, ""), ("b", 1000, 2, .2, ""),
        ("c", 1, 1, 1, ""), ("d", 1, 1, 1, ""), ("e", 1, 999, 10, ""),
        ("c", 10000, 100, 100, "duplicate_line"),
    ]
    for index, (supplier, amount, estimate, truth, error) in enumerate(specs, 1):
        line_id = f"line_{index:04d}"
        lines.append({"line_id": line_id, "supplier_id": supplier, "item_name": supplier, "quantity": "1", "unit": "kg", "amount": amount})
        truths.append({"line_id": line_id, "error_type": error, "spend_estimate_kg": estimate,
                       "true_kg_a": truth, "true_kg_b": truth})
        results.append(SimpleNamespace(judgment="none", candidates=[], rule_group="gas" if supplier == "a" else None))
    suppliers = [{"supplier_id": sid, "responded": int(sid == "e")} for sid in "abcde"]
    result = evaluate_priority(lines, truths, results, suppliers)
    scenario = result["scenarios"]["a"]["k_curve"]
    assert result["scenarios"]["a"]["tool_order"][0] == "a"
    assert result["scenarios"]["a"]["spend_order"][0] == "b"
    assert scenario[0]["tool"]["net_error_rate"] == pytest.approx(1.8 / 212.2)
    assert scenario[0]["spend_baseline"]["net_error_rate"] == pytest.approx(100 / 212.2)
    assert scenario[1]["tool"]["net_error_rate"] == 0
    assert result["valid_line_count"] == 5
    summary = summarize_seeds([result])
    assert summary["a"]["1"]["tool_lower_error_seed_share"] == 1
    assert summary["a"]["1"]["seed_count"] == 1
