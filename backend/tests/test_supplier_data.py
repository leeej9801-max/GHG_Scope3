import uuid
from io import BytesIO
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.types.json import Jsonb
from fastapi.testclient import TestClient

from app.db.connection import conninfo
from app.db.migrate import migrate
from app.pipeline import supplier
from app.pipeline.run import import_lines
from app.api import routes
from app.api import supplier_routes
from app.main import app


def test_data_row_shapes_and_validation():
    product,missing=supplier._parse_data({"supplier_id":"S","item_name":"Aluminium","pcf_kgco2e":"2.5","pcf_unit":"kg"})
    assert missing is None and product[0]["kind"]=="product" and product[0]["item_key"]=="aluminium"
    company,missing=supplier._parse_data({"supplier_id":"S","scope1_tco2e":"1","scope2_tco2e":"2","revenue":"3","revenue_currency":"KRW"})
    assert company[0]["kind"]=="company"
    assert supplier._parse_data({"supplier_id":"S","missing_reason":"미제출"})[1]==("S","미제출")
    for row in ({"supplier_id":"S"},{"supplier_id":"S","item_name":"x","pcf_kgco2e":"2"},
                {"supplier_id":"S","item_name":"x","pcf_kgco2e":"-1","pcf_unit":"kg"}):
        with pytest.raises(ValueError): supplier._parse_data(row)


def test_xlsx_template_has_two_sheets():
    from openpyxl import load_workbook
    book=load_workbook(BytesIO(supplier.template("xlsx")),read_only=True)
    assert book.sheetnames==["자료","투입 소재"]
    assert next(book["자료"].values)[0]=="협력사 번호"
    assert supplier.template("csv").startswith(b"\xef\xbb\xbf")


def test_purchase_xlsx_upload_uses_first_sheet_and_cleans_temp(monkeypatch):
    from openpyxl import Workbook
    book=Workbook(); sheet=book.active
    sheet.append(["line_id","item_name","quantity","unit","amount","currency","supplier_id","period","supplier_part_no"])
    sheet.append(["P-1","알루미늄 판재",10,"kg",20,"KRW","S-1","2024-01","PN-1"])
    buf=BytesIO();book.save(buf)
    monkeypatch.setattr(routes,"_call",lambda fn,*a,**kw:fn(object(),*a,**kw))
    original=routes.run.import_lines; seen={}
    def capture(conn,path,category,year):
        seen["path"]=path
        with open(path,encoding="utf-8-sig",newline="") as handle: seen["row"]=next(__import__("csv").DictReader(handle))
        return 7
    monkeypatch.setattr(routes.run,"import_lines",capture)
    response=TestClient(app).post("/batches/upload",data={"category":"cat1","report_year":"2024"},files={"file":("purchase.xlsx",buf.getvalue())})
    assert response.status_code==200 and response.json()=={"batch_id":7,"line_count":1}
    assert seen["row"]["supplier_part_no"]=="PN-1" and not Path(seen["path"]).exists()
    monkeypatch.setattr(routes.run,"import_lines",original)
    rejected=TestClient(app).post("/batches/upload",data={"category":"cat1","report_year":"2024"},files={"file":("purchase.xls",b"legacy")})
    assert rejected.status_code==400


@pytest.fixture
def supplier_db():
    try:
        base=conninfo()
        with psycopg.connect(base): pass
    except (RuntimeError,psycopg.OperationalError) as exc: pytest.skip(f"DB 연결 불가: {exc}")
    schema="supplier_"+uuid.uuid4().hex
    with psycopg.connect(base,autocommit=True) as admin: admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    dsn=make_conninfo(base,options=f"-csearch_path={schema},public")
    try:
        migrate(dsn)
        with psycopg.connect(dsn) as conn: yield conn
    finally:
        with psycopg.connect(base,autocommit=True) as admin: admin.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))


def _batch(conn, category="cat1"):
    path=Path(__file__).parent/"fixtures/supplier_purchases.csv"
    return import_lines(conn,path,category,2024)


def _line(conn,batch):
    return conn.execute("SELECT id FROM purchase_line WHERE batch_id=%s",(batch,)).fetchone()[0]


