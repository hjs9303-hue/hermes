# systemd-operational-verification — 상세 1/6

> 원본 SKILL.md(2026-12-21 분할, 삭제 0건)에서 옮긴 상세 본문입니다.


skill_view(name='5435-knowledge-quality-monitoring')
Systemd Operational Verification

## 사용 시점
Hermes 또는 운영 서비스가 systemd 유닛으로 등록된 상태에서 다음을 할 때 사용:
- 유닛이 실제 활성화되어 있는지 확인
- `inactive/dead`, `failed`, 비활성 원인 규명
- 새 서비스 유닛 생성 및 활성화
- 서비스 상태 변경 후 검증

## 핵심 원칙

### 1. 상태 판별 우선순위
파일 존재 → 로드 상태 → 유닛 파일 상태 → 프로세스 상태 → 실행 결과 순으로 확인한다.

### 2. oneshot 서비스 판별
- `Type=oneshot`: 실행 후 종료되면 `inactive/dead`가 정상이다.
- `RemainAfterExit=yes`인 경우도 oneshot 계열로, 종료 후 inactive가 정상일 수 있다.
- **오해 금지**: oneshot 서비스가 `inactive`라고 "꺼진 것"으로 판단하지 않는다.

### 3. simple 서비스 판별
- `Type=simple`, `Restart=no`: 정상 실행 후 종료되면 `inactive/dead`, `Result=success`로 정상 종료이다.
- `Restart=always/on-failure`인 경우는 계속 재시도하므로 상태 해석이 다름.

### 4. disabled vs enabled
- `UnitFileState=disabled`: 부팅/타겟 변경 시 자동 시작 안 함. 수동 실행은 가능.
- `UnitFileState=enabled`: 자동 시작 활성화.
- **비활성화 원인**: 사용자가 명시적으로 disable한 경우, 또는 enable하지 않은 새 유닛일 수 있다.

## 교정 워크플로

### 유닛 활성화
```bash
systemctl --user enable --now <service>
```

### 유닛 비활성화
systemctl --user disable --now <service>

### 새 유닛 생성
1. `.service` 파일 작성 (`/home/fred9303/.config/systemd/user/<name>.service`)
2. `systemctl --user daemon-reload`
3. `systemctl --user enable --now <name>.service`
4. 상태 확인: `systemctl --user status <name>.service`

## 검증 체크리스트

### 1. 유닛 상태 확인
systemctl --user show <service> --property=ActiveState,SubState,Result,UnitFileState,ExecStart

확인 항목:
- `ActiveState`: active, inactive, failed
- `SubState`: running, dead, exited
- `Result`: success, exit-code, signal, timeout
- `UnitFileState`: enabled, disabled, static

### 2. 저널 로그 확인
journalctl --user -u <service> -n 30 --no-pager

- 최근 실행 시간
- exit code/code=exited status=성공/실패
- Python traceback, import error 등

### 3. 프로세스 확인
ps aux | grep <service_name_pattern>

### 4. 서비스 파일 확인
systemctl --user show <service> --property=FragmentPath,ExecStart

## 분류 기준

### 정상 운영
- `ActiveState=active`, `SubState=running`, `Result=success`
- 또는 oneshot/simple 타입에서 `Result=success` + 정상 종료

### 미운영/비활성
- `UnitFileState=disabled`, `ActiveState=inactive` — 자동 시작 비활성화 상태
- 수동 실행은 가능하지만 자동으로 실행되지 않음

### 실패
- `ActiveState=failed` 또는 `Result=exit-code`/`signal`/`timeout`
- 저널에서 에러 로그 확인 필요

### 실행 불가
- `LoadState=not-found` — 유닛 파일 자체가 없음
- `FragmentPath=` 비어 있음 — 경로 오류

## 운영 유닛 관리 표준

### 새 서비스 등록 절차
1. `.service` 파일 생성 (WorkingDirectory, Environment, ExecStart 명시)
2. `daemon-reload`
3. `enable --now`로 즉시 활성화
4. `systemctl status` + `journalctl`로 실행 확인
5. ad-hoc 검증 스크립트 생성 → 실행 → 삭제 패턴으로 E2E 확인

### 안전한 비활성화
- 운영 중인 서비스를 중지하기 전, 해당 서비스가 담당하는 기능을 확인
- 크론/타이머에서 참조하는지 사전 확인
- 관련 데이터 흐름 단절 여부 확인

## 시간 예산 규칙
- 유닛 활성화 후 5분 내 상태 변화를 관찰
- long-running 배치 서비스는 메모리/CPU 사용량도 확인
- OCR 등 무거운 작업은 초기 메모리 피크를 확인

## 크론 서비스 연동
- `systemd --user` 서비스와 Hermes cron job은 별도 실행 경로이다.
- 둘 중 하나만 활성화하면 다른 경로는 실행되지 않을 수 있다.
- 크론 job의 `script` 경로 오류는 실제 서비스 활성화와 무관하다.

