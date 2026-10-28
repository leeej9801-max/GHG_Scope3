# T-18 보고서
- 상태: 완료

## 한 일

- `0007_supplier_data.sql`에 공급사 자료·투입 소재·미제출 사유·연결 테이블과 제약 조건을 추가했다.
- CSV/XLSX 입력, 한글·영문 열 이름, 행별 오류, 빈 양식, 구매 행 XLSX 업로드를 구현했다.
- 제품 품번·품목명·회사 자료 순서로 자동 연결하고, 수동 연결·해제, 하이브리드 차단 이유, 미제출 현황 조회를 구현했다.
- 행 조회에 `supplier_link`를 추가하고 일괄 검토 라우트를 연결했다.
- 전체 시험에 맞춰 기존 마이그레이션 개수 기대값을 6에서 7로 갱신했다(`backend/tests/test_eval_store.py`).

## 지시와 달라진 점

- 보고서 파일명은 요청에 따라 `T-18_report.md`로 작성했다.
- 기존 평가 저장소 시험의 마이그레이션 개수 고정값을 갱신했다. 0007을 추가한 뒤 기존 6개 기대값이 전체 시험을 실패시켜 필요한 수정이었다.

## 확인 못 한 것

- 아래 표에서 `시험 없음`으로 표시한 세부 경로는 전용 자동 시험으로 확인하지 않았다. 전체 시험 통과와 해당 경로별 완전 검증은 구분한다.
- `git commit` 결과는 이 보고서 작성 뒤 확인한다.

## 완료 조건 ↔ 시험 이름

| 완료 조건 | 시험 이름 / 결과 |
|---|---|
| 자료 행 해석(제품·회사·미제출 사유·부분 입력 오류) | `test_data_row_shapes_and_validation`, `test_supplier_xlsx_upload_keeps_valid_rows_and_records_missing_reason` |
| 음수·비숫자·비유한 수 오류 | `test_data_row_shapes_and_validation` (음수 포함); 비숫자·비유한 수는 시험 없음 |
| 자동 연결 우선순위와 같은 단계 최신 자료 선택 | `test_part_number_link_precedence_and_manual_protection` (품번·최신 자료); 품목명·회사 폴백은 시험 없음 |
| 연결이 유지되는 행의 검토 완료 유지, 바뀐 행만 `needs_review` | 시험 없음 |
| 수동 연결 보호 및 다른 협력사 행 거부 | `test_part_number_link_precedence_and_manual_protection` (자동 연결 보호); 다른 협력사 일괄 연결 거부는 시험 없음 |
| 제품 연결 후 supplier-specific 계산 | `test_part_number_link_precedence_and_manual_protection` |
| 완성된 회사 자료 하이브리드와 손계산 비교 | `test_company_hybrid_allocation_and_block_reasons` |
| 소재 없음에 따른 하이브리드 차단 | `test_company_hybrid_allocation_and_block_reasons`; 계수 없음·단위 불일치·통화 불일치는 시험 없음 |
| 파일 미제출 사유 저장 | `test_supplier_xlsx_upload_keeps_valid_rows_and_records_missing_reason`; 사용자 입력·빈 사유는 시험 없음 |
| 한글 양식 및 CSV/XLSX 빈 양식 | `test_xlsx_template_has_two_sheets` (XLSX 시트·한글 머리·CSV 양식 바이트) |
| 공급사 XLSX 2시트 업로드와 정상·오류 행 병행 저장 | `test_supplier_xlsx_upload_keeps_valid_rows_and_records_missing_reason` |
| 구매 XLSX 첫 시트 업로드, `.xls` 거부, 임시 파일 정리 | `test_purchase_xlsx_upload_uses_first_sheet_and_cleans_temp`; CSV와 동등 결과 비교는 시험 없음 |
| `list_unlinked` 사유 3종 및 `suppliers_without_data` 통화별 합계 | 시험 없음 |
| 일괄 검토 건너뜀 사유와 정상 완료 | 시험 없음 |
| 구매 행 응답의 `supplier_link` 필드 | 시험 없음 |
| 공급사 업로드 API의 크기 제한·형식 오류·임시 파일 정리 | 구매 XLSX 업로드 일부는 `test_purchase_xlsx_upload_uses_first_sheet_and_cleans_temp`; 공급사 업로드 API 경계 시험은 시험 없음 |
| 마이그레이션 0001~0007 임시 스키마 적용 | `test_supplier_data.py`의 `supplier_db`, `test_eval_store.py::test_store_round_trip_and_newest_first_in_temporary_schema` |
| 전체 시험 | `pytest -q -p no:cacheprovider tests` — 113 passed, 6 warnings (2026-10-28) |

## 실행한 시험과 결과

- `pytest -q -p no:cacheprovider tests/test_supplier_data.py` — 6 passed.
- `pytest -q -p no:cacheprovider tests` — 113 passed, 6 warnings in 53.37s.
- `git diff --check` — 통과.
