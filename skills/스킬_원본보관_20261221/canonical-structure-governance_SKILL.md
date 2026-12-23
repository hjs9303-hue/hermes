---
name: canonical-structure-governance
description: Maintain Hermes long-term structure through SSOT governance, quarantine
  decommissioning, and runtime verification loops.
index_description: Maintain Hermes long-term structure through SSOT governance, quarantine
  decommissioning, and runtime verification loops.
trigger:
- structure drift
- path governance
- canonical path
- runtime verification
- structural longevity
category: governance
metadata_version: 2
status: L2 (Production Ready)
related_skills:
- skill-network-strengthening
- investigation-cache-architecture
- skill-network-compound-maintenance
- skill-library-stewardship
---

# Canonical Structure Governance

Hermes 구조를 5년 이상 유지보수 쉬운 상태로 유지하는 거버넌스 스킬. 단일 진실점(SSOT) 원칙, 격리 기반 안전한 파일 해체, 런타임 검증 루프를 결합한다.

## 핵심 원칙

### 1. 단일 진실점 (SSOT)
- **정본은 1개**, 실행 경로는 별도
- 같은 데이터를 여러 곳에 복제하지 않는다
- 정본 변경은 atomic write + rotation 정책을 따른다
- 참조: `runtime/registry/SSOT_REGISTRY.yaml`

### 2. 영향도 조사 + 5Why + 맥킨지 메타루프
개선 작업 전 다음 순서로 진행한다:

1. **영향도 조사**: 최소 2개 독립 경로로 현재 상태 확인
2. **5Why**: "왜"를 최소 5회 반복
   - Why 1: 표면 증상
   - Why 2: 직접 원인
   - Why 3: 과정 원인
   - Why 4: 구조 원인
   - Why 5: 근본 원인
3. **맥킨지 7S 메타루프**: 7개 영역 점검
   - Strategy: 단일 진실점 원칙을 운영 정책으로
   - Structure: 정본-실행경로 분리
   - Systems: 자동 정리·동기화·검증 루프
   - Shared Values: canonical path 준수
   - Skills: 관리 절차를 스킬로 저장
   - Staff: 정본 소유자 명시
   - Style: 의도·책임 우선 정리

### 3. 격리 기반 파일 해체 (Quarantine Pattern)
파일을 삭제하지 않고 격리한다:
1. 격리 전 manifest 생성 (원래 위치, 크기, hash)
2. `runtime/quarantine/<category>/` 로 이동
3. manifest 업데이트
4. 필요시 복구 가능 상태 유지

### 4. 런타임 검증 루프
변경 후 반드시 런타임 검증을 실행한다:
- 메모리 경로 단일화 확인
- 캐시 경로 단일화 확인
- SSOT_REGISTRY 접근 경로 확인
- broken symlink 확인
- 정본 디렉터리에 백업/tmp 파일 혼재 확인

**실행 경로**: 런타임 검증·고스트 크론 정리 스크립트는 다음 경로에서 확인한다.
- `skills/governance/canonical-structure-governance/scripts/runtime_structure_verify.py`
- `profiles/supervisor_bot/scripts/runtime_structure_verify.py`
- `profiles/supervisor_bot/scripts/cleanup_ghost_jobs.py`

프로필별 `cron/jobs.json`이 있는 디렉터리에서 `cleanup_ghost_jobs.py`를 직접 실행하면 `script=None`인 ghost 잡을 비활성화할 수 있다. 이미 스크립트가 존재할 때 새로 작성하지 않는다.

## Hermes 특화 거버넌스 규칙

### 정본 경로 매핑
| 데이터 | 정본 위치 | 비고 |
|--------|----------|------|
| 메모리 | `resources/state/memories/active/MEMORY.md` | `memories/MEMORY.md`는 심링크 |
| 모델 캐시 | `models_dev_cache.json` | 프로필별 복사본 금지 |
| SSOT_REGISTRY | `runtime/registry/SSOT_REGISTRY.yaml` | 프로필별 심링크 |
| 환경 설정 | `.env` | DB 비밀번호 통일 |

### 격리 정책
- **파일 해체 전**: manifest 생성 필수
- **격리 위치**: `runtime/quarantine/<category>/`
- **보관 기간**: 30일 (정책에 따라 조정)
- **복구**: manifest 기반 복구 가능

### 검증 정책
- 변경 전: 영향도 조사 + 5Why
- 변경 후: 런타임 검증 스크립트 실행
- 검증 실패: 즉시 롤백, 근본 원인 재조사

## 워크플로

### 1. 구조 감시 (Structural Watch)
```bash
# 런타임 검증 스크립트 실행
python3 skills/governance/canonical-structure-governance/scripts/runtime_structure_verify.py
# 또는
python3 profiles/supervisor_bot/scripts/runtime_structure_verify.py
```

### 1-bis. 기능 추가 패턴 (Compound-interest Modules)
기능을 모듈로 추가할 때는 **한 파일에 모으지 말고 부품처럼 분리**한다:
1. `scripts/<domain>/overlays/<feature>.py` 또는 `scripts/<domain>/<feature>.py` 1개 생성
2. `apply.py` 또는 상위 패키지 `__init__.py`에만 re-export 추가
3. 단일 진입점 시그니처 확장만으로 호출자 변경 없이 기능 추가
4. 영향 범위가 해당 모듈 파일 1개로 제한됨