def _product(conn, *, sid="S-1", year=2024, part="PN-1", item="알루미늄 판재", pcf=2, uploaded_at=None):
    return conn.execute("INSERT INTO supplier_data(report_year,supplier_id,kind,part_no,item_name,item_key,pcf_kgco2e,pcf_unit,source_file,raw,uploaded_at) VALUES (%s,%s,'product',%s,%s,%s,%s,'kg','test','{}'::jsonb,COALESCE(%s,now())) RETURNING id",
        (year,sid,part,item,supplier.normalize(item),pcf,uploaded_at)).fetchone()[0]


def _company(conn, *, sid="S-1", year=2024, revenue_currency="KRW"):
    return conn.execute("INSERT INTO supplier_data(report_year,supplier_id,kind,scope1_tco2e,scope2_tco2e,revenue,revenue_currency,source_file,raw) VALUES (%s,%s,'company',1,2,100,%s,'test','{}'::jsonb) RETURNING id",(year,sid,revenue_currency)).fetchone()[0]


def _material(conn, *, part="PN-1", name="구리", factor=4, factor_unit="kg", product_unit="kg"):
    return conn.execute("INSERT INTO supplier_material(report_year,supplier_id,part_no,item_name,item_key,kind,name,qty_per_unit,qty_unit,product_unit,factor_kgco2e,factor_unit,source_file,raw) VALUES (2024,'S-1',%s,'알루미늄 판재','알루미늄 판재','material',%s,0.5,'kg',%s,%s,%s,'test','{}'::jsonb)",(part,name,product_unit,factor,factor_unit)).rowcount


def test_part_number_link_precedence_and_manual_protection(supplier_db,monkeypatch):
    from app.matching.match import MatchResult
    from app.pipeline import run
    conn=supplier_db; batch=_batch(conn)
    conn.execute("INSERT INTO supplier_data(report_year,supplier_id,kind,part_no,item_name,item_key,pcf_kgco2e,pcf_unit,source_file,raw) VALUES (2024,'S-1','product','PN-1','다른 이름','다른 이름',2,'kg','old','{}'::jsonb),(2024,'S-1','product','PN-1','또 다른 이름','또 다른 이름',3,'kg','new','{}'::jsonb)")
    result=supplier.auto_link(conn,batch)
    line=conn.execute("SELECT id FROM purchase_line WHERE batch_id=%s",(batch,)).fetchone()[0]
    assert result["changed_line_ids"]==[line]
    assert conn.execute("SELECT payload->>'kgco2e' FROM line_input WHERE purchase_line_id=%s AND kind='pcf'",(line,)).fetchone()[0]=="3.0"
    monkeypatch.setattr(run,"match_item",lambda *a,**k:MatchResult("none","confidence"))
    run.run_pipeline(conn,batch,object())
    assert conn.execute("SELECT method,kgco2e FROM calc_line WHERE purchase_line_id=%s",(line,)).fetchone()==("supplier_specific",30.0)
    supplier.link_manual(conn,1,[line],"reviewer")
    supplier.auto_link(conn,batch)
    assert conn.execute("SELECT basis FROM supplier_link WHERE purchase_line_id=%s",(line,)).fetchone()[0]=="manual"
    with pytest.raises(ValueError): supplier.link_manual(conn,1,[999999],"reviewer")


def test_company_hybrid_allocation_and_block_reasons(supplier_db,monkeypatch):
    from app.matching.match import MatchResult
    from app.pipeline import run
    conn=supplier_db; batch=_batch(conn)
    line=conn.execute("SELECT id FROM purchase_line WHERE batch_id=%s",(batch,)).fetchone()[0]
    data_id=conn.execute("INSERT INTO supplier_data(report_year,supplier_id,kind,item_name,item_key,scope1_tco2e,scope2_tco2e,revenue,revenue_currency,source_file,raw) VALUES (2024,'S-1','company','알루미늄 판재','알루미늄 판재',1,2,100,'KRW','supplier.xlsx','{}'::jsonb) RETURNING id").fetchone()[0]
    conn.execute("INSERT INTO supplier_material(report_year,supplier_id,part_no,item_name,item_key,kind,name,qty_per_unit,qty_unit,product_unit,factor_kgco2e,factor_unit,source_file,raw) VALUES (2024,'S-1','PN-1','알루미늄 판재','알루미늄 판재','material','알루미늄',0.5,'kg','kg',4,'kg','supplier.xlsx','{}'::jsonb)")
    supplier.auto_link(conn,batch)
    monkeypatch.setattr(run,"match_item",lambda *a,**k:MatchResult("none","confidence"))
    run.run_pipeline(conn,batch,object())
    calc=conn.execute("SELECT method,kgco2e FROM calc_line WHERE purchase_line_id=%s",(line,)).fetchone()
    assert calc[0]=="hybrid" and calc[1]==pytest.approx(600+10*0.5*4)
    conn.execute("DELETE FROM supplier_material")
    supplier.auto_link(conn,batch)
    blocked=conn.execute("SELECT hybrid_blocked FROM supplier_link WHERE purchase_line_id=%s",(line,)).fetchone()[0]
    assert blocked==["투입 소재 자료 없음"]
    assert conn.execute("SELECT count(*) FROM line_input WHERE purchase_line_id=%s AND kind='hybrid'",(line,)).fetchone()[0]==0


