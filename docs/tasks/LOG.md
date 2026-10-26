# LOG

한 줄 = 한 사건. 형식: `날짜 | T-번호 | 누가 | 무엇을 | 결과`

| 날짜 | 작업 | 누가 | 무엇을 | 결과 |
|---|---|---|---|---|
| 2026-10-26 | 셋업 | Claude Code | `codex exec` 시험 호출 (read-only, 기본 모델 gpt-5.5) | 실패: ChatGPT 계정에서 gpt-5.5 미지원 (400 model_not_found) |
| 2026-10-26 | 셋업 | Claude Code | `codex exec` 시험 호출 (read-only, `-m gpt-6-luna`, reasoning medium) | 성공: AGENTS.md 자동 로드, 역할·쓰기 권한·막힘 규칙 정확히 답함, 파일 변경 없음, 5,912 토큰 |
