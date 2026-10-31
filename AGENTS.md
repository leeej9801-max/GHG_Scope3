# GHG_Scope3 — 에이전트 공통 규칙

AI를 활용한 GHG Protocol Scope3 배출량 산정·검증 도구. 포트폴리오 프로토타입(사업화 확장 여지).
이 파일이 모든 에이전트(Claude Code 서브에이전트, Codex, Cursor 등)의 규칙 원본이다. `CLAUDE.md`는 이 파일을 불러오기만 한다.

## 먼저 읽을 것

1. `docs/adr/` — 확정된 결정. 특히 `0001-project-scope-and-research-plan.md`(범위·사용자·기준 문헌·일정)
2. `docs/research/_index.md` — 조사 문서 목록과 상태 (로컬 전용, gitignore)
3. `docs/research/_sources.md` — 출처 목록과 확인 여부 (로컬 전용, gitignore)
   - 워크트리에는 gitignore된 파일이 없다. 워크트리에서는 절대경로 `C:\dev\ghg\GHG_Scope3\docs\research\`로 읽기만 한다.
4. `GLOSSARY.md` — 있으면 그 용어를 쓴다

## 역할 분담

AI는 후보·설명, 계산은 코드, 결정은 사람. 배출량 숫자를 LLM이 직접 계산하지 않는다.

## 소통 규칙

- 산정식·지표·비교 축을 정하거나 실험을 시작하기 전에: 각 항을 풀어쓰고, 가짜 숫자로 예시 계산을 보이고, 틀릴 수 있는 경우와 발표용 KPI를 설명한다. 사용자가 "이해했다"고 하기 전에는 시작하지 않는다. 한 번에 비교하는 축이 3개를 넘으면 먼저 경고한다.
- 중요한 결정 전에는 선택지별 장단점, 대안, 추천과 이유를 함께 낸다.
- 처음 나오는 용어는 쓰기 전에 짧게 풀어쓴다.
- 요청하지 않은 변경, 이미 진행한 구조의 변경은 먼저 묻는다.
- 한국어로 건조하고 명확하게 쓴다. 설계 질문에는 규모·비용·시간을 숫자로 답하고, 추정이면 추정이라고 표시한다.

## 조사·문서 규칙

- 모든 주장에 출처를 단다. 출처는 `docs/research/_sources.md`에 등록하고 문서에서는 ID(예: `[S012]`)로 인용한다.
- "없다/부족하다/공백" 같은 결론은 어느 범위를 본 결과인지 먼저 적는다. 일부만 봤으면 결론이 아니라 **가설**로 표기한다.
- 모르는 값(배출계수, 단위, 비중, 플랫폼 기능)은 추정으로 채우지 않는다. `정보 필요`로 비워 둔다.
- 문서에는 확인된 사실만 쓴다. 목표·미측정은 그렇게 표시한다.
- 바뀔 수 있는 숫자는 원천 문서 한 곳에만 두고 나머지는 링크한다. 숫자가 바뀌면 grep으로 전부 찾아 한 번에 고친다.
- 코드 동작·기록 내용을 단정하기 전에 해당 파일을 먼저 읽는다. 확인 못 했으면 `확인 필요`로 표시한다.
- 유료 문헌(ISO 14064)은 원문을 쓰지 않는다. 공개 요약·2차 자료로 대체하고 `2차 출처`로 표시한다. 원문 발췌를 공개 경로에 두지 않는다.
- 작업 부산물(임시 파일, 시험 결과)은 프로젝트 밖 임시 폴더에 둔다. 작업 끝에 새 파일을 점검한다.
- 조사 문서를 만들거나 고치면 `_index.md`의 상태를 갱신한다.
- 결정은 내린 턴에 `docs/adr/`에 기록한다.

## 코드 규칙

- 공통 파이프라인(입력 정리 → 분류 → 활동량 × 배출계수 계산 → 품질 점검 → 증빙)을 두고, 카테고리 모듈은 입력 스키마·허용 산정 방법·품질 점검 규칙만 정의한다. 산정 방법 모듈은 카테고리끼리 공유한다.
- 구현하는 카테고리에 필요한 인터페이스만 만든다. 추측성 일반화(플러그인 로더 등)는 만들지 않는다.
- 합성 데이터에는 도메인 규칙을 검사하는 assert를 같이 둔다.
- 평가 도구는 앱과 같은 함수를 호출한다.

## 에이전트 오케스트레이션 (ADR 0002)

> **모드 전환 (ADR 0010)**: 아래 절은 모드 A(Claude Code 오케스트레이터) 기준이다. 현재 모드는 사용자가 선언한다. 2026-11-01(일) 23:59까지는 모드 C: Codex가 기획·지시문·구현·1차 점검을 맡고, 사용자 승인 없이 main 병합·본 DB 변경을 하지 않는다. 인수인계는 `docs/tasks/인수인계_Codex.md`.

사용자는 에이전트 사이에서 내용을 전달하지 않는다. Claude Code가 오케스트레이터로서 작업을 전달하고, 결과는 `docs/tasks/` 파일로 주고받는다. 양식은 [docs/tasks/README.md](docs/tasks/README.md)를 따른다.

- **구현(Codex)**: herdr 패널에서 실행한다. 사용자가 진행 상황을 화면으로 보고, 완료 시 Windows 시스템 알림을 받는다.
- **리뷰(agy)**: 헤드리스 `agy -p`로 실행한다. 대화형 agy 패널은 셸 명령마다 사람 승인을 기다려 무인 리뷰에 쓸 수 없다 (ADR 0002 시험 결과).

### 역할

| 에이전트 | 역할 | 쓰기 권한 |
|---|---|---|
| Claude Code | 기획, 조사, 설계, 지시문 작성, 디스패치, **최종 코드 점검**, 병합 | 메인 체크아웃 |
| Codex CLI | 지시문 단위 구현, 버그 수정 | 자기 워크트리만 |
| Antigravity CLI (`agy`) | 조사 보조, `확인 필요` 항목 독립 재확인. **구현 리뷰는 하지 않는다** (2026-10-27 사용자 결정) | 없음. 결과는 표준 출력으로 내고, 오케스트레이터가 `T-xx_요청서.md`로 저장한다 |

`agy`를 쓸 수 없는 상황(로그인 만료, 한도 소진)에는 `codex exec review`로 리뷰한다. 이때 리뷰 파일에 "같은 도구 리뷰"라고 적는다.

### 흐름

1. Claude Code가 `docs/tasks/T-xx_지시문.md`를 쓰고 커밋한다. 커밋하지 않은 파일은 워크트리에 보이지 않는다.
2. 작업마다 워크트리를 만든다: `git worktree add C:\dev\ghg\GHG_Scope3-wt\T-xx -b task/T-xx`
3. 작업마다 herdr 워크스페이스를 만들고 Codex를 띄운다. 서로 독립된 작업은 워크스페이스를 따로 만들어 동시에 실행해도 된다.
4. `herdr agent prompt … --wait` 또는 헤드리스 `codex exec`로 지시문을 전달한다. 오케스트레이터는 요청서를 읽고 바로 최종 점검(5번)으로 간다.
   - 구현 작업의 agy 1차 리뷰는 2026-10-27부터 하지 않는다 (사용자 결정). T-04·T-05·T-08a·T-06에서 agy는 지시문 대조는 잘했지만 계산·판정 논리와 데이터 정합성 결함(T-08a 판정, T-06 PVC 계수·중복 행 정답)을 연속으로 놓쳐 최종 점검을 줄여 주지 못했다.
   - Codex가 `blocked`가 되면 `herdr agent read`로 이유를 읽고 사용자에게 알린다. **에이전트의 권한·신뢰 프롬프트를 오케스트레이터가 대신 승인하지 않는다.** 자동 모드 보안 검사가 거부한다.
   - 폴더 신뢰 확인(`Trust this folder?`)은 사용자가 herdr 화면에서 직접 Enter를 눌러 통과시킨다. 새 워크트리 경로마다 뜨는지는 `확인 필요`다.
5. Claude Code가 최종 점검한다: diff를 직접 읽고, 시험을 직접 실행하고, 지시문 완료 조건·ADR·AGENTS.md 코드 규칙과 대조한다. 결함이 있으면 `T-xx_점검.md`에 적고 Codex에 수정 지시한다.
   - 결함 수정이 15줄 이하면 Claude Code가 작업 브랜치에서 직접 고치고 커밋한다. 무엇을 고쳤는지 `T-xx_점검.md`와 LOG에 적는다 (사용자 결정, 2026-10-27).
   - Codex 샌드박스에서는 `uv`·Docker가 보이지 않는다 (T-04). 시험 실행은 Claude Code가 한다. 요청서의 커밋·완료 서술은 `git log`·`git status`로 확인한다.
6. 최종 점검을 통과하면 병합 승인을 사용자에게 요청한다. 병합 뒤 워크트리를 지운다: `git worktree remove C:\dev\ghg\GHG_Scope3-wt\T-xx`
7. 각 단계를 `docs/tasks/LOG.md`에 한 줄씩 기록한다. 작업마다 재지시 횟수와 최종 점검에서 찾은 결함 수를 적는다.

### 위임 효율 보고 (사용자 지시, 2026-10-26)

위임의 목적은 Claude Code의 토큰 절감이다. 수정 지시가 오히려 토큰을 더 쓰면 목적에 어긋난다. 다음 중 하나면 작업을 멈추고 사용자에게 보고한다. 보고에는 재지시 횟수, 결함 수·종류, 직접 구현했을 때와의 비용 비교(추정이면 추정 표시)를 넣는다.
- 한 작업의 재지시가 2회를 넘는다.
- 최종 점검에서 Codex 요청서가 "완료"라고 한 항목의 중대한 결함(계산 오류, 지시문 범위 위반, 시험 누락)이 연속 2개 작업에서 나온다.
- 수정 지시를 쓰고 다시 점검하는 비용이 직접 구현하는 비용보다 클 것으로 판단된다.

### 실행 명령 (herdr 0.9.5, codex-cli 0.163.0, agy 1.4.7에서 확인)

herdr는 설치 직후 열려 있던 셸의 PATH에 없을 수 있다. 그럴 때는 `$env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')`로 갱신한다. 사용자가 herdr 화면을 보려면 별도 터미널 창에서 `herdr`를 실행해 같은 세션에 붙는다.

