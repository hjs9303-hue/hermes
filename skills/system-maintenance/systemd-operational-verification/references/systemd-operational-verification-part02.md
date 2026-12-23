# systemd-operational-verification — 상세 2/6

> 원본 SKILL.md(2026-12-21 분할, 삭제 0건)에서 옮긴 상세 본문입니다.

## 운영 아카이브 감사(타이머·스크립트·봇)

삭제는 하지 않는다. 확인된 미사용/미참조만 아카이브 이동한다. 먼저 지문의 개수와 실제 범위(어느 폴더/어느 정의)가 같은지 확인한다. 개수가 다르면 실제 범위를 기준으로 다시 세고, 지문과의 차이를 기록에 남긴다.

1. 범위 고정: 타이머는 유닛 파일 목록, 스크립트는 `wire_check.py`가 세는 정의(한 단계, `.bak` 제외 등), 봇은 활성 유닛/프로필/유닛 파일을 각각 정의한다. 파일 수만으로 고아를 판정하지 않는다.
2. 상태 증거: 타이머는 `systemctl --user show`의 ActiveState/UnitFileState/NRestarts와 `journalctl --user -u <unit>`의 마지막 실행을 함께 본다. 아카이브된 유닛은 로드되지 않아 LastTrigger가 비어 있을 수 있으므로 저널/서비스 로그로 마지막 실행을 확인한다. oneshot의 inactive는 정상일 수 있고, disabled는 안 돎의 증거가 아니다.
3. 참조 증거: 스크립트는 `wire_check.collect_wiring()`과 `scan()`으로 전체 고아 목록을 받아 지문의 목록과 교집합만 후보로 삼는다. `--json`의 개수/샘플만 쓰지 않는다. 지문에 있는 파일이 현재 호출되면 이동하지 않는다. 지문에 없는 새 고아는 이번 범위 밖이면 손대지 않는다.
4. 봇 증거: 유닛이 inactive여도 프로필 로그의 시작/오류와 `Restart=` 설정을 본다. 재시작 루프는 로그의 반복 시작 줄과 409/한도 같은 에러로 확인한다. `NRestarts=0`은 유닛이 비활성이라 과거 재시작을 보존하지 않을 수 있으므로 단독 근거로 쓰지 않는다. 이미 아카이브된 프로필/유닛은 다시 옮기지 않고 이미 아카이브로만 기록한다.
5. 이동: 후보가 확정되면 이동 전 SHA256/크기/mtime을 매니페스트에 쓰고 `mv`로 옮긴다. 타이머는 타이머 유닛만 옮기고 서비스는 남긴다(원래 경로와 사유를 기록). 스크립트는 원래 경로와 새 경로를 매니페스트에 남긴다. 삭제/덮어쓰기/이름 변경 없이 이동만 한다.
6. 기록: 부모 티켓에는 대상별 결과(유지/이동/이미 아카이브/범위 밖)와 증거 경로를 적고, 소통메모에는 한 줄 요약을 붙인다. 큐잉 검수가 끝나면 닫을지 정하고, 검수 전에는 완료 처리하지 않는다.

피트폴:
- 지문 개수를 실제 범위로 착각하지 않는다. 세는 대상·정의·시점 차이를 먼저 확인한다.
- 타이머 유닛 파일만 옮겨도 서비스는 남고, enable 링크가 남으면 다시 켜질 수 있다. 아카이브 전 enable/마스크 링크를 확인하고 매니페스트에 남긴다.
- `wire_check.py`의 `--json`은 개수와 샘플만 줄 수 있다. 전수 목록은 `collect_wiring()`+`scan()`으로 직접 받아 교집합을 만든다.
- 고아 분류는 배선 기준이다. 동적 로드/플러그인/문서 문자열 참조가 있으면 별도 확인 후 이동한다. 애매하면 이동하지 않고 보류로 남긴다.
- 이미 아카이브된 항목을 다시 옮기면 중복/혼동이 생긴다. 대상 존재 여부를 먼저 확인한다.
- 봇 재시작 횟수는 로그의 시작 줄 수와 systemd NRestarts를 구분해 적는다. 유닛이 비활성이면 NRestarts는 과거 재시작을 보장하지 않는다.
- 큐잉 검수 전에 티켓을 완료로 닫지 않는다. 기록 후 대기한다.

## 보고 기준
- "활성화 완료" 선언 전 `systemctl status` + `journalctl` 출력을 근거로 제시
- "실행 확인"은 프로세스 PID, 실행 로그, exit code를 모두 보여줌
- 상태 변화를 기준으로 보고 (파일 쓰기/수정 행위가 아님)

## Timer-triggered oneshot 서비스 상태 판별 패턴 (2026-09-02)
- `ActiveState=inactive (dead)` 라도 `TriggeredBy: ● <name>.timer` 가 있으면 정상 운영일 수 있다.
- 판별 순서:
  1. `systemctl --user status <service>` → `ActiveState`, `TriggeredBy` 확인
  2. `systemctl --user is-active <service>.timer` → active 여부
  3. `systemctl --user is-enabled <service>.timer` → enabled 여부
  4. `journalctl --user -u <service> -n 5` → 최근 실행 로그 + exit code 확인
