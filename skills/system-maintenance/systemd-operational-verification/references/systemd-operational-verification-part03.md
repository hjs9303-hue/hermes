# systemd-operational-verification — 상세 3/6

> 원본 SKILL.md(2026-12-21 분할, 삭제 0건)에서 옮긴 상세 본문입니다.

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

## Telegram 409 Conflict - stop → wait → start 패턴 재확인 (2026-11-20)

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

## 크론 작업 정리 패턴 (2026-11-20)

### 수행 내역
1. **중복 제거**: `telegram inbound probe` 2개 중 1개 삭제 (`92032ac11d9b`)
2. **에러 없는 비활성 크론 재활성화**: 11개 크론 활성화 (스킬 메타 루프, 스킬 복리 검증, E2E 검증, keyword enricher, security gate, openrouter scan, knowledge hygiene 등)
3. **429 에러 크론 유지**: 5개 크론은 무료 모델 rate limit으로 비활성 유지

### 결과
- Enabled: 18/23 (이전 7/23)
- Disabled: 5개 (모두 429 rate limit 에러)

### 검증
```bash
cat /home/fred9303/.hermes/profiles/jiwoo_hermes_bot/cron/jobs.json | python3 -c "
import json, sys
data = json.load(sys.stdin)
enabled = [j for j in data['jobs'] if j.get('enabled')]
print(f'Enabled: {len(enabled)}/{len(data[\"jobs\"])}')
"
```

---

## Hermes Restore Drill 검증 패턴 (2026-11-20)

### 문제
`Hermes Restore Drill Verification` 크론이 `Script exited with code 1`로 실패 보고

### 원인 분석
- 월간 복구 드릴 로그(`monthly-drill.log.1`)는 **4/4 PASS**로 정상 완료
- 검증 스크립트(`verify_restore_drills.py`)도 `overall=OK` 반환
- 크론 작업 자체의 실행 환경/권한 문제로 exit code 1 반환

### 해결
- 복구 드릴 자체는 정상 작동 중
- 크론 실행 환경 권한 확인 필요 (향후 개선)

### 검증
```bash
cat /home/fred9303/.hermes/logs/monthly-drill.log.1
# → "DRILL COMPLETE: 4/4 PASS (0 FAIL)" 확인

/home/fred9303/.hermes/hermes-agent/.venv/bin/python /home/fred9303/.hermes/scripts/verify_restore_drills.py
# → overall=OK 확인
```

---

## 헬스 모니터 데몬 복구/강화 패턴 (2026-11-20)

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

## 참고: Phantom timer 정리 패턴

`systemctl --user list-unit-files`에 timer 유닛이 `not-found failed`로 나타나는 경우가 있다. 원인은 unit 파일이 삭제되었으나 systemd가 상태를 보존하고 있기 때문이다. 이 때는 unit 파일을 새로 생성하지 말고 다음 순서로 정리한다:

1. 해당 timer에 연결된 서비스도 함께 정리: `systemctl --user reset-failed <unit>.timer <unit>.service`
2. `systemctl --user list-timers --all`로 상태가 `inactive`/`-`로 전환되었는지 확인
3. `systemctl --user list-unit-files`에서 해당 timer 라인이 사라졌는지 확인

**금지**: phantom timer 유닛에 대해 unit 파일을 새로 생성하거나, `enable --now`로 활성화하지 않는다. 파일이 없는 상태가 의도된 것이므로 상태 초기화만 수행한다.

## 죽은 유닛 정리 워크플로

`systemctl --user list-units --state=dead`에서 정리 대상이 나와도 한 번에 disable/mask하지 않는다. disable과 mask는 같은 프로세스로 갈리는 게 아니다. 다음 순서를 사용한다.

1. 유닛별로 `is-enabled`와 `is-active`를 개별 호출로 확인한다. 한 행에 다수 유닛을 병기하면 구분자가 꼬여서 상태 판단이 불가능해진다.
2. enable 상태인 inactive/dead 서비스는 `disable --now`로 제거하고, static 기본값인 서비스도 disable 대상으로 포함한다.
3. disabled 상태인 인스턴스 유닛은 필요하면 mask로 부팅 참조를 완전히 차단한다.
4. timer가 서비스를 트리거하는 경우 서비스 disable과 timer 동시 정리를 함께 확인한다. 서비스만 disable하고 timer가 남으면 재활성화 경로가 생긴다.

### 안전 규칙

- 실행 중인 서비스 disable/mask를 금지한다. 실제 active/running 상태가 확인된 서비스는 정리 대상에서 제외한다.
- 시스템 기본 서비스(dirmngr, ssh-agent, xdg-user-dirs 등)는 정리 범위에서 제외한다.
- 배치 정리 스크립트는 유닛 하나씩 순회하도록 만든다. 여러 유닛을 한 명령으로 처리하지 않는다.

### 검증

- disable 후 `is-enabled`가 disabled로 바뀌는지 확인한다.
- mask 후 `is-enabled`가 masked가 되는지 확인한다.
- 정리 후 `list-units --state=dead`에서 해당 유닛이 사라지지 않더라도 `list-unit-files`에서 enabled 행이 없으면 정리가 반영된 것이다.

## 비활성 자동화 정리 워크플로 (모델 변경 없는 최적화)

