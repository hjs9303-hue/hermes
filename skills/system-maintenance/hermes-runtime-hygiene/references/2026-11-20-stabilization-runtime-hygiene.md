# 2026-11-20: 주기적 헬스체크/쿼터 모니터링 데몬 및 차트 잡 동기화 (Runtime Hygiene 관점)

## 배경
새로 추가한 대시보드 기능들(헬스체크, 쿼터, 검증루프, 워크플로)이 운영 환경에서 안정적으로 돌아가도록 런타임 위생 차원에서 자동화·모니터링 강화.

## 작업 내용

### 1. 대시보드 systemd 서비스화 (Runtime Hygiene 표준)
- **파일**: `/etc/systemd/system/hermes-dashboard.service`
- **핵심 설정**: 
  - `MemoryMax=1G` / `MemoryHigh=800M` / `MemorySwapMax=512M` (OOM 방지)
  - `Restart=always` / `RestartSec=5` (자동 복구)
  - `KillMode=mixed` / `TimeoutStopSec=10` (정상 종료 보장)
- **적용 원칙**: all long-running systemd services에 메모리 제한 필수 (hermes-runtime-hygiene #OOM Protection)

### 2. 주기적 헬스체크/쿼터 모니터링 데몬 (Systemd Timer 대체)
- **스크립트**: `/home/fred9303/.hermes/scripts/health_monitor.py`
- **서비스**: `/etc/systemd/system/hermes-health-monitor.service`
- **주기**: 5분마다 (300초) `GET /api/bots/health`, `GET /api/bots/quota` 호출
- **임계치 알림**: 
  - 봇 다운 (6개 중 1개라도 inactive)
  - 안티그래비티 쿼터 100% 초과 (warning/critical)
  - 대시보드 port 8082 응답 실패 → 서비스 재시작
- **알림 중복 방지**: 봇 이슈 1시간, 쿼터 알림 2시간 쿨다운
- **현재 구현**: `print("[ALERT] ...")` 로그 출력 → 추후 Telegram Bot API 연동 필요

### 3. 차트 생성 잡 상태 동기화 버그 수정 (Runtime Hygiene: 데이터 무결성)

#### 문제 1: `SUCCEEDED` ↔ `completed` 매핑 누락
- `_finish_job`에서 `status="completed"` 전달 → execution ledger는 `SUCCEEDED`만 유효
- `transition()`이 조용히 실패 (bare `except Exception: pass`)
- **수정**: `_finish_job`에서 `completed`→`SUCCEEDED`, `failed`→`FAILED_FINAL` 매핑 후 `_record_ledger_job` 호출

#### 문제 2: `serve_action_jobs` 상태 정규화 누락
- ledger 반환: `SUCCEEDED`/`FAILED_FINAL`/`CANCELLED`
- 대시보드 체크: `completed`/`failed`만 처리 → `SUCCEEDED` 잡이 `RECEIVED`로 남음
- **수정**: ledger 상태를 대시보드 상태로 매핑 (`SUCCEEDED`→`completed`, `FAILED_FINAL`→`failed`)

#### 문제 3: `CANCELLED` 상태 처리 (재시작 시 데이터 무결성)
- 대시보드 재시작 시 실행 중 잡이 `CANCELLED` 기록됨
- 이미 PDF 생성된 경우 `completed`로 처리 필요
- **수정**: `CANCELLED` + PDF 존재 → `completed`로 강제 변환 (serve_action_jobs에서 자동)

### 4. 차트 생성 타임아웃 수정
- **기존**: `est_seconds=18` (4차트 + PDF 생성에 부족, 실제 30-60초 소요)
- **수정**: `est_seconds=60` 
- **파일**: `server.py` line ~4186 `_track_job` 호출부

### 5. 프라이빗 변수 임포트 수정
- `TEXTBOOKS_DIR` → `_TEXTBOOKS_DIR` (언더스코어 prefix = private convention)
- **수정**: `from scripts.knowledge_base.textbook_builder import _TEXTBOOKS_DIR`

## 검증 결과
- 대시보드 재시작 후 7개 종목 모두 `completed` 표시
- 작업 게시판(자동화 탭) 전부 초록색 완료
- 통합 워크플로에서 LINK-USD 재생성 성공 (60초 내 완료)
- 헬스 모니터 5분 주기 정상 작동 중 (journalctl 확인)
- 안티그래비티 3~4호기 주간 90%+ 임박 경고 감지 중

## Runtime Hygiene 관점 교훈
1. **모든 장시간 서비스에 systemd 메모리 제한 필수** (OOM kill 방지)
2. **상태 전이 매핑은 양방향으로** (Producer: completed→SUCCEEDED, Consumer: SUCCEEDED→completed)
3. **데몬은 systemd 서비스로** (크론보다 재시작/로그/의존성 관리 용이)
4. **알림 중복 제거 쿨다운 필수** (노이즈 방지)
5. **PDF 등 아티팩트 존재 여부로 상태 역추적 가능** (CANCELLED → completed 보정)

## 향후 개선 (Runtime Hygiene 백로그)
- `send_telegram` 실제 구현 (health_monitor.py alert path)
- 안티그래비티 2~4호기 쿼터 리셋(11/23) 후 정상화 확인
- 대시보드 메모리 누수 주기적 확인 (MemoryHigh 임계치 모니터링)
- execution ledger 상태 전이 자동 검증 스크립트 추가