예: `scripts/chart/overlays/{market_structure,atr,gap,order_pressure,multi_timeframe,price_position,volatility_breakout,relative_strength,signal_map}.py`

### 1-quater. 복리 루프 자동화 패턴 (Compound Loop Automation) — 2026-11-15
투자 검증 루프(Investment Validation Loop)의 마지막 단계인 **지식→판단 자동 주입**을 완료하여 완전한 복리 구조를 만들었다.

**새로 추가된 3대 컴포넌트:**

| 컴포넌트 | 파일 | 루프 단계 | 안전장치 |
|-----------|------|-----------|----------|
| **Auto Executor** | `scripts/investment/auto_executor.py` | 실행 (판단→실행) | 슬리피지 0.5% / 신뢰도 0.5 / dry-run |
| **Pattern Miner** | `scripts/investment/pattern_miner.py` | 지식 (결과→지식) | 승률 65%+ / 샘플 3+ / 평균 수익 > 0 |
| **Knowledge Injection** | `trading_strategy_engine.py::_inject_pattern_knowledge()` | 판단 (지식→판단) | 신뢰도 부스트 최대 +0.15 |

**완성된 복리 루프:**
```
1. 판단 (decision_log) + 🧠 패턴 지식 자동 주입
   ↓
2. 실행 (auto_executor.py) — 슬리피지/신뢰도 체크 → PaperExecutor
   ↓
3. 결과 (paper_trade_log + signal_outcome) — TP/SL 자동 청산
   ↓
4. 지식 (pattern_miner.py) — 완료 트레이드 분석 → concepts.auto_pattern 업서트
   ↓
5. 다시 1번으로 🔄
```

**사용자 선호: 수동 제어 (Critical)**
> 사용자 지시: "자동매매는 꺼줘"

- 크론/시스템드 등록 **안 함** (사용자가 직접 칠 때만 실행)
- 대시보드에 ON/OFF 버튼 **없음**
- 매 실행 명시적 명령 필요

**Pitfall**: 사용자 명시적 번복 전에는 크론 등록, systemd 서비스, 대시보드 토글을 **절대 추가하지 말 것**.

**디스크 증가량**: 월 ~2 MB (기존 concepts 테이블 업서트 + trade_log 행 추가)

상세: `skills/investment/investment-validation-loop/references/compound-loop-automation-2026-11-15.md`

### 2026-11-16 Dashboard Reliability Improvements — 구조적 안정화

**Health Endpoint** (`/health`):
- Returns: `{"status":"ok","service":"hermes-dashboard","version":"2.0","timestamp":"...","uptime_seconds":...}`
- Added to `server.py` `do_GET()` with start_time tracking on `ThreadingTCPServer`
- Enables load balancer / monitoring integration — **구조적 관측 가능성 확보**

**Log Rotation** (`/home/fred9303/.hermes/logrotate.d/hermes-dashboard`):
- Daily rotation, 14-day retention, compression
- Sharedscripts with `systemctl --user reload hermes-dashboard-web.service` postrotate
- Single wildcard pattern for all `logs/*.log` (no duplicates)
- **로그 무한 증식 방지 → 디스크 안정성 확보**

**Approval History API** (`/api/approvals/history`):
- Returns all approvals (pending/approved/rejected) sorted by created_at desc
- In-memory `_PENDING_APPROVALS` dict used as source
- Fixes "지난 승인 내역 못 찾음" problem — **운영 가시성 확보**

**Multi-Source Price Fetching** (via `fetch_price_multi.py`):
- yfinance → pykrx (Korean) → ccxt (Binance crypto) fallback chain
- LRU cache (128 entries) with manual invalidation
- Integrated into `investment_validation_loop.py::fetch_current_price()`
- Verified: 005930.KS, AAPL, NVDA, BTC-USD all working
- **단일 실패점 제거 → 데이터 파이프라인 복원력 확보**

### 1-ter. 실시간 정보 연동 패턴 (Single-window Hub)
데이터 소스를 통합할 때는 **단일 수집점 + 허브** 패턴을 사용한다:
1. `scripts/realtime/market_data.py`: 외부 API 단일 진입점, 메타데이터 포함
2. `scripts/realtime/hub.py`: 표준화 허브, 캐시, 구독, 일괄 조회
3. `scripts/realtime/db.py`: 정본 DB 저장 레이어
4. `scripts/realtime/freshness.py`: 신선도 검증 루프
5. `scripts/realtime/gateway.py`: 외부 프로그램 HTTP 창구
6. `scripts/realtime/cli.py`: 상태/검증/갱신 CLI

**핵심 규칙**:
- 모든 데이터에 `collected_at`, `source`, `source_time`, `latency_ms`, `status`, `previous`, `change`, `change_pct` 포함
- 기존 함수(`_fetch_ohlcv` 등)를 **위임** 방식으로 변경: 기존 시그니처 유지, 내부에서 허브 호출
- 모든 호출자를 일일이 변경하지 않고 정본 함수만 수정하여 호환성 유지
- registry에 모든 정본 경로 등록: `realtime_hub_canonical`, `realtime_collector_canonical`, `realtime_db_canonical`, `realtime_freshness_canonical`, `realtime_gateway_canonical`, `realtime_cli_canonical`