```powershell
# 구현 1) 작업 워크트리 폴더로 herdr 워크스페이스 생성 → 출력 JSON의 root_pane.pane_id를 쓴다
herdr workspace create --cwd C:\dev\ghg\GHG_Scope3-wt\T-xx --label T-xx --focus

# 구현 2) 그 패널에 Codex 시작. 쓰기는 워크트리 안으로 제한. 모델은 -m으로 명시
herdr agent start codex-T-xx --kind codex --pane <pane_id> --timeout 90000 -- -m gpt-6.1-sol -s workspace-write -c model_reasoning_effort="medium"

# 구현 3) 지시문 전달. --wait는 idle/done/blocked 중 하나가 될 때까지 기다린다
herdr agent prompt codex-T-xx "docs/tasks/T-xx_지시문.md를 읽고 수행한 뒤 docs/tasks/T-xx_요청서.md를 써라" --wait --timeout 1800000

# 구현 4) 결과 읽기, 상태 확인
herdr agent read codex-T-xx --source recent-unwrapped --lines 60
herdr agent get codex-T-xx

# 구현 대체 (herdr를 쓸 수 없을 때): 헤드리스. 화면에는 보이지 않는다
codex exec -C C:\dev\ghg\GHG_Scope3-wt\T-xx -s workspace-write -m gpt-6-luna -o C:\dev\ghg\GHG_Scope3-wt\T-xx\docs\tasks\T-xx_codex-last.md "docs/tasks/T-xx_지시문.md를 읽고 수행한 뒤 docs/tasks/T-xx_요청서.md를 써라"

# 리뷰: 헤드리스 agy. 결과는 표준 출력으로 받아 파일로 저장
agy -p "docs/tasks/T-xx_지시문.md의 완료 조건 기준으로 task/T-xx 브랜치의 diff를 리뷰하고, docs/tasks/README.md의 리뷰 양식으로 답하라" --model gemini-4-argon-medium --mode plan --print-timeout 600s | Out-File -Encoding utf8 docs\tasks\T-xx_리뷰.md

# 리뷰 대체 (agy 불가 시)
codex exec review
```

