# Cron Health Governance — 2026-08-06 사례

## 사건 개요

사용자가 "Hermes Alert Checker (job_id: 7ff5fecbcc8e)" cron이 WARNING을 반복 발송한다고 보고함. 단일 사건 처리로 보였으나 분석 결과 **근본 구조 문제**가 드러남.

## 5WHY 분석 요약

**WHY 1**: WARNING이 왜 떴나?
→ telegram_alert.py가 증거 freshness 임계치(5~10분) 초과 감지

**WHY 2**: freshness가 왜 초과됐나?
→ reality_gate.py가 하루 1회(00:00)만 실행, 마지막 실행이 27분 전

**WHY 3**: reality_gate.py가 왜 자주 안 돌았나?
→ jobs.json/cron에는 등록되어 있으나 systemd timer 또는 자동 실행 메커니즘 없음

**WHY 4**: 자동 실행이 왜 없었나?
→ "jobs.json에 등록되어 있으니까 실행된다"는 암묵적 가정이 있었음, 검증 없음

**WHY 5 (근본 원인)**:
→ **Existence ≠ Operation** — 시스템에 등록되었다고 실제로 작동한다는 보장이 없음. SSOT 검증 부재.

## 발견된 패턴

### 패턴 A: jobs.json ↔ filesystem 불일치

전수조사 결과 (45개 cron):
- 24건: 정상 작동
- 20건: 한 번도 실행 안 됨 (등록만 되고 작동 안 함)
- 1건: 에러 상태로 반복 실패
- 2건: 의도치 않은 일시정지

**핵심 사례**: chaos_롤백 후 jobs.json은 복원됐지만 script 파일은 복원되지 않음. 등록만 된 dead cron 다수 발견.

### 패턴 B: 검증 도구의 자기참조 루프 위험

검증기가 "문제 발견 → 자동 수정 → 재검증"을 하면 매번 다른 상태를 검증하게 됨. 책임 분리 원칙:
- ✅ 검증 도구: 상태 분류만
- ❌ 검증 도구: 자동 수정/복원/삭제/pause

### 패턴 C: 검증 상태 모델 (8종)

HEALTHY / PENDING_FIRST_RUN / MISSING_SCRIPT / NOT_EXECUTABLE / NOT_EXECUTED / IMPORT_ERROR / RUNTIME_ERROR / NO_SCRIPT

**오탐 방지 핵심**: PENDING_FIRST_RUN vs NOT_EXECUTED 구분
- weekly/monthly cron은 첫 실행 전까지 last_run_at=None이 정상
- next_run_at > now → PENDING_FIRST_RUN (정상, 알림 억제)
- next_run_at < now인데 실행 없음 → NOT_EXECUTED (비정상)

## 구축한 거버넌스 레이어

### 도구 3종

1. `cron_health_verify.py` (검증 전용)
   - 8가지 상태 분류
   - cron_health_score 계산
   - Evidence 저장 (cron_health_latest.json + history/)

2. `cron_health_to_metrics.py` (메트릭 통합)
   - cron_health_score를 operational_metrics.json에 병합
   - 다른 메트릭은 보존

3. `ensure_reality_gate_timer.sh` (systemd timer 자가 복구)
   - service/timer unit 파일이 없으면 자동 생성
   - timer가 inactive이면 enable + start
   - evidence가 30분+ stale이면 즉시 1회 실행

### 3중 복구 구조

1. Layer 1: systemd timer (정상 실행)
2. Layer 2: jobs.json cron 등록 (프로필 복원 대비)
3. Layer 3: 가드 cron (systemd unit 자체 재생성)

### prevention_rules.yaml 추가

- PREV-010: cron_registration_without_script_filesystem_check (HIGH, BLOCK)
- PREV-011: cron_health_score_degradation_without_alert (MEDIUM, WARN)

## 사용자가 명시한 정책 (2026-08-06)

"영어안뜨게 단어 못바꾸나? 내부 문서 시스템안건드리고 리스크없는것만"

**원칙**:
- ✅ 변경 가능: docstring, 사용자-facing print, echo, argparse help
- ❌ 변경 금지: 거버넌스/*.yaml, status 키 (HEALTHY 등), 증거 JSON, logger.info

**판단 기준**: "이걸 바꾸면 누가 검색해서 쓰는가?" 검색/필터링 키면 보존.

## 메타루프

이번 세션은 단순 cron 고치가 아니라:
- "시스템이 자기 상태를 스스로 검증하는 구조"로 전환
- 개별 사건 → 패턴 분석 → 도구화 → 거버넌스 레이어 구축
- 5WHY를 통해 "WHY 5 (근본 원인)"까지 도달한 것이 핵심

## 운영 결과

- cron_health_score: 72.9/100 (HEALTHY 48 + PENDING 9, 문제 15건)
- 9건 MISSING_SCRIPT, 6건 RUNTIME_ERROR 발견
- 향후 자동 알림 시스템 기반 마련

## 보류 결정

- RESTORE_CANDIDATE 3건 즉시 복원 X
- sync-language-정책 자동 pause X
- 07:00 동시 실행 정책 결정 X (데이터 축적 후)

## 다음 행동

- D+1: RESTORE_CANDIDATE 3건 처리 결정
- D+3: cron_health_verify 결과를 daily_ops_report에 자동 포함
- D+7: score 추이 확인 → PREV-011 발동 여부
- D+14: prevention_rules review_triggers 도달 (observation_count 20+)
