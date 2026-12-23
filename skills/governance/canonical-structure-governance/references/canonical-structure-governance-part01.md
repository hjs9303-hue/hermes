# canonical-structure-governance — 상세 1/3

> 원본 SKILL.md(2026-12-21 분할, 삭제 0건)에서 옮긴 상세 본문입니다.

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