def test_supplier_xlsx_upload_keeps_valid_rows_and_records_missing_reason(supplier_db):
    from openpyxl import Workbook
    book=Workbook(); data=book.active;data.title="자료"
    data.append(list(supplier.DATA_COLUMNS))
    data.append(["S-2",None,"PN-2","부품",2,"kg",None,None,None,None,None,None])
    data.append(["S-bad",None,"PN-bad","불완전",2,None,None,None,None,None,None,None])
    data.append(["S-3","회사",None,None,None,None,1,2,100,"KRW",2024,None])
    data.append(["S-4",None,None,None,None,None,None,None,None,None,None,"자료 미제출"])
    materials=book.create_sheet("투입 소재");materials.append(list(supplier.MATERIAL_COLUMNS))
    materials.append(["S-2","PN-2","부품","소재","구리",0.5,"kg","kg",4,"kg CO2e/kg","공급사"])
    buf=BytesIO();book.save(buf)
    result=supplier.upload(supplier_db,buf.getvalue(),"data.xlsx",2024)
    assert result=={"added":{"product":1,"company":1,"material":1,"missing_reason":1},"errors":[{"sheet":"자료","row":3,"reason":"product 자료의 pcf_unit가 빠짐"}]}
    assert supplier_db.execute("SELECT source FROM supplier_missing_reason WHERE supplier_id='S-4'").fetchone()[0]=="file"


def test_item_name_fallback_links_without_purchase_part_number(supplier_db):
    conn=supplier_db; batch=_batch(conn); line=_line(conn,batch)
    conn.execute("UPDATE purchase_line SET raw=raw-'supplier_part_no' WHERE id=%s",(line,))
    data_id=_product(conn,part=None)
    result=supplier.auto_link(conn,batch)
    assert result["changed_line_ids"]==[line]
    assert conn.execute("SELECT supplier_data_id,basis FROM supplier_link WHERE purchase_line_id=%s",(line,)).fetchone()==(data_id,"item_name")


def test_company_fallback_links_when_no_product_data(supplier_db):
    conn=supplier_db; batch=_batch(conn); line=_line(conn,batch); data_id=_company(conn)
    result=supplier.auto_link(conn,batch)
    assert result["changed_line_ids"]==[line]
    assert conn.execute("SELECT supplier_data_id,basis FROM supplier_link WHERE purchase_line_id=%s",(line,)).fetchone()==(data_id,"company")


def test_item_name_step_selects_latest_uploaded_data(supplier_db):
    conn=supplier_db; batch=_batch(conn); line=_line(conn,batch)
    conn.execute("UPDATE purchase_line SET raw=raw-'supplier_part_no' WHERE id=%s",(line,))
    conn.execute("UPDATE purchase_line SET item_name='알루미늄 판재' WHERE id=%s",(line,))
    conn.execute("INSERT INTO supplier_data(report_year,supplier_id,kind,item_name,item_key,pcf_kgco2e,pcf_unit,source_file,raw,uploaded_at) VALUES (2024,'S-1','product','알루미늄 판재','알루미늄 판재',1,'kg','older','{}'::jsonb,now()-interval '1 day')")
    latest=_product(conn,part=None,pcf=7)
    supplier.auto_link(conn,batch)
    assert conn.execute("SELECT supplier_data_id FROM supplier_link WHERE purchase_line_id=%s",(line,)).fetchone()[0]==latest
    assert conn.execute("SELECT payload->>'kgco2e' FROM line_input WHERE purchase_line_id=%s AND kind='pcf'",(line,)).fetchone()[0]=="7.0"


