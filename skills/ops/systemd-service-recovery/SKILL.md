---
name: systemd-service-recovery
description: systemd 서비스 SIGKILL 루프, failed 상태, 의존성 단절 복구 스킬. journalctl 로그 분석, 실행
  경로 확인, 최소 수정으로 정상화한다.
index_description: Use when recovering systemd services stuck in SIGKILL loops, failed
  states, or dependency breaks.
trigger:
- systemd recovery
- SIGKILL loop
- service failed
- 서비스 복구
category: ops
metadata_version: 2
status: L2 (Production Ready)
related_skills:
- local-llm-script-integration
- db-canonical-role-separation
- gateway-restart-with-verification
- systemd-operational-verification
- youtube-pipeline-runtime-verification
- news-knowledge-pipeline-operations
- service-restart-loop-investigation
- telegram-operational-verification
---
skill_view(name='5435-knowledge-quality-monitoring')

# systemd 서비스 복구 스킬

## 사용 시점
systemd 서비스가 반복 종료/재시작(SIGKILL 루프), failed 상태, 의존성 단절로 정상 동작하지 않을 때 사용한다.

## 복구 순서

### 1. 상태 확인
- `systemctl --user is-active <unit>`로 현재 상태 확인
- `systemctl --user status <unit>`로 상세 상태 확인
- `journalctl --user -u <unit>`로 최근 로그 확인

### 2. SIGKILL 루프 진단
- shutdown 경로부터 조사한다. 재시작만 반복하지 않는다.
- OOM killer, 타임아웃, 권한 오류를 구분한다.

### 3. 의존성 확인
- `systemctl --user cat <unit>`로 의존성 확인
- EnvironmentFile 존재 여부 확인
- 실행 경로(ExecStart) 존재 여부 확인

### 4. 최소 수정
- 설정 오류면 unit 파일 수정
- 환경변수 오류면 EnvironmentFile 수정
- 실행 파일 오류면 경로 수정 또는 복구

### 5. 복구 검증
- `systemctl --user daemon-reload` 실행
- `systemctl --user start <unit>`로 시작
- `systemctl --user is-active <unit>`로 정상 확인
- journalctl 로그에서 오류 없음 확인

## 보고 형식
- 원인: SIGKILL 원인 또는 failed 이유
- 조치: 적용한 복구 방법
- 결과: 서비스 정상화 여부

## 추가 패턴: Restart=always 루프인데 ExecStart 대상이 없는 경우 (프로필 아카이브 후)

### 증상
- `systemctl --user status <unit>`이 `activating (auto-restart)`를 반복하고, journalctl에 `can't open file '.../bot.py': [Errno 2] No such file or directory` 또는 status=2/INVALIDARGUMENT가 반복된다.
- 유닛은 `disabled`일 수 있다. disabled여도 이미 시작된 유닛은 Restart=always로 계속 재시작한다.

### 진단
1. `systemctl --user cat <unit>`로 ExecStart 경로와 Restart 정책 확인.
2. ExecStart 경로의 파일이 실제로 있는지 확인: `test -f <path> && echo yes || echo no`.
3. 프로필 디렉터리가 아카이브로 옮겨졌는지 확인: `ls -l <profile dir>`.
4. journalctl에서 애플리케이션 오류인지 파일 없음인지 구분한다. 파일 없음이면 앱 문제가 아니라 경로/프로필 문제다.

### 조치 (프로필이 더 이상 필요 없을 때)
1. `systemctl --user stop <unit>` → `disable <unit>` (재시작 루프부터 멈춘다).
2. 유닛 파일을 아카이브 폴더로 이동한다.
3. `systemctl --user daemon-reload`.
4. 필요하면 `systemctl --user reset-failed <unit>`.
5. `is-enabled`가 not-found, `is-active`가 inactive인지 확인한다. 서버가 아니라 사용자 유닛만 다룬다. 서버 재시작은 하지 않는다.
6. 프로필 디렉터리와 bot.py가 이미 아카이브에 있으면 다시 옮기지 않는다. 아카이브 매니페스트에 원인/조치/결과를 남긴다.

### 주의
- `cleanup_*.sh` 같은 ExecStartPre가 exit 0으로 끝나도, ExecStart 대상이 없으면 루프는 계속된다. ExecStartPre 성공만 보고 원인을 판단하지 않는다.
- disabled 상태는 "지금 시작 안 함"일 뿐, 이미 활성화된 유닛의 재시작을 막지 않는다.