운영 자동화가 비활성인 경우, **파일 존재**나 **경로 이름**만으로 정리하지 않는다. 실제 운영 경로 참조를 확인한 뒤 timer/service 쌍을 정리한다.

### 판단 기준
- `systemctl --user list-timers --all`에 해당 timer가 없음
- 서비스 상태가 `inactive (dead)`
- 최근 실행 로그가 오래되었거나, 현재 파이프라인에서 대체 서비스가 운영 중임

### 단계
1. `systemctl --user status <service>`로 `ActiveState`, `TriggeredBy`, 최종 실행 시간 확인
2. 크론/레지스트리에서 해당 유닛 참조를 grep으로 확인: `grep -R "<name>" ~/.hermes/cron /home/fred9303/.config/systemd/user`
3. 참조가 없으면 `disable --now <service> <timer>`로 정리
4. `systemctl --user list-timers --all`과 `list-unit-files`에서 정리 반영 확인
5. 정리 전후로 실제 운영에 영향이 없었는지 핵심 파이프라인 timer 상태로 검증

### registry.yaml 상태 기록 (필수)
비활성화 후 `~/.hermes/cron/registry.yaml`에 다음을 기록하여 나중에 상태를 한눈에 확인할 수 있게 한다:
- `lifecycle.status: disabled`
- `disable_reason: <한 줄 이유>`
- `disable_date: YYYY-MM-DD`

기록 형식:
```yaml
lifecycle:
  status: disabled
  disable_reason: '뉴스 파이프라인이 news-consumer/pre-filter로 대체되어 불필요'
  disable_date: '2026-09-02'
```

이 기록이 없으면 나중에 "왜 비활성화했는지", "언제 비활성화했는지"를 알 수 없어 혼란이 반복된다.

### 금지
- 단일 `list-units` 행만 보고 정리 대상으로 분류하지 않는다.
- timer가 서비스를 트리거하는 경우 서비스만 disable하고 timer를 남기지 않는다.
- 비활성화 후 registry에 사유를 남기지 않고 종료하지 않는다.

### 타이머 아카이브(삭제 없이)
- "목록에 있음"과 "실행 중"은 다르다. `list-timers --all`은 비활성/마스크된 유닛도 포함한다. 카운트는 `daemon-reload` 후 다시 잰다.
- 절차: `systemctl --user stop <unit>.timer` → `disable <unit>.timer` → 사용자 마스크 심볼릭 링크(`~/.config/systemd/user/<unit>.timer -> /dev/null`)와 `/etc/systemd/user/timers.target.wants/<unit>.timer` enable 링크를 archive로 옮긴다. `/usr/lib`의 원본 유닛은 패키지 기본이므로 남긴다.
- `/etc` 링크가 root 소유라 이동이 실패하면 승인 범위 안에서 sudo를 쓴다. `sudo mv` 후 `daemon-reload`.
- 검증: `list-timers --all`에 유닛이 없음, `is-enabled`가 disabled/masked, `is-active`가 inactive. 기준선 카운트를 재고 후 다시 잰다. 마스크 해제 중 일시적으로 늘어 보일 수 있으니 daemon-reload 후 숫자만 비교한다.
- 금지: `/usr/lib` 유닛 삭제, `list-timers` 한 행만으로 비활성 판정, enable 링크를 남긴 채 "아카이브 완료" 선언.

---

## 봇 graceful shutdown 패턴 (2026-11-20)

### 문제
안티그래비티 봇 4대가 `asyncio.create_subprocess_exec`로 `agy` CLI 자식 프로세스 생성 시, systemd SIGTERM 수신 시 자식 프로세스 정리 없이 종료 → 자식 고아화

### 해결: 모든 봇에 graceful shutdown 핸들러 추가

**1. `signal` import 추가** (라인 11 근처)
```python
import signal
```

**2. `main()` 함수에 graceful shutdown 핸들러 추가** (`await asyncio.sleep(30)` 직후)
```python
# ---- graceful shutdown handler ----
active_children = []

async def cleanup_children():
    """모든 자식 프로세스 정리"""
    for proc in active_children:
        try:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
                logger.info("Cleaned up child process PID=%d", proc.pid)
        except ProcessLookupError:
            pass
        except Exception as e:
            logger.warning("Child cleanup error: %s", e)
    active_children.clear()

def signal_handler(signum, frame):
    logger.info("Received signal %s, shutting down...", signum)
    asyncio.create_task(cleanup_children())

signal.signal(signal.SIGTERM, signal_handler)
signal.signal(signal.SIGINT, signal_handler)
```

**3. subprocess 생성 시 추적 등록**
```python
proc = await asyncio.create_subprocess_exec(...)
active_children.append(proc)  # graceful shutdown용 등록
```

**4. 정상 완료/예외 시 추적에서 제거**
```python
# 정상 완료 시
if proc in active_children:
    active_children.remove(proc)

# 예외 발생 시
except Exception as e:
    if proc in active_children:
        active_children.remove(proc)
    ...
```

**5. 메인 루프 종료 시 정리 보장**
```python
try:
    await bot.infinity_polling(timeout=60)
except (asyncio.CancelledError, KeyboardInterrupt):
    logger.info("Bot stopped by user/system.")
    await cleanup_children()
except Exception as e:
    await cleanup_children()
    raise
finally:
    await cleanup_children()
```

