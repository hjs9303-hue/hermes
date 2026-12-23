# systemd-operational-verification — 상세 6/6

> 원본 SKILL.md(2026-12-21 분할, 삭제 0건)에서 옮긴 상세 본문입니다.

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