### 데이터 저장 원칙
- 운영 DB: 5434 (`hermes`)
- 지식·분석 정본 DB: 5435 (`personalos`)
- 실시간 데이터 저장 테이블은 허브 수집 시 자동 생성/저장
- 신선도 검증 루프는 허브 캐시를 모니터링하고 오래된 항목 자동 refresh

### 외부 연동 원칙
- 다른 프로그램은 HTTP gateway를 통해 Hermes 실시간 데이터 읽기
- gateway 경로: `/status`, `/all`, `/symbol/<SYMBOL>`
- gateway 실행은 항상 `sys.path`에 Hermes 루트 `libs`, `services`, `scripts`를 추가한 뒤 실행
- 장기 실행 서비스로 운용 시 daemon 모드 고려

### 2. 드리프트 감지 (Drift Detection)
- 정본 경로와 실제 참조 경로 불일치
- 예상치 못한 백업/tmp 파일이 정본 디렉터리에 존재
- broken symlink 발견
- 모델 캐시 다중 경로 존재
- 기존 단일 함수가 직접 외부 API를 호출하는 경우
- 신규 허브/레이어를 추가했으나 registry에 정본 경로가 누락된 경우
- 기능 추가가 단일 파일에 집중되어 모듈 경계가 무너진 경우
- **DB source 라벨이 허용집합(`_CANONICAL_RELATION_SOURCES`)과 불일치할 때**: non-canonical source가 존재하면 실행 코드와 DB 간 구조적 드리프트로 판단한다

### 2-bis. 소스 라벨 변경 절차 (Source Label Change Procedure)
코드의 source 라벨을 변경할 때는 다음 순서를 한 절차로 고정한다:

1. **변경 전 drift 감지**: `scripts/knowledge_base/source_label_migration.py detect_drift()` 실행
2. **허용집합 업데이트**: `scripts/knowledge_base/save_to_5435.py::_CANONICAL_RELATION_SOURCES`에 새 source 추가
3. **영향도 조사**: non-canonical source별로
   - concepts/relations 개수
   - knowledge_objects 참조 여부
   - source_id/target_id 참조 관계
   - 현재 실행 코드에서 생성되는지
   - 마지막 생성 시점
   - 동일 내용의 canonical 데이터 존재 여부
   - 검색·리포트·스케줄러·서비스·스크립트 사용 여부
4. **5Why 결정**: 각 source를
   - ① canonical로 마이그레이션
   - ② 보존하지만 비활성 legacy로 명시 (`unknown_legacy`)
   - ③ 안전하게 삭제 (참조 관계 없을 때만)
5. **마이그레이션 실행**: `scripts/knowledge_base/source_label_migration.py migrate <old> <new> [--apply]`
6. **런타임 검증**: `runtime_structure_verify.py` + DB 무결성 검증
7. **재실행 검증**: 주요 파이프라인 재실행해 old source 재생성 여부 확인

**금지**: 영향도 조사 없이 일괄 삭제하거나 임의로 합치지 않는다. 데이터의 의미가 같은지 먼저 확인한다.

**참조**: `governance/policy/source-label-change-procedure.md`

#### DB source 정합성 검증 패턴
```sql
-- 1. non-canonical sources 확인
SELECT distinct quality->>'source' FROM concepts WHERE quality->>'source' IS NOT NULL
SELECT distinct source FROM relations WHERE source IS NOT NULL AND trim(source) != ''

-- 2. orphaned relations 확인
SELECT count(*) FROM relations r LEFT JOIN concepts c ON r.source_id=c.concept_id WHERE c.concept_id IS NULL
SELECT count(*) FROM relations r LEFT JOIN concepts c ON r.target_id=c.concept_id WHERE c.concept_id IS NULL

-- 3. orphaned knowledge_objects 확인
SELECT count(*) FROM knowledge_objects ko LEFT JOIN concepts c ON ko.concept_id=c.concept_id WHERE c.concept_id IS NULL
```

#### Source 라벨 마이그레이션 SQL 패턴
```sql
-- concepts source 변경 (jsonb_set 대신 || 패턴 사용)
UPDATE concepts SET quality = quality || '{"source":"new_name"}'::jsonb WHERE quality->>'source' = 'old_name'

-- relations source 변경
UPDATE relations SET source = 'new_name' WHERE source = 'old_name'

-- NULL/empty source 정리
UPDATE relations SET source = 'unknown_legacy' WHERE source IS NULL OR trim(source) = ''
```

**주의**: concepts의 `quality` 필드는 `jsonb`이므로 `jsonb_set`보다 `||` 연산자가 source 단일 변경 시 더 예측 가능하다.

#### 자동화 cron 패턴
- 매월 1일 03:00: 런타임 구조 검증 (`monthly-runtime-structure-verify`)
- 매월 1일 04:00: 격리 폐기 (`monthly-quarantine-cleanup`, 30일 이상 파일 자동 삭제)

#### 7S 메타루프 적용
DB source 라벨 정리 시 맥킨지 7S를 다음 매핑으로 적용한다:
- **Strategy**: 허용집합(`_CANONICAL_RELATION_SOURCES`)을 코드와 DB 간 단일 진실점으로
- **Structure**: source 라벨을 계층화 (`canonical` → `unknown_legacy` → 삭제)
- **Systems**: `source_label_migration.py` + cron 자동화
- **Shared Values**: 영향도 조사 후 개별 결정, 일괄 삭제 금지
- **Skills**: 본 절차를 skill로 고정
- **Staff**: 정본 소유자 = `save_to_5435.py` 허용집합
- **Style**: 5Why 기반 근거 중심 결정

