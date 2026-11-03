"""Tables for purchasing and supplier follow-up."""

from app.escalation.path import upgrade_path
from app.escalation.priority import rank_suppliers, request_list
from app.export.package_report import SHEET_NAMES


def build_next(data, _grouped=False):
    if not _grouped:
        from copy import copy
        sheets = {}
        for category in ('cat1','cat2','cat4','cat5','cat6'):
            rows = [r for r in data.rows if (r.get('classification') or {}).get('category', 'cat1') == category]
            if not rows and (data.rows or category == 'cat2'):
                continue
            part = copy(data)
            part.rows = rows
            for name, values in build_next(part, True).items():
                for value in values:
                    if '알림' not in value:
                        value['카테고리'] = category
                target = sheets.setdefault(name, [])
                target.extend(v for v in values if '알림' not in v or not any('알림' in x for x in target))
        return sheets
    lines, suppliers = [], {}
    for row in data.rows:
        supplier_id = str(row.get("supplier") or "")
        method = row.get("method") or "none"
        assumptions = row.get("assumptions") or {}
        lines.append({"line_id": str(row["id"]), "supplier_id": supplier_id, 'category': (row.get('classification') or {}).get('category'),
                      "amount_krw": float(row["amount"] or 0), "current_estimate_kg": float(row["kgco2e"] or 0),
                      "current_method": method, "hybrid_complete": bool(assumptions.get("complete")),
                      "has_domestic_factor": row.get("factor_source") not in (None, ""),
                      "has_quantity": row.get("quantity") not in (None, ""), "rule_list_group": None})
        if supplier_id:
            suppliers[supplier_id] = {"supplier_id": supplier_id, "responded": int(bool(row["supplier_input"]))}
    requests = request_list(lines, list(suppliers.values()), top_n=len(suppliers))
    scores = {rank.supplier_id: rank.score for rank in rank_suppliers(lines, list(suppliers.values()))}
    request_rows = [{"공급사": item.supplier_id, "점수": scores[item.supplier_id], "요청 데이터": item.needs,
                     "다음 방법": item.next_methods, "행 수": item.target_line_count} for item in requests]
    unresolved = [{"행 ID": row["id"], "품목": row["item_name"], "공급사": row.get("supplier"),
                   "상태": row["status"], "사유": row.get("form_text") or row.get("naics_code"),
                   "해소 방법": {"needs_form": "형태 선택", "needs_naics": "업종 선택",
                                 "needs_review": "검토", "excluded_error": "예외 승인"}.get(row["status"])}
                 for row in data.rows if row["status"] != "reviewed"]
    upgrades = []
    for row in data.rows:
        path = upgrade_path({"current_method": row.get("method") or "none", 'item_name': row.get('item_name'),
                             'category': (row.get('classification') or {}).get('category'),
                             "hybrid_complete": bool((row.get("assumptions") or {}).get("complete")),
                             "has_domestic_factor": row.get("factor_source") not in (None, ""),
                             "has_quantity": row.get("quantity") not in (None, "")})
        upgrades.append({"행 ID": row["id"], "현재 방법": row.get("method"), "다음 방법": path.next_method,
                         "필요 데이터": path.needs, "담당": path.who, "설명": path.note})
    sheets = {SHEET_NAMES["supplier"]: request_rows, SHEET_NAMES["unresolved"]: unresolved,
              SHEET_NAMES["upgrade"]: upgrades}
    if not data.batch["confirmed"]:
        for sheet_rows in sheets.values():
            sheet_rows.insert(0, {"알림": "미확정: 확정 전 결과입니다"})
    from app.export.collect import classification_columns
    return classification_columns(sheets, data)
