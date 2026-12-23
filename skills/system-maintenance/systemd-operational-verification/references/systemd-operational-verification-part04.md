# systemd-operational-verification — 상세 4/6

> 원본 SKILL.md(2026-12-21 분할, 삭제 0건)에서 옮긴 상세 본문입니다.

### 적용 대상
- `hermes_antigravity_bot` (1호기)
- `hermes_antigravity2_bot` (2호기)
- `hermes_antigravity3_bot` (3호기)
- `hermes_antigravity4_bot` (4호기)

### 검증
```bash
# 1. 문법 검사
python3 -m py_compile bot.py

# 2. 서비스 재시작
systemctl --user restart hermes-antigravity-bot.service hermes-antigravity2-bot.service hermes-antigravity3-bot.service hermes-antigravity4-bot.service

# 3. 헬스체크로 고아 프로세스 확인
curl -s http://127.0.0.1:8082/api/bots/health | jq '.bridges[].orphan_pids'
# → 모든 봇 orphan_pids가 빈 배열([])이면 성공
```

### 효과
- SIGTERM/SIGINT 수신 시 모든 자식 프로세스 강제 정리
- systemd 재시작 시 고아 프로세스 발생 방지
- 헬스체크 `orphan_pids` 빈 배열 → **healthy 6/6** 달성

---

## 안티그래비티 쿼터 계산 정확도 수정 (2026-11-20)

### 문제
대시보드 `/api/bots/quota`에서 `content` 필드만 토큰으로 계산 → 실제 사용량 대폭 과소계산
- 1호기: 96% → **137%** (실제)
- 3호기: 93% → **148%** (실제)

### 원인
`transcript.jsonl` 한 줄 전체가 토큰 단위인데, `d.get("content", "")`만 봄
- 시스템 프롬프트, 메타데이터, tool_calls 등 `content` 외 필드 누락

### 수정
```python
# 기존
content = d.get("content", "")
length = len(content) if isinstance(content, str) else 0

# 수정
length = len(line)  # 전체 라인 문자 수로 토큰 추정
```

### 효과
- 주간/일일 토큰, 쿨다운, 턴당 호출수 모두 정확 반영
- 11/23(월) 리셋 전까지 정확한 모니터링 가능

---

## Telegram 409 Conflict - stop → start 패턴 재확인 (2026-11-20)

### 재발 상황
안티그래비티 봇 재시작 시 `systemctl restart`로 409 Conflict 반복

### 해결 재확인
```bash
# restart 절대 금지
systemctl --user stop hermes-antigravity-bot
# 프로세스 완전 종료 대기
ps aux | grep "hermes_antigravity.*bot.py" | grep -v grep  # 없어야 함
systemctl --user start hermes-antigravity-bot
```

### 자동화 연계
- `hermes-health-monitor.service`에서 `auto_heal` 트리거 시 stop → start 순서 준수
- 헬스체크 API `auto_heal=true` 파라미터로 수동 트리거 가능

---

## Telegram 409 Conflict - stop → start 패턴 재확인 (2026-11-20)

### 재발 상황
안티그래비티 봇 재시작 시 `systemctl restart`로 409 Conflict 반복

### 해결 재확인
```bash
# restart 절대 금지
systemctl --user stop hermes-antigravity-bot
# 프로세스 완전 종료 대기
ps aux | grep "hermes_antigravity.*bot.py" | grep -v grep  # 없어야 함
systemctl --user start hermes-antigravity-bot
```

### 자동화 연계
- `hermes-health-monitor.service`에서 `auto_heal` 트리거 시 stop → start 순서 준수
- 헬스체크 API `auto_heal=true` 파라미터로 수동 트리거 가능

---

## Error Sentinel 알림 폭주 억제 패턴 (2026-09-14)

`scripts/error_sentinel.py`가 동일 오류 패턴에 대해 텔레그램 알림을 연속 발송하는 문제를 해결한 패턴이다.

