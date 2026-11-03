"""Tables for independent verification and sample recalculation."""

import json

from app.export.package_report import SHEET_NAMES


def build_verifier(data):
    details, recalc = [], []
    for row in data.rows:
        details.append({"행 ID": row["id"], "원본 행": row["line_ref"], "품목": row["item_name"], "수량": row["quantity"],
                        "단위": row["unit"], "금액": row["amount"], "통화": row["currency"], "공급사": row["supplier"],
                        "매칭 판정": row["match_judgment"], "매칭 경로": row["match_path"], "신뢰도": row["match_confidence"],
                        "1순위 후보": (row["match_candidates"] or [{}])[0].get("name") if row.get("match_candidates") else None,
                        "계수 출처": row["factor_source"], "계수 버전": row["factor_version"], "계수명": row["factor_name"],
                        "계수 단위": row["factor_unit"], "계수값": row["factor_kgco2e"], "계수 기준연도": row["factor_reference_year"],
                        "방법": row["method"], "활동량": row["activity_value"], "활동 단위": row["activity_unit"],
                        "kgCO2e": row["kgco2e"], "계산식": (row.get("assumptions") or {}).get("formula"),
                        **{f"DQI {dimension}": (row.get("dqi") or {}).get(dimension, {}).get("grade")
                           for dimension in ("시간", "지리", "기술", "완전성", "신뢰성")},
                        "출장 구분": ((row.get("assumptions") or {}).get("inputs") or {}).get("kind"),
                        "RF 요청": ((row.get("assumptions") or {}).get("inputs") or {}).get("rf_requested"),
                        "RF 적용": ((row.get("assumptions") or {}).get("inputs") or {}).get("rf_applied"),
                        "RF 비고": ((row.get("assumptions") or {}).get("inputs") or {}).get("rf_reason"),
                        "상태": row["status"], "검토자": row["reviewed_by"], "검토 시각": row["reviewed_at"], "입력 해시": row["line_hash"],
                        "미제출 사유": row.get("missing_reason"), "사유 기록자": row.get("missing_reason_by"),
                        "사유 기록 시각": row.get("missing_reason_at"), "사유 출처": row.get("missing_reason_source")})
        assumptions = row.get("assumptions") or {}
        inputs = assumptions.get("inputs") or {}
        distance = row.get("method") == "distance_based" or "treatment" in inputs or inputs.get("kind") == "hotel"
        quantity, unit = (row["activity_value"], row["activity_unit"]) if distance else (row["quantity"], row["unit"])
        formula_ready = row.get("method") in {"average_data", "supplier_specific", "distance_based"} and quantity is not None and row.get("factor_kgco2e") is not None
        recalc.append({"행 ID": row["id"], "수량": quantity if formula_ready else None,
                       "단위": unit if formula_ready else None,
                       "계수값": row["factor_kgco2e"] if formula_ready else None,
                       "계수단위": row["factor_unit"] if formula_ready else None,
                       "환율": inputs.get("fx_krw_per_usd"), "환율 출처": inputs.get("fx_source"),
                       "저장 결과 (kgCO2e)": row["kgco2e"] if formula_ready else None})
    evidence = [{"행 ID": row["line_id"], "종류": row["kind"], "시각": row["created_at"],
                 "payload": json.dumps(row["payload"], ensure_ascii=False, default=str, sort_keys=True)}
                for row in data.evidence]
    checks = [{"종류": "발견", "행 ID": row["line_id"], "규칙": row["payload"].get("rule_id"),
               "심각도": row["payload"].get("severity"), "메시지": row["payload"].get("message"), "사유": None, "승인자": None}
              for row in data.findings]
    checks.extend({"종류": "예외 승인", "행 ID": row["line_id"], "규칙": row["rule_id"], "심각도": None,
                   "메시지": None, "사유": row["reason"], "승인자": row["acked_by"]} for row in data.acknowledgements)
    confirmations = []
    for entry in data.confirmations:
        if entry["line_hashes"]:
            for line_id, digest in entry["line_hashes"].items():
                confirmations.append({"확정자": entry["confirmed_by"], "확정 시각": entry["confirmed_at"],
                                      "범위 해시": entry["scope_hash"], "행 ID": line_id, "행 해시": digest,
                                      "변경 여부": int(line_id) in entry["changed_line_ids"]})
    sheets = {SHEET_NAMES["lines"]: details, SHEET_NAMES["evidence"]: evidence,
              SHEET_NAMES["checks"]: checks, SHEET_NAMES["recalc"]: recalc,
              SHEET_NAMES["confirmation"]: confirmations}
    if not data.batch["confirmed"]:
        for sheet_rows in sheets.values():
            sheet_rows.insert(0, {"알림": "미확정: 확정 전 결과입니다"})
    from app.export.collect import classification_columns
    return classification_columns(sheets, data)
