# 0002. 에이전트 오케스트레이션: Claude Code 오케스트레이터 + herdr 패널(구현) + 헤드리스 agy(리뷰) (A2)

- 상태: 채택
- 날짜: 2026-10-26
- 결정 방식: 선택지 비교 후 사용자 확인

## 맥락

Claude Code, Codex CLI, Antigravity CLI 세 도구를 함께 쓴다. 사용자가 도구 사이에서 내용을 직접 옮기면 그 전달이 병목이 된다. 사용자는 전달을 자동화하고 작업을 병렬로 나누기를 원한다.

작업 환경은 Windows 11이다. WSL에는 Linux 배포판이 없다(`docker-desktop`만 있음). codex-cli 0.163.0은 설치되어 있고, `agy`는 설치되어 있지 않다.

## 검토한 선택지

| 안 | 내용 | 기각·채택 이유 |
|---|---|---|
| herdr | 에이전트 상태를 보여 주는 터미널 멀티플렉서 | 처음에는 "macOS·Linux 전용이라 WSL이 필요하다"는 2차 기사만 보고 기각했으나 **틀린 근거**였다. 공식 문서는 Windows 베타 지원(ConPTY 패널, 시스템 알림, MP3 알림음, Claude Code·Codex·Antigravity CLI 연동 설치)을 명시한다. herdr 자체는 에이전트에 메시지를 자동으로 넘기지 않지만, `herdr agent prompt <이름> "..." --wait`, `herdr agent wait <이름> --until idle` 같은 CLI로 오케스트레이터가 전달할 수 있다. 사용자의 가시성·완료 알림 요구에 맞으므로 시험 대상으로 재검토한다 (아래 "변경 이력") |
| Orca | 워크트리 격리 GUI | Windows를 지원하지만 2차 자료로만 확인했다. 7~9일 일정에 학습 비용이 든다. 상태 화면이 필요해지면 다시 검토한다 |
| MCP 브릿지·Claude Squad | Codex를 MCP 도구로 등록, 또는 tmux 기반 세션 관리 | `codex mcp-server`의 공식 문서를 찾지 못했다. 일부 래퍼는 샌드박스를 끈다. Claude Squad는 tmux와 WSL이 필요하다 |
| **A2 (채택, 2026-10-26 수정)** | Claude Code가 구현은 herdr 패널의 Codex(`herdr agent start/prompt --wait`)로, 리뷰는 헤드리스 `agy -p`로 실행하고, 결과를 `docs/tasks/` 파일로 회수한다 | 사용자는 결정과 병합 승인만 한다. 구현 진행을 화면으로 보고 완료 알림을 받는다. 지시문·요청서·리뷰·LOG 기록이 포트폴리오 근거로 남는다. 처음에는 herdr 없이 헤드리스 `codex exec`만 쓰는 안으로 채택했으나, 사용자가 진행 상황이 안 보이는 점을 병목으로 꼽아 herdr를 시험한 뒤 구현 경로를 바꿨다 |

## 결정

- 역할: Claude Code는 기획·설계·디스패치·병합, Codex는 구현, Antigravity는 리뷰·테스트·사실 재확인을 맡는다.
- 핸드오프: `docs/tasks/`에 둔다. git이 추적하고 공개된다.
- 격리: 작업마다 `C:\dev\ghg\GHG_Scope3-wt\T-xx` 워크트리와 `task/T-xx` 브랜치를 쓴다.
- 안전: 샌드박스는 `workspace-write`를 쓴다. 샌드박스 우회 옵션은 금지한다. `main` 병합은 사용자 승인 후에만 하고, push는 하지 않는다.
- 세부 규칙은 `AGENTS.md`의 "에이전트 오케스트레이션" 절에 둔다.

## 변경 이력