## Cross-DB 서비스 경계 규칙
- 5434 operational DB와 5435 knowledge DB는 **서비스 실행 경로**에서 명확히 분리해야 한다.
- worker.py가 5434에서 실행되더라도 코드 내에 5435를 쓰는 분기가 있으면 **이중 경로**가 되어 디버깅이 어렵다.
- **규칙**: 5434 서비스는 5434 DB만, 5435 서비스는 5435 DB만 직접 연결한다. cross-DB 작업은 별도 서비스로 분리한다.
- 새 서비스 생성 전 `information_schema.columns`로 실제 테이블 스키마를 확인한다. 5434/5435는 같은 `processing_queue` 이름이어도 컬럼이 다를 수 있다.
- 큐 소비자와 비즈니스 로직 writer는 **역할별로 분리**한다. writer를 큐 소비자로 개조하면 책임이 섞여서 유지보수가 어렵다.
  - **큐 소비자**: 작업 선택, 상태 전이, 재시도 관리
  - **writer**: 단건 평가, 결과 저장
- 새 환경설정 체계를 만들지 말고, 기존 `get_knowledge_db_config()` 같은 정본 로더를 재사용한다.

## psycopg2 파라미터 바인딩 안전 패턴
- `:name` 형태 바인딩이 실패하는 환경이 있다 (`SyntaxError: near ":"`).
- **안전한 패턴**: `%(name)s` 사용
  ```sql
  SET status='failed', last_error=%(err)s WHERE id=%(qid)s
- `INTERVAL` 표현식에 변수를 삽입할 때는 f-string이 아니라 실제 정수/문자열로 직접 구성한다.

## 스크립트 임포트 경로 패턴
- `scripts.hermes_path`, `scripts.knowledge_gate_lib` 등 패키지 스타일 임포트가 있는 스크립트를 직접 실행하려면 `PYTHONPATH="$HERMES_HOME" python3 scripts/<name>.py` 형태로 호출한다.
- 절대경로로 직접 실행하면 `ModuleNotFoundError`가 발생한다.
- systemd service unit의 `ExecStart`와 검증 스크립트 모두에 적용해야 한다.
- **주의**: worker.py에서 `from scripts.investment.decision_outcome_writer import evaluate_and_record`가 동작하는 것은 PYTHONPATH가 이미 해당 경로를 포함하기 때문이다. standalone 스크립트에서는 동일한 PYTHONPATH를 보장해야 한다.

## Timer 기반 환경변수 오버라이드
- 환경변수 기본값은 `.env`에 두고, timer 트리거 시에만 `Environment=`로 오버라이드한다.
- 예: `.env`에는 `AUTO_PROMOTION_ENABLED=0`, service unit에 `Environment="AUTO_PROMOTION_ENABLED=1"` 추가.
- 효과: 수동 실행은 비활성, timer 실행만 자동화 기능 활성화.
- 수동 실행과 timer 실행을 분리해 오염 위험을 줄인다.

## 스크립트 임포트 경로 패턴
- `scripts.hermes_path`, `scripts.knowledge_gate_lib` 등 패키지 스타일 임포트가 있는 스크립트를 직접 실행하려면 `PYTHONPATH="$HERMES_HOME" python3 scripts/<name>.py` 형태로 호출한다.
- 절대경로로 직접 실행하면 `ModuleNotFoundError`가 발생한다.
- systemd service unit의 `ExecStart`와 검증 스크립트 모두에 적용해야 한다.

## 검증 스크립트 패턴
- ad-hoc 검증 스크립트는 `/home/fred9303/.hermes/tmp/` 아래에 생성하고 PASS 후 즉시 삭제한다.
- 정식 테스트 스위트는 환경변수/경로 문제로 실패할 수 있으므로, 임시 스크립트로 경로·권한·동작을 먼저 확인한 뒤 정식 검증으로 넘어간다.
- 검증 스크립트 자체가 임시 파일을 생성하는 경우, 마지막에 정리 코드를 넣어 흔적을 남기지 않는다.

## service restart 시작 한도 초과 복구
- `systemctl --user restart <unit>`가 `start-limit-hit`로 실패하면:
  1. `reset-failed <unit>`
  2. `start <unit>`
  3. `journalctl --user -u <unit> -n 20`로 재시작 로그 확인
- 반복 재시작 시 `daemon-reload`를 먼저 실행하는 것이 아니라, 실패 원인을 먼저 확인한다.

### 재발 방지 실천 (2026-09-07 세션에서 적용함)
- `systemctl --user restart hermes-llm-proxy.service`가 **포트 충돌**(address already in use)로 실패할 때, systemd 재시작 없이 **nohup 프로세스가 포트를 점유**한 상태에서 반복 시도 → "Start request repeated too quickly" 루프.
- **핵심**: 단순 `reset-failed` → `start`만으로는 포트 충돌이 해결되지 않음. 반드시 **충돌 프로세스 확인 → kill → reset-failed → start** 순서로 진행.
- `start_llm_proxy.sh`를 nohup 래퍼에서 systemd 래퍼로 교체 (2026-09-07): `nohup python3 llm_proxy.py` 호출 제거 → `systemctl --user {reset-failed,start,restart} hermes-llm-proxy.service`만 사용.

## 새 서비스 등록 시 표준 검증 항목

unit 파일 생성 후 `enable --now` 하기 전에 다음을 확인한다:

| 항목 | 누락 시 리스크 |
|------|--------------|
| `MemoryHigh=` / `MemoryMax=` | 메모리 누수 시 시스템 전체 SIGKILL |
| `StartLimitIntervalSec=` / `StartLimitBurst=` | 반복 실패 시 너무 빠른 재시작으로 리소스 고갈 |
| `TimeoutStopSec=` | SIGTERM 무시 프로세스가 영원히 남음 |
| `RestartSec=` | 기본 100ms로 짧아서 재시작 폭풍 가능 |

NAS OCR 기준: `MemoryHigh=2G`, `MemoryMax=3G`. 다른 서비스도 리소스 특성에 맞춰 설정.

## Hermes 서비스 균일 하드닝 기준 (2026-09-02)
- 대상: `~/.config/systemd/user/hermes-*.service`
- 정책:
  - `MemoryHigh=2147483648` (`2G`)
  - `StartLimitBurst=3`
- 예외:
  - dashboard, postgres, meta-loop, signal-generator 등 무거운 서비스는 리소스 특성에 따라 별도 검토
- 확인:
  grep -RniE 'MemoryHigh=infinity|StartLimitBurst=5' ~/.config/systemd/user
- 검증:
  systemctl --user show <unit> -p MemoryHigh,StartLimitBurst

## EnvironmentFile 로드 실패 무음 패턴 (2026-09-02)

systemd unit 파일에 `EnvironmentFile=`이 명시되어 있어도, 실제 프로세스 환경(`/proc/<PID>/environ`)에 해당 변수가 없을 수 있다.

### 확인 포인트
# 1. unit에 선언된 EnvironmentFile 목록
systemctl --user show <unit> -p EnvironmentFile

# 2. unit이 실제 주입한 환경변수 (전체)
systemctl --user show <unit> -p Environment

# 3. 실제 프로세스 환경 (이게 진짜)
cat /proc/<MainPID>/environ | tr '\0' '\n' | grep KEY

### 오탐 패턴
- unit 파일에는 `EnvironmentFile=/path/to/.env`가 있고, `.env` 파일 자체에도 `KEY=value`가 존재함
- `systemctl --user show <unit> -p Environment` 출력에도 `KEY`가 보이지 않음
- `.env` 파일에 주석·공백 줄이 있어도 파싱에는 영향 없지만, **파일 권한이나 인코딩 문제**로 systemd가 파일을 무시할 수 있음
- 두 번째 `EnvironmentFile`이 첫 번째를 덮어쓰는 것이 아니라, **첫 번째 파일 자체가 로드되지 않을 수 있음**

### 최소 수정
구조적 해결: **환경변수 주입에 의존하지 않고 코드가 정본 파일을 직접 읽도록 수정**한다.

```python
# worker.py 시작 부분에서
from libs.core.db_config import get_operational_database_url
import os

