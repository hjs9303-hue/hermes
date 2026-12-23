# 시스템 실행 경로 검증 패턴 (2026-09-02)

이 문서는 2026-09-02 세션에서 발견된 실행 경로 검증 패턴을 기록한다.

## 검증 스크립트 설계 원칙

1. **존재 ≠ 사용**: 파일이 있더라도 실제 호출·import·실행 경로가 확인되어야 운영 코드로 확정한다.
2. **시스템d cgroup 포맷 파싱**: `ExecStart=`는 cgroup 포맷이다.
   - `{ path=/usr/bin/python3 ; argv[]=/usr/bin/python3 /opt/.../watcher/main.py ; ... }`
   - `path=`에서 인터프리터 경로를 추출하고, `argv[]=`에서 스크립트 경로를 추출한다.
   - 인터프리터 자체를 스크립트 경로로 오판하지 않도록, `argv[]`에서 인터프리터와 같은 경로는 제외한다.
3. **Python import 확인**:
   - stdlib 모듈은 외부 파일로 찾지 않고 `sys.stdlib_module_names`로 제외한다.
   - 로컬 경로 후보: `script_dir/`, `HERMES_HOME/`, `HERMES_HOME/libs/`, `HERMES_HOME/services/`, `HERMES_HOME/scripts/`
   - 패키지 디렉터리는 `__init__.py` 존재 여부로 추가 확인한다.
   - 로컬 경로에 없으면 `importlib.util.find_spec()`로 최종 확인한다.
4. **비Python 스크립트**: `.sh`나 `docker` 등은 import 검증을 건너뛴다.

## 세션 하베스트 실패 복구 패턴

- `hermes-session-harvest@<profile>.service`가 `failed`로 반복될 때, 저널에서 `FileNotFoundError`가 profile-local `runtime/harvest_findings.json` 또는 `runtime/events/` 경로에서 발생하면 **출력 디렉터리 누락**일 가능성이 높다.
- 최소 수정: 스크립트 시작부에서 `out.parent.mkdir(parents=True, exist_ok=True)`와 `events_dir.mkdir(parents=True, exist_ok=True)`를 보장한다.
- 복구 후 전체 인스턴스를 `systemctl --user restart`로 다시 시작하고, journal에서 `Finished` + `exit-code=success`가 연속으로 나오는지 확인한다.
- profile-local state 경로를 `resources/state/<profile>/` 정본 + 심볼릭 링크로 정리한 경우, service unit이나 스크립트가 이전 경로를 하드코딩하고 있지는 않은지 grep으로 확인한다.

## 상태 저장소 정본 구조 패턴

- profile-local `00_현재상태.md`, `SESSION_HISTORY.md`, `worklog/`는 단일 정본 아래 두고, profile-local 경로는 심볼릭 링크로 유지한다.
- 정본 경로: `/home/fred9303/.hermes/resources/state/<profile>/`
- 적용 대상: supervisor_bot, hermes_gpt12_bot, hermes_gpt3_bot, hermes_gpt4_bot, jiwoo_hermes_bot, jiwoo_investing_bot, verify_bot
- 검증: 정본 경로 파일 존재 + 심볼릭 링크 연결 + 중복 파일 제거 확인
- 중복 정리: supervisor_bot 등 profile-local과 worklog/에 같은 파일이 2곳에 있으면 worklog/ 쪽을 정리한다.

## 사전 게이트 검증 패턴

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

## 서비스 생명주기 표준 템플릿

- 기본값: `MemoryHigh=2147483648`, `StartLimitBurst=3`, `Restart=on-failure`, `RestartSec=5`
- 예외 허용: dashboard-web, postgres, pipeline-meta-loop, signal-generator만 `MemoryHigh=infinity` 허용
- 템플릿 파일: `/home/fred9303/.config/systemd/user/hermes-service-template.service`
- 적용: 신규 서비스 생성 시 템플릿 참조 의무화, 기존 서비스 drift 정합은 별도 단계에서 처리
