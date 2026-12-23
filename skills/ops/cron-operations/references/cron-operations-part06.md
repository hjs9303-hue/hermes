# cron-operations — 상세 6/7

> 원본 SKILL.md(2026-12-21 분할, 삭제 0건)에서 옮긴 상세 본문입니다.

## 참고
- [2026-09-03 크론 패키지 이중화 드리프트](references/2026-09-03-cron-package-duplication-drift.md) — site-packages/hermes-agent 이중화 원인과 교정, gateway 재시작 필수
- [2026-09-06 Dual jobs.json → 심링크 전환](references/2026-09-06-dual-jobs-json-symlink.md) — 이중 구조의 5년 리스크, 영향도 조사, 심링크 전환 실행, 검증
- [2026-09-02 크론 5년 유지 구조 원점 회고](references/2026-09-02-cron-5year-retrospective.md) — evidence 기반 운영 전환, jobs.json SSOT, cron_wrapper.sh 표준화, meta_loop_verify exit code 수정
- [2026-09-14 Error Sentinel 로그 회전 허위 양성](references/2026-09-14-error-sentinel-log-rotation-false-positive.md) — errors.log rotate 시 sentinel이 과거 오류를 "재발"로 재탐지 → 텔레그램 알림 폭격 패턴과 회피
- [2026-09-02 analysis.technical 모듈 복구](references/2026-09-02-analysis-technical-module-recovery.md) — telegram_chart_handler.py IndentationError 원인과 교정, 모듈 독스트링 삽입 위치 오류 주의
- [2026-09-02 GC=F 차트 생성 경로 조사](references/2026-09-02-gc-f-chart-investigation.md) — 이미지 생성 경로 불투명 문제의 5Why + 메타루프 개선 기록
- [2026-09-06 다중 프로필 크론 충돌 및 죽은 잔재 탐지](references/2026-09-06-multi-profile-cron-collision.md) — supervisor_bot/dispatch_bot 중복 실행, state/supervisor_bot 죽은 잔재
- [2026-09-06 Cron 정리 — 중복 실행 확정 및 죽은 잔재 제거](references/2026-09-06-cron-cleanup-dedup.md) — 3중 중복 실행 확정, 죽은 jobs.json 3개 제거, dispatch_bot 자식 프로세스 구조 확인
- 연관 스킬 로드: `skill_view(name='gateway-restart-with-verification')`

## 역할 기반 크론 실행 분리 패턴 (2026-09-06)

여러 프로필이 동일 `HERMES_HOME`에서 실행될 때, 크론 실행 책임을 **단일 프로필에 위임**하고 나머지는 **알람 전용**으로 분리하는 구조.

### 원칙
- **supervisor_bot** = cron 유일 실행자 + 실제 검사/작업 수행
- **dispatch_bot** = 알람/통지 전용 (cron 0개, 작업 실행 0개, 검사 0개)
- **jiwoo_hermes_bot** = 대화 전용 (cron 0개)
- 작업 결과/이벤트 → dispatch_bot이 Telegram 등으로 전달

### 분리 불가 시 임시 조치
dispatch_bot이 gateway.main의 **자식 프로세스**로 실행 중이면 개별 중단이 불가능하다.
- `systemctl --user` 서비스가 아니라 `gateway.main`이 직접 프로세스 생성
- `kill` 후 자동 재시작됨
- **유일한 방법**: `gateway.yaml` 설정 수정 + 게이트웨이 전체 재시작

### 탐지 명령
```bash
# 프로세스 시작 시간 확인 (재시작 감지)
ps -o pid,lstart,args -p $(pgrep -f 'dispatch_bot gateway run')

# 프로세스 계층 확인 (부모가 gateway.main인지)
pstree -p $(pgrep -f 'gateway.main') | grep dispatch
```

