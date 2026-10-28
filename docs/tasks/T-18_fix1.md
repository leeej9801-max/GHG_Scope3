# T-18 수정 지시 1: 보강 시험

최종 점검에서 코드 구조는 문제없었으나 시험이 부족하다. 보고서 표에서 `시험 없음`인 완료 조건을 시험으로 채운다. 파일은 `Get-Content -Encoding utf8`로 읽는다.

## 범위
- `backend/tests/test_supplier_data.py`에 시험 추가 (기존 시험은 고치지 않는다)
- `backend/tests/fixtures/supplier_*` 추가 가능
- 시험이 실제 결함을 드러내면 `backend/app/pipeline/supplier.py`, `backend/app/api/supplier_routes.py`, `backend/app/pipeline/review.py`, `backend/app/api/routes.py`의 해당 부분만 고친다. 고친 내용은 보고서에 적는다. 그 밖의 파일은 건드리지 않는다.
- 커밋하지 않는다. 오케스트레이터가 한다. `git add` 승인을 묻는 명령을 실행하지 않는다.

## 추가할 시험 (각각 독립된 시험 함수, 가짜 통과 금지: 결과 값을 직접 단언한다)
1. 자동 연결 품목명 폴백: 구매 행에 `supplier_part_no`가 없고 같은 협력사의 제품 자료 `item_key`가 같으면 `basis='item_name'`.
2. 자동 연결 회사 폴백: 제품 자료가 없고 회사 자료만 있으면 `basis='company'`.
3. 같은 단계 여러 개면 `uploaded_at`이 가장 늦은 자료(품목명 단계에서도).
4. 검토 완료 유지: 이미 `reviewed`인 행의 연결이 안 바뀌면 `auto_link`를 다시 불러도 `reviewed` 유지, `changed_line_ids`에 없음. 연결이 바뀐 행은 `needs_review`.
5. 연결이 사라진 경우(자료 삭제): 자동 연결이었던 행은 `supplier_link`와 그 자료로 만든 `line_input`이 지워지고 `needs_review`. `manual` 연결은 남는다.
6. `link_manual`이 다른 협력사 행(또는 다른 연도 배치)을 거부하고 DB를 바꾸지 않음. `unlink`는 연결과 `line_input`을 지우고 `needs_review`. 다음 `auto_link`에서 다시 자동 연결됨.
7. 하이브리드 막힘 이유 각각: 소재 계수 없음(`소재 '이름' 배출계수 없음`), 제품 단위와 구매 단위 다름, 매출 통화와 구매 통화 다름. 막히면 `line_input` hybrid가 없고 방법이 `hybrid`로 바뀌지 않는다.
8. 기타 상류 없이도 소재가 있으면 하이브리드로 계산되고 계산 결과 `complete`가 False, `missing`에 "기타 상류" 포함(ADR 0007: 계산하고 표시한다).
9. `list_unlinked`: 이유 3종(협력사 번호가 구매 내역에 없음 / 품번이 구매 내역에 없음 / 품목명이 다름).
10. `suppliers_without_data`: `status` none/blocked, 통화별로 줄이 나뉘고 `amount_sum` 큰 순, `missing_reason` 값, 연결된 제품 자료가 있는 협력사는 빠짐.
11. `record_missing_reason`: 정상 저장(`source='user'`), 빈 사유·빈 담당자 오류, 같은 협력사 덮어쓰기.
12. `mark_reviewed_bulk`: `needs_form`/`needs_naics` 행은 건너뛰고 이유 반환, 나머지는 `reviewed`, 빈 사용자 처리, 한 행 실패가 다른 행을 되돌리지 않음. `POST /lines/review-bulk` API 한 번.
13. `GET /batches/{id}/lines`의 `supplier_link` 값(연결 있음/없음). DB 없이 하려면 `_call` 대체 방식을 기존 시험처럼 쓴다.
14. 공급사 업로드 API: 정상(.csv), `.xls`/`.txt` 400, 5MB 초과 413, 응답에 `changed_line_ids`·`batch_ids`·`errors`, 자료가 자동 연결됨. 임시 파일이 남지 않음(`tempfile` 사용 시).
15. 비숫자(`"abc"`)·`inf`·`nan` 값이 `_parse_data`에서 ValueError.
16. CSV 영문 머리(`supplier_id` 등)와 한글 머리가 같은 결과.
17. 구매 XLSX 업로드 결과가 같은 내용의 CSV와 같은 행 수·열 값(`supplier_part_no` 포함)을 만든다.

## 시험 실행
전과 같이 `.env.test`를 읽어 `.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests/test_supplier_data.py`. 끝나면 전체 `tests`를 한 번 돌린다. 전체 시험이 샌드박스에서 임시 폴더 권한으로 멈추면 샌드박스 밖 실행을 요청하지 말고 요청서에 "전체 시험 못 돌림"이라고 적는다(오케스트레이터가 돌린다).

## 보고서
`docs/tasks/T-18_report.md`를 갱신한다. 완료 조건 ↔ 시험 이름 표에서 `시험 없음`이 남은 항목은 이유를 적는다. 제품 코드를 고쳤다면 무엇을 왜 고쳤는지 따로 적는다.
