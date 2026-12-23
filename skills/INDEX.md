# N100 정예 공용 스킬 INDEX (13코어 라우팅 · 2026-12-22 CORE-016)

> 스킬 선택은 `공유/스킬/skill_map.json` + `skill_router.py --match` 1줄로도 한다. 목록 통독 금지.
> 13코어 물리 통합 중 1단계(검증·큐 코어 2개) 완료 2026-12-22, 나머지 11개는 다음 그룹. 이 표는 라우팅 정본이다.

- 원인/상태 진실 확인 -> `5why-root-cause` / `worker-truth-check`  (core-5why-truth)
- 패치 완료 전 실전 검증 -> `core-verify-gate/verify-before-done` / `core-verify-gate/verification` / `core-verify-gate/monitoring`  (1단계 완료 2026-12-22)
- 티켓 발급·선점·마감·버스 -> `core-queue-ops/queue-ticket-ops` / `core-queue-ops/ticket-file-lock-modular` / `core-queue-ops/factory-supervisor` / `core-queue-ops/execution-change`  (1단계 완료 2026-12-22)
- 0토큰 도구·대용량 ZIP -> `zero-token-toolbox` / `proactive-improvement-discovery`  (core-zero-token)
- 아카이브·백업DR·인증만료 -> `archive-with-refcheck` / `auth-precheck` / `backup-restore-drill` / `memory-canonical-path-governance` / `system-maintenance`  (core-safety-backup-auth)
- 4대 앱 HTML/UI/디자인 수정 -> `app-html-safe-patch` / `human-ui-design` / `design-system-ivory-dark`  (core-app-ui-design)
- 투자 4대 엔진(READ_ONLY) -> `invest_standard` / `invest-skill-pack` / `investment` / `stock-analysis`  (core-invest-engine)
- 차분남/ICT/삼촌 매매법 -> `chabun-chart-analyzer` / `chabun-trading-method` / `ict-circle-trading` / `uncle-chart-trading-method`  (core-invest-playbooks)
- 텔레그램/유튜브 수집 -> `telegram-telethon-watch` / `telegram-analysis-pipeline` / `youtube-smart-capture`  (core-ingest-tg-yt)
- 공부앱(부교공 기계일반+NCS) -> `youtube-textbook-delivery` / `knowledge-storage`  (core-study-textbook)
- 프록시/모델 라우팅 -> `proxy-infrastructure-stabilization` / `hermes-proxy-dynamic-routing` / `hermes-profile-model-sync` / `model-benchmark`  (core-infra-proxy)
- 웹 크롤링(scrapling) -> `scrapling` / `information-collection`  (core-web-crawl)
- 스킬 양식 -> `_templates`  (core-skill-template)

## 이전 INDEX.md 내용(참고)
# Legacy archive
SKILLS_5YEAR_STRUCTURE_GOVERNANCE.md.bak -> SKILLS_5YEAR_STRUCTURE_GOVERNANCE.md

# 스킬 선택은 공유/스킬/skill_map.json + skill_router.py --match 1줄로 한다 (261220-SKL1). 목록 통독 금지.

- **verify-before-done** (`skills/verify-before-done/SKILL.md`) — 패치 후 실제 1회 실행·rc=0 영수증 확인 전 완료 금지
- **auth-precheck** (`skills/auth-precheck/SKILL.md`) — 네이버·Google OAuth·Telegram 세션 만료 0원 사전 감지
- **app-html-safe-patch** (`skills/app-html-safe-patch/SKILL.md`) — 4대 앱 백업·모듈 정본 일치·HTTP 200·JS 문법 검사 세트
- **queue-ticket-ops** (`skills/queue-ticket-ops/SKILL.md`) — 티켓 발급·보류 해제·마감 앞머리/ready/owner 표준 규격
- **archive-with-refcheck** (`skills/archive-with-refcheck/SKILL.md`) — 아카이브 무삭제 이동 전 코드·타이머·크론 역참조 스캔

- `public-event-0token`: 0토큰 공공기관 무료 이벤트·공모전 하루 1회 자동 수집/조회 (`r70` 합체)
- `runtime-verify-no-silent-fail` — 실환경(`venv`) 1회 `rc=0` · `import *`/`rXX` AST · `except: pass` 금지 3대 검수 스킬

- `cookie-0token-crawl`: 봇 차단 로그인 사이트(네이버·스레드 등) 쿠키 JSON(0600) 주입 0토큰 증분 수집 표준