### 중복 실행 확정 증거
```bash
# ticker_heartbeat inode 비교 (같으면 같은 파일, 다르면 별도 파일)
stat -c '%i %n' ~/.hermes/cron/ticker_heartbeat ~/.hermes/profiles/supervisor_bot/cron/ticker_heartbeat ~/.hermes/profiles/dispatch_bot/cron/ticker_heartbeat 2>/dev/null

# 프로세스별 HERMES_STATE_HOME 확인
for pid in $(pgrep -f 'gateway run'); do
  echo "=== PID $pid ==="
  cat /proc/$pid/environ 2>/dev/null | tr '\0' '\n' | grep -E 'HERMES_HOME|HERMES_PROFILE|HERMES_STATE_HOME'
done
```

## 다중 프로필 크론 충돌 패턴 (2026-09-06)

두 개 이상의 프로필이 동일한 `HERMES_HOME`에서 실행되면, 각 gateway 프로세스가 **동일한 `jobs.json`을 읽어 동일한 잡을 중복 실행**할 수 있다.

### 탐지 방법
```bash
# 각 gateway 프로세스의 환경변수 확인
for pid in $(pgrep -f 'gateway run'); do
  echo "=== PID $pid ==="
  cat /proc/$pid/environ 2>/dev/null | tr '\0' '\n' | grep -E 'HERMES_HOME|HERMES_PROFILE'
done
```

두 프로세스의 `HERMES_HOME`이 같고 `HERMES_PROFILE`가 다르면, 동일한 `HERMES_HOME/cron/jobs.json`을 읽고 있는 것이다.

### 증상
- 동일한 잡이 병렬 실행됨 (로그에 동일 타임스탬프 2개)
- ticker_heartbeat 파일이 별도로 N개 존재 (inode 다름)
- `cronjob list` 결과가 프로필마다 동일

### 근본 원인
`_current_cron_store()`는 `HERMES_STATE_HOME` 환경변수가 없으면 `HERMES_HOME/cron/jobs.json`을 반환한다. `gateway.main.py`는 `HERMES_STATE_HOME`을 `hermes_home/state/default_profile`으로 설정하지만, **프로필별로 다른 값**을 설정해야 한다. 설정이 누락되거나 동일한 `HERMES_HOME`을 쓰는 프로필이 있으면 충돌한다.

### 교정
1. 각 프로필의 `HERMES_HOME`을 `~/.hermes/profiles/<profile>`로 분리
2. 또는 `HERMES_STATE_HOME`을 프로필별로 명시적으로 설정
3. 분리 전까지는 한 프로필의 잡만 활성화하고 다른 프로필은 `enabled=False`

### 검증
```bash
# ticker_heartbeat inode 확인 (달라야 정상)
stat -c '%i %n' ~/.hermes/cron/ticker_heartbeat ~/.hermes/profiles/*/cron/ticker_heartbeat 2>/dev/null
```

## 죽은 크론 저장소 탐지 패턴 (2026-09-06)

`state/<profile>/cron/jobs.json` 경로에 파일이 존재하더라도, 어떤 프로세스도 읽지 않으면 **죽은 잔재**다.

### 판단 기준
- `next_run_at`이 과거이고 `last_run_at`이 null이면 미실행 상태
- `lsof -p <gateway_pid>`로 열린 파일 목록에 해당 jobs.json이 없으면 미사용
- `ticker_heartbeat` 파일이 오래되었거나 존재하지 않으면 이 저장소를 읽는 프로세스가 없음

### 정리 순서
1. `state/<profile>/cron/jobs.json`의 잡 id가 다른 정본에 존재하는지 확인
2. 존재하면 → 중복 제거 (삭제 안전)
3. 존재하지 않고 유일한 잡이면 → 이관 여부 판단
4. 스크립트 파일도 존재하지 않는 잡은 → 삭제 대상

### 예시 (2026-09-06 확인)
- `state/supervisor_bot/cron/jobs.json`: 1잡 (`auto-study-from-phone-sync`)
  - `next_run_at`: 2026-08-11 (멈춤), `last_run_at`: null
  - 스크립트 `nas_phone_sync_auto_study.py`: 존재하지 않음
  - 이 잡은 다른 어떤 정본에도 존재하지 않음
  - → **삭제 대상** (또는 보존 원하면 별도 이관)

