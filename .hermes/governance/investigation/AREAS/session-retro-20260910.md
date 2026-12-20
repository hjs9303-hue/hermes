유형: area
상태: 확정
검증상태: 검증됨
마지막검증일: 2026-09-10
재검증조건: []
다음행동: ""
근거:
  - LESSON-20260910-session-token-bloat-and-proxy-resilience.md
  - rebuild_skills_index.py execution (0 collisions)
  - session_start_verify.py PASS (0 failures)
  - systemctl --user status (4 daemons active)
영향:
  - 9대 텔레그램 봇 응답 속도 및 세션 안정성 영구 유지
  - 백그라운드 journal 경고 100% 제거
관련조사:
  - investigation/INDEX.yaml:session-retro-20260910
관련의사결정:
  - DECISION-20260910-session-token-cleanup
관련문제사건:
  - 429 RateLimit caused by oversized prompt tokens (>50k)
  - OfficeCLI MCP connection spam

## 상태: 검증됨
# 세션 원점 회고 및 5년 유지보수 구조 검토 2026-09-10

> 원점 복기 → 놓친 점/비효율/재발 방지 → 최소 부품 교정 → 런타임 검증 → 조사지도 갱신 → 세션정리

## 1. 실행 경로 요약
이번 세션은 "현재 오류나는 곳 더 개선할 곳 없어?" 질의에서 시작하여 9대 텔레그램 봇의 응답 신뢰성 회복, 로컬 LLM 프록시(NVIDIA 10키 풀, 550B 모델) 안정화, 백그라운드 저널 노이즈 제거, 그리고 세션 전반의 구조적 회고 및 5년 복리 유지보수 체계 점검을 목표로 수행했다.
초기에는 봇 무반응의 원인을 외부 모델(StepFun/Nous) 장애로 단정했으나, 실측 결과 각 봇의 `gateway_routing` SQLite 테이블에 과거 대화 기록(5만~18.8만 토큰)이 비대하게 누적되어 새 메시지 유입 시 즉시 모델 한도 초과 및 429 오류를 낸 것이었음을 규명했다.
18개 비대화 세션을 클린 세션으로 초기화하고, OfficeCLI MCP 연결 경고 차단, 스킬 인덱스 내 중복 디렉터리(`telegram-multibot-operations/telegram-multibot-operations`) 정리, 9봇 아키텍처 SSOT 반영, 그리고 회고 LESSON을 생성하여 무결성을 확보했다.

## 2. 5 Why 핵심 분석

### 봇 무반응 및 429 에러
- WHY 1: 사용자가 텔레그램 봇에 메시지를 보냈을 때 일부 봇이 침묵하거나 429를 반환함.
- WHY 2: 봇이 모델에 전송하는 프롬프트 토큰 수가 최대 188,000개에 달해 모델의 단일 요청 한도를 초과함.
- WHY 3: `gateway_routing` 세션 테이블에 과거 대화 히스토리가 정리되지 않고 지속적으로 누적됨.
- WHY 4: 사용자가 수동으로 `/new`를 입력하지 않는 한 기존 세션 ID가 계속 유지되어 대화가 길어질수록 팽창함.
- WHY 5 (근본 원인): 세션 토큰 한도 초과 시 자동으로 새 세션으로 분기하거나 프롬프트 크기를 감시·초기화하는 운영 절차가 누락되어 있었음.
- 대책: 50,000 토큰 초과 세션 즉시 초기화(18건 완료, 잔여 0건) 및 향후 점검 매뉴얼을 LESSON 및 스킬에 명시.

### OfficeCLI MCP 저널 경고 스팸
- WHY 1: `journalctl --user -u hermes-gateway`에 5분마다 `MCP server 'officecli' failed initial connection` 경고가 반복 기록됨.
- WHY 2: `~/.hermes/config.yaml`에 `officecli`가 활성화 상태로 남아 있으나 로컬 바이너리와 표준 STDIO 통신 연결이 원활하지 않음.
- WHY 3: 메인 게이트웨이에서는 officecli 도구를 직접 쓰지 않고 프로필별로 분기됨에도 기본 config에 켜져 있었음.
- 대책: `~/.hermes/config.yaml`에서 `mcp_servers.officecli.enabled: false` 설정으로 백그라운드 서브프로세스 재연결 차단.

