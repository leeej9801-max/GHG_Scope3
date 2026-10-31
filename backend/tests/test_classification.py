import csv

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from app.classification import arm_a, classify, decide
from app.evaluation.e4_category import load_cases
from app.api import routes, supplier_routes
from app.main import app
from app.matching.match import MatchResult
from app.pipeline import classification, confirm, review, run
from test_pipeline_db import pipeline_db


@pytest.mark.parametrize("fixed,expected", [("Y", "cat2"), ("N", "cat1"), ("", "undecided")])
def test_fixed_asset_domain_branches(fixed, expected):
    assert arm_a(dict(item="부품 구매", fixed_asset=fixed, transport_party="", cost_payer="")) == expected


@pytest.mark.parametrize("party,payer,expected", [
    ("own", "self", "scope12"), ("own", "", "scope12"),
    ("third", "self", "cat4"), ("third", "", "cat4"),
    ("", "self", "undecided"), ("", "", "undecided"),
])
def test_frozen_transport_field_branches(party, payer, expected):
    case = dict(item="화물 운송", fixed_asset="N", transport_party=party, cost_payer=payer)
    result = classify(case)
    assert result["category"] == expected
    assert result["inputs"] == case and result["keyword"] == "운송" and result["reason"]
    assert decide(case, "cat4") == expected


def test_app_preserves_frozen_e4_eval_results():
    cases = [c for c in load_cases() if c["split"] == "eval"]
    assert len(cases) == 15
    assert sum(arm_a(c) == c["expected"] for c in cases) == 15
    # T-27: S002 Cat.4 transport synonym / Cat.5 wastewater, no new performance claim.
    assert [c["id"] for c in cases if arm_a(c) != c["expected"]] == []


def purchases(conn, tmp_path, fixed=None):
    path = tmp_path / "purchases.csv"
    fields = ["line_id", "item_name", "quantity", "unit", "amount", "currency", "supplier_id", "period"]
    if fixed is not None:
        fields.append("fixed_asset")
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(fields)
        for n, item in enumerate(("부품 구매", "장비 구매", "화물 운송", "서버 구매")):
            writer.writerow([str(n), item, "2", "kg", "10", "KRW", f"S{n}", "2024-01"] + ([] if fixed is None else [fixed[n]]))
    return run.import_lines(conn, path, "cat1", 2024)


def test_upload_optional_column_and_validation(pipeline_db, tmp_path):
    conn, _ = pipeline_db
    old = purchases(conn, tmp_path)
    assert conn.execute("SELECT raw->>'fixed_asset' FROM purchase_line WHERE batch_id=%s", (old,)).fetchall() == [("",)] * 4
    new = purchases(conn, tmp_path, ["N", "Y", "N", ""])
    assert conn.execute("SELECT raw->>'fixed_asset' FROM purchase_line WHERE batch_id=%s ORDER BY id", (new,)).fetchall() == [("N",), ("Y",), ("N",), ("",)]
    before = conn.execute("SELECT count(*) FROM import_batch").fetchone()[0]
    with pytest.raises(ValueError, match="Y/N"):
        purchases(conn, tmp_path, ["N", "bad", "N", ""])
    assert conn.execute("SELECT count(*) FROM import_batch").fetchone()[0] == before


