# T-18 보고서
- 상태: 완료

## 한 일

- 공급사 자료 표·CSV/XLSX 처리·자동/수동 연결·하이브리드 차단·미제출 사유·일괄 검토를 구현했다.
- T-18_fix1에서 요청한 시험을 추가하고, 행 목록 API에서 nullable `status` 매개변수의 PostgreSQL 타입 추론 오류를 `text` 형변환으로 수정했다.
- 공급사 삭제/수동 연결 유지와 미제출 집계를 위한 `supplier_deleted_manual.csv`, `supplier_missing_cases.csv` fixture를 추가했다.
- 기존 마이그레이션 시험의 개수 기대값을 0007 추가에 맞춰 7로 갱신했다(`backend/tests/test_eval_store.py`).
- 기존 구현 커밋: `0317367`. T-18_fix1 변경은 커밋하지 않았고 `git add`도 하지 않았다.

## T-18_fix1 시험 대응

| 요청 항목 | 시험 이름 |
|---|---|
| 자동 연결 품목명 폴백 | `test_item_name_fallback_links_without_purchase_part_number` |
| 자동 연결 회사 폴백 | `test_company_fallback_links_when_no_product_data` |
| 품목명 단계 최신 업로드 자료 | `test_item_name_step_selects_latest_uploaded_data` |
| 검토 완료 유지 및 연결 변경 시 `needs_review` | `test_auto_link_preserves_review_until_link_changes` |
| 삭제된 자동 연결 정리 및 수동 연결 유지 | `test_auto_link_cleans_deleted_auto_data_but_keeps_unmatched_manual_link` |
| 협력사·연도 불일치, 연결 해제와 재연결 | `test_manual_link_rejects_supplier_or_year_mismatch_and_unlink_reconnects` |
| 소재 계수 없음·단위 불일치·통화 불일치 차단 | `test_hybrid_blocks_material_without_factor`, `test_hybrid_blocks_product_unit_mismatch`, `test_hybrid_blocks_purchase_revenue_currency_mismatch` |
| 기타 상류 없이 계산 후 불완전 표시 | `test_hybrid_without_other_upstream_calculates_incomplete` |
| 미연결 자료 사유 3종 | `test_list_unlinked_reports_supplier_part_and_item_name_reasons` |
| 미제출 현황 상태·통화별 합계·정렬·사유·제품 연결 제외 | `test_suppliers_without_data_groups_by_currency_and_excludes_linked_product` |
| 담당자 미제출 사유 저장·검증·덮어쓰기 | `test_record_missing_reason_validates_and_overwrites` |
| 일괄 검토 API, 누락 행·차단 상태 건너뜀, 부분 성공·빈 사용자 | `test_mark_reviewed_bulk_api_skips_blocked_rows_without_rolling_back` |
| 행 조회의 `supplier_link` 유무 | `test_batch_lines_api_returns_supplier_link_or_null` |
| 공급사 CSV 업로드·자동 연결·잘못된 확장자·5MB 제한 | `test_supplier_upload_api_accepts_csv_autolinks_and_rejects_bad_or_large_files` |
| `abc`, `inf`, `nan` 입력 거부 | `test_parse_data_accepts_non_numeric_and_non_finite_values_only_as_errors` |
| 영문·한글 CSV 머리의 동일 해석 | `test_english_and_korean_csv_headers_parse_to_same_row` |
| 구매 CSV와 XLSX 업로드 행·열 비교 | `test_purchase_csv_and_xlsx_upload_import_identical_supplier_part_values` |

## 완료 조건 ↔ 시험 이름

| 완료 조건 | 시험 이름 / 결과 |
|---|---|
| 제품·회사·동시 입력·미제출 사유·부분/음수 입력 오류 | `test_data_row_shapes_and_validation`, `test_supplier_xlsx_upload_keeps_valid_rows_and_records_missing_reason` |
| 비숫자·비유한 수 오류 | `test_parse_data_accepts_non_numeric_and_non_finite_values_only_as_errors` |
| 자동 연결 우선순위 및 같은 단계 최신 자료 선택 | `test_part_number_link_precedence_and_manual_protection`, `test_item_name_fallback_links_without_purchase_part_number`, `test_company_fallback_links_when_no_product_data`, `test_item_name_step_selects_latest_uploaded_data` |
| 변경 없는 행 검토 완료 유지, 변경 행 재검토 | `test_auto_link_preserves_review_until_link_changes` |
| 수동 연결 보호, 협력사/연도 검증, 연결 해제 후 재연결 | `test_part_number_link_precedence_and_manual_protection`, `test_manual_link_rejects_supplier_or_year_mismatch_and_unlink_reconnects` |
| 삭제된 자동 연결의 입력 정리 | `test_auto_link_cleans_deleted_auto_data_but_keeps_unmatched_manual_link` |
| 제품 연결 후 supplier-specific 계산 | `test_part_number_link_precedence_and_manual_protection` |
| 회사 자료 하이브리드 계산·손계산·불완전 표시 | `test_company_hybrid_allocation_and_block_reasons`, `test_hybrid_without_other_upstream_calculates_incomplete` |
| 하이브리드 차단 이유·hybrid 입력 미생성·방법 비변경 | `test_company_hybrid_allocation_and_block_reasons`, `test_hybrid_blocks_material_without_factor`, `test_hybrid_blocks_product_unit_mismatch`, `test_hybrid_blocks_purchase_revenue_currency_mismatch` |
| 파일·사용자 미제출 사유의 저장 및 오류 | `test_supplier_xlsx_upload_keeps_valid_rows_and_records_missing_reason`, `test_record_missing_reason_validates_and_overwrites` |
| 한글 빈 양식, CSV/XLSX 입력 | `test_xlsx_template_has_two_sheets`, `test_supplier_xlsx_upload_keeps_valid_rows_and_records_missing_reason`, `test_english_and_korean_csv_headers_parse_to_same_row` |
| 구매 CSV/XLSX 동등 결과, `.xls` 거부, 임시 파일 정리 | `test_purchase_csv_and_xlsx_upload_import_identical_supplier_part_values`, `test_purchase_xlsx_upload_uses_first_sheet_and_cleans_temp` |
| `list_unlinked` 사유 3종 | `test_list_unlinked_reports_supplier_part_and_item_name_reasons` |
| `suppliers_without_data` 상태·통화별 합계 | `test_suppliers_without_data_groups_by_currency_and_excludes_linked_product` |
| 일괄 검토와 행별 건너뜀 사유 | `test_mark_reviewed_bulk_api_skips_blocked_rows_without_rolling_back` |
| 구매 행 API의 `supplier_link` | `test_batch_lines_api_returns_supplier_link_or_null` |
| 공급사 업로드 API 정상·오류 확장자·413·자동 연결 | `test_supplier_upload_api_accepts_csv_autolinks_and_rejects_bad_or_large_files` |
| 마이그레이션 0001~0007 임시 스키마 | `supplier_db` fixture, `test_store_round_trip_and_newest_first_in_temporary_schema` |
| 전체 시험 | `pytest -q -p no:cacheprovider tests` — 132 passed, 6 warnings (2026-10-28) |

## 실행한 시험과 결과

- `pytest -q -p no:cacheprovider tests/test_supplier_data.py` — 25 passed in 52.29s.
- `pytest -q -p no:cacheprovider tests` — 132 passed, 6 warnings in 83.89s.
- `git diff --check` — 통과.