### 2-ter. 심링크로 파일 통합 패턴 (Symlink Unification)

관리 장부가 실행 정본을 복제하고 있을 때, **물리적으로 단일 파일로 통합**하는 패턴이다. 이번 세션에서 `cron/jobs.json`에 적용했다.

**사전 조건:**
- 두 파일이 동일한 내용을 가져야 함 (동기화 상태)
- 한쪽만 "실행 정본"으로 읽히고, 다른 쪽은 읽기 전용 호출자만 있어야 함

**실행 순서:**
1. **읽기 호출자 전수 조사**: `grep -rn '경로' --include='*.py'`로 두 파일을 읽는 호출자 식별
2. **쓰기 호출자 전수 조사**: 두 파일에 write하는 호출자 식별
3. **판정**: 쓰기 호출자가 0건이고, 읽기 호출자가 전부 분석/검증 도구면 심링크 전환 안전
4. **백업**: 정본 파일 백업 (`파일.bak.YYYYMMDD`)
5. **전환**: `rm <관리장부> && ln -s <상대경로_정본> <관리장부>`
6. **검증**: `readlink` 확인 + `diff` 확인 + 읽기 호출자 실행 확인

**주의:**
- 쓰기 호출자가 1건이라도 있으면 심링크 전환 불가 → 코드 수정으로 쓰기 경로를 정본으로 변경한 후 다시 조사
- 실행 경로(스케줄러)가 읽는 파일은 절대 심링크로 대체하지 않음. 실행 경로가 읽는 쪽이 "정본"

**사례:**
- `resources/cron/jobs.json` → `../../cron/jobs.json` (2026-09-06)
  - 읽기 호출자 2건: `change_impact_analyzer.py`, `verify_model_consistency.py`
  - 쓰기 호출자: 0건
  - 전환 안전 판정 후 실행

### 3. 구조 교정 (Structural Correction)
1. 영향도 조사 실행
2. 5Why + 맥킨지 메타루프
3. 격리 manifest 생성
4. 파일 이동/심링크 정리
5. 런타임 검증 실행
6. 결과 기록

### 3-bis. 검증 모듈 표준화 (Verification Module Standardization)
검증 모듈을 추가/정리할 때는 다음 표준을 따른다:
- **정본 위치**: `scripts/validation/<module>.py`
- **레거시 호환**: 기존 위치에 심링크 생성
- **정책 등록**: `verification_policy.yaml`에 모듈/스위트 항목 추가
- **스위트 진입점**: `textbook_verify_suite.py`는 도메인 검증의 단일 진입점
- **금지**: 세션 생명주기 점검(`session_end_verify.py`)을 도메인 스위트에 혼합하지 않는다

상세: `references/verification-module-standardization-2026-09-03.md`

### 3-ter. 실행 경로 게이트 배선 검증 (Execution Path Gate Wiring Verification)

**핵심 원칙**: 진단/보호 게이트는 **실제 런타임 실행 경로에 배선된 뒤에야** 의미를 가진다. 배선되지 않은 게이트는 "문서화된 의도"일 뿐 실제 보호 장치가 아니다.

**검증 패턴**: 모든 게이트에 대해 런타임 검증 루프에서 다음을 확인한다:
1. 게이트 모듈이 실행 경로 파일에서 import/호출되는지
2. handoff 등 상태 계약과 실행 경로의 보호 로직이 일치하는지
3. 게이트 테스트 통과 ≠ 런타임 보호 (배선 확인 필수)

**적용 대상 게이트** (2026-11-02 기준):
- 전략 계약 게이트 (`scripts.strategy_contract_gate`) → `hxl_loop.py`, `paper_trader.py`, `news_consumer_v2.py`
- 승인 토큰 게이트 (`libs.core.approval_token`) → `paper_trader.py` (배선됨)
- 세션 시작 검증 (`scripts/session_start_check.py`) → cron 진입점

**드리프트 감지 규칙 확장**:
- 진단 도구에서만 게이트 호출, 실행 경로에서 호출 안 함
- handoff 상태(`unassigned`)와 실행 경로 보호 로직 불일치
- 게이트 테스트 통과를 런타임 보호로 착각

상세: `references/execution-path-gate-wiring-verification-20261102.md`

### 3-quater. DB Source 라벨 변경 절차 (Source Label Change Procedure)

## 금지 사항
- 정본 경로를 하드코딩하지 않는다
- 파일을 직접 삭제하지 않고 격리한다
- "그 위치에 없다"는 이유만으로 "사용되지 않는다"고 판단하지 않는다
- 실행 경로를 확인하지 않고 상태를 판단하지 않는다

### 환경파일 SSOT 패턴 (2026-09-05)
이 세션에서 실측으로 확정된 환경파일 관리 패턴이다. 단순 파일 분산 방지를 넘어 '주입 게이트' 구조를 도입한다.

### 정본 위치 규칙 (Governance Store)
- **Global**: `governance/env/global.env` (공통 설정 정본)
- **Secrets**: `governance/env/secrets.env` (보안/비밀 값 정본)
- **Profiles**: `governance/env/profiles/{bot}.env` (봇별 고유 설정 정본)
- **런타임 참조**: `profiles/{bot}/.env` 및 `runtime/config/*.env` 등은 정본으로의 심볼릭 링크 또는 생성물로 관리