## 추가 패턴: 타이머 잡 실패 ≠ 실제 서비스 중단
- 보조 잡(`hermes-session-harvest@.service`, 검증 스크립트 등)이 실패해도,
  실제 워커(`gateway run` 자식 프로세스)가 `active (running)`이면 **서비스는 동작 중**이다.
- 이 경우 `journalctl --user -u <보조잡>`에서 업스트림 파일 파싱 오류를 먼저 확인한다.
  특히 `/home/fred9303/.hermes/governance/investigation/INDEX.yaml` 같은 공유 YAML 파일 끝이 깨지면
  `yaml.safe_load(...)` 호출 경로가 모두 실패한다.
- **확인 포인트**
  1. `systemctl --user status hermes-gateway.service`에서 `Active: active (running)` 확인
  2. 실제 프로필 워커 PID가 CGroup 하위에 존재하는지 확인
  3. 실패한 타이머/잡의 로그와 업스트림 YAML/JSON 파일을 교차검증

## 주의사항
- 재시작만 반복하지 말고 shutdown 경로부터 조사한다.
- 설정 변경 전 영향도 조사를 먼저 수행한다.

## 시스템d 유닛 파일이 비표준 경로에 있는 경우 (L3 패턴)

`systemctl status <unit>`에서 "could not be found"가 나오면, 유닛 파일이 systemd가 인식하는 경로에 설치되지 않은 것입니다.

### 증상
- `systemctl status hermes-llm-proxy.service` → "Unit could not be found"
- `.service` 파일이 `~/.hermes/scripts/` 등 비표준 경로에 존재
- `journalctl`에는 동일 유닛 이름의 오류가 반복 기록됨

### 확인 방법
```bash
# 1. systemd가 인식하는 유닛 목록 확인
systemctl list-unit-files | grep <unit-name>

# 2. 유닛 파일 실제 위치 찾기
find /etc/systemd/system /usr/lib/systemd/system ~/.hermes -name '<unit-name>*'

# 3. 포트 점유 여부 확인 (가장 흔한 즉시 종료 원인)
ss -tlnp | grep <port>
```

### 수정 방법
```bash
# 1. 실행 중인 점유 프로세스가 있으면 종료
ss -tlnp | grep <port>  # PID 확인
kill <pid>

# 2. 유닛 파일을 systemd가 인식하는 경로에 복사
cp ~/.hermes/scripts/<unit>.service /etc/systemd/system/

# 3. systemd 재로드 및 활성화
systemctl daemon-reload
systemctl enable --now <unit>.service
```

### 흔한 패턴: 수동 실행과 systemd의 포트 충돌
- 사용자가 터미널에서 수동으로 서비스를 실행한 뒤 (`uvicorn ... --port 18081`), systemd가 동일 포트로 재시작하려면 즉시 실패
- `Restart=on-failure` + `RestartSec=10` → 3회 실패 → `Start request repeated too quickly`로 완전 중단
- **판단 기준**: `ss -tlnp`에서 해당 포트를 점유하는 프로세스가 존재하면 포트 충돌이 근본 원인
- **해결**: 수동 실행 중인 프로세스를 종료하거나, systemd 유닛의 포트를 변경

### 이번 세션 사례 (2026-09-07)
- `hermes-llm-proxy.service` 유닛 파일이 `/home/fred9303/.hermes/scripts/`에만 있어 systemd가 인식하지 못함
- PID 3139818(→3139837)이 `uvicorn scripts.llm_proxy:app --port 18081`을 수동 실행 중
- `ss -tlnp | grep 18081` → `python(pid=3139837)`이 포트 점유
- systemd 유닛 미등록 + 포트 점유 = 서비스 시작 불가
- 해결: 수동 프로세스 종료 후 유닛 파일을 `/etc/systemd/system/`에 복사

## 추가 패턴: @app.on_event("startup") 내 asyncio.run() 호출 오류 (2026-09-07)

### 증상
- `hermes-llm-proxy.service`가 반복 시작/크래시를 반복
- 로그에 `ValueError: a coroutine was expected, got None`이 나타남
- `Application startup complete` 이후 백그라운드 스레드에서 에러 발생
- `Restart=on-failure` + `RestartSec=10` → 3회 실패 → `Start request repeated too quickly`로 완전 중단