def test_auto_link_preserves_review_until_link_changes(supplier_db):
    conn=supplier_db; batch=_batch(conn); line=_line(conn,batch); first=_product(conn)
    supplier.auto_link(conn,batch)
    conn.execute("UPDATE line_review SET status='reviewed',reviewed_by='reviewer',reviewed_at=now() WHERE purchase_line_id=%s",(line,))
    same=supplier.auto_link(conn,batch)
    assert same["changed_line_ids"]==[]
    assert conn.execute("SELECT status FROM line_review WHERE purchase_line_id=%s",(line,)).fetchone()[0]=="reviewed"
    second=_product(conn,pcf=9)
    changed=supplier.auto_link(conn,batch)
    assert changed["changed_line_ids"]==[line]
    assert conn.execute("SELECT supplier_data_id FROM supplier_link WHERE purchase_line_id=%s",(line,)).fetchone()[0]==second
    assert conn.execute("SELECT status FROM line_review WHERE purchase_line_id=%s",(line,)).fetchone()[0]=="needs_review"
    assert first!=second


def test_auto_link_cleans_deleted_auto_data_but_keeps_unmatched_manual_link(supplier_db):
    conn=supplier_db
    batch=import_lines(conn,Path(__file__).parent/"fixtures/supplier_deleted_manual.csv","cat1",2024)
    lines=[r[0] for r in conn.execute("SELECT id FROM purchase_line WHERE batch_id=%s ORDER BY id",(batch,))]
    auto_data=_product(conn)
    manual_data=_product(conn,part="PN-2",item="다른 부품")
    supplier.auto_link(conn,batch)
    supplier.link_manual(conn,manual_data,[lines[1]],"reviewer")
    conn.execute("DELETE FROM supplier_data WHERE id=%s",(auto_data,))
    supplier.auto_link(conn,batch)
    assert conn.execute("SELECT count(*) FROM supplier_link WHERE purchase_line_id=%s",(lines[0],)).fetchone()[0]==0
    assert conn.execute("SELECT count(*) FROM line_input WHERE purchase_line_id=%s AND payload->>'supplier_data_id'=%s",(lines[0],str(auto_data))).fetchone()[0]==0
    assert conn.execute("SELECT status FROM line_review WHERE purchase_line_id=%s",(lines[0],)).fetchone()[0]=="needs_review"
    assert conn.execute("SELECT supplier_data_id,basis FROM supplier_link WHERE purchase_line_id=%s",(lines[1],)).fetchone()==(manual_data,"manual")
    assert conn.execute("SELECT payload->>'supplier_data_id' FROM line_input WHERE purchase_line_id=%s AND kind='pcf'",(lines[1],)).fetchone()[0]==str(manual_data)


def test_manual_link_rejects_supplier_or_year_mismatch_and_unlink_reconnects(supplier_db):
    conn=supplier_db; batch=_batch(conn); line=_line(conn,batch); data_id=_product(conn)
    conn.execute("UPDATE purchase_line SET supplier='OTHER' WHERE id=%s",(line,))
    with pytest.raises(ValueError,match="협력사 번호 또는 자료 연도"):
        supplier.link_manual(conn,data_id,[line],"reviewer")
    assert conn.execute("SELECT count(*) FROM supplier_link").fetchone()[0]==0
    assert conn.execute("SELECT count(*) FROM line_input").fetchone()[0]==0
    conn.execute("UPDATE purchase_line SET supplier='S-1' WHERE id=%s",(line,))
    newer=import_lines(conn,Path(__file__).parent/"fixtures/supplier_purchases.csv","cat1",2025)
    other_year=_line(conn,newer)
    with pytest.raises(ValueError,match="협력사 번호 또는 자료 연도"):
        supplier.link_manual(conn,data_id,[other_year],"reviewer")
    assert conn.execute("SELECT count(*) FROM supplier_link").fetchone()[0]==0
    assert conn.execute("SELECT count(*) FROM line_input").fetchone()[0]==0
    supplier.auto_link(conn,batch)
    supplier.unlink(conn,line,"reviewer")
    assert conn.execute("SELECT count(*) FROM supplier_link WHERE purchase_line_id=%s",(line,)).fetchone()[0]==0
    assert conn.execute("SELECT count(*) FROM line_input WHERE purchase_line_id=%s AND kind='pcf'",(line,)).fetchone()[0]==0
    assert conn.execute("SELECT status FROM line_review WHERE purchase_line_id=%s",(line,)).fetchone()[0]=="needs_review"
    supplier.auto_link(conn,batch)
    assert conn.execute("SELECT supplier_data_id,basis FROM supplier_link WHERE purchase_line_id=%s",(line,)).fetchone()==(data_id,"part_no")