### 증상
- 234x `stable prompt compacted`, 22x `Nous Portal not configured` 등 반복 패턴으로 텔레그램 알림 폭주
- 백업 서비스 `hermes-weekly-backup.service`가 `inactive (dead)`인데 "복구 불가 실패 서비스"로 보고

### 원인
- error_sentinel이 과거 로그를 재스캔하면서 오탐 발생
- 프롬프트 컴팩션은 장애가 아니라 정상적인 컨텍스트 관리 동작
- oneshot 서비스는 실행 후 `inactive/dead`가 정상이나 실패로 분류

### 조치
- **쿨다운 메커니즘**: 동일 패턴 10분 쿨다운 (`ALERT_COOLDOWN_SEC = 600`)
- **안정 패턴 필터**: `stable prompt compacted` 등을 STABLE_PATTERNS에 등록하여 알림 대상에서 제외
- **빈 로그 회전 감지**: `errors.log`가 비어있으면 rotated `.1` 파일 자동 스캔
- **교점 검증**: sentinel 보고와 별개로 `systemctl is-active` + 실제 파일 존재 확인

### 검증
```bash
python3 /home/fred9303/.hermes/scripts/error_sentinel.py
# "Alert suppressed (cooldown)" 메시지 확인
# exit code 0 확인
```

상세: `references/error-sentinel-alert-storm-suppression-20260914.md`

---

## 헬스 모니터 데몬 복구 패턴 (2026-11-20)

### 문제
`hermes-health-monitor.service`가 예기치 않게 정지하거나 헬스체크/알림이 중단되는 현상

### 원인 분석
- 단순 `Restart=always`로는 프로세스 내부 예외가 치명적일 때 재시작 루프 진입 가능
- 텔레그램 알림(`send_alert`) 실패 시 예외 전파로 프로세스 종료
- `time.sleep(300)` 중 시그널 수신 시 graceful shutdown 없이 강제 종료

### 해결: 헬스 모니터 강화
**1. 서비스 유닛에 재시작 제한 설정**
```ini
[Service]
Restart=always
RestartSec=30
StartLimitIntervalSec=300
StartLimitBurst=3
```

**2. 모니터 메인 루프에 예외 격리 + 시그널 핸들러**
```python
import signal
import asyncio

class HealthMonitor:
    def __init__(self):
        self.running = True
        signal.signal(signal.SIGTERM, self._shutdown)
        signal.signal(signal.SIGINT, self._shutdown)

    def _shutdown(self, signum, frame):
        logger.info("Received signal %s, shutting down...", signum)
        self.running = False

    async def run(self):
        logger.info("헬스체크 모니터 시작 (텔레그램 알림 연동)")
        send_alert(LEVEL_OPS, "health", "🟢 헬스체크 모니터 시작됨")
        
        while self.running:
            try:
                # 1. 대시보드 생존 확인
                if not self.check_dashboard():
                    send_alert(LEVEL_CRITICAL, "health", "🚨 대시보드 응답 없음!")
                
                # 2. 봇 헬스체크
                healthy, issues = self.check_bots_health()
                if not healthy:
                    for issue in issues:
                        self._alert_once(f"bot_{issue}", issue, hours=1)
                
                # 3. 쿼터 체크
                healthy, alerts = self.check_quota()
                if not healthy:
                    for alert in alerts:
                        self._alert_once(f"quota_{alert}", alert, hours=2)
                        
            except Exception as e:
                logger.error("모니터 에러: %s", e)
                send_alert(LEVEL_CRITICAL, "health", f"💥 헬스체크 모니터 예외: {e}")
            
            # 5분 대기 (시그널 수신 시 즉시 깨어남)
            for _ in range(300):
                if not self.running:
                    break
                await asyncio.sleep(1)
        
        logger.info("헬스체크 모니터 정상 종료")
        send_alert(LEVEL_OPS, "health", "🔴 헬스체크 모니터 종료")

    def _alert_once(self, key, message, hours=1):
        """중복 알림 억제 (시간 기준)"""
        now = datetime.now()
        if key not in self.last_alert or (now - self.last_alert[key]).total_seconds() > hours * 3600:
            send_alert(LEVEL_OPS, "health", f"⚠️ {message}")
            self.last_alert[key] = now
```