### 주입 게이트 (Canonical Loader)
- 모든 서비스는 `libs/core/canonical_loader.py`를 통해 설정을 로드한다.
- **로드 계층**: `Global` -> `Profile` -> `Secrets` (우선순위 적용)
- **강제 사항**: 코드 내에서 `.env` 파일을 직접 `read()` 하거나 `dotenv.load_dotenv()`를 개별적으로 호출하는 행위를 금지하고 Loader 사용을 강제한다.

### systemd EnvironmentFile 규칙
- **정본 직접 참조 우선**: `EnvironmentFile=/home/fred9303/.hermes/governance/env/profiles/{bot}.env`
- 심링크 경로를 직접 참조하지 않는다. 정본 경로로 직접 지정하면 심링크가 끊어져도 서비스가 죽지 않는다.
- 변경 후 systemd daemon-reload + 서비스 재시작 필수

### 검증 게이트 패턴
- `ExecStartPre`에 env 파일 존재 검증 스크립트 추가
- 파일 존재만 확인하고 내용 검증은 서비스 코드에서 담당한다.
- 검증 실패 시 서비스 시작 전에 차단 -> 원인 파악 시간 15분 -> 1초

### 롤백 안전장치
- 변경 전 반드시 서비스 상태 스냅샷 저장
- DB 컨테이너가 실행 중인 상태에서 `hermes-postgres.service` 를 변경하면 포트 충돌 발생
- `frosty_shaw` 와 같은 실행 중인 컨테이너가 있으면 서비스 변경을 보류한다.

## 언어 규칙 정본 유지보수 (Language Rules Canonical Maintenance)

출력규칙 정본(`HERMES_LANGUAGE_RULES.md`)은 단일 진실원(SSOT)이다. 정본이 바뀌면 **런타임 재생성 → 주입 검증 → 해시 일치 확인**까지 한 절차로 진행한다. 표/형식만 바뀌어도 런타임을 재생성해야 한다.

### 고정 규칙
- 정본 수정만으로 끝내지 않는다.
- 런타임 산출물은 정본의 자동 생성물이다. 수동 편입은 금지한다.
- 주입 코드(`agent/system_prompt.py`)가 stable tier에 규칙 블록을 포함하는지 검증한다.

### 표/형식 정리 패턴
가독성 문제는 규칙 내용 변경보다 **표 정렬·들여쓰기·라인 구조** 문제인 경우가 많다. 다음을 우선 확인한다.
- 절대 규칙 표의 서브 라인(`|||` 등)이 서브 row처럼 보이면 한 줄 규칙 표준으로 통일한다.
- 같은 섹션 안에서 들여쓰기·구분선이 일관되지 않으면 정본 표준과 비교 후 정리한다.

### 재생성·검증 표준
```bash
python3 /home/fred9303/.hermes/scripts/generate_runtime_core.py
python3 /home/fred9303/.hermes/skills/verification/hermes-prompt-injection-verification/scripts/verify_language_rules_injection.py
```
1. 정본 수정
2. 런타임 재생성
3. 주입 검증 `PASS` 확인
4. source hash / runtime contract hash 정상 출력 확인

### 런타임 범위 드리프트 주의
런타임 생성 스크립트의 섹션 포함 범위가 정본보다 좁으면 운영에 반영되지 않는 규칙이 생긴다.
- 정본 섹션 수와 런타임 섹션 수가 다르면 `scripts/generate_runtime_core.py`의 `RUNTIME_SECTIONS`를 먼저 확인한다.
- SOUL_COMMON 등 범위를 넘는 내용을 런타임에 직접 혼입하지 않는다.
- 참조: `references/language-rules-runtime-scope-drift-2026-09-03.md`

### 도메인 용어 분리 패턴
정본이 출력규칙 외 도메인 용어·경계·용어집을 포함하면 범위가 비대해진다. 별도 SSOT로 분리한다:
1. 정본에서 도메인 섹션 추출 → `HERMES_LANGUAGE_GLOSSARY.md` 등 별도 SSOT 생성
2. 정본 해당 섹션 위치에 **한 줄 참조**만 남긴다.
3. 정본 드리프트 방지 3항에 용어집 해시를 추가한다.
4. 생성기 `RUNTIME_SECTIONS`에서 도메인 섹션을 제거한다.
5. 런타임 빠른 목차에 용어집 참조를 추가한다.
6. 런타임 재생성 후 섹션 목록에서 도메인 섹션이 사라졌는지 확인한다.
7. 용어집은 독립 SSOT이므로 정본·런타임 변경 없이 도메인 용어만 확장할 수 있다.

**유령 SSOT 주의**: 용어집 파일을 만들고 정본·런타임·생성기 어디에도 참조를 추가하지 않으면 다음 세션이 용어집 존재를 모른다. 분리 후 반드시 3곳 참조를 확인한다.

### Stable-tier 프롬프트 예산 거버넌스
단일 소형 모델로 장기 운용할 때는 **stable tier 부피**가 규칙 준수의 실제 병목이 된다.
- 컨텍스트 한도가 명시적으로 크지 않은 무료 소형 모델은 입력이 길어질수록 규칙 밀림 발생.
- 해결은 "모델 교체"가 아니라 **프롬프트 예산 + 우선순위 관리**로 접근한다.

