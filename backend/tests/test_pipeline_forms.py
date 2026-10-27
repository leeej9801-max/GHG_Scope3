import csv
from pathlib import Path

from app.pipeline.forms import form_check


def rows():
    path=Path(__file__).parents[1]/"app/matching/material_families.csv"
    with path.open(encoding="utf-8",newline="") as f: return list(csv.DictReader(f))


def test_aluminum_requires_form_without_token_and_reports_range():
    result=form_check("알루미늄 구매", "알루미늄화성박", rows())
    assert result.needs_form
    assert result.price_range["min"] < result.price_range["max"]


def test_aluminum_form_token_suggests_variant():
    result=form_check("알루미늄 판", "알루미늄화성박", rows())
    assert not result.needs_form
    assert result.suggested["factor_name"] == "알루미늄 판"


def test_single_family_duplicate_names_and_unknown():
    catalog=rows()
    assert not form_check("산소", "산소", catalog).needs_form
    chlorine=form_check("염소", "염소", catalog)
    assert not chlorine.needs_form and len(chlorine.options)==1
    assert not form_check("미등록 물질", "미등록 물질", catalog).needs_form
