# systemd-operational-verification — 상세 5/6

> 원본 SKILL.md(2026-12-21 분할, 삭제 0건)에서 옮긴 상세 본문입니다.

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