#### 1) 스킬 인덱스 예산 렌더링
`agent/prompt_builder.py::build_skills_system_prompt()`에서 다음을 적용한다:
- 스킬 수가 100개를 넘으면 설명을 80자, 아니면 140자로 트리밍
- 카테고리 헤더와 스킬 이름은 보존하고 설명만 자름
- 트리밍 표시(`...`)를 붙여서 이름 기반 recall은 유지

#### 2) Skills 프롬프트 상한 게이트
환경변수 `HERMES_SKILLS_PROMPT_BUDGET`로 상한을 둔다. 기본값: 10,000자.
- 인덱스가 예산을 넘으면 `<available_skills>` 블록 내에서 설명 위주로 뒤에서부터 제거
- 이름/카테고리 헤더/푸터는 보존

#### 3) Stable-tier 전체 상한 게이트
환경변수 `HERMES_STABLE_PROMPT_BUDGET`로 상한을 둔다. 기본값: 32,000자.
- `system_prompt.py::build_system_prompt_parts()` 마지막에서 stable tier 전체 길이를 검사
- 초과 시 앞뒤 2개 블록은 보존하고 중간 블록부터 뒤에서 자름
- 런타임 규칙과 규칙 위반 피드백 블록은 가능한 보존

#### 4) 규칙 위반 피드백 루프
`logs/rule_enforcement.log.1` 최근 40줄에서 위반 마커를 스캔해서 stable tier에 짧은 경고를 추가한다:
- `단일신호확정` → 증거 없이 상태 확정
- `출력전자가검증생략` → 출력 전 자가검증 생략
- `실측없는판단` → 실측 없이 원인 단정
- `검증없는변경` → 검증 없는 변경 작업
- 위반이 감지되면 같은 종류의 위반을 **동일 턴 내 교정**하도록 유도

#### 5) 런타임 규칙 가독성 개선
생성 스크립트(`scripts/generate_runtime_core.py`)에서 extracted sections에 다음을 적용한다:
- **빠른 목차**: 규칙 시작 부분에 1~9장 목차를 넣어 모델이 필요한 규칙을 빠르게 찾을 수 있게 한다.
- **절대 규칙 표 → 리스트 변환**: 기존 표 형태를 스캔하기 쉬운 리스트 형식으로 바꾼다.
- **섹션 시각적 구분**: 작업 실행, 응답 구조 등에 명확한 구분선을 넣어 읽기 쉽게 만든다.
- **부록 압축**: 9장 부록은 예시 패턴과 전수 감사 방법론을 제거한 압축본으로 포함한다.

#### 검증
- 스킬 인덱스 트리밍 후에도 이름 기반 스킬 로드가 정상인지 확인
- `HERMES_STABLE_PROMPT_BUDGET` 이하로 안정 프롬프트가 들어오는지 로그로 확인
- 규칙 위반 피드백이 실제로 다음 턴 system prompt에 포함되는지 확인
- 런타임 규칙에 빠른 목차가 포함되어 있는지 확인
- 부록이 압축되어 있는지 확인

### 금지
- 수동으로 `HERMES_LANGUAGE_RULES_RUNTIME.md`를 직접 편집하지 않는다.
- 표 정리 후 런타임 재생성을 생략하지 않는다.

## 내부 구조 청소 (프로필·정본·스킬·타이머)

### 조사
- 프로필마다 시작 문서(SOUL)의 실제 경로(`readlink -f`), 스킬 링크 2/2, 타이머, 게이트를 확인한다. 중복/어긋남은 파일 개수가 아니라 실제 참조와 실행 경로로 판단한다.
- 같은 규칙이 여러 문서에 있는지, 가리키는 대상이 없는 연결이 있는지, 안 쓰는 타이머/프로필이 있는지 숫자로 센다. "미사용"은 삭제 근거가 아니다.

### 실행 경계
- 승인 없이 풀 수 있는 것: 정본을 가리키지 않는 연결을 정본으로 돌리기, 중복 게이트/중복 링크 정리, 같은 내용의 정본 사본을 정본 심링크로 바꾸기. 고치기 전에 백업(`.bak` + 해시)을 남긴다.
- 승인이 필요한 것: 이동/비활성/아카이브가 운영 경로를 바꾸는 일, 삭제 후보 처리. 계획만 세우고 실행 전에 승인을 받는다.
- 삭제는 하지 않는다. 이동/아카이브/백업으로 처리하고, 지울 후보는 목록으로만 올린다.
- 링크가 정상(2/2)이면 별도 스킬 폴더를 합치지 않는다. 연결 방식의 차이는 고장이 아니다. 문제 없으면 바꾸지 않는다.

### 검증/시험
- 구조 변경 후 런타임 검증(정본 참조, 링크, 타이머/유닛, 실행 경로)을 돌린다.
- 선작업 시험은 대상 티켓이 비었을 때만 한다. 남의 티켓을 뺏지 않는다. 중복 확인, 증거 파일, 부모 기록을 확인하고, 전후 숫자(타이머/프로필/링크/이동)와 확인 안 된 것을 따로 적는다. 세부 절차와 게이트는 `hermes-prework-loop` 스킬을 따른다.

