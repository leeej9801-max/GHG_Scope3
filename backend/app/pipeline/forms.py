"""Material form prompts. Token matching is a heuristic, not a material classifier.

One-character tokens can match accidentally, and materials absent from the fixed
families file cannot be checked. The file is intentionally treated as read-only.
"""
import csv
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

FAMILIES_PATH = Path(__file__).parents[1] / "matching" / "material_families.csv"
STOP = {"생산공정", "생산", "제조", "원료", "재활용원료"}
MATERIALS = ("고밀도 폴리에틸렌", "스테인레스", "스테인리스", "알루미늄", "수소")


def normalize(value):
    return " ".join(unicodedata.normalize("NFKC", str(value or "")).casefold().split())


@dataclass(frozen=True)
class FormCheck:
    needs_form: bool
    family: str | None
    options: list[dict]
    price_range: dict | None
    reason: str
    suggested: dict | None = None


def _tokens(name):
    text = str(name)
    for material in MATERIALS:
        text = re.sub(re.escape(material), " ", text, flags=re.IGNORECASE)
    return [part for part in re.split(r"[\s(),]+", text.strip()) if part and part not in STOP]


def form_check(item_name, top_candidate_name, family_rows=None):
    if family_rows is None:
        with FAMILIES_PATH.open(encoding="utf-8", newline="") as handle:
            family_rows = list(csv.DictReader(handle))
    candidate = normalize(top_candidate_name)
    matched_family = next((row["family"] for row in family_rows
                           if normalize(row["factor_name"]) in candidate or candidate in normalize(row["factor_name"])), None)
    if matched_family is None:
        return FormCheck(False, None, [], None, "소재 목록에서 후보를 찾지 못했습니다.")
    family = matched_family
    rows = [row for row in family_rows if row["family"] == family]
    unique = {}
    for row in rows:
        unique.setdefault(normalize(row["factor_name"]), row)
    options = list(unique.values())
    if len(options) < 2:
        return FormCheck(False, family, options, None, "형태 변형이 하나뿐입니다.")
    tokens = [(row, _tokens(row["factor_name"])) for row in options]
    item = normalize(item_name)
    suggested = next((row for row, parts in tokens if any(part.casefold() in item for part in parts)), None)
    values = [float(row["kgco2e"]) for row in options]
    return FormCheck(suggested is None, family, options,
                     {"min": min(values), "max": max(values), "unit": "kgco2e"},
                     "품목명에 형태 구분 토큰이 없습니다." if suggested is None else "품목명에서 형태 구분 토큰을 찾았습니다.", suggested)