def _assert_hybrid_blocked(conn,batch,line,expected,monkeypatch):
    from app.matching.match import MatchResult
    from app.pipeline import run
    supplier.auto_link(conn,batch)
    assert conn.execute("SELECT hybrid_blocked FROM supplier_link WHERE purchase_line_id=%s",(line,)).fetchone()[0]==[expected]
    assert conn.execute("SELECT count(*) FROM line_input WHERE purchase_line_id=%s AND kind='hybrid'",(line,)).fetchone()[0]==0
    monkeypatch.setattr(run,"match_item",lambda *a,**k:MatchResult("none","confidence"))
    run.run_pipeline(conn,batch,object())
    method=conn.execute("SELECT payload->>'method' FROM evidence WHERE purchase_line_id=%s AND kind='method' ORDER BY id DESC LIMIT 1",(line,)).fetchone()[0]
    assert method!="hybrid"


def test_hybrid_blocks_material_without_factor(supplier_db,monkeypatch):
    conn=supplier_db; batch=_batch(conn); line=_line(conn,batch); _company(conn); _material(conn,factor=None,factor_unit=None)
    _assert_hybrid_blocked(conn,batch,line,"소재 '구리' 배출계수 없음",monkeypatch)


def test_hybrid_blocks_product_unit_mismatch(supplier_db,monkeypatch):
    conn=supplier_db; batch=_batch(conn); line=_line(conn,batch); _company(conn); _material(conn,product_unit="t")
    _assert_hybrid_blocked(conn,batch,line,"제품 단위 t가 구매 단위 kg와 다름",monkeypatch)


def test_hybrid_blocks_purchase_revenue_currency_mismatch(supplier_db,monkeypatch):
    conn=supplier_db; batch=_batch(conn); line=_line(conn,batch); _company(conn,revenue_currency="USD"); _material(conn)
    _assert_hybrid_blocked(conn,batch,line,"매출 통화와 구매 통화가 다름",monkeypatch)


def test_hybrid_without_other_upstream_calculates_incomplete(supplier_db,monkeypatch):
    from app.matching.match import MatchResult
    from app.pipeline import run
    conn=supplier_db; batch=_batch(conn); line=_line(conn,batch); _company(conn); _material(conn)
    supplier.auto_link(conn,batch)
    monkeypatch.setattr(run,"match_item",lambda *a,**k:MatchResult("none","confidence"))
    run.run_pipeline(conn,batch,object())
    assumptions=conn.execute("SELECT assumptions FROM calc_line WHERE purchase_line_id=%s",(line,)).fetchone()[0]
    assert assumptions["complete"] is False
    assert "기타 상류" in assumptions["missing"]


def test_list_unlinked_reports_supplier_part_and_item_name_reasons(supplier_db):
    conn=supplier_db; batch=_batch(conn)
    _product(conn,sid="NOT-IN-ERP",part="X",item="외부")
    _product(conn,part="MISSING-PART",item="다른 이름")
    _product(conn,part=None,item="구매 내역에 없는 품목")
    reasons={row["supplier_id"]+":"+str(row["part_no"]):row["reason"] for row in supplier.list_unlinked(conn,2024)}
    assert reasons["NOT-IN-ERP:X"]=="협력사 번호 NOT-IN-ERP가 구매 내역에 없음"
    assert reasons["S-1:MISSING-PART"]=="품번 MISSING-PART가 구매 내역에 없음"
    assert reasons["S-1:None"]=="품목명 '구매 내역에 없는 품목'이 구매 품목명과 다름"