- 2026-10-26 정정: herdr 기각 근거("Windows 미지원, WSL 필요")를 공식 문서(herdr.dev, /docs/windows-beta/, /docs/agent-automation/) 기준으로 바로잡았다. 사용자가 진행 상황이 안 보이고 완료 알림이 없는 점을 병목으로 꼽았다. 헤드리스 `codex exec`·`agy -p`는 herdr 패널에 나타나지 않으므로, herdr를 쓰려면 Codex·agy를 패널에서 띄우고 오케스트레이터가 `herdr agent prompt`로 작업을 전달하는 구조로 바꿔야 한다. 이 구조가 Windows 베타에서 되는지 시험한 결과는 아래에 있다.
- 시험 대상: herdr 0.9.5 stable (windows-x86_64, SHA-256 검증 포함 설치 스크립트).
- 2026-10-26 시험 결과 (herdr 0.9.5, Windows):
  - 설치: 검토한 로컬 `install.ps1`을 사용자 실행 정책(RemoteSigned)으로 실행해 성공. `-ExecutionPolicy Bypass`는 자동 모드 보안 검사가 거부했다. 설치 위치 `C:\Users\leeej\.herdr\`, 사용자 PATH 수정.
  - `herdr agent start codex-worker --kind codex --pane <id> -- -m gpt-6-luna -s read-only`: Codex가 폴더 신뢰 확인에서 `blocked`로 멈췄다. 사용자가 직접 Enter를 눌러 통과시켜야 했다(저장되는 보안 설정이라 오케스트레이터가 대신 누르지 않음). 사용자는 앱 안 Terminal 패널에서 키가 안 먹어 별도 터미널 창으로 herdr에 붙었다.
  - `herdr agent prompt codex-worker "..." --wait --timeout 180000`: 성공. 37초 만에 `done`으로 반환, 응답 읽기(`herdr agent read`) 성공, 파일 변경 없음.
  - `herdr agent start agy-reviewer --kind agy --pane <id> -- --model gemini-4-argon-medium --mode plan`: 성공(`idle`, 준비 완료).
  - **agy `--mode plan`은 파일 생성을 막지 않았다.** 요청한 시험 파일 `docs/tasks/_plan_mode_test.txt`가 권한 요청 없이 실제로 만들어졌다(시험 후 삭제). "plan 모드 = 읽기 전용"으로 믿으면 안 된다.
  - agy는 plan 모드에서도 **셸 명령(`git status --short`)마다 권한을 묻고 `blocked`로 멈춘다.** 대화형 패널에서는 사람이 승인해야 진행된다. `herdr agent send-keys`로 오케스트레이터가 승인하는 것은 자동 모드 보안 검사가 거부했다. 따라서 대화형 agy 패널은 무인 리뷰에 쓸 수 없다. 헤드리스 `agy -p`에서 셸 명령이 어떻게 처리되는지는 확인하지 못했다 (`확인 필요`).
  - 완료 시 Windows 시스템 알림이 왔다 (사용자 확인, Codex 시험 완료 시점). 알림음은 따로 확인하지 않았다.
  - 결론: 가시성(패널 화면)과 완료 알림 요구는 herdr로 충족된다. 단 이 경로는 Codex 같은 구현 작업자에게 쓴다. 무인 리뷰는 헤드리스 `agy -p`로 하며, 그 셸 명령 처리는 첫 리뷰에서 확인한다.

## 결과

- 비대화형 실행 중에는 도구가 사용자에게 물을 수 없다. 그래서 막히면 요청서에 기록하고 멈추는 규칙이 필요하다.
- 구현 진행은 herdr 화면에서 실시간으로 본다. 헤드리스로 실행하는 리뷰는 화면에 나타나지 않고 결과 파일로 확인한다.
- herdr는 Windows 베타다. 설치 스크립트가 사용자 PATH를 수정한다. 제거하려면 `C:\Users\leeej\.herdr`를 지우고 사용자 PATH에서 herdr 항목을 뺀다.
- Codex의 폴더 신뢰 확인은 사용자가 직접 승인해야 한다. 새 워크트리마다 뜨는지는 첫 구현 작업에서 확인한다 (`확인 필요`).
- 도구마다 사용량 한도가 따로 소모된다.
- 지시문은 커밋해야 워크트리에 보인다. 그래서 디스패치 전에 커밋이 필요하다.
- `agy` 1.4.7을 설치하고 헤드리스 시험 호출에 성공했다(2026-10-26). 교차 리뷰는 Gemini 계열 모델(`gemini-4-argon-medium`)로 한다. `agy`를 쓸 수 없을 때만 `codex exec review`로 대신하며, 이 경우 같은 계열 리뷰라는 점을 리뷰 파일에 적는다.
- `agy --mode plan`이 쓰기·셸 실행을 어디까지 막는지는 확인하지 않았다. 리뷰어가 테스트를 실행할 수 있는지는 첫 리뷰 작업에서 확인한다.

## 추가 결정 (2026-10-29, 사용자 결정): 실험 작업 한정 agy 코드 작성 허용

- 배경: Codex 주간 한도가 거의 소진됐다. 그동안 agy는 조사·재확인만 하고 코드를 쓰지 않았다.
- 시험 결과(2026-10-29, 헤드리스 `agy -p`): `--mode plan`은 계획서만 쓴다. `--mode accept-edits`는 파일을 쓰지만 셸 명령은 권한 프롬프트를 못 띄워 자동 거부된다. `permissions.allow` 규칙을 주면 명령이 시작되지만 결과가 돌아오지 않았다(원인 미확인). 그래서 agy는 코드를 **쓰기만** 하고, 시험 실행은 오케스트레이터가 한다.
- 결정: `docs/experiments/`의 실험 작업(E1~E5)에 한해 agy가 워크트리에서 `--mode accept-edits`로 코드를 쓸 수 있다. 커밋과 병합은 오케스트레이터가 한다. `--dangerously-skip-permissions`는 쓰지 않는다. 구현 리뷰를 agy에 맡기지 않는 기존 결정은 그대로다.
- 위임 효율 보고 기준(재지시 2회 초과 등)은 agy에도 같이 적용한다. 이 시험 운영 결과를 보고 확대·철회를 정한다.
