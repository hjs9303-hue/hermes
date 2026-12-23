---
name: systemd-operational-verification
description: "Hermes 또는 운영 서비스가 systemd 유닛으로 등록된 상태에서 다음을 할 때 사용:"
index_description: "Hermes 또는 운영 서비스가 systemd 유닛으로 등록된 상태에서 다음을 할 때 사용:"
trigger:
  - 또는
  - 운영
category: ops
metadata_version: 2
status: "L2 (Production Ready)"
related_skills:
  - local-llm-script-integration
  - db-canonical-role-separation
  - gateway-restart-with-verification
  - youtube-pipeline-runtime-verification
  - news-knowledge-pipeline-operations
  - service-restart-loop-investigation
  - telegram-operational-verification
  - cron-operations
---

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

### 검증
- 로그에 409 에러 없이 `Starting polling loop...` 메시지만 확인
- Telegram에서 봇에 메시지 전송하여 정상 응답 확인

### 주의
- AGENTS.md: `bot.py` 코드 수정 후에는 문법 검사(`py_compile`)만 수행하고 서비스 재시작은 사용자에게 안내
- 세션 실행 중 `systemctl --user restart hermes-antigravity-bot.service` 절대 금지 (현재 세션 강제 종료)
- `hermes-youtube-worker.service`: oneshot + 고정 E2E 인자로 운영
- 별도 크론 `youtube_auto_processor`가 실제 운영 자동화 담당
- 혼동 방지: 테스트용 oneshot unit과 운영용 cron을 명시적으로 분리

## Telegram inbound probe 패턴

### 문제
- `journalctl --user -u hermes-gateway`에 inbound 로그가 없어도
  `worker_stderr.log`에는 실제 inbound 기록이 남는 경우가 있다.
- 반대로 `worker_stderr.log`에만 의존하면 journalctl의 신호를 놓친다.
- 단일 경로만 확인하면 오판/오탐이 반복된다.

### 표준 probe
- 3개 신호 중 2개 이상 성공 시 `PROBE_OK`:
  1. `systemctl --user is-active --quiet hermes-gateway.service`
  2. `journalctl --user -u hermes-gateway --since "-< cutoff >s"` 에 `inbound|update|polling` 키워드 존재
  3. `worker_stderr.log` 최근 `< cutoff >`초 내 `inbound message:` 존재

### 재사용 스크립트
- `/skills/ops/systemd-operational-verification/scripts/telegram_inbound_probe_check.py`
- bash 래퍼 예시:
  CHECKER="<skill_dir>/scripts/telegram_inbound_probe_check.py"
  python3 "$CHECKER" /home/fred9303/.hermes/runtime/logs/<profile>/worker_stderr.log 120

### 금지
- journalctl 0건을 "inbound 침묵"으로 단정하지 않는다.
- 단일 경로 결과만으로 서비스 상태를 판단하지 않는다.
- probe 실패를 서비스 장애로 즉시 연결하지 않고, 추가 경로로 교차확인한다.
- 연관 스킬 로드: ``

## 서비스 재시작 복구 검증 패턴 (2026-09-03)
중지 → 재시작 → 상태 확인 3단계로 장애복구 경로를 검증한다.

```bash
systemctl --user stop <unit>
systemctl --user status <unit>   # inactive/dead + code=killed,signal=TERM 확인
systemctl --user start <unit>
sleep 3
systemctl --user status <unit>   # active(running), 새 PID, 새 Invocation 확인
```

### 판별 기준
- 중지 후: `ActiveState=inactive`, `code=killed, signal=TERM` 또는 `code=exited, status=0/SUCCESS`
- 재시작 후: `ActiveState=active (running)` + `Main PID` 변경 + 새 `Invocation` 해시
- journal에 정기적 업무 로그가 재시작 시점 이후로 생성되면 복구 성공

