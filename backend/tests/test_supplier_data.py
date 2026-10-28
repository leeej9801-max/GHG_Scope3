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