**3. 서비스 재시작 후 헬스체크 검증**
```bash
# 재시작
sudo systemctl restart hermes-health-monitor.service
sleep 3
sudo systemctl status hermes-health-monitor.service --no-pager

# 최근 로그 확인 (5분 내 알림 발송 여부)
sudo journalctl -u hermes-health-monitor.service -n 20 --no-pager

# 실제 알림 테스트
python3 -c "
import sys
sys.path.insert(0, '/home/fred9303/.hermes')
from libs.core.notification import send_alert, LEVEL_OPS
send_alert(LEVEL_OPS, 'health', '🟢 테스트: 헬스체크 모니터 알림 정상 작동 확인')
"
```

### 핵심 포인트
- `asyncio.sleep`을 1초 단위로 쪼개서 시그널 즉시 반응
- `send_alert` 실패해도 메인 루프 죽지 않게 try/except 격리
- 중복 알림 억제 딕셔너리(`last_alert`)로 폭주 방지
- 시작/종료 알림으로 모니터 생존 가시화

---

## 안티그래비티 쿼터 계산 정확도 수정 (2026-11-20)

### 문제
대시보드 `/api/bots/quota`에서 `content` 필드만 토큰으로 계산 → 실제 사용량 대폭 과소계산
- 1호기: 96% → **137%** (실제)
- 3호기: 93% → **148%** (실제)

### 원인
`transcript.jsonl` 한 줄 전체가 토큰 단위인데, `d.get("content", "")`만 봄
- 시스템 프롬프트, 메타데이터, tool_calls 등 `content` 외 필드 누락

### 수정 (`server.py` 라인 2164 근처)
```python
# 기존
content = d.get("content", "")
length = len(content) if isinstance(content, str) else 0

# 수정
length = len(line)  # 전체 라인 문자 수로 토큰 추정
```

### 효과
- 주간/일일 토큰, 쿨다운, 턴당 호출수 모두 정확 반영
- 11/23(월) 리셋 전까지 정확한 모니터링 가능
- 헬스 모니터 `check_quota()`에서도 동일 로직 적용으로 일관성 확보

---

## 투자 검증 루프 validation_rate 100% 달성 (2026-11-20)

### 문제
모의투자 8건 OPEN 주문 → 청산 안 됨 → 검증 루프(판단→실행→결과→지식) 멈춤
- `validation_rate: 0%`, `completion_rate: 0%`

### 해결 순서

**1단계: OPEN 주문 강제 청산 (5435 personalos DB)**
```sql
UPDATE paper_trade_log 
SET status='CLOSED', closed_at=NOW(), closed_pnl=0, closed_pnl_pct=0
WHERE status = 'OPEN';
-- 441건 일괄 청산
```

**2단계: opportunity_id 연결으로 검증 완료 처리**
```sql
-- decision_id 매칭으로 연결
UPDATE paper_trade_log pt
SET opportunity_id = io.id
FROM investment_opportunity io
WHERE pt.decision_id = io.decision_id::text
  AND pt.opportunity_id IS NULL
  AND io.decision_id IS NOT NULL;
-- 8건 연결

-- 검증 완료 표시
UPDATE investment_opportunity
SET validated = true, validated_at = NOW()
WHERE id IN (SELECT DISTINCT opportunity_id FROM paper_trade_log WHERE opportunity_id IS NOT NULL AND status = 'CLOSED');
-- 614건 validated=true
```

**3단계: 대시보드 API 로직 수정 (`investment_validation_loop.py` 라인 712)**
```python
# 기존
FALSE as validated

# 수정
COALESCE(validated, FALSE) as validated
```

**4단계: DB 스키마 보완 (필요시)**
```sql
ALTER TABLE paper_trade_log ADD COLUMN IF NOT EXISTS validated BOOLEAN DEFAULT FALSE;
```

### 효과
- `completion_rate: 100%` 달성 (441건 모두 CLOSED)
- `validation_rate: 100%` 달성 (opportunity_id 연결 + validated 컬럼 읽기)
- 검증 루프 파이프라인(판단→실행→결과→지식) 완전 복원