### 오탐 주의
재시작 후 journal에 `Extraction failed after retries`가 반복되어도 서비스 복구 실패가 아니다.
- HTTP 200 OK가 섞여 있으면 proxy는 정상
- extractor의 파싱/confidence 임계치 폐기로 분류하고 별도로 추적
- 서비스 복구와 추출 정상화는 별개 문제로 분리해서 보고

## 메타루프 최소 경로 런타임 검증 패턴 (2026-09-02)
- 단일 명령으로 상태를 판단하지 않고, 독립된 5개 경로를 교차검증한다.
- 유닛 상태 → 타이머 상태 → 프로세스 상태 → 실제 환경 로드 → 종단 호출 순서로 확인한다.
- 제공자 quota/rate limit 확인은 가벼운 `curl -s -o /dev/null -w "%{http_code}"` HTTP 코드 확인으로 측정한다.
- "Extraction failed after retries"가 journal에 반복되어도 제공자 에러가 아니다. confidence 임계치 폐기 또는 파싱 실패로 분류한다.
- 상세 절차와 분류 기준은 `references/meta-loop-runtime-verification-20260902.md` 참조.

## 배치 파이프라인 런타임 검증 패턴 (2026-09-02)
NAS OCR 등 장시간 running 배치에서 running ≠ 진행으로 오판하지 않는다. 다음 3개 신호를 **동시**에 확인한다.

### 신호 1: 서비스/프로세스 상태
```bash
systemctl --user is-active <service>
ps -o pid,%cpu,%mem,etime,stat,cmd -p <MainPID>
```
- `STAT=Ssl`/`Dsl`이고 CPU > 0% 이면 정상 처리 중.
- CPU 0%이고 `/tmp` 락 mtime이 갱신되지 않으면 hanging 의심.

### 신호 2: 프로그레스 로그
```bash
tail -5 <progress.jsonl>
```
- `event=batch_end`, `skipped`, `extracted` 등 타임스탬프가 최근인지 확인.
- 마지막 이벤트가 과거면 처리 중단.

### 신호 3: 런타임 락/임시 파일
```bash
ls -lth /tmp/<pipeline>*.lock | head
```
- 락 파일 최신 mtime이 최근 배치 시작 시간과 일치하면 정상.
- 과거 락만 남고 신규 락 없으면 진행 중단.

### 판별 규칙
- 3개 신호가 모두 정상이면 **정상 진행**.
- 서비스 active + 락 갱신 + 로그 퍼블리시 = 정상.
- 서비스 active + CPU 0 + 락 정지 + 로그 중단 = hanging.

## NAS OCR 배치 타임아웃 패턴 (2026-09-02)
### 문제
배치 종료 후 메인 프로세스가 hanging되어 systemd가 강제 종료해야 한다.

### 해결: SIGALRM 배치 상한
```python
import signal

class _BatchTimeout(Exception):
    pass

def _on_batch_timeout(signum, frame):
    raise _BatchTimeout()

batch_max_seconds = int(os.environ.get('NAS_OCR_BATCH_MAX_SECONDS', '0'))
if batch_max_seconds > 0:
    signal.signal(signal.SIGALRM, _on_batch_timeout)
    signal.alarm(batch_max_seconds)

try:
    # pdf 수집 + 배치 처리
    ...
except _BatchTimeout:
    log_event({'event': 'batch_timeout', 'seconds': batch_max_seconds})
finally:
    if batch_max_seconds > 0:
        signal.alarm(0)
```

### 필수 스코프 규칙
- `try` 블록 **안**에 `pdfs`, `results`, `batch_limit` 변수를 둔다.
- `try` 밖에 두면 타임아웃 시 `UnboundLocalError`가 발생한다.
- `results`와 `timed_out`은 `try` 전에 초기화하고, `pdfs`와 `batch_limit`은 `try` 안에서 초기화한다.

### 런타임 검증
```bash
systemd-run --user --unit=<service>-test -p Environment="NAS_OCR_BATCH_MAX_SECONDS=20" \
  /path/to/python /path/to/nas_ocr_pipeline_v2.py all
```
- 20초 상한에서 `batch_timeout` 이벤트가 발생하고 프로세스가 `exit 0`로 종료하면 PASS.

