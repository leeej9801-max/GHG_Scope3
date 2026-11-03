"""Tables for the disclosure preparer's export package."""

from collections import Counter, defaultdict

from app.export.quality_table import explanation_text, improvement_list, quality_table

SHEET_NAMES = {"summary": "요약", "required": "필수보고항목", "methods": "방법별",
               "quality": "품질등급표", "explanation": "설명문초안", "improvement": "개선목록",
               "lines": "행명세", "evidence": "증빙이력", "checks": "점검결과",
               "recalc": "재계산입력", "confirmation": "확정기록", "supplier": "공급사요청목록",
               "unresolved": "미결행", "upgrade": "상향경로"}
SHEET_NAMES["excluded"] = "제외오류"


def build_report(data, _grouped=False):
    if not _grouped:
        from copy import copy
        sheets = {}
        for category in ('cat1', 'cat2', 'cat4', 'cat5', 'cat6'):
            rows = [r for r in data.rows if (r.get('classification') or {}).get('category', 'cat1') == category]
            if not rows and (data.rows or category == 'cat2'):
                continue
            part = copy(data)
            part.rows, part.batch = rows, {**data.batch, 'category': category}
            for name, values in build_report(part, True).items():
                for value in values:
                    if '알림' not in value:
                        value['카테고리'] = category
                target = sheets.setdefault(name, [])
                target.extend(v for v in values if '알림' not in v or not any('알림' in x for x in target))
        return sheets
    batch, rows = data.batch, data.rows
    kg_total = sum(float(row["kgco2e"]) for row in rows if row.get("kgco2e") is not None)
    calc_rows = [row for row in rows if row.get("method") and row.get("kgco2e") is not None]
    method_counts = Counter(row["method"] for row in calc_rows)
    supplier_kg = sum(float(row["kgco2e"]) for row in calc_rows if row["method"] in {"supplier_specific", "hybrid"})
    supplier_share = supplier_kg / kg_total * 100 if kg_total else None
    table = quality_table(calc_rows)
    methods = []
    for method in sorted(method_counts):
        selected = [row for row in calc_rows if row["method"] == method]
        methods.append({"방법": method, "행 수": len(selected), "배출량 (kgCO2e)": sum(float(x["kgco2e"]) for x in selected),
                        "배출량 (tCO2e)": sum(float(x["kgco2e"]) for x in selected) / 1000,
                        "행 비율 (%)": len(selected) / len(calc_rows) * 100 if calc_rows else None})
    source_groups = defaultdict(lambda: {"count": 0, "kg": 0.0})
    for row in calc_rows:
        key = (row.get("factor_source") or "정보 필요", row.get("factor_version") or "정보 필요")
        source_groups[key]["count"] += 1
        source_groups[key]["kg"] += float(row["kgco2e"])
    source_summary = [{"출처": source, "버전": version, "행 수": v["count"], "배출량 (kgCO2e)": v["kg"]}
                      for (source, version), v in sorted(source_groups.items())]
    assumptions = Counter(str(value) for row in calc_rows
                          for value in ((row.get("assumptions") or {}).get("assumptions") or []))
    explanations = explanation_text(table, method_counts, round(supplier_share, 1) if supplier_share is not None else None,
                                   str(batch["category"]))
    required = [
        {"항목": 1, "내용": "범위 밖(입력으로 받음)", "값": "", "근거/비고": ""},
        {"항목": 2, "내용": "카테고리별 Scope3 총배출", "값": kg_total / 1000, "근거/비고": "저장된 행별 kgCO2e 합 ÷ 1000 (tCO2e)"},
        {"항목": 3, "내용": "6대 가스 합계", "값": "정보 필요", "근거/비고": "저장된 계수는 CO2e 단일 값이라 가스별 분리 불가"},
        {"항목": 4, "내용": "포함한 카테고리·활동", "값": f"{batch['category']}, {len(rows)}행", "근거/비고": "이 배치에 포함된 행"},
        {"항목": 5, "내용": "제외한 카테고리·활동과 사유", "값": "정보 필요", "근거/비고": "사용자 입력 칸; excluded_error 행은 점검결과 시트 참조"},
        {"항목": 6, "내용": "범위 밖(입력으로 받음)", "값": "", "근거/비고": ""},
        {"항목": 7, "내용": "생물기원 CO2", "값": "정보 필요", "근거/비고": "행별 생물기원 구분 정보 없음"},
        {"항목": 8, "내용": "데이터 유형·출처와 품질 설명", "값": "품질등급표·설명문초안 시트", "근거/비고": source_summary},
        {"항목": 9, "내용": "방법론·할당·가정", "값": methods, "근거/비고": [{"가정": k, "빈도": v} for k, v in sorted(assumptions.items())]},
        {"항목": 10, "내용": "공급사 데이터로 계산한 배출 비율", "값": supplier_share, "근거/비고": "supplier_specific + hybrid 배출량 ÷ 전체 배출량 (%)"},
    ]
    last_error = {e["line_id"]: e["payload"]["error"] for e in data.evidence if e["kind"] == "calc" and "error" in (e["payload"] or {})}
    summary = [{"배치": batch["id"], "카테고리": batch["category"], "보고 연도": batch["report_year"],
                "확정 상태": "확정" if batch["confirmed"] else "미확정", "확정자": batch["confirmed_by"],
                "확정 시각": batch["confirmed_at"], "범위 해시": batch["scope_hash"]}]
    summary[0].update({'행 수': len(rows), '배출량 (kgCO2e)': kg_total,
                       '계산 행 수': len(calc_rows), '검토 완료': sum(r.get('status') == 'reviewed' for r in rows),
                       '미결 행 수': sum(r.get('status') != 'reviewed' for r in rows),
                       '범위': '해당 구매 배치의 Cat.1·2·4·5·6 지원범위. 연간 전사 Scope3·외부 검증 완료를 뜻하지 않음'})
    warning_count = sum(bool((row.get("classification") or {}).get("warnings")) for row in rows)
    summary[0]["분류 상태"] = f"운송비 부담자 정보 필요 {warning_count}행" if warning_count else ""
    sheets = {SHEET_NAMES["summary"]: summary, SHEET_NAMES["required"]: required,
            SHEET_NAMES["methods"]: list(methods), SHEET_NAMES["quality"]: [
                {"품질 칸": d, "등급": g, "행 수": table["cells"][d][g]["count"], "비율": table["cells"][d][g]["ratio"]}
                for d in table["dimensions"] for g in table["grades"]],
            SHEET_NAMES["explanation"]: [{"설명문 초안": explanations}],
            SHEET_NAMES["improvement"]: improvement_list(rows),
            SHEET_NAMES["excluded"]: [{"행 ID": row["id"], "품목": row["item_name"], "사유": last_error.get(row["id"], "정보 필요")}
                                      for row in rows if row.get("status") == "excluded_error"]}
    if not batch["confirmed"]:
        for sheet_rows in sheets.values():
            sheet_rows.insert(0, {"알림": "미확정: 확정 전 결과입니다"})
    from app.export.collect import classification_columns
    return classification_columns(sheets, data)
