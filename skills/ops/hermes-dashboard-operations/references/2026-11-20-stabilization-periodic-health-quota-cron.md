# 2026-11-20: 주기적 헬스체크/쿼터 크론 및 잡 상태 동기화 안정화

## 배경
대시보드에 새로 추가한 기능들(헬스체크, 쿼터, 검증루프, 워크플로)이 운영 환경에서 끊김 없이 돌아가도록 만들기 위한 안정화 작업.

## 작업 내용

### 1. 대시보드 systemd 서비스화
- **파일**: `/etc/systemd/system/hermes-dashboard.service`
- **핵심**: MemoryMax=1G, MemoryHigh=800M, Restart=always, RestartSec=5
- **효과**: 부팅 시 자동 실행, 크래시 시 자동 재시작, OOM 방지

### 2. 주기적 헬스체크/쿼터 모니터링 데몬
- **스크립트**: `/home/fred9303/.hermes/scripts/health_monitor.py`
- **서비스**: `/etc/systemd/system/hermes-health-monitor.service`
- **주기**: 5분마다 `/api/bots/health`, `/api/bots/quota` 호출
- **임계치**: 봇 다운/쿼터 100% 초과 시 텔레그램 알림 (send_telegram 구현 필요)
- **대시보드 헬스체크**: port 8082 응답 확인 → 실패 시 재시작

### 3. 차트 생성 잡 상태 동기화 버그 수정

#### 문제 1: `SUCCEEDED` ↔ `completed` 매핑 누락
- `_finish_job`에서 `status="completed"` 전달 → ledger는 `SUCCEEDED`만 유효
- `transition()`이 조용히 실패 (예외 삼킴)
- **수정**: `_finish_job`에서 `completed`→`SUCCEEDED`, `failed`→`FAILED_FINAL` 매핑

#### 문제 2: `serve_action_jobs` 상태 정규화 누락
- ledger 반환: `SUCCEEDED`/`FAILED_FINAL`/`CANCELLED`
- 대시보드 체크: `completed`/`failed`만 처리 → `SUCCEEDED` 잡이 `RECEIVED`로 남음
- **수정**: ledger 상태를 대시보드 상태로 매핑 (`SUCCEEDED`→`completed`, `FAILED_FINAL`→`failed`)

#### 문제 4: `CANCELLED` 상태 처리
- 대시보드 재시작 시 실행 중 잡이 `CANCELLED` 기록됨
- 이미 PDF 생성된 경우 `completed`로 처리 필요
- **수정**: `CANCELLED` + PDF 존재 → `completed`로 강제 변환

### 4. 차트 생성 타임아웃 수정
- **기존**: `est_seconds=18` (4차트 + PDF 생성에 부족)
- **수정**: `est_seconds=60` 
- **파일**: `server.py` line ~4186 `_track_job` 호출부

### 5. 프라이빗 변수 임포트 수정
- `TEXTBOOKS_DIR` → `_TEXTBOOKS_DIR` (언더스코어 prefix = private)
- **수정**: `from scripts.knowledge_base.textbook_builder import _TEXTBOOKS_DIR`

## 검증 결과
- 대시보드 재시작 후 7개 종목 모두 `completed` 표시
- 작업 게시판(자동화 탭) 전부 초록색 완료
- 통합 워크플로에서 LINK-USD 재생성 성공 (60초 내 완료)
- 헬스 모니터 5분 주기 정상 작동 중

## 향후 개선
- `send_telegram` 실제 구현 (현재 로그만 출력)
- 안티그래비티 2~4호기 쿼터 리셋(11/23) 대기
- 대시보드 메모리 누수 주기적 확인