- 모델은 `-m`으로 명시한다. 사용자 전역 설정(`~/.codex/config.toml`)의 `gpt-5.5`는 현재 모델 목록(`codex debug models`)에 없어 ChatGPT 계정에서 400 오류가 난다 (2026-10-26 확인). 목록에 있는 모델은 `gpt-6.1-sol`, `gpt-6.1-terra`, `gpt-6-luna`이다 (2026-10-29 사용자 지정: 구현은 `gpt-6.1-sol` 사용).
- `agy` 1.4.7 (2026-10-26 확인). 설치 경로 `C:\Users\leeej\AppData\Local\agy\bin\agy.exe`. 설치 직후 열려 있던 세션은 PATH를 못 읽으므로 새 세션이나 `$env:Path` 갱신이 필요하다.
  - 모델은 `--model`로 명시한다. 교차 리뷰의 목적상 Claude 계열이 아닌 `gemini-4-argon-medium`을 쓴다. 목록은 `agy models`.
  - `--mode plan`을 쓴다. 단 plan 모드는 **읽기 전용이 아니다**: 파일 생성이 권한 요청 없이 실행됐다 (2026-10-26 확인, 대화형 패널). 셸 명령은 권한을 묻는다. 헤드리스 `-p`에서 셸 명령이 어떻게 처리되는지는 `확인 필요`다. 리뷰어의 쓰기 금지는 plan 모드가 아니라 지시문 규칙과 리뷰 후 `git status` 확인으로 지킨다.
  - `--dangerously-skip-permissions`는 쓰지 않는다.
  - 헤드리스 agy는 `search_web`(검색 요약)만 쓰고 원문을 열지 못한다. **근거 URL을 지어낼 수 있다**: T-02에서 근거 URL 4개가 모두 404였다 (2026-10-26). agy 결과는 2차 출처로 취급하고, 문서에 쓰기 전에 핵심 주장을 오케스트레이터가 원문으로 대조한다.
  - agy의 검색 출처 URL은 `vertexaisearch.cloud.google.com/grounding-api-redirect/...` 리다이렉트로 온다. 실제 주소는 오케스트레이터가 `curl -s -o /dev/null -w "%{redirect_url}" <URL>`로 푼다 (T-03에서 확인).
  - 대화 기록은 `~\.gemini\antigravity-cli\brain\<conversation-id>\.system_generated\logs\transcript_full.jsonl`에 남는다. 출력 저장에 실패해도 여기서 되찾을 수 있다.