## 다중 프로필 크론 충돌 패턴 (2026-09-06)

두 개 이상의 프로필이 동일한 `HERMES_HOME`에서 실행되면, 각 gateway 프로세스가 **동일한 `jobs.json`을 읽어 동일한 잡을 중복 실행**할 수 있다.

### 탐지 방법
```bash
for pid in $(pgrep -f 'gateway run'); do
  echo "=== PID $pid ==="
  cat /proc/$pid/environ 2>/dev/null | tr '\0' '\n' | grep -E 'HERMES_HOME|HERMES_PROFILE'
done
```

두 프로세스의 `HERMES_HOME`이 같고 `HERMES_PROFILE`가 다르면 충돌 상태.

### 근본 원인
`_current_cron_store()`는 `HERMES_STATE_HOME`이 없으면 `HERMES_HOME/cron/jobs.json`을 반환한다. `gateway.main.py`는 `HERMES_STATE_HOME`을 설정하지만, 프로필별로 다른 값이 설정되어야 한다. 설정 누락 시 충돌.

### 교정
1. 각 프로필의 `HERMES_HOME`을 `~/.hermes/profiles/<profile>`로 분리
2. 또는 `HERMES_STATE_HOME`을 프로필별로 명시적 설정
3. 분리 전까지는 한 프로필의 잡만 활성화

## 죽은 크론 저장소 탐지 패턴 (2026-09-06)

`state/<profile>/cron/jobs.json`이 존재해도 읽는 프로세스가 없으면 **죽은 잔재**.

### 판단 기준
- `next_run_at` 과거 + `last_run_at` null → 미실행
- `lsof -p <gateway_pid>`에 해당 파일 없음 → 미사용
- `ticker_heartbeat` 미갱신 → 이 저장소를 읽는 프로세스 없음

### 정리 순서
1. 잡 id가 다른 정본에 존재하면 → 삭제 안전
2. 유일한 잡이면 → 이관 여부 판단
3. 스크립트 파일도 없으면 → 삭제 대상

## 세션 종료: 시점별 정리 (2026-09-19)
- 의미 있는 작업 세션이 끝날 때 `session-impact-reporter`로 대표 변화 3개, 전/후 사용자 체감, 자가검사를 생성한다.
- `governance/session_learning/YYYY-MM-DD-session-close.md`에 기록한다.
- 조사 지도는 변경 전에만 갱신하고, 완료 후에는 다음 세션 백로그로 남기지 않는다.
- **조사 지도 갱신 시**: `investigation_map_search`로 현재 상태를 확인하고, stale 항목은 `currently_valid=False`로 표시하거나 폐기 처리한다. 도메인 분류(`runtime`, `investment`, `governance` 등)를 빠뜨리지 않는다.

## 메타루프: 재발 방지 교정 (2026-09-19)
- 이번 세션에서 확인된 반복 패턴을 `recurring-improvement-patterns`에 기록한다.
- **반복 패턴**: 스크립트 경로를 `python3 /path --args` 형태로 jobs.json에 기록하면, 경로 탐색 도구가 basename만 추출하여 파일을 못 찾는다. **교정**: 항상 basename만 기록.
- **5년 유지보수 체크리스트**: 5년 뒤에도 동일 실수를 반복하지 않도록, `session_start_verify.py` 경로 정규화 버그와 `jobs.json` script 형식 불일치를 체크리스트에 추가한다.

- `last_error`의 `ModuleNotFoundError`가 현재 파일의 import와 불일치하면, **현재 파일 상태를 정본으로 보고** 오류 원인을 재조사한다.
- 교훈 reference: `references/2026-09-03-cron-stale-error-crossprofile-edit.md`
- 시스템 Python 패키지 누락 시 `pip3 install <패키지> --break-system-packages`로 시스템 site-packages에 설치한다.
- cross-profile 편집 시 `patch` 툴에 `cross_profile=True`를 반드시 전달한다.

