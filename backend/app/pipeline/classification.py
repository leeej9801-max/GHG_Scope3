"""Supplier classification inputs; values match the frozen E4 cases."""
from app.pipeline import review


def list_transport(conn, batch_id):
    if not conn.execute("SELECT 1 FROM import_batch WHERE id=%s", (batch_id,)).fetchone():
        raise ValueError("배치를 찾을 수 없습니다")
    rows = conn.execute(
        "SELECT DISTINCT p.supplier,COALESCE(t.transport_party,''),COALESCE(t.cost_payer,'') "
        "FROM purchase_line p JOIN import_batch b ON b.id=p.batch_id "
        "LEFT JOIN supplier_transport t ON t.report_year=b.report_year AND t.supplier_id=p.supplier "
        "WHERE p.batch_id=%s AND p.supplier IS NOT NULL ORDER BY p.supplier", (batch_id,))
    return [dict(zip(("supplier_id", "transport_party", "cost_payer"), row)) for row in rows]


def save_transport(conn, batch_id, suppliers):
    batch = conn.execute("SELECT report_year FROM import_batch WHERE id=%s", (batch_id,)).fetchone()
    if not batch:
        raise ValueError("배치를 찾을 수 없습니다")
    allowed = {row["supplier_id"] for row in list_transport(conn, batch_id)}
    for row in suppliers:
        if row["supplier_id"] not in allowed:
            raise ValueError("배치에 없는 협력사입니다")
        if row["transport_party"] not in {"", "own", "third"} or row["cost_payer"] not in {"", "self"}:
            raise ValueError("운송 주체 또는 부담자 값이 잘못되었습니다")
    changed_batches = set()
    for row in suppliers:
        changed = conn.execute(
            "INSERT INTO supplier_transport(report_year,supplier_id,transport_party,cost_payer) VALUES (%s,%s,%s,%s) "
            "ON CONFLICT(report_year,supplier_id) DO UPDATE SET transport_party=EXCLUDED.transport_party,cost_payer=EXCLUDED.cost_payer "
            "WHERE (supplier_transport.transport_party,supplier_transport.cost_payer) IS DISTINCT FROM "
            "(EXCLUDED.transport_party,EXCLUDED.cost_payer) RETURNING supplier_id",
            (batch[0], row["supplier_id"], row["transport_party"], row["cost_payer"])).fetchone()
        if not changed:
            continue
        lines = conn.execute(
            "SELECT p.id,p.batch_id FROM purchase_line p JOIN import_batch b ON b.id=p.batch_id "
            "WHERE b.report_year=%s AND p.supplier=%s", (batch[0], row["supplier_id"])).fetchall()
        for lid, bid in lines:
            conn.execute("UPDATE purchase_line SET classification=NULL WHERE id=%s", (lid,))
            review._invalidate_line(conn, lid, "needs_review")
            conn.execute("DELETE FROM match_candidate WHERE purchase_line_id=%s", (lid,))
            conn.execute("DELETE FROM evidence WHERE purchase_line_id=%s AND kind IN ('match','method','calc','finding')", (lid,))
            review._evidence(conn, lid, "transport_input", row)
            changed_batches.add(bid)
    for bid in changed_batches:
        conn.execute("UPDATE category_confirmation SET active=false,invalidated_at=now(),invalidated_reason='classification input changed' WHERE batch_id=%s AND active", (bid,))
    return {"batch_ids": sorted(changed_batches)}