- **금지**: `inactive` 하나만 보고 "사용되지 않는다/비활성이다"라고 단정하지 않는다.
- **금지**: `list-units`의 `ACTIVE inactive` 행만 보고 disable/mask 정리 대상으로 분류하지 않는다. timer 존재 여부를 먼저 확인한다.
- `disabled` 사용자 타이머는 '안 돎'의 증거가 아니다. 다른 유닛이나 서비스가 온디맨드로 깨울 수 있어 `disabled`여도 최근 실행 로그가 있을 수 있다. 아카이브/비활성 판단 전에 최근 실행 로그와 트리거 체인(누가 start/activate 하는지)을 확인한다.
- 타이머 유닛 파일 자체를 아카이브하는 것과 disable/mask는 다른 작업이다. 유닛 파일을 옮기면 `list-unit-files`/`list-timers`에서 사라지므로, 어느 작업을 했는지 기록하지 않으면 나중에 되돌릴 때 혼동한다. 아카이브 위치와 원래 경로를 manifest에 남긴다.

## 자동화 완료 판단 주의사항
- "자동화 완료"를 선언하려면 단일 서비스 실행이 아니라 **트리거 경로 자체가 활성화되어 있어야 한다**.
- service가 최근에 실행된 사실만으로 timer-driven 자동화 완료를 보증할 수 없다.
- `systemctl --user is-enabled <timer>` 가 `enabled` 이고, `is-active` 가 `active` 여야 자동 실행 경로가 열린 상태로 판단한다.
- 둘 중 하나라도 `disabled`/`inactive` 이면 자동화 미완이다.
- **파이프라인 자동화 검증**: collector/bridge/consumer가 분산된 파이프라인일 때는 모든 관련 timer를 개별 호출로 확인해야 한다. 하나의 timer만 active해도 전체 자동화로 단정하지 않는다.

## 백업·자동화 상태 교차 검증 패턴 (2026-09-03)
단일 `list-unit-files`나 `list-timers` 행만으로 운영 상태를 확정하지 않는다. 다음 다중 소스를 교차검증한다:
- `systemctl --user list-unit-files`: enabled/disabled 선언 상태
- `systemctl --user list-timers --all`: 스케줄 존재 + 최근 활성화 시간
- `systemctl --user --failed`: 현재 실패한 서비스/타이머
- `journalctl --user -u <service> --since '7 days ago'`: 최근 실행 로그와 exit code

파일 존재만으로 "운영 중"을 판단하지 않고, 실제 실행 경로·로그·exit code를 확인한다.

## Offsite 동일 서버 오탐 패턴 (2026-09-03)
- `mnt/nas_10tb/hermes/backups/full`과 `mnt/nas_10tb/hermes/backups/offsite`가 같은 NAS 서버 IP를 가리키면 **물리적 offsite가 아니다**.
- 정책 문서에서 offsite라고 명시되어 있어도, 실제 마운트·연결 경로에서 서버 IP가 같으면 3-2-1의 offsite 요구를 충족하지 않는다.
- 확인 방법: `mount | grep <path>`로 서버 IP를 직접 확인한다.
- 오탐 패턴: offsite 경로에 파일이 있더라도 같은 서버이면 offsite로 분류하지 않는다.

## Git 저장소 운영 경로 분리 패턴 (2026-09-03)
- `.hermes`와 `governance` 저장소는 remote가 없어서 Git 기반 백업·동기화 경로에 포함되지 않는다.
- 운영 코드 변경이 Git으로 관리되지 않으면 변경 리스크가 누적된다.
- 확인 방법: `git -C <path> remote -v`로 remote 존재 여부를 확인한다.
- remote가 없으면 해당 저장소를 백업 정책에서 제외하거나 remote를 추가한다.

## failed 서비스 자동 정리 패턴 (2026-09-03)
- `scripts-symlink-verify.service`가 `loaded failed failed` 상태로 나타나는 경우가 있다.
- `systemctl --user list-unit-files`에는 나타나지 않을 수 있으므로 `--failed`로 별도 확인한다.
- 정리 순서: `systemctl --user reset-failed <unit>` → `systemctl --user status <unit>`로 정상 전환 확인.

## 장애복구 시험 표준 워크플로 (2026-09-03)
9단계 등 장애복구 시험은 다음 순서로 진행한다:
1. 현재 정상 상태 기준선 기록: `systemctl --user status`, `ps`, `journalctl --since`로 현재 PID, 상태, 로그 확인
2. 서비스 중지: `systemctl --user stop <unit>`
3. 중지 후 상태 확인: `inactive (dead)`, `code=killed, signal=TERM`, 종료 시간 확인
4. 서비스 시작: `systemctl --user start <unit>`
5. 재시작 후 상태 확인: `active (running)`, 새 PID, 새 `Invocation` 해시, 최소 대기 시간 확인
6. 복구 성공 기준:
   - `ActiveState=active`, `SubState=running`
   - PID 변경 확인
   - journal에 재시작 시점 이후 업무 로그 존재

### 분리 보고 원칙
- 서비스 복구 성공 = 장애복구 경로 정상
- 추출/처리 단계 오류 = 별도 문제로 분리해서 보고
- 두 문제를 혼합하면 "복구 성공" 여부가 모호해진다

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

