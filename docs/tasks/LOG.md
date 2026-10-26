# LOG

한 줄 = 한 사건. 형식: `날짜 | T-번호 | 누가 | 무엇을 | 결과`

| 날짜 | 작업 | 누가 | 무엇을 | 결과 |
|---|---|---|---|---|
| 2026-10-26 | 셋업 | Claude Code | `codex exec` 시험 호출 (read-only, 기본 모델 gpt-5.5) | 실패: ChatGPT 계정에서 gpt-5.5 미지원 (400 model_not_found) |
| 2026-10-26 | 셋업 | Claude Code | `codex exec` 시험 호출 (read-only, `-m gpt-6-luna`, reasoning medium) | 성공: AGENTS.md 자동 로드, 역할·쓰기 권한·막힘 규칙 정확히 답함, 파일 변경 없음, 5,912 토큰 |
| 2026-10-26 | 셋업 | Claude Code | `agy` 1.4.7 시험 호출 (`-p`, `--model gemini-4-argon-medium --mode plan`) | 성공: AGENTS.md와 docs/tasks/README.md를 읽고 역할·쓰기 권한·판정 값을 정확히 답함, 파일 변경 없음. plan 모드의 쓰기·셸 제한 범위는 미확인 |
| 2026-10-26 | 셋업 | Claude Code | herdr 0.9.5 설치, ghg 워크스페이스 생성, `herdr agent start/prompt --wait`로 Codex 시험 | 성공: 37초, 응답 회수, 파일 변경 없음, 완료 시 Windows 시스템 알림 도착(사용자 확인). Codex 신뢰 확인은 사용자가 직접 승인 |
| 2026-10-26 | 셋업 | Claude Code | herdr 패널의 agy(plan 모드)에 셸 명령·파일 생성 시험 | 부분: 셸 명령마다 권한 요청으로 `blocked`. 오케스트레이터의 대리 승인은 보안 검사가 거부. plan 모드가 파일 생성은 막지 않음: 권한 요청 없이 시험 파일이 만들어짐(삭제함) |