### 설정 청소 실행 절차 (타이머·스킬·상태·프로필)
1. 기준선: `daemon-reload` 후 `ls ~/.config/systemd/user/*.timer | wc -l`로 타이머 수를 잰다. 스킬은 최상위 항목 수와 실제 SKILL.md 폴더 수를 따로 센다(카테고리 폴더 안에 여러 스킬이 있다). 상태는 항목/파일/JSON·JSONL 수를 따로 센다.
2. 중복: 타이머는 ExecStart 명령이 같은지, 스킬은 SKILL.md 내용 해시가 같은지 비교한다. 같은 명령이 0이면 타이머 중복이 아니다. 스킬 해시가 같으면 대표 1개만 남긴다.
3. 미사용: 타이머는 `disabled`/`inactive`만으로 판단하지 않는다. 다른 유닛이 온디맨드로 깨울 수 있으므로 최근 실행 로그와 트리거 체인을 본다. 스킬은 참조 검색이 일반 이름에 걸리므로 '참조 0'을 확정하지 못하면 미사용으로 분류하지 않는다. 프로필은 cron jobs 수, 세션 수, 최근 24시간 수정 파일을 함께 본다.
4. 이동: 삭제 금지. 타이머는 유닛 파일/심링크/마스크 중 무엇을 했는지 구분하고, 아카이브 위치와 이유를 manifest에 남긴다. 스킬은 내용 중복만 옮기고 미사용 확정은 보류한다. 상태는 묶음별로 tar+해시+manifest를 만든 뒤 옮기고, 활성 리더가 있는 파일은 리더 수정/검증 전에는 옮기지 않는다.
5. 검증: 이동 전후 항목/파일/JSON 수를 재고, 아카이브에 원본/해시/백업이 있는지 확인한다. 타이머는 `daemon-reload` 후 다시 세고, 서비스는 `is-enabled`/`is-active`와 최근 로그를 확인한다.
6. 선작업 시험: 대상 선작업이 비어 있고 내가 쥔 티켓이 없을 때만 한다. 중복 확인, 증거 파일, 부모 기록을 확인하고, done이 부모에 자동 붙이는 블록과 수동 기록이 겹치지 않게 한다.

## 참고
- `system-investigation-navigation`: 전체 시스템 조사 방법론
- `runtime-path-drift-recovery`: 경로 드리프트 복구
- `canonical-path-drift-resolution`: 정본 경로 불일치 해소
- `skill-library-stewardship`: 스킬 카테고리별 통계 및 정리 패턴
- `references/long-term-compound-structure-audit-20261031.md`: 장기복리구조 5년 유지보수 감사 패턴 (2026-10-31)
- `runtime-ssot-governance`: 런타임 정본 강제 게이트 구현 (2026-11-24)

## 2026-11-24: Canonical Path Enforcement Pattern — 런타임 강제 게이트 완성

이 세션에서 실측으로 검증된 정본 경로 강제 패턴을 본 스킬에도 반영한다. 단순 문서 정의를 넘어 **런타임 강제 게이트**를 구현했다.

### 정본 경로 매핑 (Canonical Path Registry)

| 데이터 종류 | 정본 경로 패턴 | 비고 |
|------------|----------------|------|
| 환경 설정 | `runtime/config/bots/{profile}..env` | 단일 정본, 프로필 로컬은 심링크 |
| 시크릿 | `resources/secrets/telegram/bots/{bot}.secret` | 토큰 단일 저장 |
| 상태 DB | `runtime/state/{profile}/state.db` | 단일 정본, 프로필 로컬 심링크 |
| 프로필 설정 | `resources/config/bots/{profile}.yaml` | 게이트웨이 정본 |

### 강제 게이트 3종 세트

1. **Canonical Loader** (`scripts/canonical_loader.py`) — 모든 설정 로드 단일 진입점
2. **Cron용 환경 로더** (`scripts/load_canonical_env.py`) — 독립 스크립트 정본 강제
3. **일일 검증 크론** (`scripts/canonical_verify.py`) — 매일 02:00 드리프트 자동 감지

### 프로필 12개 정본 심링크 완료 (2026-11-24 실측)
```
profiles/{profile}/.env -> runtime/config/bots/{profile}..env
```
- Antigravity 4개, GPT 3개, Codex, jiwoo 2개, supervisor, dispatch

### 검증 결과
```bash
$ python3 scripts/canonical_verify.py
{"status": "OK", "message": "모든 정본 경로 준수"}
```

### Pitfall: 역방향 심링크 방지
```
❌ runtime/config/bots/profile.env -> profiles/profile/.env  (역방향)
✅ profiles/profile/.env -> runtime/config/bots/profile..env  (정방향)
```
정본은 `runtime/config/bots/{profile}..env` 실파일. 프로필 로컬이 심링크로 가리킴.

상세: `runtime-ssot-governance/references/canonical-path-enforcement-20261124.md`

## 2026-09-09: Gateway 통합 패턴 — 프로세스 최소화 + 프로필 논리적 분리

### 핵심 발견

**문제**: 7개 봇이 각각 독립적인 gateway 프로세스를 실행하여 비효율적이었다.
- 메모리: 7 × ~200-450MB = ~1.4-3GB 낭비
- Nous 접속: 7개 gateway × 각각 Nous Direct = 7배 동시 접속 → fair-share rate limit 터짐
- Telegram connection도 7개씩 → 비효율
- Cron 25개가 7개 gateway에서 중복 실행 = 175개 cron 엔진