## 3. 맥킨지 메타루프 (Meta-Loop)

### 1차 판단
외부 LLM 제공자(Nous/StepFun) 문제로 추정하고 엔비디아 프록시 우회 및 모델 스왑에 집중함.

### 2차 MECE 점검
- 봇 응답 실패 요인 분류:
  1) 인프라/네트워크: 프록시 포트 18081, 텔레그램 웹훅/롱폴링 (모두 정상)
  2) 모델 제공자: Nous 429, NVIDIA API 키 슬롯 (10개 키 정상)
  3) 시스템 내부 데이터: 세션 라우팅 테이블 컨텍스트 크기 (18건 비대화 확인 - 핵심 요인)
  4) 데몬 상태: 4개 유닛 모두 active (정상)

### 3차 메타 반성
- 증상(모델 오류 응답)에 매몰되어 실제 실행 경로로 유입되는 페이로드 크기(프롬프트 토큰 누적)를 1차 조사에서 놓쳤음.
- 실측 우선 원칙에 따라 DB 내부의 `last_prompt_tokens`를 확인한 뒤에야 진정한 병목을 해소할 수 있었음.

### 4차 최종 판단
- 인프라 변경을 최소화하고, 내부 세션 데이터 위생과 설정 파일 보정이라는 '최소 부품'으로 문제를 완벽히 교정함.
- 5년 지속 가능성: 7봇 멀티플렉싱 + 2봇 독립 CLI 브릿지 구조와 세션 토큰 점검 프로토콜로 영구 안정성 확보.

## 4. 효율 분석

### 잘한 점
- `systemctl --user --failed` 및 저널 로그를 전수 조사하여 숨어 있던 MCP 경고를 포착·차단한 점.
- 7개 봇 데이터베이스를 전수 쿼리하여 50k 초과 세션 18건을 정확히 찾아내고 데이터 손상 없이 클린 세션으로 분기한 점.
- 스킬 디렉터리의 중복 중첩 폴더를 찾아 정리하고 `rebuild_skills_index.py`를 통해 collision 0을 확인한 점.
- `session_start_verify.py`를 실행하여 15개 항목 전체 PASS를 실측 입증한 점.

### 비효율 및 아쉬운 점
- 세션 초반에 "외부 API 문제"라는 가설에 편향되어 세션 토큰 누적 상태 조사를 즉시 착수하지 못했던 점.
- 스킬 디렉터리에 남아 있던 중복 폴더(`telegram-multibot-operations/telegram-multibot-operations`)가 사전에 감지되지 않았던 점.

## 5. 최소 부품 교정 내역
1. `~/.hermes/config.yaml`: `mcp_servers.officecli.enabled: false` 적용.
2. `skills/ops/telegram-multibot-operations`: 중복 서브폴더 제거, 9봇 아키텍처 SSOT 반영.
3. `skills/skills_index.json`: 충돌 0건으로 정상 재생성.
4. `governance/lessons/LESSON-20260910-session-token-bloat-and-proxy-resilience.md`: 회고 교훈 생성.

## 6. 런타임 검증 결과
- `systemctl --user status hermes-gateway hermes-antigravity-bot hermes-codex-bot hermes-llm-proxy`: 4개 데몬 정상 가동.
- `python3 scripts/runtime_identity_verify.py`: 통과 identity check (findings=0).
- `python3 scripts/session_start_verify.py`: 15개 항목 전체 PASS (0 failures).
- 50k 초과 세션: 0건.

## 7. 세션정리 5단계 루틴 완료 증명
1. LESSON 작성: `LESSON-20260910-session-token-bloat-and-proxy-resilience.md`
2. 오보 여부 확인: 외부 API 장애로 단정했던 초기 추정 교정 완료.
3. MISJUDGMENT 등록: 등록 기준(구조적 재발 방지)에 따라 LESSON에 원인과 대책을 완전 통합.
4. 경로맵 및 INDEX.yaml 업데이트: 본 회고 문서 및 조사 색인 반영.
5. DECISION 정리 및 세션 인수인계: `governance/SESSION_RESUME.md` 갱신.