### 원인
- `llm_proxy.py`의 `startup()` async 함수 내에서 `threading.Thread`를 만들어 `_verify()`를 실행
- `_verify()` 내부에서 `asyncio.run(_initial_verify())` 호출
- `_initial_verify`가 `def`(동기 함수)이었으므로 `_initial_verify()`는 `None`을 반환
- `asyncio.run(None)` → `ValueError: a coroutine was expected, got None`
- FastAPI/Uvicorn이 이미 이벤트 루프를 실행 중이므로 `asyncio.run()`이 새 루프를 생성할 수 없음

### 수정
```python
# 수정 전
def _initial_verify():
    import time
    time.sleep(1)
    ...

# 수정 후  
async def _initial_verify():
    import time
    await asyncio.sleep(1)
    ...
```

### 핵심 규칙
- `@app.on_event("startup")` async 함수 내에서 `asyncio.run()` 호출은 금지
- `asyncio.run()`은 새 이벤트 루프를 생성하는데, 이미 running인 루프가 있으면 에러 발생
- `_initial_verify`가 `async def`가 아니면 `asyncio.run()`에 `None`이 들어감
- `time.sleep()` 대신 `await asyncio.sleep()` 사용
- `threading.Thread`로 실행하는 함수가 `asyncio.run()`을 호출하면, 해당 함수는 반드시 `async def`여야 함

### 판별
1. `journalctl -u hermes-llm-proxy.service`에서 `ValueError: a coroutine was expected` 확인
2. `grep -n "asyncio.run" llm_proxy.py`에서 `asyncio.run()` 호출 확인
3. `grep -n "def _initial_verify\|async def _initial_verify"`에서 함수 타입 확인
4. `def`인 경우 → `async def`로 변경

### 검증
```bash
systemctl restart hermes-llm-proxy.service
sudo journalctl -u hermes-llm-proxy.service --no-pager -n 10 | grep -i "error\|exception\|traceback\|ValueError"
# Should show NO ValueError
curl -s http://127.0.0.1:18081/health  # 정상 응답 확인
```

## 시스템d 유닛 타임아웃 장시간 실행 패턴 (2026-09-15)

### 증상
- `hermes-news-intelligence.service`가 반복 `failed (Result: timeout)`
- 매 5분 정확히 killed (300초)
- CPU 2.5s / peak 37.5M — 가벼운 편이므로 네트워크/DB 지연이 원인일 가능성 높음

### 원인
- `TimeoutStartSec=300`이었으나 실제 실행에 9분+ 소요
- `--notify` 플래그가 Telegram 전송을 블로킹
- `Type=oneshot`이므로 timeout이 start 전체에 적용

### 수정
1. `TimeoutStartSec=300` → `900` (15분)
2. `--notify` 제거 → stdout/journal만 출력

### 검증
- `systemctl --user is-active` + `status` + 프로세스 존속 3단계 확인
- `journalctl --user -u <unit>`에서 `code=exited, status=0/SUCCESS` 확인

### 교훈
- oneshot 서비스의 timeout은 "최대 실행 시간"이므로 실제 평균 + 여유를 두어야 함
- `--notify` 같은 동기 블로킹 호출이 있으면 타임아웃 위험
- 타임아웃 해소 후 첫 실행은 반드시 3단계 검증 (is-active, status, PID 존속)

## PYTHONPATH 누락 패턴 (2026-09-28)

### 증상
- 시스템드 서비스가 `python3 /absolute/path/to/script.py`로 실행 시 `ModuleNotFoundError: No module named '<package>'` 발생
- 스크립트가 `from <package>` 형태로 HERMES_ROOT 아래 패키지를 import할 때, PYTHONPATH가 없으면 실패

### 원인
- Python은 절대 경로로 실행한 스크립트의 디렉터리를 자동으로 sys.path에 넣지 않음
- `WorkingDirectory` 설정만으로는 sys.path에 추가되지 않음
- `HERMES_HOME` 환경변수는 애플리케이션 레벨 config용이며, Python import resolution에는 영향 없음

### 수정
```ini
[Service]
Environment=PYTHONPATH=/home/fred9303/.hermes
```

### 검증
1. 수동 실행: `PYTHONPATH=/home/fred9303/.hermes python3 /home/fred9303/.hermes/scripts/<script>.py`
2. 시스템드 재시작: `systemctl --user daemon-reload && systemctl --user restart <unit>`
3. Sentinel 재확인: `error_sentinel.py` 실행 후 `failed_unhealed_units: []`