- 디스패치 스크립트(PowerShell 5.1)에 한글 문자열을 직접 쓰지 않는다. BOM 없는 UTF-8 스크립트를 ANSI로 읽어 프롬프트와 파일 이름이 깨진다 (T-01·T-02에서 발생). 한글 파일 이름은 파일 시스템에서 찾아 쓰고, 출력 파일은 `[IO.File]::WriteAllLines`에 UTF-8 인코딩을 명시해 쓴다.
  - 모델 목록에 `claude-*`와 `gpt-oss-*`도 있지만, 같은 계열 리뷰를 피하려고 쓰지 않는다.
- herdr 시험 결과 (2026-10-26): `herdr agent prompt … --wait`는 작은 작업 기준 37초 만에 `done`으로 반환했고 응답 회수가 됐다. `--wait`를 `--timeout` 없이 쓰면 무한정 기다릴 수 있으므로 항상 `--timeout`(ms)을 준다.
- herdr의 `agent start`는 패널이 셸 프롬프트 상태일 때만 된다. 패널 분할은 `herdr pane split <pane_id> --direction right|down --cwd <경로> --no-focus`.
- `--dangerously-bypass-approvals-and-sandbox`는 쓰지 않는다.
- `codex exec --worktree`(Codex 관리 워크트리)는 쓰지 않는다. 위치와 브랜치를 오케스트레이터가 정한다.
- **Codex 실행 전 확인 (2026-10-27 장애에서 배운 것)**:
  - Codex 데스크톱 앱이 켜져 있으면 CLI 샌드박스의 셸 명령이 응답하지 않았다(첫 파일 읽기부터 1분 넘게 멈춤, 단일·병렬·herdr·헤드리스 모두). 앱을 끄자 단일·병렬 모두 명령당 2~5초로 정상이 됐다. 원인은 추정이다. 디스패치 전에 `codex.exe app-server` 프로세스가 있으면 사용자에게 앱을 꺼 달라고 한다.
  - herdr 워크스페이스는 PowerShell에서 만든다. bash(Git Bash)에서 `--cwd`를 넘기면 작업 폴더가 홈(`~`)으로 잡혔다. Codex를 띄운 뒤 지시문을 보내기 전에 `herdr agent get`의 `cwd`가 워크트리인지 확인한다.
  - herdr `agent prompt`로 보낸 긴 지시문이 입력창에만 들어가고 제출되지 않는 일이 2번 있었다. Enter 전송은 보안 검사가 거부한다. 이때는 사용자에게 Enter를 부탁하거나 헤드리스 `codex exec`로 바꾼다. 헤드리스는 `< /dev/null`로 표준 입력을 닫는다.
  - 지시문에 "파일은 `Get-Content -Encoding utf8`로 읽어라"를 넣는다. PowerShell 5.1이 BOM 없는 UTF-8 한글 파일을 ANSI로 읽어 깨진다.
  - 헤드리스 `codex exec`(승인 정책 never)에서는 Codex가 커밋하지 못한다. 워크트리의 git 메타데이터(`.git/worktrees/T-xx`)가 샌드박스 쓰기 범위 밖이다(T-05·T-08a). 작업자 산출물은 오케스트레이터가 `task/T-xx`에 커밋하고 메시지에 그 사실을 적는다.