def test_suppliers_without_data_groups_by_currency_and_excludes_linked_product(supplier_db):
    path=Path(__file__).parent/"fixtures/supplier_missing_cases.csv"
    conn=supplier_db; batch=import_lines(conn,path,"cat1",2024)
    _company(conn,sid="BLOCK"); supplier.record_missing_reason(conn,2024,"NO-DATA","미응답","담당자")
    conn.execute("INSERT INTO supplier_data(report_year,supplier_id,kind,item_name,item_key,pcf_kgco2e,pcf_unit,source_file,raw) VALUES (2024,'PRODUCT','product','P 품목','p 품목',1,'kg','test','{}'::jsonb)")
    supplier.auto_link(conn,batch)
    result=supplier.suppliers_without_data(conn,batch)
    assert [(x["supplier_id"],x["status"],x["currency"],x["amount_sum"]) for x in result]==[
        ("NO-DATA","none","KRW",100),("BLOCK","blocked","KRW",30),("BLOCK","blocked","USD",10)]
    assert result[0]["missing_reason"]=="미응답"
    assert result[1]["blocked_reasons"]==["투입 소재 자료 없음"]


def test_record_missing_reason_validates_and_overwrites(supplier_db):
    conn=supplier_db
    supplier.record_missing_reason(conn,2024,"S-1","  제출 거부  ","담당자A")
    supplier.record_missing_reason(conn,2024,"S-1","  회신 대기  ","담당자B")
    assert conn.execute("SELECT reason,recorded_by,source FROM supplier_missing_reason WHERE report_year=2024 AND supplier_id='S-1'").fetchone()==("회신 대기","담당자B","user")
    for reason,user in (("  ","담당자"),("사유"," ")):
        with pytest.raises(ValueError): supplier.record_missing_reason(conn,2024,"S-1",reason,user)
    assert conn.execute("SELECT reason FROM supplier_missing_reason WHERE supplier_id='S-1'").fetchone()[0]=="회신 대기"


def test_mark_reviewed_bulk_api_skips_blocked_rows_without_rolling_back(supplier_db,monkeypatch):
    conn=supplier_db; batches=[_batch(conn) for _ in range(3)]
    ids=[_line(conn,b) for b in batches]
    conn.execute("UPDATE line_review SET status='needs_form' WHERE purchase_line_id=%s",(ids[0],))
    conn.execute("UPDATE line_review SET status='needs_naics' WHERE purchase_line_id=%s",(ids[1],))
    conn.execute("INSERT INTO calc_line(purchase_line_id,method,kgco2e,assumptions) VALUES (%s,'supplier_specific',6,'{\"complete\":true}')", (ids[2],))
    monkeypatch.setattr(routes,"_call",lambda fn,*args,**kwargs:fn(conn,*args,**kwargs))
    response=TestClient(app).post("/lines/review-bulk",json={"line_ids":[ids[0],ids[1],ids[2],999999],"user":"검토자"})
    assert response.status_code==200
    assert response.json()=={"reviewed":[ids[2]],"skipped":[
        {"line_id":ids[0],"reason":"needs_form 상태를 먼저 해소해야 합니다"},
        {"line_id":ids[1],"reason":"needs_naics 상태를 먼저 해소해야 합니다"},
        {"line_id":999999,"reason":"구매 행을 찾을 수 없습니다: 999999"}]}
    assert [r[0] for r in conn.execute("SELECT status FROM line_review WHERE purchase_line_id=ANY(%s) ORDER BY purchase_line_id",(ids,))]==["needs_form","needs_naics","reviewed"]
    blank=TestClient(app).post("/lines/review-bulk",json={"line_ids":[ids[2]],"user":" "})
    assert blank.json()=={"reviewed":[],"skipped":[{"line_id":ids[2],"reason":"검토자가 필요합니다"}]}
    assert conn.execute("SELECT status FROM line_review WHERE purchase_line_id=%s",(ids[2],)).fetchone()[0]=="reviewed"


def test_batch_lines_api_returns_supplier_link_or_null(supplier_db,monkeypatch):
    conn=supplier_db; batch=_batch(conn); line=_line(conn,batch); data_id=_product(conn)
    supplier.auto_link(conn,batch)
    monkeypatch.setattr(routes,"_call",lambda fn,*args,**kwargs:fn(conn,*args,**kwargs))
    monkeypatch.setattr(routes.confirm,"check_confirmation",lambda *args:{"confirmed":False})
    response=TestClient(app).get(f"/batches/{batch}/lines")
    assert response.status_code==200
    assert response.json()["lines"][0]["supplier_link"]=={
        "supplier_data_id":data_id,"basis":"part_no","kind":"product","hybrid_blocked":None,"missing_reason":None}
    supplier.unlink(conn,line,"reviewer")
    empty=TestClient(app).get(f"/batches/{batch}/lines")
    assert empty.json()["lines"][0]["supplier_link"] is None