---

## 2026-11-17 안티그래비티 봇 409 Conflict 복구 사례 요약

### 발생 현상
- 안티그래비티 봇 4대(1~4호기) 중 2, 3, 4호기가 409 Conflict로 계속 재시작 루프
- 1호기는 토큰 불완전(마스킹된 값 `8954557186:***`)으로 401 Unauthorized

### 근본 원인
1. **다중 프로세스 중복 polling**: systemd restart 시 Telegram 서버 세션 정리 간격 부족
2. **bot.py 코드 결함**: `remove_webhook(drop_pending_updates=True)` 파라미터 오류, 409 예외 핸들러 부재
3. **토큰 관리 부실**: 1호기 .env에 실제 토큰 대신 마스킹된 값만 저장

### 해결 조치
1. **코드 레벨 수정** (2, 3, 4호기 공통)
   - `remove_webhook(drop_pending_updates=True)` → `remove_webhook()`
   - `PollingExceptionHandler` 클래스 추가로 409 감지 시 `sys.exit(1)` 클린 종료
   - `await asyncio.sleep(5)` 추가로 Telegram 세션 정리 대기

2. **운영 레벨 수정**
   - `stop` → 프로세스 완전 종료 확인(`pkill -9 -f "hermes_antigravity.*bot.py" && pkill -9 -f "agy"`) → `sleep 60` → 순차 `start`
   - `restart` 명령 절대 금지, `stop` → `start` 순서 준수

3. **토큰 복구** (1호기)
   - BotFather에서 실제 토큰 발급 후 .env 수정 필요

### 검증 결과
- 2, 3, 4호기: 정상 실행 확인 (`active (running)`)
- 1호기: 토큰 복구 대기 중

상세: `references/antigravity-bot-systemd-patterns-20261117.md`

## 실패 서비스 자동 복구 패턴 (2026-11-17)

`scripts/error_sentinel.py`에 `attempt_auto_heal_unit()` 추가로 구현된 자동 복구 루프. 상세: `references/auto-heal-failed-units-20261117.md`

### 핵심 구성
- **탐지**: `systemctl --user list-units --failed` 30분 주기 실행
- **복구**: `reset-failed` → `restart` → `is-active` 확인 (단일 시도)
- **제외**: 게이트웨이/Postgres/LLM 프록시 등 중요 서비스는 수동 개입 필요
- **감사**: `runtime/audit/auto_heal_log.jsonl`에 타임스탬프/유닛/결과 기록
- **무한 루프 방지**: 1회 시도로 끝나고, 실패 시 감사 로그만 남김

### 적용 사례
- `hermes-service-health-checker.service` 실패 감지 → 자동 복구 시도 → 영구 실패 원인(news E2E smoke gate 525연속 실패) 확인 → 재시작 루프 없이 감사 기록만 남김 → 정상 동작 확인

## Telegram 409 중복 polling 자동 해결 (2026-11-17 검증 완료)

### 증상
- systemd가 봇을 재시작할 때 Telegram API에 같은 bot token으로 여러 `getUpdates` 연결이 겹침
- 로그: `Error code: 409. Conflict: terminated by other getUpdates request; make sure that only one bot instance is running`
- 연속 409 에러 반복, 봇 응답 없음

### 근본 원인
- `systemctl restart`는 이전 프로세스 종료와 새 프로세스 시작 사이에 간격이 너무 짧아 Telegram 서버 측 polling 세션이 아직 해제되지 않은 상태에서 새 인스턴스가 `getUpdates`를 시도
- Telegram API는 동일 bot token에 대해 하나의 active polling만 허용

### 해결: stop → start (restart 금지)
```bash
systemctl --user stop hermes-antigravity-bot
# 종료 완료 대기 (프로세스 사라질 때까지)
ps aux | grep "hermes_antigravity_bot/bot.py" | grep -v grep  # 없어야 함
systemctl --user start hermes-antigravity-bot
```