## 세션 시작 시 경로 정규화 검증 (2026-09-19)
- `session_start_verify.py`의 phantom cron 체크가 스크립트 경로의 **하위 디렉터리를 무시**하고 파일명만 비교하므로, `chart/watch_checker.py` 같은 상대 경로를 `watch_checker.py`로 잘라서 탐색한다.
- **증상**: `phantom_cron: FAIL`이 보고되지만 실제로는 파일이 존재함. 경로 탐색이 잘못된 것.
- **근본 원인**: `session_start_verify.py` line 126-130에서 `Path(script).name`으로부터 `script_name`을 추출한 뒤 `HERMES/scripts/<script_name>`을 탐색. 하위 디렉터리(`chart/`)가 lost됨.
- **교정**: `script` 필드 값을 그대로 `HERMES/scripts/<script>`로 탐색하도록 수정. `script_name` 변수 제거.
- **검증**: `session_start_verify.py` 실행 후 `phantom_cron: PASS` 확인.
- **주의**: `jobs.json`의 `script` 필드가 `python3 /full/path --args` 형태인 경우도 있다. 이 경우 script 필드 자체가 파일 경로가 아니므로 경로 탐색 대상에서 제외하거나, 프리픽스를 제거하고 실제 스크립트 경로만 탐색하도록 처리한다.
- **jobs.json script 필드 형식 불일치**: 동일 cron에도 `python3 /home/fred9303/.hermes/scripts/investigation_map_sync.py --verify`, `chart/watch_checker.py`, `investment_watchdog.py`, `scripts/telegram_health_check.sh` 등 여러 형식이 공존. **basename-only 정책**으로 통일하되, `scripts/` 접두사가 붙은 경우는 제거한다.
- 마크다운 리포트의 표/체크박스/구분선을 그대로 TTS에 넘기면 **"샵샵" 소리**가 나고, 티커 코드가 영어로 읽힌다.
- `_extract_summary()`에서 반드시 정리할 것:
  1. **테이블 행** (`| ... |`) → 파이프/하이픈 제거, 종목+방향+신뢰도만 추출
  2. **체크박스** (`- [ ]`) → 마커 제거, 텍스트만 남김
  3. **볼드** (`**텍스트**`) → 마커 제거
  4. **인용문** (`> `) → 화살표 기호만 남김
  5. **구분선** (`---`, `------`) → 완전 제거
  6. **헤더** (`#`, `##`, `###`) → 제거
  7. **티커 정리**: 종목 코드(`005930.KS`)는 한국어 이름(`삼성전자`)으로 변환하거나 생략
- **소스 탐색 순서**: OTE 시그널 테이블(`### 오늘의 OTE 시그널`) → 한 줄 요약(`> `) → 체크리스트
- **검증**: 추출된 텍스트를 먼저 `print()`로 확인 후 TTS 변환. 533자 → 320자 정도로 압축이 정상.
- 자세한 패턴: `references/voice-briefing-extraction-pattern.md`
- **음성 선택**: `VOICE_MODEL` 환경변수 또는 스크립트 상수로 변경 가능. 한국어 여성 음성은 `ko-KR-SunHiNeural` 1개뿐이며, 남성 음성(`ko-KR-InJoonNeural`, `ko-KR-HyunsuMultilingualNeural`)이 더 자연스러운 경우가 많음. 변경 후 반드시 청취 확인.

## voice_briefing.py 순환 래퍼 실패 패턴 (2026-09-19)
- `voice_briefing.py`가 `subprocess.run([sys.executable, SCRIPT])`으로 **자기 자신**을 호출하면 무한 재귀 → SIGTERM (code -15).
- **탐지**: `SCRIPT` 상수가 자기 자신의 경로인지, `subprocess` 호출 대상이 자기 자신인지 확인. `strace -p <pid>`로 `clone/execve` 반복 패턴 확인.
- **교정**: 래퍼를 실제 로직으로 교체하고 profile-local도 동일 구조로 정렬. `--test`로 음성 파일 생성 검증 후 `cronjob action=run`으로 재검증.
- 참조: `references/voice-briefing-circular-wrapper-failure.md`

