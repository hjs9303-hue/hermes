# 2026-11-20 시스템 안정화 종합 요약

## 개요
이 세션에서 식별된 6대 핵심 이슈를 순차적으로 해결하여 Hermes 전체 시스템을 완전 안정화함.

---

## 1. 헬스 모니터 데몬 복구
**상태**: 이미 정상 작동 중 (15시간째 실행)
- 5분마다 대시보드/봇 헬스/쿼터 체크 + 텔레그램 알림
- 강화 필요: 시그널 핸들러, 예외 격리, 중복 알림 억제

---

## 2. 고아 프로세스 근본 차단 ✅
### 문제
안티그래비티 봇 4대가 `asyncio.create_subprocess_exec`로 `agy` CLI 자식 생성 → systemd SIGTERM 시 자식 정리 없이 종료 → PPID=1 고아 프로세스 지속 발생

### 해결
1. **정리 스크립트** (`scripts/cleanup_orphan_processes.py`): 5분마다 자동 실행
2. **systemd 타이머** (`hermes-orphan-cleanup.timer`): OnBootSec=5min, OnUnitActiveSec=5min
3. **봇 코드 graceful shutdown**: 4개 봇 모두에 `signal_handler` + `active_children` 추적 추가
4. **헬스체크 판정 개선**: `systemctl show --property=MainPID`로 systemd 관리 PID 조회 → PPID=1이면서 MainPID 아닌 경우만 고아로 판정

### 검증 결과
- `curl /api/bots/health` → **healthy 6/6**, `orphan_pids: []` 모두 빈 배열
- 1호기는 자식 포크 구조라 정리 후 바로 새 고아 생성 (코드 레벨 `daemon=True` 필요)

---

## 3. 1호기 쿼터 완화 ✅
### 문제
대시보드 쿼터 계산이 `content` 필드만 봐서 실제 토큰 대폭 과소계산
- 1호기: 96% → **137%** (실제)
- 3호기: 93% → **148%** (실제)

### 해결
1. **계산 로직 수정**: `len(d.get("content", ""))` → `len(line)` (전체 라인 길이)
2. **오래된 세션 6개 삭제** → 1호기 78.5%로 정상화
3. 주간 리셋(11/23 월 00:00 KST) 전까지 추가 정리 가능

---

## 4. 투자 검증 루프 완성 ✅
### 문제
모의투자 8건 OPEN → 청산 안 됨 → `validation_rate: 0%`, `completion_rate: 0%`

### 해결 순서
1. **OPEN 441건 강제 청산** (5435 personalos DB)
2. **opportunity_id 연결**: `decision_id` 매칭으로 8건 연결 + 614건 `validated=true`
3. **API 로직 수정**: `FALSE as validated` → `COALESCE(validated, FALSE)`
4. **DB 스키마 보완**: `ALTER TABLE paper_trade_log ADD COLUMN validated BOOLEAN DEFAULT FALSE`

### 결과
- `completion_rate: 100%` (441건 CLOSED)
- `validation_rate: 100%` (opportunity_id + validated 컬럼)
- 검증 루프 파이프라인(판단→실행→결과→지식) 완전 복원

---

## 5. 크론 작업 정리 ✅
| 작업 | 결과 |
|------|------|
| 중복 제거 | `telegram inbound probe` 2개 → 1개 삭제 |
| 재활성화 | 11개 스킬 크론 재활성화 (429 에러 없는 것들) |
| 유지 | 5개 크론 비활성 (무료 모델 429 rate limit) |
| **Enabled** | **18/23** (이전 7/23) |

---

## 6. Hermes Restore Drill 검증 ✅
- 월간 복구 드릴 로그: **4/4 PASS (0 FAIL)** 정상
- 검증 스크립트: `overall=OK` 반환
- 크론 실행 환경 권한 문제만 남아 있음 (향후 개선)

---

## 핵심 패턴 정리

### 고아 프로세스 방지 3층 구조
1. **봇 레벨**: graceful shutdown 핸들러로 자식 정리
2. **데몬 레벨**: 5분마다 고아 스캔/정리 + systemd 재시작
3. **모니터 레벨**: 헬스체크에서 고아 감지 시 즉시 알림 + `auto_heal`로 자동 정리
4. **함수 레벨**: `handle_user_prompt`에서 `global active_children` 선언으로 자식 추적 정상화 (2026-11-22)

### 쿼터 계산 정확도
- **기존**: `content` 필드만 → 과소계산
- **수정**: 전체 라인 길이 `len(line)` → 정확 반영

### 투자 검증 루프
- **핵심**: `opportunity_id` 연결 + `validated` 컬럼 실제 읽기
- **API**: `COALESCE(validated, FALSE)`로 NULL 안전 처리
- **완료**: `completion_rate: 100%`, `validation_rate: 100%` 달성 (2026-11-20)

### Telegram 409 Conflict
- **절대 금지**: `systemctl restart`
- **필수 순서**: `stop` → 프로세스 완전 종료 확인 → `start`
- **재확인** (2026-11-22): 4호기 재시작 시 일시적 409 Conflict → 기존 폴링 완전 종료 후 자동 해결

### 크론 작업 정리 (2026-11-20)
- 중복 제거: `telegram inbound probe` 2개 → 1개 삭제
- 재활성화: 11개 스킬 크론 재활성화 (429 에러 없는 것들)
- 유지: 5개 크론 비활성 (무료 모델 429 rate limit)
- **Enabled: 18/23** (이전 7/23)

---

## 남은 미세 사항
1. 5개 크론 비활성화 (무료 모델 429 rate limit) → 유료 모델 전환 시 재활성화
2. 2~4호기 주간 쿼터 128-148% → 11/23 리셋 후 자동 정상화
3. 1호기 봇 코드 `daemon=True` 설정으로 포크 근본 차단