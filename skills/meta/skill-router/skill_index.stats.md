# 스킬 인덱스 통계

- 생성: 2026-12-11T09:34:37+09:00 (build_skill_index.py)
- 전체 264개 = 활성 66 + 트리내 아카이브 0 + 아카이브 198
- 자료 자산(resources) 6개

| 도메인 | 활성 | 아카이브 |
|---|---|---|
| ops | 29 | 84 |
| invest | 17 | 46 |
| misc | 3 | 20 |
| knowledge | 3 | 15 |
| telegram | 6 | 10 |
| content | 0 | 12 |
| study | 7 | 3 |
| meta | 1 | 8 |

## 활성 스킬 목록

- `investment/asset2-quant-screener` (사용 0회, 최근 -) — 11.4만 개념DB + 밸류/수급/모멘텀 스코어 조회
- `chabun-chart-analyzer` (사용 0회, 최근 -) — 차분남의 차트 분석 방법을 헤르메스가 실행할 수 있도록 구현한 분석 스킬. EMA/볼린저/다이버전스/리테스트 패턴을 자동 감지하고, 차분남 원칙
- `investment/chabun-live-radar` (사용 0회, 최근 -) — EMA20/60 정배열 리테스트·볼린저·RSI·거래량 돌파 감시
- `chabun-trading-method` (사용 2회, 최근 2026-09-19) — 차분남(차트분석하는남자) 매매법 학습 및 적용 스킬. 35,515건의 메시지를 마이닝하여 추출한 매매 원칙, 타점 판단 기준, 손절/익절 규칙,
- `investment/daily-market-brief` (사용 0회, 최근 -) — 관심 6종목 스캔 + 플레이북 기반 일일 1장 브리핑 생성
- `investment/investment-automation-pipeline` (사용 1회, 최근 2026-11-20) — Investment automation with systemd socket activation: detect -> judge -> execute
- `investment/investment-validation-loop` (사용 26회, 최근 2026-11-21) — Use when managing the loop from market data to investment judgment, mock executi
- `investment/kobong-oicvd-alert` (사용 0회, 최근 -) — 거래량 2.0x 스파이크 및 20일 지지/저항 플립 포착
- `investment/kobong-trading-method` (사용 7회, 최근 2026-09-15) — 코봉방 전용 매매법. 타점, 트리거, OIP, 볼륨스파이크, 리마인드 시스템 기반 진입/손절/목표.
- `investment/laoer-vr5-calculator` (사용 0회, 최근 -) — 현재가·평단·진행회차(T) 기준 분할매수/리밸런싱 산출
- `investment/multi-guru-confluence` (사용 0회, 최근 -) — 차분남·코봉·삼촌·라오어 관점 동시 타점 채점
- `investment/multi-timeframe-chart-report` (사용 15회, 최근 2026-09-20) — 멀티 타임프레임(주봉·일봉·4시간봉) 분리 차트와 6페이지 완결형 통합 기술적 분석 리포트(PDF)를 생성하고 텔레그램으로 배포하는 스킬. 사용
- `investment/position-risk-guard` (사용 0회, 최근 -) — 계좌 총액·손절가 기준 1~2% 리스크 적정 수량 및 손익비 산출
- `investment/tg37-sentiment-pulse` (사용 0회, 최근 -) — 텔레그램 OCR·텍스트 내 주요 종목 언급 빈도 및 심리 집계
- `uncle-chart-trading-method` (사용 2회, 최근 2026-09-16) — 투자삼촌(uncle_chart777)의 1년봉/달봉 BIAS, 주봉/일봉 유동성(Liquidity) 스윕, FVG/OB 지지저항, 4시간봉 CI
- `investment/uncle-smc-orderblock` (사용 0회, 최근 -) — 오더블록·FVG·유동성 스윕 구간 분석
- `investment/ziten-macro-regime` (사용 0회, 최근 -) — 금리·달러·BTC 도미넌스 기반 위험선호/회피 국면 요약
- `knowledge-storage/knowledge-pipeline-closure-verification` (사용 47회, 최근 2026-12-09) — Audit pipeline closure with runtime process, code path, and DB
- `knowledge/nas-telegram-knowledge-pipeline` (사용 230회, 최근 2026-12-09) — Absorb offline Telegram HTML/photo exports from NAS into 5435 knowledge
- `knowledge-storage/news-knowledge-pipeline-operations` (사용 93회, 최근 2026-11-15) — news-knowledge-pipeline-operations skill
- `meta/skill-router` (사용 0회, 최근 -) — 요청 → skill_index.json 검색 → 1~3개 lazy 로드 → 실행 → 검증. 스킬 240여 개를 프롬프트에 싣지 않는다.
- `execution-change/evidence-based-system-modification` (사용 61회, 최근 2026-11-24) — 시스템 변경 전 실측 기반 증거 수집과 변경 후 검증을 강제하는 워크플로.
- `leisure/korean-webnovel-scraping` (사용 10회, 최근 2026-08-16) — 뉴토끼(newtoki1.org) 웹소설 회차 수집 및 NAS 03_소설/뉴토끼/<제목>/ 정리 스킬 (IPv4 강제 우회 적용)
- `leisure/tokisync` (사용 0회, 최근 -) — 뉴토끼(newtoki1.org) 웹소설 회차 수집 및 NAS 03_소설/뉴토끼/<제목>/ 정리 스킬 (IPv4 강제 우회 적용)
- `system-maintenance/backup-auto-audit` (사용 11회, 최근 2026-11-03) — Use when auditing backup health for disabled weekly jobs, missing
- `ops/bg-run` (사용 0회, 최근 -) — Runs long command detached and posts result to /events.
- `governance/canonical-structure-governance` (사용 64회, 최근 2026-11-24) — Maintain Hermes long-term structure through SSOT governance, quarantine
- `ops/cron-operations` (사용 124회, 최근 2026-11-21) — 크론 운영 표준: 알림 정책, LLM 호출 빈도, 수동/자동 크론 구분, 도구 실패 시 JSON 직접 편집
- `ops/gateway-restart-with-verification` (사용 25회, 최근 2026-11-17) — gateway 재기동 전/후 실측 건강검사와 복구 보고 자동화.
- `ops/hancom-eq-restore` (사용 0회, 최근 -) — Checks/counts Hancom HyhwpEQ private-use math glyphs in Korean HWP PDFs.
- `ops/hermes-dashboard-operations` (사용 30회, 최근 2026-11-20) — Build/deploy HERMES Dashboard — 13 components, systemd/Caddy, WebSocket, PWA/Tel
- `system-maintenance/hermes-runtime-hygiene` (사용 21회, 최근 2026-11-21) — Clean Hermes tmp/cache/logs and disable unused services without
- `monitoring/hermes-status-check` (사용 19회, 최근 2026-11-22) — Use when <헤르메스 시스템 전체 상태 점검 필요>. Collects system info, memory, CPU, disk, proces
- `ops/invest-brief` (사용 0회, 최근 -) — Pulls live 8082 dashboard snapshot in concise JSON.
- `ops/law-watch` (사용 0회, 최근 -) — Checks Korean law.go.kr effective dates for railway/public enterprise acts.
- `ops/log-compress` (사용 0회, 최근 -) — Compresses log/journal lines into top 15 error patterns.
- `information-collection/model-instability-recovery` (사용 13회, 최근 2026-09-30) — 모델 응답이 불규칙하거나 가끔만 작동하는 증상은 대부분 **모델 자체의 불안정**이 원인이다. 응답 경로·메시지
- `ops/nas-dup-scan` (사용 0회, 최근 -) — Read-only duplicate file scanner by size+MD5.
- `ops/nas-quick-find` (사용 0회, 최근 -) — Fast bounded NAS file finder excluding restricted folders.
- `ops/pickle-keyring-collab` (사용 0회, 최근 -) — 피클↔키링↔헤르메스 3자 분업: 선점(running) 선언 → 작업 → done 이벤트 + 작업일지. 메시지함으로 보조 지시.
- `system-maintenance/provider-failover` (사용 27회, 최근 2026-10-22) — Use when handling provider 4xx/5xx errors and automatically switching
- `proxy-infrastructure-stabilization` (사용 32회, 최근 2026-09-28) — Systematic approach to resolving Proxy 503 errors, iron-proxy infrastructure iss
- `ops/quarantine-lifecycle-management` (사용 6회, 최근 2026-12-10) — 격리 매니페스트 age 계산, pending/approval 상태 판단, 필드 드리프트 탐지 표준.
- `ops/recurring-error-investigation` (사용 13회, 최근 2026-11-17) — Diagnose recurring sentinel errors — service conflicts, provider misconfig, impo
- `ops/routing-investigation` (사용 35회, 최근 2026-10-01) — LLM 라우팅 구조 실측을 위한 표준 프로토콜.
- `governance/runtime-ssot-governance` (사용 14회, 최근 2026-11-24) — 설정 파편화 제거 및 실행 경로-정본 지도 일치화 워크플로우.
- `ops/symlink-drift-detector` (사용 9회, 최근 2026-12-10) — Use when detecting symlink drift, broken links, or canonical-vs-symlink
- `ops/sys-pulse` (사용 0회, 최근 -) — 0.1s N100 system health pulse: load, RAM, disks, units, proxy.
- `ops/system-stabilization-patterns` (사용 0회, 최근 -) — Use when stabilizing Hermes production: orphan processes, health checks, validat
- `system-maintenance/systemd-operational-verification` (사용 99회, 최근 2026-11-22) — Hermes 또는 운영 서비스가 systemd 유닛으로 등록된 상태에서 다음을 할 때 사용:
- `ops/systemd-service-recovery` (사용 27회, 최근 2026-11-21) — Use when recovering systemd services stuck in SIGKILL loops, failed
- `ops/web-digest` (사용 0회, 최근 -) — Fetches web article/blog text and summarizes in Korean via free solar-mini model
- `ops/yt-digest` (사용 0회, 최근 -) — Extracts YouTube subtitles via yt-dlp and produces a first-pass Korean summary u
- `ops/exam-drill` (사용 0회, 최근 -) — Extracts random N quiz questions from restored study markdown.
- `ops/nas-ocr-pipeline-runtime-verification` (사용 31회, 최근 2026-12-09) — NAS OCR 런타임 검증, timeout 개선, backup 경로 점검, SIGKILL 원인 규명
- `ops/nas-smart-ocr` (사용 0회, 최근 -) — 스캔 PDF 판별 → ocrmypdf kor+eng OCR → 수식·표 페이지 200dpi PNG 추출 → report.md. smart_ocr
- `knowledge-storage/nas-study-organizer` (사용 0회, 최근 -) — NAS 학습자료 정리 규칙: 한글 폴더명·DOC- 정규화·구자료 분리·99_구판/날짜·신뢰 폴더.
- `knowledge/pdf-study-knowledge-pipeline` (사용 4회, 최근 2026-12-09) — PDF 학습자료에서 5435 concept JSON까지 이어지는 5년 유지 학습 파이프라인. NAS 정본 보존,
- `knowledge-storage/pdf-study-pipeline` (사용 8회, 최근 2026-12-09) — PDF 학습자료 일괄 변환 스킬. 노트/개념카드/NAS 양쪽 저장 파이프라인을 제공한다.
- `youtube-textbook-delivery` (사용 78회, 최근 2026-12-09) — YouTube 링크 → 자동 교재 생성 → 교재 직접 출력.
- `monitoring/hermes-telegram-token-health` (사용 13회, 최근 2026-09-23) — Telegram bot token health check with format, validity, and drift detection.
- `ops/telegram-409-conflict-resolver` (사용 14회, 최근 2026-11-21) — Use when resolving Telegram getUpdates 409 conflicts caused by
- `ops/telegram-bot-auto-recovery` (사용 8회, 최근 2026-11-17) — Auto-recovery for Telegram bots with 0-to-horizon investigation
- `user-request-handling/telegram-gateway-ops` (사용 40회, 최근 2026-09-29) — 텔레그램 게이트웨이 장애 시 canonical restart와 복구 시퀀스.
- `ops/telegram-multibot-operations` (사용 24회, 최근 2026-11-21) — 9대 텔레그램 봇 운영 검증 규칙. 게이트웨이 멀티플렉싱(7봇) 및 독립 CLI 브릿지(2봇), 세션 비대화 방지, Telegram getMe 
- `user-request-handling/telegram-operational-verification` (사용 96회, 최근 2026-11-21) — 텔레그램 봇이 정상인지 판단할 때는 프로세스 존재 여부가 아니라 **실제 발신 가능 여부**를 기준으로 한다.
