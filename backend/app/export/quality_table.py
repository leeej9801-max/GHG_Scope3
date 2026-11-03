"""Build a simplified semiconductor-guidance quality table from stored DQI.

Grade ranges follow app.quality.dqi assumptions; this table is a simplified
format inspired by semiconductor guidance [reference 9], not a new scoring rule.
"""

from app.escalation.path import upgrade_path
from app.quality.dqi import DIMENSIONS, GRADES, aggregate_dqi

QUALITY_TABLE_SENTENCES = {
    "dimension": "{category}의 계산 {n}행 중 {dimension} 대표성이 '{grade}' 이상인 행은 {percent}%입니다.",
    "methods": "방법별 행 비율은 {distribution}입니다.",
    "supplier": "공급사 데이터로 계산한 배출 비율은 {share}%입니다.",
    "missing": "{dimensions} 정보는 정보 필요입니다.",
    "footer": "자동 생성 초안입니다. 보고 전 담당자가 검토해야 합니다.",
}


def quality_table(rows):
    aggregate = aggregate_dqi([row.get("dqi") or {} for row in rows])
    count = len(rows)
    return {"dimensions": list(DIMENSIONS), "grades": list(GRADES), "row_count": count,
            "cells": {dimension: {grade: {"count": sum(1 for row in rows
                     if (row.get("dqi") or {}).get(dimension, {}).get("grade", "정보 필요") == grade),
                     "ratio": aggregate[dimension][grade] if count else None}
                      for grade in GRADES} for dimension in DIMENSIONS}}


def explanation_text(table, method_counts, supplier_share, category="Cat.1"):
    n = table["row_count"]
    lines = []
    for dimension in DIMENSIONS:
        good = sum(table["cells"][dimension][g]["count"] for g in GRADES[:2])
        percent = round(100 * good / n, 1) if n else None
        lines.append(QUALITY_TABLE_SENTENCES["dimension"].format(category=category, n=n, dimension=dimension,
                                                                   grade="좋음", percent=percent if percent is not None else "정보 필요"))
    total = sum(method_counts.values())
    distribution = ", ".join(f"{method} {round(100 * count / total, 1)}%" for method, count in method_counts.items()) if total else "정보 필요"
    lines.append(QUALITY_TABLE_SENTENCES["methods"].format(distribution=distribution))
    lines.append(QUALITY_TABLE_SENTENCES["supplier"].format(share=supplier_share if supplier_share is not None else "정보 필요"))
    missing = [d for d in ("완전성", "신뢰성") if table["cells"][d]["정보 필요"]["count"]]
    if missing:
        lines.append(QUALITY_TABLE_SENTENCES["missing"].format(dimensions="·".join(missing)))
    lines.append(QUALITY_TABLE_SENTENCES["footer"])
    return "\n".join(lines)


def improvement_list(rows):
    result = []
    for row in rows:
        bad = [{"dimension": dimension, "reason": value.get("reason", "")}
               for dimension, value in (row.get("dqi") or {}).items() if value.get("grade") == "나쁨"]
        if bad:
            path = upgrade_path({"current_method": row.get("method") or "none",
                                 'category': (row.get('classification') or {}).get('category'), 'item_name': row.get('item_name'),
                                 "hybrid_complete": bool((row.get("assumptions") or {}).get("complete")),
                                 "has_domestic_factor": row.get("factor_source") not in (None, ""),
                                 "has_quantity": row.get("quantity") not in (None, "")})
            result.append({"행 ID": row["id"], "품질 칸": ", ".join(x["dimension"] for x in bad),
                           "사유": "; ".join(x["reason"] for x in bad), "다음 방법": path.next_method,
                           "필요 데이터": ", ".join(path.needs)})
    return result