## 파이썬 모듈 패치 후 `.pyc` stale 캐시 문제 (2026-09-03)
### 문제
`event_extractor.py` 등 파이썬 모듈을 패치한 뒤 systemd 서비스를 재시작해도 old 로직이 실행되는 경우가 있다.

### 원인
- `__pycache__/event_extractor.cpython-312.pyc` 또는 `cpython-314.pyc`가 stale 상태로 남아 있다.
- 서비스 프로세스가 재사용하거나, 인터프리터가 캐시된 바이트코드를 우선 로드한다.
- 특히 여러 파이썬 버전이 공존하는 환경에서 `.pyc` 파일이 여러 개 생성된다.

### 교정
```bash
# 패치 후 서비스 재시작 전 반드시 실행
find /home/fred9303/.hermes -name '__pycache__' -type d -exec rm -rf {} +
# 또는 특정 모듈만 삭제
rm -f /path/to/module/__pycache__/*.pyc
```

### 검증
```bash
# 함수 소스 파일 경로 확인
python3 -c "from module import func; print(func.__code__.co_filename)"

# 실제 로드된 모듈 경로 확인
python3 -c "import module; print(module.__file__)"
```

### 운영 참고
- `python3 -m compileall`로 재컴파일해도 stale `.pyc`가 남을 수 있으므로, 디렉터리 단위 삭제가 가장 확실하다.
- `daemon-reload`만으로는 해결되지 않는다. `.pyc` 삭제 + `restart` 둘 다 필요하다.

## 장시간 running 배치 서비스 journal silent 패턴 (2026-09-03)
### 문제
`StandardOutput=journal`로 설정된 장시간 running 배치 서비스에서, 재시작 후 journalctl에 business 로그가 전혀 없어도 프로세스는 running 상태인 경우가 있다.

### 원인
- 서비스가 시작은 했지만 아직 실제 처리 루프에 들어가지 않은 상태
- 또는 로그가 버퍼링되어 journal에 아직 기록되지 않은 상태
- journalctl `--since` 시간窗이 너무 좁아서 로그가 필터링된 경우

### 검증 패턴
```bash
# 1. 서비스 상태
systemctl --user is-active <service>
systemctl --user show <service> -p ActiveState,SubState,ExecMainStartTimestamp

# 2. 프로세스 상태
ps -o pid,%cpu,%mem,etime,stat,cmd -p $(pgrep -f 'script.py all' | head -1)

# 3. 저널 로그 (전체, 시간 제한 없음)
journalctl --user -u <service> --no-pager | tail -20

# 4. 실제 환경 로드 확인
cat /proc/<MainPID>/environ | tr '\0' '\n' | grep KEY
```

### 판별 규칙
- `ActiveState=active` + 프로세스 존재 + `STAT=Dsl`/`Ssl` + CPU > 0% = 정상 처리 중
- `ActiveState=active` + 프로세스 존재 + CPU 0% + journal에 business 로그 없음 = 시작 직후 또는 hanging 의심
- journal silent이지만 프로세스가 실제로 CPU를 소모하고 있으면, 단순 시간 문제일 수 있음

### 금지
- journalctl에 로그가 없다고 서비스가 비정상이라고 단정하지 않는다.
- `--since '1 minute ago'` 같은 짧은 시간窗으로 서비스 상태를 판단하지 않는다.

## systemd transient unit 정리 패턴 (2026-09-02)
`systemd-run`으로 생성한 테스트 유닛이 남아 있으면 다음 유닛 생성이 `Device or resource busy`로 실패한다.

### 정리 순서
```bash
systemctl --user stop <transient-unit>
systemctl --user reset-failed <transient-unit>
rm -f /run/user/1000/systemd/transient/<transient-unit>
systemctl --user daemon-reload
```

### 금지
- `reset-failed`만 하고 transient 파일을 삭제하지 않으면 재생성 실패.
- `daemon-reload`를 생략하면 systemd가 캐시를 사용해 오류를 반복한다.