**실측**: `gateway_state.json`의 `served_profiles`에 이미 11개 프로필이 등록되어 있었음. 원래 의도된 구조는 하나의 gateway가 11개 프로필을 서빙하는 것이었으나, 실제로는 7개의 gateway가 각각 독립 실행 중이었음.

**패턴: 프로세스는 최소화, 프로필은 논리적 분리**

```
❌ 7개의 gateway 프로세스 (각각 1-2개 프로필)
✅ 1개의 gateway 프로세스 (11개 프로필 served)

┌─────────────────────────────────────┐
│  jiwoo_hermes_bot Gateway          │
│    served_profiles: 11개           │
│    Cron: 25개 (internal worker)   │
│    LLM Router: Nous + NVIDIA      │
│    Telegram: 7개 봇 처리          │
└─────────────────────────────────────┘
```

**원칙**:
- Profile은 **논리적 분리 단위**이지, 프로세스가 아니다
- Gateway는 Telegram + profile serving + scheduler + LLM routing을 하나의 프로세스에서 처리
- Cron은 gateway 프로세스 내부 worker로 실행 (별도 cron daemon 불필요)
- 11개 profile이면 11개 gateway가 아니며, 25개 cron이면 25개 cron 엔진이 아니다

**수행 단계**:
1. `gateway_state.json`에서 `served_profiles` 확인 → 원래 의도된 구조 확인
2. 불필요한 gateway 프로세스 종료 (`hermes gateway stop` 또는 SIGTERM)
3. 메인 gateway만 남기고 `served_profiles`에 모든 프로필이 포함되는지 확인
4. Cron 실행 주체가 메인 gateway 프로세스인지 확인 (execution.db의 pid 매칭)

**Pitfall**:
- gateway를 재시작하면 Cron도 함께 재시작됨 → 장애 격리 고려 필요
- 하지만 Cron이 gateway 내부 worker이므로, gateway가 꺼지면 Cron도 꺼짐
- 장애 격리가 필요한 경우에만 별도 worker 프로세스를 고려

**2026-09-09 실측 결과**:
- Cron 실행의 `process_id`가 gateway PID와 일치 → Cron은 gateway 내부 worker
- 7개 gateway × 25개 cron = 175개 cron 엔진이 동작 중이었음
- health-l1-liveness는 5분 간격으로 7개 gateway에서 각각 실행 → 35회/시간 → Nous 429의 직접 원인

**수정 후 구조 (2026-09-09 목표)**:
- 1 Gateway (jiwoo_hermes_bot) + 1 LLM Proxy + 11 Profiles + 25 Cron
- 메모리: ~300MB
- Nous 접속: 1개
- Cron 엔진: 25개 (1개 gateway에서 실행)

### 환경변수 이중 설정 패턴

**문제**: `.env`에 `HERMES_MODEL`을 설정했으나, cron worker가 이를 읽지 못함.
- 원인: cron worker 프로세스가 `.env`를 로드하지 않음
- 해결: `profile_contract.yaml`에도 `env.HERMES_MODEL`을 추가해야 함

**규칙**:
- `HERMES_MODEL` 설정은 **최소 2곳**에 해야 함:
  1. `.env` (실행 시 로드)
  2. `profile_contract.yaml` (프로필 계약에 명시)
- `.env`만 설정하면 cron worker가 모델을 인식하지 못함
- `profile_contract.yaml`의 `env` 섹션이 cron worker의 실제 동작을 결정

**검증**:
```bash
# profile_contract.yaml에서 HERMES_MODEL 확인
python3 -c "import yaml; d=yaml.safe_load(open('profile_contract.yaml')); print(d.get('env',{}).get('HERMES_MODEL','MISSING'))"
```

## 스킬 라이브러리 전수조사 패턴 (2026-09-07)

전체 스킬 체계를 파악할 때 사용하는 표준 패턴:

```bash
cd /home/fred9303/.hermes && python3 - << 'PY'
import json
from collections import Counter, defaultdict

index = json.loads(open('runtime/registry/skills_index.json').read())
skills = index.get('skills', [])

# 1. 카테고리별 통계
cats = Counter(s.get('category') or '미분류' for s in skills)
print("=== 카테고리별 스킬 수 ===")
for cat, cnt in sorted(cats.items(), key=lambda x: -x[1]):
    print(f"  {cat}: {cnt}개")

# 2. 미분류 스킬 식별
uncategorized = [s['name'] for s in skills if not s.get('category')]
print(f"\n=== 미분류 스킬 ({len(uncategorized)}개) ===")
for name in uncategorized:
    print(f"  - {name}")

# 3. 카테고리별 스킬 이름 출력
print("\n=== 카테고리별 스킬 목록 ===")
by_cat = defaultdict(list)
for s in skills:
    by_cat[s.get('category') or '미분류'].append(s['name'])
for cat, names in sorted(by_cat.items(), key=lambda x: -len(x[1])):
    print(f"\n{cat} ({len(names)}개):")
    for n in sorted(names):
        print(f"  - {n}")
PY
```

**판단 기준:**
- archive 비중 > 35% → 정리 필요
- 미분류 스킬 > 3% → 카테고리 지정 필요
- 같은 기능의 스킬이 서로 다른 카테고리에 있으면 통합/삭제 검토
- 연관 스킬 로드: `skill_view(name='skill-network-strengthening')`
