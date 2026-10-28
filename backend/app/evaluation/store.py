"""Persist and retrieve evaluation reports without recalculating their metrics."""

from psycopg.types.json import Jsonb


def save_run(conn, report, label=None):
    if report.get("basis") != "합성 데이터 기준":
        raise ValueError("합성 데이터 기준 평가만 저장할 수 있습니다")
    return conn.execute(
        "INSERT INTO eval_run (label,seeds,b1_seeds,basis,report) VALUES (%s,%s,%s,%s,%s) RETURNING id",
        (label, report.get("seeds", []), report.get("b1_seeds", []), report["basis"], Jsonb(report)),
    ).fetchone()[0]


def _first(mapping):
    return next(iter(mapping.values()), None) if isinstance(mapping, dict) else None


def _summary(report):
    b1 = (_first(report.get("b1_by_seed")) or {}).get("b1", {})
    b1_summary = {}
    for key, name in (("allowed_top3", "b1_allowed_top3"), ("strict_top3", "b1_strict_top3")):
        value = b1.get(key)
        b1_summary[name] = None if value is None else {
            "rate": value.get("rate"), "n": value.get("n"), "wilson_95": value.get("wilson_95"),
            **({"pass": value.get("status") == "pass"} if key == "allowed_top3" else {}),
        }
    rule_recall = b1.get("no_factor", {}).get("rule_list_recall")
    b1_summary["none_rule_recall"] = None if rule_recall is None else {
        "rate": rule_recall.get("rate"), "n": rule_recall.get("n"), "pass": rule_recall.get("status") == "pass",
    }

    b5 = (_first(report.get("b5_by_seed")) or {}).get("error_detection")
    b5_summary = None if b5 is None else {
        kind: {"k": value.get("detected"), "n": value.get("n"), "rate": value.get("rate")}
        for kind, value in b5.items()
    }

    priority_summary = report.get("priority_seed_summary")
    priority = {}
    for scenario in ("a", "b"):
        value = (priority_summary or {}).get(scenario, {}).get("1")
        priority[scenario] = None if value is None else {
            "tool_net_error_mean": value.get("tool_net_error_distribution", {}).get("mean"),
            "spend_net_error_mean": value.get("spend_net_error_distribution", {}).get("mean"),
            "tool_win_seed_share": value.get("tool_lower_error_seed_share"),
        }
    if priority_summary is None:
        priority = None
    return {**b1_summary, "b5_detection": b5_summary, "priority_k1": priority}


def list_runs(conn):
    rows = conn.execute(
        "SELECT id,created_at,label,seeds,b1_seeds,basis,report FROM eval_run ORDER BY created_at DESC,id DESC"
    ).fetchall()
    return [
        {"id": row[0], "created_at": row[1], "label": row[2], "seeds": row[3], "b1_seeds": row[4],
         "basis": row[5], "summary": _summary(row[6])}
        for row in rows
    ]


def get_run(conn, run_id):
    row = conn.execute(
        "SELECT id,created_at,label,seeds,b1_seeds,basis,report FROM eval_run WHERE id=%s", (run_id,)
    ).fetchone()
    if row is None:
        return None
    return {"id": row[0], "created_at": row[1], "label": row[2], "seeds": row[3], "b1_seeds": row[4],
            "basis": row[5], "report": row[6]}