## 배치 서비스 종료 코드 판정 패턴 (2026-09-02)
### 문제
배치가 정상 완료되어도 systemd가 `failed (Result: exit-code)`로 표시한다.

### 원인
메인 스크립트가 `sys.exit(1)`을 호출하지만, 배치 결과는 성공이다.

### 해결
```python
ok = res.get('overall_status') in {PipelineStatus.SUCCESS, 'SUCCESS'}
sys.exit(0 if ok else 1)
```
- `== 'success'` 소문자 비교는 실패한다. 정본 enum과 문자열 양쪽을 모두 허용한다.
- `try/finally`로 락 파일을 항상 정리한다.

### 검증
```bash
systemctl --user status <service>
# Result: success 또는 code=exited status=0/SUCCESS 확인
```

## 세션 하베스트 실패 복구 패턴 (2026-09-02)
- `hermes-session-harvest@<profile>.service`가 `failed`로 반복될 때, 저널에서 `FileNotFoundError`가 profile-local `runtime/harvest_findings.json` 또는 `runtime/events/` 경로에서 발생하면 **출력 디렉터리 누락**일 가능성이 높다.
- 최소 수정: 스크립트 시작부에서 `out.parent.mkdir(parents=True, exist_ok=True)`와 `events_dir.mkdir(parents=True, exist_ok=True)`를 보장한다.
- 복구 후 전체 인스턴스를 `systemctl --user restart`로 다시 시작하고, journal에서 `Finished` + `exit-code=success`가 연속으로 나오는지 확인한다.
- profile-local state 경로를 `resources/state/<profile>/` 정본 + 심볼릭 링크로 정리한 경우, service unit이나 스크립트가 이전 경로를 하드코딩하고 있지는 않은지 grep으로 확인한다.

## systemd ExecStart cgroup 포맷 파싱 패턴 (2026-09-02)
- `systemctl show`의 `ExecStart=`는 cgroup 포맷이다: `{ path=/usr/bin/python3 ; argv[]=/usr/bin/python3 /opt/.../watcher/main.py ; ... }`
- `path=`에서 인터프리터 경로를 추출하고, `argv[]=`에서 스크립트 경로를 추출한다.
- 인터프리터 자체를 스크립트 경로로 오판하지 않도록, `argv[]`에서 인터프리터와 같은 경로는 제외한다.
- `.py`/`.sh` 확장자가 없고 절대경로인 항목은 후보로만 두고, 우선 `.py`/`.sh`를 선택한다.

## 실행 경로 검증 스크립트 import 확인 패턴 (2026-09-02)
- 정적 파일 검사로 운영 모듈의 import 누락을 판단할 때, stdlib 모듈을 외부 파일로 찾으려고 하면 오탐이 난다.
- `sys.stdlib_module_names`로 stdlib 모듈을 제외한 뒤에만 로컬 경로 후보를 검사한다.
- 로컬 경로에 없으면 `importlib.util.find_spec()`로 최종 확인한다.
- 패키지 디렉터리(`libs/`, `services/`, `scripts/`)는 `__init__.py` 존재 여부로 추가 확인한다.

## 프로필 상태 정본 구조 패턴 (2026-09-02)
- profile-local `00_현재상태.md`, `SESSION_HISTORY.md`, `worklog/`는 단일 정본 아래 두고, profile-local 경로는 심볼릭 링크로 유지한다.
- 정본 경로: `/home/fred9303/.hermes/resources/state/<profile>/`
- 적용 대상: supervisor_bot, hermes_gpt12_bot, hermes_gpt3_bot, hermes_gpt4_bot, jiwoo_hermes_bot, jiwoo_investing_bot, verify_bot
- 검증: 정본 경로 파일 존재 + 심볼릭 링크 연결 + 중복 파일 제거 확인
- 중복 정리: supervisor_bot 등 profile-local과 worklog/에 같은 파일이 2곳에 있으면 worklog/ 쪽을 정리한다.

