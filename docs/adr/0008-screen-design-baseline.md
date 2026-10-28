# 0008. 화면은 외부 시안(design-flow-harness)을 기준으로 하고, 화면 용어는 "협력사"로 쓴다

- 상태: 확정 (2026-10-28, 사용자 결정)
- 바꾸는 것: ADR 0006의 방향(LCI-Match 화면을 복사해 맞춘다), ADR 0007 결정 6의 "LCI-Match·food_system 완성도 기준 정리" 단계
- 관련: ADR 0006, ADR 0007

## 맥락

사용자가 다른 저장소(`C:\dev\designflowherness\designflowharness`)에서 이 도구의 화면 시안을 만들어 넘겼다. 화면 6개와 상태 11개로 되어 있고, ADR 0007의 흐름(협력사 자료 별도 화면, 점검·확정 화면 없음, 검토 표 일괄 "검토 완료")과 맞는다. 색은 LCI-Match 파랑·흰 팔레트를 쓴다.

## 결정

1. **화면 구현의 기준은 시안의 `design/03-design-rules/preview.html`과 `design-rules.md`다.** Figma는 기준이 아니다(화면 5개까지만 있음). LCI-Match·food_system에서 완성도 기준을 따로 뽑는 단계는 하지 않는다. 앞으로는 LCI-Match도 이 시안에 맞춘다.
2. **시안에 없는 색·간격 값은 넣지 않는다.** 필요하면 사용자에게 먼저 묻는다.
3. **구역은 패널(둥근 테두리, 제목줄, 하단 바)로 나눈다.** 같은 모양 카드를 나열하지 않는다. 실험 결과 화면만 타일 격자를 쓴다.
4. **화면 문구는 "협력사"로 쓴다.** ADR, 코드 식별자, DB 열 이름은 "공급사(supplier)"를 그대로 둔다.
5. 시안 안의 숫자는 가짜다. 구현할 때 API 값으로 바꾼다.

## 결과

- 클릭 가능한 흐름 시안: https://claude.ai/artifact/RdajammfvffCcMzCo4hpc4 (preview.html에 화면 이동만 덧붙임. 글꼴은 Artifact 제약으로 Pretendard 대신 Noto Sans KR)
- 시안에 아직 그리지 않은 것: 협력사 자료 "구매 행 고르기" 창, 협력사 자료 올리기 창(양식 열 구성), [내보내기] 메뉴. 프론트 구현 전에 정한다.
