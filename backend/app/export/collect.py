"""Collect export inputs from the database without changing pipeline state."""

from dataclasses import dataclass
from typing import Any

from app.pipeline.confirm import line_hash


@dataclass
class BatchData:
    batch: dict[str, Any]
    rows: list[dict[str, Any]]
    evidence: list[dict[str, Any]]
    findings: list[dict[str, Any]]
    acknowledgements: list[dict[str, Any]]
    confirmations: list[dict[str, Any]]


def collect_batch(conn, batch_id: int) -> BatchData | None:
    batch_row = conn.execute(
        "SELECT id,category,report_year,source_name,created_at FROM import_batch WHERE id=%s", (batch_id,)
    ).fetchone()
    if batch_row is None:
        return None
    batch = dict(zip(("id", "category", "report_year", "source_name", "created_at"), batch_row))
    raw_rows = conn.execute(
        "SELECT p.id,p.line_ref,p.item_name,p.quantity,p.unit,p.amount,p.currency,p.supplier,p.period,"
        "r.status,r.selected_factor_id,r.form_text,r.naics_code,r.reviewed_by,r.reviewed_at,"
        "c.method,c.activity_value,c.activity_unit,c.kgco2e,c.dqi,c.assumptions,c.factor_id,"
        "COALESCE(f.name,sf.title,pcf.payload->>'name'),COALESCE(f.source,sf.source,pcf.payload->>'source',CASE WHEN c.method='supplier_specific' THEN '공급사 입력' END),"
        "COALESCE(f.version,sf.version,pcf.payload->>'version'),COALESCE(f.unit,CASE WHEN c.method='spend_based' THEN 'USD' END,pcf.payload->>'unit'),"
        "COALESCE(f.kgco2e,sf.kgco2e_per_usd,(pcf.payload->>'kgco2e')::double precision),"
        "COALESCE(f.reference_year,sf.usd_year,CASE WHEN pcf.payload->>'reference_year' ~ '^[0-9]{4}$' THEN (pcf.payload->>'reference_year')::integer END),f.geography,"
        "mc.judgment,mc.path,mc.confidence,mc.candidates,mr.reason,mr.recorded_by,mr.recorded_at,mr.source "
        "FROM purchase_line p JOIN line_review r ON r.purchase_line_id=p.id "
        "LEFT JOIN LATERAL (SELECT * FROM calc_line WHERE purchase_line_id=p.id ORDER BY id DESC LIMIT 1) c ON true "
        "LEFT JOIN factor f ON f.id=COALESCE(c.factor_id,r.selected_factor_id) AND (c.method IN ('average_data','distance_based') OR c.method IS NULL) "
        "LEFT JOIN LATERAL (SELECT source,version,title,kgco2e_per_usd,usd_year FROM spend_factor WHERE naics_code=r.naics_code ORDER BY id DESC LIMIT 1) sf ON c.method='spend_based' "
        "LEFT JOIN LATERAL (SELECT payload FROM line_input WHERE purchase_line_id=p.id AND kind='pcf') pcf ON c.method='supplier_specific' "
        "LEFT JOIN LATERAL (SELECT payload->>'judgment' judgment,payload->>'path' path,payload->>'confidence' confidence,payload->'candidates' candidates FROM evidence WHERE purchase_line_id=p.id AND kind='match' ORDER BY id DESC LIMIT 1) mc ON true "
        "LEFT JOIN supplier_missing_reason mr ON mr.supplier_id=p.supplier AND mr.report_year=%s "
        "WHERE p.batch_id=%s ORDER BY p.id", (batch["report_year"], batch_id)
    ).fetchall()
    fields = ("id", "line_ref", "item_name", "quantity", "unit", "amount", "currency", "supplier", "period",
              "status", "selected_factor_id", "form_text", "naics_code", "reviewed_by", "reviewed_at",
              "method", "activity_value", "activity_unit", "kgco2e", "dqi", "assumptions", "factor_id",
              "factor_name", "factor_source", "factor_version", "factor_unit", "factor_kgco2e",
              "factor_reference_year", "factor_geography", "match_judgment", "match_path", "match_confidence", "match_candidates",
              "missing_reason", "missing_reason_by", "missing_reason_at", "missing_reason_source")
    rows = [dict(zip(fields, row)) for row in raw_rows]
    line_ids = [row["id"] for row in rows]
    for row in rows:
        row["supplier_input"] = bool(conn.execute(
            "SELECT 1 FROM line_input WHERE purchase_line_id=%s AND kind IN ('pcf','hybrid') LIMIT 1", (row["id"],)
        ).fetchone())
        row["line_hash"] = line_hash(conn, row["id"])
        travel = (row.get("assumptions") or {}).get("inputs") or {}
        if travel.get("kind") and travel.get("rf_applied"):
            row["factor_kgco2e"] = travel["factor"]  # 항공 RF 포함 계수를 실제 적용했으므로 재계산 계수값을 맞춘다
        row["classification"] = conn.execute("SELECT classification FROM purchase_line WHERE id=%s", (row["id"],)).fetchone()[0]
    if line_ids:
        evidence = [dict(zip(("id", "line_id", "kind", "created_at", "payload"), r)) for r in conn.execute(
            "SELECT id,purchase_line_id,kind,created_at,payload FROM evidence WHERE purchase_line_id=ANY(%s) ORDER BY id", (line_ids,)
        )]
        acknowledgements = [dict(zip(("line_id", "rule_id", "reason", "acked_by", "acked_at"), r)) for r in conn.execute(
            "SELECT purchase_line_id,rule_id,reason,acked_by,acked_at FROM line_ack WHERE purchase_line_id=ANY(%s) ORDER BY purchase_line_id,rule_id", (line_ids,)
        )]
    else:
        evidence, acknowledgements = [], []
    findings = [e for e in evidence if e["kind"] == "finding"]
    confirmation_rows = conn.execute(
        "SELECT id,confirmed_by,confirmed_at,scope_hash,line_hashes,active,invalidated_at,invalidated_reason "
        "FROM category_confirmation WHERE batch_id=%s ORDER BY id", (batch_id,)
    ).fetchall()
    confirmations = []
    current_hashes = {str(row["id"]): row["line_hash"] for row in rows}
    for result in confirmation_rows:
        saved = result[4] or {}
        changed = sorted(int(k) for k in set(saved) | set(current_hashes) if saved.get(k) != current_hashes.get(k))
        confirmations.append(dict(zip(("id", "confirmed_by", "confirmed_at", "scope_hash", "line_hashes",
                                       "active", "invalidated_at", "invalidated_reason"), result))
                             | {"changed_line_ids": changed,
                                "confirmed": bool(result[5] and not changed)})
    batch["confirmed"] = bool(confirmations and confirmations[-1]["confirmed"])
    batch["confirmed_by"] = confirmations[-1]["confirmed_by"] if batch["confirmed"] else None
    batch["confirmed_at"] = confirmations[-1]["confirmed_at"] if batch["confirmed"] else None
    batch["scope_hash"] = confirmations[-1]["scope_hash"] if batch["confirmed"] else None
    batch["changed_line_ids"] = confirmations[-1]["changed_line_ids"] if confirmations else []
    return BatchData(batch, rows, evidence, findings, acknowledgements, confirmations)


def classification_columns(sheets, data):
    from app.classification import status_text
    by_id = {str(row["id"]): row.get("classification") for row in data.rows}
    for rows in sheets.values():
        for row in rows:
            key = str(row.get("행 ID"))
            if key in by_id:
                result = by_id[key]
                row["분류 상태"] = status_text(result)
                row['카테고리'] = (result or {}).get('category', 'cat1')
                if result and result.get("manual"):
                    manual = result["manual"]
                    row.update({"분류 수정자": manual["modified_by"], "분류 수정 시각": manual["modified_at"],
                                "분류 수정 사유": manual["reason"]})
    return sheets