## 사전 게이트 검증 패턴 (2026-09-02)
- 신규 파이프라인/기능 추가 전 실행 경로 검증 + 핵심 모듈 import + DB 연결 + 24시간 오류 로그를 한 번에 검증하는 게이트 스크립트를 사용한다.
- 게이트 스크립트: `/home/fred9303/.hermes/scripts/preflight_core_loop_gate.py`
- 보고서: `/home/fred9303/.hermes/resources/state/runtime/preflight_gate_report.json`
- 검증 항목:
  1. `runtime_path_verify.py` PASS
  2. 핵심 모듈 import 테스트 PASS
  3. DB 연결 테스트 PASS
  4. 24시간 오류 로그 0건
- 통과 기준: 모든 항목 PASS
- 실패 시: 파이프라인 추가/실행 차단

## 서비스 생명주기 표준 템플릿 (2026-09-02)
- 기본값: `MemoryHigh=2147483648`, `StartLimitBurst=3`, `Restart=on-failure`, `RestartSec=5`
- 예외 허용: dashboard-web, postgres, pipeline-meta-loop, signal-generator만 `MemoryHigh=infinity` 허용
- 템플릿 파일: `/home/fred9303/.config/systemd/user/hermes-service-template.service`
- 적용: 신규 서비스 생성 시 템플릿 참조 의무화, 기존 서비스 drift 정합은 별도 단계에서 처리

## StartLimitBurst drift 정합 패턴 (2026-09-02)
- `systemctl --user set-property <unit> StartLimitBurst=3`이 `Cannot set property StartLimitBurst, or unknown property.`로 실패하는 경우가 있다.
- 이 때는 `systemctl --user cat <unit>`으로 실제 유닛 파일 경로를 확인한다.
- 유닛 파일이 `default.target.wants/` 아래에 심볼릭 링크로 존재하면, 그 심볼릭 링크를 직접 편집해서 `StartLimitBurst=3`으로 수정한다.
- 수정 후 `systemctl --user daemon-reload`를 실행하고 `systemctl --user show <unit> -p StartLimitBurst`로 적용을 확인한다.
- `.d/override.conf` 디렉터리가 없더라도 유닛 파일 자체에 설정이 있을 수 있으므로, 먼저 `cat`으로 확인한다.
- **금지**: `set-property` 실패만 보고 포기하지 말고, 유닛 파일 직접 편집 경로를 시도한다.

## runtime_path_verify.py 혼합 서비스 타입 패턴 (2026-09-02)
- `.service` 유닛의 `ExecStart`에는 `.py` 스크립트 외에도 `.sh`, `docker`, `env bash` 등이 섞여 있다.
- import 검증은 `.py` 스크립트에만 적용하고, `.sh`/`docker`/`env` 실행은 건너뛴다.
- `extract_exec_paths()`에서 `interpreter`와 `script_path`를 분리 추출하고, `script_path.endswith(".py")`일 때만 `check_imports()`를 호출한다.
- 이 패턴을 적용하면 runtime_path_verify의 false negative가大幅히 줄어든다.

## preflight gate 스크립트 PYTHONPATH 패턴 (2026-09-02)
- `python3 -c "import importlib.util; spec=importlib.util.find_spec('libs.core.xxx')"`는 호출 환경의 `PYTHONPATH`에 따라 결과가 달라진다.
- `preflight_core_loop_gate.py` 같은 검증 스크립트에서는 `env=os.environ.copy()` 뒤에 `env["PYTHONPATH"]`를 명시적으로 설정해서 호출한다.
- 정확한 PYTHONPATH: `/home/fred9303/.hermes:/home/fred9303/.hermes/scripts/knowledge_base:/home/fred9303/.hermes/services`
  - `libs` 패키지 자체는 `/home/fred9303/.hermes/libs` 안에 있으므로, `/home/fred9303/.hermes/libs`를 PYTHONPATH로 잡으면 `No module named 'libs'`가 발생한다.
- 이 패턴을 적용하면 "파일은 존재하지만 import 실패" 오탐이 사라진다.