def test_supplier_upload_api_accepts_csv_autolinks_and_rejects_bad_or_large_files(supplier_db,monkeypatch):
    conn=supplier_db; batch=_batch(conn); line=_line(conn,batch)
    monkeypatch.setattr(supplier_routes,"_call",lambda fn,*args,**kwargs:fn(conn,*args,**kwargs))
    client=TestClient(app)
    csv_data=("supplier_id,supplier_name,part_no,item_name,pcf_kgco2e,pcf_unit,scope1_tco2e,scope2_tco2e,revenue,revenue_currency,data_year,missing_reason\n"
              "S-1,공급사,PN-1,알루미늄 판재,2,kg,,,,,,\n")
    response=client.post("/supplier-data/upload",data={"report_year":"2024"},files={"file":("supplier.csv",csv_data,"text/csv")})
    assert response.status_code==200
    assert response.json()=={"added":{"product":1,"company":0,"material":0,"missing_reason":0},"errors":[],"changed_line_ids":[line],"batch_ids":[batch]}
    assert conn.execute("SELECT basis FROM supplier_link WHERE purchase_line_id=%s",(line,)).fetchone()[0]=="part_no"
    for filename in ("old.xls","notes.txt"):
        rejected=client.post("/supplier-data/upload",data={"report_year":"2024"},files={"file":(filename,b"x")})
        assert rejected.status_code==400
    large=client.post("/supplier-data/upload",data={"report_year":"2024"},files={"file":("large.csv",b"x"*(5*1024*1024+1))})
    assert large.status_code==413


def test_parse_data_accepts_non_numeric_and_non_finite_values_only_as_errors():
    for value in ("abc","inf","nan"):
        with pytest.raises(ValueError):
            supplier._parse_data({"supplier_id":"S","item_name":"품목","pcf_kgco2e":value,"pcf_unit":"kg"})


def test_english_and_korean_csv_headers_parse_to_same_row():
    import csv
    import io
    english={"supplier_id":"S","supplier_name":"회사","part_no":"P","item_name":"품목","pcf_kgco2e":"2","pcf_unit":"kg",
             "scope1_tco2e":"","scope2_tco2e":"","revenue":"","revenue_currency":"","data_year":"2024","missing_reason":""}
    korean=dict(zip(supplier.DATA_COLUMNS,english.values()))
    def parsed(headers,row):
        text=io.StringIO(newline="");writer=csv.DictWriter(text,fieldnames=headers);writer.writeheader();writer.writerow(row)
        parsed_headers,rows=supplier._rows(text.getvalue().encode(),"x.csv")["자료"]
        return supplier._parse_data(supplier._mapped(parsed_headers,rows[0]))[0]
    assert parsed(list(english),english)==parsed(list(korean),korean)


def test_purchase_csv_and_xlsx_upload_import_identical_supplier_part_values(monkeypatch):
    import csv
    import io
    from openpyxl import Workbook
    headers=["line_id","item_name","quantity","unit","amount","currency","supplier_id","period","supplier_part_no"]
    values=["P-1","알루미늄 판재","10","kg","20","KRW","S-1","2024-01","PN-1"]
    book=Workbook();book.active.append(headers);book.active.append(values)
    xlsx=BytesIO();book.save(xlsx)
    text=io.StringIO(newline="");writer=csv.writer(text);writer.writerow(headers);writer.writerow(values)
    imported=[]
    monkeypatch.setattr(routes,"_call",lambda fn,*args,**kwargs:fn(object(),*args,**kwargs))
    def capture(conn,path,category,year):
        with open(path,encoding="utf-8-sig",newline="") as handle: imported.append(list(csv.DictReader(handle)))
        return len(imported)
    monkeypatch.setattr(routes.run,"import_lines",capture)
    client=TestClient(app)
    xlsx_response=client.post("/batches/upload",data={"category":"cat1","report_year":"2024"},files={"file":("rows.xlsx",xlsx.getvalue())})
    csv_response=client.post("/batches/upload",data={"category":"cat1","report_year":"2024"},files={"file":("rows.csv",text.getvalue(),"text/csv")})
    assert xlsx_response.json()=={"batch_id":1,"line_count":1}
    assert csv_response.json()=={"batch_id":2,"line_count":1}
    assert imported[0]==imported[1] and imported[0][0]["supplier_part_no"]=="PN-1"