# 환경변수 의존성 제거: 정본 파일에서 직접 URL 구성
if not os.environ.get("DATABASE_URL"):
    os.environ["DATABASE_URL"] = get_operational_database_url()

### 검증
# 1. unit 재시작
systemctl --user restart <unit>

# 2. 프로세스 환경 확인 (이번에는 DATABASE_URL이 보여야 함)
cat /proc/<new_MainPID>/environ | tr '\0' '\n' | grep DATABASE_URL

# 3. journal에서 정상 업무 로그 확인
journalctl --user -u <unit> --since "1m ago" | grep -E "Starting|Fetched|error"

### 금지
- `.env` 파일 내용만 보고 "환경이 정상"이라고 판단하지 않는다. 반드시 `/proc/<PID>/environ`으로 실제 환경을 확인한다.
- EnvironmentFile 문제를 systemd 재시작으로 해결하려고 하지 않는다. `daemon-reload`만으로는 로드 실패 원인이 해결되지 않는다.
-
## 셸 스크립트 쓰기-디스크 불일치 패턴
특정 셸 스크립트에서 `patch`, `write_file`, `execute_code`로 부분 편집이 **성공 보고**를 해도 디스크 내용이 바뀌지 않는 경우가 있다.

### 검증 규칙
1. 편집 후 **반드시 readback**으로 전체 파일을 다시 읽는다.
2. 2회 이상 동일한 부분 편집이 실패하면 **부분 편집을 포기**하고 전체 파일 `write_file`로 덮어쓴다.
3. 덮어쓴 뒤에도 readback으로 바이트 단위까지 확인한다.

### 금지
- `patch`/`write_file` 성공 보고를 파일 변경 완료로 단정하지 않는다.
- 동일 라인을 3회 이상 반복 편집 시도하지 않고, 전체 덮어쓰기로 전환한다.
- "아마 적용되었을 것"이라고 추측하지 않고, 항상 readback 근거를 제시한다.