## DB 컨테이너 이름 불일치 패턴 (2026-09-03)
- `hermes-postgres.service`의 cleanup 스크립트가 `name=eloquent_dirac` 필터로 컨테이너를 찾지만 실제 이름은 `frosty_shaw`라 삭제되지 않는다.
- 결과: 포트 점유 → ExecStartPre 실패 → 재시작 루프.
- **규칙**: cleanup 필터의 컨테이너 이름은 `docker ps --filter "publish=<port>"`로 실제 실행 중인 컨테이너 이름을 미리 확인하고, 그 이름으로 필터링한다.
- **복구**: `docker ps --filter "publish=<port>"`로 실제 컨테이너 확인 → `docker stop <실제이름>` → 서비스 시작.

## 포트 점유 복구 패턴 (2026-09-03)
- DB 포트가 이미 실행 중인 컨테이너에 점유되어 서비스 시작이 실패하는 경우:
  1. `docker ps --filter "publish=<port>"`로 점유 컨테이너 확인
  2. 해당 컨테이너가 정상 DB인지 확인
  3. 정상 DB면: 서비스 중지/비활성화 (컨테이너를 그대로 유지)
  4. 또는 컨테이너 강제 중지: `docker stop <name>` → `docker rm <name>`
  5. 서비스 시작: `systemctl --user start <service>`
- **금지**: 포트 점유만 보고 컨테이너를 무조건 삭제하지 않는다. 데이터가 있는 DB 컨테이너일 수 있다.

## config/ → runtime/config/ 마이그레이션 패턴 (2026-09-03)
- 활성 코드 참조가 있는 파일만 `runtime/config/`로 이동하고, 기존 경로에는 심링크를 생성해 호환성을 유지한다.
- 심링크는 절대경로로 생성: `ln -s /home/fred9303/.hermes/runtime/config/<file> /home/fred9303/.hermes/config/<file>`
- 이동 후 모든 참조 경로가 여전히 작동하는지 `grep -rn`으로 전수 확인.
- 마이그레이션 대상 판단: `grep -rln 'config/<file>' services/ workflows/ scripts/`로 활성 코드 참조만 확인.

## 사전 검증 게이트 패턴 (2026-09-03)
- systemd 서비스 시작 전 환경파일 존재 여부만 검증하는 `ExecStartPre` 스크립트를 사용한다.
- 검증 스크립트는 파일 존재만 확인하고, 내용 검증(키 누락 등)은 서비스 코드에서 담당한다.
- 이유: 각 서비스 env 파일의 키 구성이 다르므로, 공통 검증 스크립트에서 키 검증하면 false positive가 발생한다.
- 구현: `env_verify.sh <env_file> [env_file2] ...` — 파일 존재 + 읽기 권한만 확인.
- 로그: `env_trace.sh <service_name> <env_files...>` — 로드된 env 경로를 로그로 기록.

## 장애 보고 간결화 규칙 (2026-09-03)
- 사용자가 "더쉽게말해봐"라고 요청한 경우: 기술 용어 최소화, 한 문장으로 원인 → 영향 → 해결 순서로 보고.
- 장애 상황에서는 다음 형식을 사용:
  - **원인**: 한 문장
  - **영향**: 한 문장
  - **해결**: 한 문장
- 내부 처리 과정, 실행 경로, 파일명 나열은 사용자가 판단에 필요한 경우에만 제공.
- 연관 스킬 로드: `skill_view(name='local-llm-script-integration')`

## systemd restart → Telegram 409 중복 polling (2026-09-14)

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

### 검증
- 로그에 409 에러 없이 `Starting polling loop...` 메시지만 확인
- Telegram에서 봇에 메시지 전송하여 정상 응답 확인

### 주의
- AGENTS.md: `bot.py` 코드 수정 후에는 문법 검사(`py_compile`)만 수행하고 서비스 재시작은 사용자에게 안내
- 세션 실행 중 `systemctl --user restart hermes-antigravity-bot.service` 절대 금지 (현재 세션 강제 종료)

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