def test_transport_api_pipeline_exclusion_and_hash_invalidation(pipeline_db, tmp_path, monkeypatch):
    conn, _ = pipeline_db
    batch = purchases(conn, tmp_path, ["N", "Y", "N", ""])
    other = purchases(conn, tmp_path, ["N", "Y", "N", ""])
    def call(fn, *args, **kwargs):
        try:
            return fn(conn, *args, **kwargs)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
    monkeypatch.setattr(supplier_routes, "_call", call)
    monkeypatch.setattr(routes, "_call", call)
    client = TestClient(app)
    url = f"/batches/{batch}/supplier-transport"
    assert len(client.get(url).json()) == 4
    body = {"suppliers": [{"supplier_id": "S2", "transport_party": "third", "cost_payer": "self"}]}
    assert client.post(url, json=body).json() == {"batch_ids": [batch, other]}
    assert client.get(url).json()[2] == body["suppliers"][0]
    third_party_payer = {"suppliers": [{"supplier_id": "S2", "transport_party": "third", "cost_payer": "third"}]}
    assert client.post(url, json=third_party_payer).json() == {"batch_ids": [batch, other]}
    assert client.get(url).json()[2] == third_party_payer["suppliers"][0]
    invalid = {"suppliers": [{"supplier_id": "S2", "transport_party": "invalid"}]}
    assert client.post(url, json=invalid).status_code == 400
    assert client.get(url).json()[2] == third_party_payer["suppliers"][0]
    assert client.post(url, json={"suppliers": [{"supplier_id": "unknown"}]}).status_code == 400
    assert client.get("/batches/999999/supplier-transport").status_code == 400

    seen = []
    def match(item, **kwargs):
        seen.append(item)
        return MatchResult("none", "confidence")
    monkeypatch.setattr(run, "match_item", match)
    lids = [r[0] for r in conn.execute("SELECT id FROM purchase_line WHERE batch_id=%s ORDER BY id", (batch,))]
    conn.execute("INSERT INTO line_input(purchase_line_id,kind,payload) SELECT id,'pcf',%s FROM purchase_line WHERE batch_id=%s", (Jsonb({"kgco2e":3,"unit":"kg"}), batch))
    run.run_pipeline(conn, batch, object())
    assert seen == ["부품 구매"]
    assert conn.execute("SELECT purchase_line_id,kgco2e FROM calc_line").fetchall() == [(lids[0], 6.0)]
    rows = client.get(f"/batches/{batch}/lines").json()["lines"]
    assert [r["classification"]["category"] for r in rows] == ["cat1", "cat2", "cat4", "undecided"]
    assert rows[1]["status"] == "excluded_error"  # Cat.2 needs acquisition and suitability confirmation.
    assert rows[2]["status"] == "excluded_category"
    assert rows[3]["calculation"] is None
    review.input_supplier(conn, lids[1], "pcf", {"kgco2e":3,"unit":"kg"})
    assert conn.execute("SELECT status FROM line_review WHERE purchase_line_id=%s", (lids[1],)).fetchone() == ("needs_review",)
    with pytest.raises(ValueError, match="미계산"):
        review.mark_reviewed(conn, lids[1], "reviewer")

    before = confirm.line_hash(conn, lids[0])
    conn.execute("UPDATE purchase_line SET raw=jsonb_set(raw,'{fixed_asset}','\"Y\"') WHERE id=%s", (lids[0],))
    assert confirm.line_hash(conn, lids[0]) != before
    conn.execute("UPDATE purchase_line SET raw=jsonb_set(raw,'{fixed_asset}','\"N\"') WHERE id=%s", (lids[0],))
    conn.execute("INSERT INTO category_confirmation(batch_id,confirmed_by,scope_hash,line_hashes) VALUES (%s,'test','hash','{}')", (other,))
    result = classification.save_transport(conn, batch, [{"supplier_id":"S0","transport_party":"own","cost_payer":"self"}])
    assert result["batch_ids"] == [batch, other]
    assert conn.execute("SELECT active FROM category_confirmation WHERE batch_id=%s", (other,)).fetchone() == (False,)
    assert conn.execute("SELECT count(*) FROM calc_line").fetchone()[0] == 0
    run.run_pipeline(conn, batch, object())
    assert conn.execute("SELECT classification->>'category' FROM purchase_line WHERE id=%s", (lids[0],)).fetchone() == ("cat1",)
    assert conn.execute("SELECT count(*) FROM calc_line").fetchone()[0] == 1


def test_other_categories_do_not_block_cat1_confirmation(pipeline_db, tmp_path, monkeypatch):
    conn, _ = pipeline_db
    batch = purchases(conn, tmp_path, ["N", "Y", "N", "N"])
    classification.save_transport(conn, batch, [{"supplier_id":"S2","transport_party":"third","cost_payer":"self"}])
    monkeypatch.setattr(run, "match_item", lambda *a, **k: MatchResult("matched", "matched"))
    conn.execute("INSERT INTO line_input(purchase_line_id,kind,payload) SELECT id,'pcf',%s FROM purchase_line WHERE batch_id=%s", (Jsonb({"kgco2e":3,"unit":"kg"}), batch))
    run.run_pipeline(conn, batch, object())
    from app.pipeline.capital import save
    capital_id = conn.execute("SELECT id FROM purchase_line WHERE batch_id=%s AND classification->>'category'='cat2'", (batch,)).fetchone()[0]
    save(conn, capital_id, {'method':'supplier_specific','acquisition_year':2024,'user':'tester','boundary':'cradle_to_gate','source':'synthetic device product document'})
    run.run_pipeline(conn, batch, object())
    for lid, in conn.execute("SELECT p.id FROM purchase_line p JOIN line_review r ON r.purchase_line_id=p.id WHERE batch_id=%s AND status='needs_review'", (batch,)).fetchall():
        review.mark_reviewed(conn, lid, "reviewer")
    assert not any(confirm.blockers(conn, batch)["counts"].values())
    assert confirm.confirm_category(conn, batch, "approver")["confirmed"]
    assert confirm.check_confirmation(conn, batch)["confirmed"]
    assert classification.save_transport(conn, batch, [{"supplier_id":"S2","transport_party":"third","cost_payer":"self"}]) == {"batch_ids":[]}
    assert confirm.check_confirmation(conn, batch)["confirmed"]
    from app.export.collect import collect_batch
    data = collect_batch(conn, batch)
    assert data.batch["confirmed"]
    assert sum(row["kgco2e"] or 0 for row in data.rows) == 18
    assert sum(row["status"] == "excluded_category" for row in data.rows) == 1
