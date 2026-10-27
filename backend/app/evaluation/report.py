"""Serialize evaluation results and render a concise Markdown report."""
import json
from pathlib import Path

DISCLAIMER = "합성 데이터 기준. 시나리오 나는 가스·특수 재료를 고배출 소재로 가정(배수 2~5배)한 것이므로 이 결과는 '그런 상황이라면'이다. 시나리오 가(무작위 배수)에서의 결과를 함께 본다."


def write_report(report, out_dir: Path):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    (out_dir / "report.md").write_text(render_markdown(report), encoding="utf-8")


def render_markdown(report):
    lines = ["# 평가 결과", "", DISCLAIMER, ""]
    for seed, result in report.get("b1_by_seed", {}).items():
        b1 = result["b1"]
        lines += [f"## B1 매칭 및 국내 계수 없음 (seed {seed})", "",
                  f"- 대상 {b1['eligible_factor_rows']}행, 오류 주입 제외 {b1['excluded_error_rows']}행.",
                  f"- strict 상위 3개: {b1['strict_top3']['hits']}/{b1['strict_top3']['n']} = {b1['strict_top3']['rate']!s}; 95% Wilson {b1['strict_top3']['wilson_95']}; small_sample={str(b1['strict_top3']['small_sample']).lower()}.",
                  f"- allowed 상위 3개: {b1['allowed_top3']['hits']}/{b1['allowed_top3']['n']} = {b1['allowed_top3']['rate']!s}; 95% Wilson {b1['allowed_top3']['wilson_95']}; 합격선 85% {b1['allowed_top3']['status']}; small_sample={str(b1['allowed_top3']['small_sample']).lower()}.",
                  f"- 국내 계수 없음 규칙 목록 재현율: {b1['no_factor']['rule_list_recall']['hits']}/{b1['no_factor']['rule_list_recall']['n']} = {b1['no_factor']['rule_list_recall']['rate']!s}; 95% Wilson {b1['no_factor']['rule_list_recall']['wilson_95']}; 합격선 100% {b1['no_factor']['rule_list_recall']['status']}.",
                  f"- 전체 없음 재현율: {b1['no_factor']['overall_recall']['hits']}/{b1['no_factor']['overall_recall']['n']} = {b1['no_factor']['overall_recall']['rate']!s}, 95% Wilson {b1['no_factor']['overall_recall']['wilson_95']}; 정밀도: {b1['no_factor']['overall_precision']['hits']}/{b1['no_factor']['overall_precision']['n']} = {b1['no_factor']['overall_precision']['rate']!s}, 95% Wilson {b1['no_factor']['overall_precision']['wilson_95']}. 목록 밖 시험은 비율 없이 개수만 기록.",
                  "- 허용만 적중한 행의 계수 차이, 소재별 계수 수·범위는 report.json 참조. 소재 목록은 측정 전 고정.", ""]
        lines += ["### 소재별 허용 계수와 계수 차이", "", "| 소재 | 허용 계수 수 | 범위 (kgCO2e/kg) | 허용만 적중 오차 n | 평균 | 중앙값 | 최댓값 |", "|---|---:|---:|---:|---:|---:|---:|"]
        for family, value in b1["allowed_only_factor_error_by_family"].items():
            limits = value["factor_value_range_kgco2e"]
            error = value["allowed_only_error"]
            span = f"{limits[0]}–{limits[1]}" if limits else "—"
            lines.append(f"| {family} | {value['allowed_factor_count']} | {span} | {error['n']} | {error['mean']} | {error['median']} | {error['max']} |")
        lines += ["", "### 품목별 allowed 상위 3개 적중률", "", "| 품목 | 적중 | 분모 | 적중률 | 95% Wilson |", "|---|---:|---:|---:|---|"]
        for item, value in b1["allowed_top3_by_item"].items():
            lines.append(f"| {item} | {value['hits']} | {value['n']} | {value['rate']} | {value['wilson_95']} |")
        misses = b1["no_factor"]["rule_list_recall"]["misses"]
        lines += ["", "규칙 목록 놓침: " + ("; ".join(f"{row['item_name']} (표기: {row['notation']})" for row in misses) if misses else "없음"), "",
                  "목록 밖 시험 6품목 (none 판정 수 / 행 수): " + "; ".join(f"{row['item_name']} {row['none']}/{row['n']}" for row in b1["no_factor"]["out_of_list_item_counts"].values()), ""]
    if report.get("b5_by_seed"):
        lines += ["## B5 오류 탐지", "", "| 오류 | 탐지 | 분모 | 비율 | 95% Wilson | small_sample |", "|---|---:|---:|---:|---|---|"]
        seed, b5 = next(iter(report["b5_by_seed"].items()))
        for kind, value in b5["error_detection"].items():
            lines.append(f"| {kind} | {value['detected']} | {value['n']} | {value['rate']!s} | {value['wilson_95']} | {str(value['small_sample']).lower()} |")
        lines += ["", f"오탐: {b5['false_positives']}. Q05 판단 건너뜀 {b5['q05_skipped_rows']}행(오류 행 {b5['q05_skipped_error_rows']}행). Q06~Q08 미측정: {', '.join(b5['unmeasured_rules'])}. 형태 확인 필요 비율: 미측정(T-11 파이프라인 후속).", ""]
    if report.get("priority_seed_summary"):
        lines += ["## 공급사 지원 우선순위", "", "k별 순오차율 분포와 tool 순서가 기준선보다 낮은 seed의 비율입니다. 행별 절대 오차율 분포는 각 seed 상세 JSON에 있습니다.", ""]
        for scenario, values in report["priority_seed_summary"].items():
            lines += [f"### 시나리오 {scenario}", "", "| k | Tool 순오차율 평균 [p25–p75] (seed n) | 구매액 순 평균 [p25–p75] | tool 승 seed 비율 | small_sample |", "|---:|---:|---:|---:|---|"]
            for k, value in values.items():
                tool = value["tool_net_error_distribution"]
                spend = value["spend_net_error_distribution"]
                lines.append(f"| {k} | {tool['mean']} [{tool['p25']}–{tool['p75']}] (n={value['seed_count']}) | {spend['mean']} [{spend['p25']}–{spend['p75']}] | {value['tool_lower_error_seed_share']} | {str(value['small_sample']).lower()} |")
            lines.append("")
    lines += ["## 한계", "", "- 입력은 T-06 합성 구매 데이터이며 실제 구매 데이터 분포와 다를 수 있습니다.", "- 시나리오 나의 가스·특수 재료 배수는 입력 설계 가정입니다.", "- 분모가 10 미만인 지표는 `small_sample`로 표시합니다.", "- 이 실행에서는 Q06~Q08 및 형태 확인 필요 비율을 측정하지 않았습니다.", ""]
    return "\n".join(lines)