### 시험 실행과 요청서 양식 (사용자 결정, 2026-10-27)

- 시험 전용 DB: 컨테이너 `ghg-db` 안의 `ghg_test`(역할 `ghg_test`, 별도 비밀번호). 접속 값은 저장소 루트 `.env.test`(gitignore)에 있다. 본 DB(`ghg`)의 비밀번호는 작업자에게 주지 않는다. 작업자는 `.env.test`를 읽어 환경변수로 쓴다.
- Codex 샌드박스에서 `uv`·Python·DB 접속이 되는지는 `확인 필요`다. 2026-10-27 두 번 시험에서 셸 출력이 비어 원인을 못 가렸다. 다음 디스패치 때 `-c sandbox_workspace_write.network_access=true`를 주고 첫 작업으로 확인시킨다. 안 되면 시험 실행은 오케스트레이터가 한다. **2026-10-27 T-16에서 `network_access=true`로도 `uv`·Python을 못 찾아 시험을 실행하지 못했다(원인 추정: 샌드박스 계정이 사용자 프로필의 uv Python을 못 읽음). 시험 실행은 오케스트레이터가 하고, 작업자 요청서의 '시험 통과'는 증거로 쓰지 않는다.**
- 작업자의 "시험 통과" 보고는 증거로 쓰지 않는다. 오케스트레이터가 직접 실행한다.
- 요청서에 "완료 조건 ↔ 시험 이름" 표를 넣는다. 시험이 없는 완료 조건은 `시험 없음`으로 적는다.

- **Codex가 시험을 돌리게 하는 방법 (2026-10-27 진단·확인)**: 원인은 샌드박스 계정(`CodexSandboxOnline`)이 `C:\Users\leeej\AppData\Roaming\uv\python`(uv가 받은 Python)을 읽지 못해 `.venv`의 `python.exe`와 `uv`가 실행되지 않는 것이었다.
  1. Python을 접근 가능한 곳에 한 번 설치: `UV_PYTHON_INSTALL_DIR=C:\dev\ghg\_tools\py uv python install 3.12` (설치 완료, 저장소 밖)
  2. **디스패치 전에 오케스트레이터가 워크트리 `backend`에서** `UV_LINK_MODE=copy uv sync --python C:\dev\ghg\_tools\py\cpython-3.12-windows-x86_64-none\python.exe`로 `.venv`를 만든다. 작업자는 `uv`를 쓰지 않는다.
  3. 작업자는 `.env.test`를 읽어 `$env:KEY`로 설정한 뒤 `cd backend; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests/...`로 실행한다. `-p no:cacheprovider`가 없으면 출력이 돌아오지 않는 일이 있었다(원인 미확인). 3개 시험에 약 40초.
  4. 확인: T-16 워크트리에서 단위 시험 3개와 DB 시험 2개(skip 0)가 Codex 샌드박스에서 통과.
  5. 그래도 작업자의 "통과" 보고는 증거로 쓰지 않고 오케스트레이터가 다시 실행한다. 새 의존성을 추가한 작업은 오케스트레이터가 `uv sync`를 다시 해야 한다.

### 작업자·리뷰어 규칙

- 지시문의 "범위" 밖 파일은 고치지 않는다.
- 막히면 추측으로 진행하지 않는다. 요청서에 `상태: 막힘`과 결정이 필요한 점을 적고 멈춘다. 오케스트레이션 중에는 사용자에게 즉답을 구할 수 없기 때문이다.
- 지시와 달라진 점, 확인 못 한 것은 요청서에 숨기지 않고 적는다.
- 리뷰어는 코드를 고치지 않는다. 판정과 근거만 쓴다.
- 커밋은 작업자가 자기 브랜치(`task/T-xx`)에만 한다. `main` 병합은 사용자 승인 후 Claude Code만 한다. push는 하지 않는다.

## Agent skills

### Issue tracker

Issues live in GitHub Issues (`leeej9801-max/GHG_Scope3`), via the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Default vocabulary: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` + `docs/adr/` at the repo root. See `docs/agents/domain.md`.
