# cron-operations — 상세 5/7

> 원본 SKILL.md(2026-12-21 분할, 삭제 0건)에서 옮긴 상세 본문입니다.

## 크론 표준 래퍼 패턴 (cron_wrapper.sh)
- 모든 `no_agent: true` 크론은 `script` 대신 `cron_wrapper.sh`를 사용한다.
- 원본 스크립트 이름은 `jobs.json`의 `prompt` 필드 첫 줄에 `<job_name>: <script_name>` 형태로 보관한다. `script_args` 필드는 현재 미지원이다.
- `cron_wrapper.sh`는 다음을 수행한다:
 1. `profiles/<profile>/scripts/` → `scripts/` → 다른 profile scripts/ 순으로 스크립트를 검색한다.
 2. 스크립트를 실행하고 stdout/stderr를 캡처한다.
 3. `governance/evidence/cron/`에 실행 증거 JSON을 저장한다.
 4. 원본 출력을 그대로 전달한다.
 5. **원본 스크립트의 exit code를 그대로 반환한다.**
- 이 패턴을 쓰면 스크립트 경로 문제와 증거 누락을 한 번에 해결한다.

## cron_wrapper.sh 검증 및 버그 패치
- **실행 전 필수 검증**: 수정/배포 후 반드시 `cron_wrapper.sh <실제_스크립트>`로 직접 테스트한다.
- **확인된 버그 패턴**:
 1. `find_script` 함수 내 `if [ -f "$d/$SCRIPT_NAME"; then` → `]` 누락으로 syntax error가 발생한다. 정상 형태는 `if [ -f "$d/$SCRIPT_NAME" ]; then` 이다.
 2. 함수 내부에서 인자 `$1`을 `local name="$1"`로 받은 뒤, 루프에서 `"$d/$name"` 대신 `"$d/$SCRIPT_NAME"`을 써야 한다. `$name`은 함수 로컬이고, `$SCRIPT_NAME`이 실제 전달 인자이기 때문이다.
 3. `find_script` 루프에서 `echo "$d/$name"`으로 반환하면 실제 파일명과 다른 경로가 반환될 수 있다. 반드시 `echo "$d/$SCRIPT_NAME"`으로 통일한다.
- **검증 명령**:
  - `bash -n /home/fred9303/.hermes/scripts/cron_wrapper.sh` 로 문법 검사
  - `/home/fred9303/.hermes/scripts/cron_wrapper.sh <실제_스크립트>` 로 실제 실행 테스트
- 버그가 있으면 모든 `no_agent: true` 크론이 실패하므로, `last_status=error` + `Script not found` 가 여러 job에서 동시에 발생하면 `cron_wrapper.sh`를 먼저 의심한다.

## cron_wrapper.sh 실행 권한 패턴
- `cron_wrapper.sh`는 스크립트를 **직접 실행**한다: `"$SCRIPT_PATH" "$@"`.
- Python 스크립트는 shebang(`#!/usr/bin/env python3`)이 있어도 **실행 비트가 없으면** `Permission denied`로 실패한다.
- **규칙**: `profiles/<profile>/scripts/*.py`는 cron_wrapper가 직접 호출하므로 **항상 `chmod +x`**를 확인한다.
- wrapper 자체에서 권한을 보정하려면 `chmod +x "$SCRIPT_PATH"`를 추가할 수 있으나, 정책상 정본 퍼미션은 유지하는 게 좋다. 따라서 스크립트 배포/복사 시 원본 퍼미션을 보존한다.
- **증상**: `cron_wrapper.sh` 테스트에서 `Permission denied`가 나오면 스크립트 파일 권한을 먼저 확인한다. shebang 존재 여부와 무관하게 실행 비트가 필요하다.

## investment_watchdog 크론 경로 교정 패턴 (2026-09-03)
- `jobs.json`의 `script`가 상대 경로 `cron_wrapper.sh`여도 실제 실행은 **절대 경로로 해석**해야 한다.
- profile-local `jobs.json`에서 상대 경로만 쓰면 runner가 `profiles/<profile>/scripts/cron_wrapper.sh`를 찾아 `Script not found`로 실패한다.
- **규칙**: jobs.json의 `script`는 실제로 실행 가능한 절대 경로로 기록하거나, runner가 지원하는 basename 정책을 확인한 뒤 사용한다.
- **검증**: 수정 후 `cron_wrapper.sh <스크립트>` 직접 실행과 `cronjob list` 상태를 함께 확인한다.

## jobs.json stale error 정리 패턴
- `cron_wrapper.sh` 버그로 여러 job이 `last_status=error` + 오래된 `last_error`를 가진 채로 남을 수 있다.
- wrapper를 수정한 뒤에도 **jobs.json 메타데이터는 자동으로 복구되지 않는다**.
- **정리 순서**:
  1. `last_error`가 stale한 job들을 `jobs.json`에서 직접 식별한다.
  2. 해당 job들의 `last_status`, `last_error`, `last_delivery_error`를 `null`로 설정한다.
  3. 재실행 테스트로 실제 성공을 확인한다.
- `enabled=False`인 ghost job의 `last_status`는 점수 계산에서 제외되므로, enabled jobs만 우선 정리한다.

## 누락 모듈 구조적 갭 패턴
- 크론 스크립트가 존재하지 않는 모듈을 import하면 `ModuleNotFoundError`로 실패한다.
- 예: `run_technical_outcome_tracker.py` → `analysis.technical.outcome_evaluator`는 현재 코드베이스에 없다.
- 이는 wrapper 버그가 아니라 **코드 구조 갭**이다.
- **triage**:
  1. 모듈이 실제로 필요한 기능인지 확인.
  2. 대체 경로가 있는지 검색 (`grep -rn 'evaluate_judgment'` 등).
  3. 정본을 복원하거나, 해당 크론 잡을 비활성화한다.
- 불확실한 모듈을 새로 생성하기보다, 먼저 기존 코드에서 해당 책임이 어디로 이동했는지 확인한다. 정책: "미사용 ≠ 불필요", "정본 존재 ≠ 책임 대체 완료".

## Evidence 디렉토리 구조
- 단일 evidence 디렉터리: `governance/evidence/cron/`
 - `cron_health_history/` — 건강점수 이력
 - `meta_loop_verify_*.json` — 메타루프 검증 결과
 - `runtime_verify_latest.json` — 런타임 경로 검증 결과 (cron 관련만)
 - `<script_name>_<timestamp>.json` — 개별 크론 실행 증거
- jobs.json이 SSOT이다. evidence는 보조 기록이다.
- 다음 세션은 evidence 디렉토리를 먼저 확인하여 현재 상태를 파악한다.

## 크론 스크립트 실제 파일 규칙
- `profiles/<profile>/scripts/` 내 스크립트는 **반드시 실제 파일**이어야 한다.
- 심링크는 안 된다. scheduler 경로 검증 로직이 `outside the scripts directory`로 판단해 차단한다.
- 해결: 글로벌 `scripts/`에서 실제 파일을 복사해 profile scripts/에 넣는다.
- `shutil.copy2`로 복사하고 원본 퍼미션을 유지한다.
- 복사 후 profile scripts/와 global scripts/는 독립적이다. 한쪽만 수정해도 다른 쪽에 반영되지 않는다.

## 크론 jobs.json 중복/경로 혼재 규칙
- 동일 이름의 job이 여러 개 있으면 `id`로 구분해 수정한다.
- 절대 경로 vs basename 경로가 혼재되어 있으면 basename으로 통일한다.
- `script` 필드에 절대 경로(`/home/fred9303/.hermes/scripts/...`)를 쓰면 `Blocked: script path resolves outside the scripts directory` 오류가 발생한다.
- 해결: `script`은 basename만 쓰고, 실제 파일은 profile scripts/에 둔다.

## 런타임 경로 검증 크론 전용 필터 (jobs.json SSOT)
- `runtime_path_verify.py`는 더 이상 keyword 목록으로 크론을 추측하지 않는다.
- **단일 진실점(SSOT)**: `profiles/*/cron/jobs.json`에 정의된 크론만 검증한다.
- jobs.json의 `script`/`name`을 보고 systemd unit 매핑을 만든 뒤, 해당 unit만 검사한다.
- systemd 전역 검증이 필요한 경우 별도 스크립트로 분리한다.
- 검증 단위: systemd service unit. jobs.json에 매핑되지 않은 unit은 건너뛴다.
 
## 크론 상태 불일치 해소 규칙
- **stale error**: `last_status=error`인 disabled jobs는 점수 계산에서 완전히 제외하고, enabled jobs의 상태에도 반영하지 않는다.
- **evidence override**: `last_status=error`라도 최근 evidence 파일이 `exit_code=0`이면 `EVIDENCE_OK`로 오버라이드.
- **duplicate job**: 동일 이름의 job이 여러 개 있으면 `id`로 구분해 수정한다. 절대 경로 vs basename 경로가 혼재되어 있으면 basename으로 통일한다.
- **disabled job 스킵**: `cron_health_verify.py`는 `enabled=False`이거나 `last_status=error`인 disabled jobs를 점수 계산과 상세 내역에서 모두 건너뛴다.

## 메타루프 검증 결과 해석
- `ALL_OK` = 구조검증 PASS + 크론건강 PASS + 시스템 이슈 없음
- `CRON_OK` = 구조검증 PASS + 크론건강 PASS + 시스템 이슈 있음 → 별도 관리
- `ISSUES_FOUND` = 크론건강 FAIL 또는 구조검증 FAIL
- systemd unit 오류는 크론 건강도와 분리해 관리한다.

## 크론 건강검증 evidence-aware 패턴
- `cron_health_verify.py`는 `last_status=error`라도 최근 evidence 파일이 `exit_code=0`을 기록하면 `EVIDENCE_OK`로 오버라이드한다.
- evidence 파일 이름 패턴: `<job_name>_<YYYY-MM-DD>_*.json`
- LLM-driven jobs(`no_agent=False`, `script` 없음)는:
  - 검증 대상에 포함하되 점수 계산에서 제외한다.
  - 상태가 `error`인 경우 `LLM_ERROR`로 별도 카운트한다.
- 누락 스크립트는 스냅샷(`runtime/snapshots/skills/`)에서 자동 복원 시도 후 `MISSING_SCRIPT` 유지.

## 런타임 실행 경로 검증 패턴
- `runtime_path_verify.py`는 다음을 확인한다:
  1. 스크립트 파일 존재 여부 (여러 후보 경로)
  2. 심볼릭 링크 정상성
  3. Python 구문 검증 (`ast.parse`)
  4. 최근 실행 evidence 파일 존재 및 성공 여부
  5. `last_status=error` + `evidence=success` 불일치 감지
- 결과는 `governance/evidence/cron/runtime_verify_latest.json`에 저장한다.
- 불일치 발견 시 exit 1, 그 외 exit 0.

## 메타루프 검증 패턴 (McKinsey Meta-Loop)
- `scripts/meta_loop_verify.py`는 5단계를 한 파일로 실행한다:
  - M1: 문제 재정의
  - M2: 가설 수립
  - M3: 실험 설계
  - M4: 실험 실행 (health + runtime verify)
  - M5: 유지보수 설계
- 결과는 `meta_loop_verify_<YYYYMMDD_HHMMSS>.json`으로 저장한다.
- **exit code 규칙**:
  - `ALL_OK` / `CRON_OK` → exit 0
  - `ISSUES_FOUND` → exit 1
- `CRON_OK`는 구조검증 PASS + 크론건강 PASS + 시스템 이슈 있음 을 의미한다. 시스템 이슈는 별도 관리한다.
- `runtime_path_verify.py`가 시스템 전역 검증이 아닌 크론 관련 경로만 검사하도록 필터링되어 있다.

## 크론 상태 분류 의무 순서
1. evidence 파일 확인 → 있으면 상태 우선
2. 스크립트 존재/실행 가능 확인
3. 구문/import 검증
4. `last_status` 참고
5. 분류 코드: HEALTHY, PENDING_FIRST_RUN, MISSING_SCRIPT, NOT_EXECUTABLE, IMPORT_ERROR, RUNTIME_ERROR, LLM_DRIVEN, LLM_ERROR

## 복합 파이프라인 닫힘 검증 패턴
- 여러 입력원(N개) → 공통 저장소(5435 등) 구조에서 **"모든 경로가 실제로 닫혔는지"** 검증하는 표준 순서:
  1. **Service layer**: `systemctl --user list-units --type=service --state=running` + timer `list-timers`로 각 파이프라인 서비스/타이머 활성 상태 확인
  2. **Process layer**: `ps aux | grep <파이프라인_스크립트>`로 실제 런타임 프로세스 존재 확인. 서비스가 active여도 워커 프로세스가 죽을 수 있음
  3. **Code path**: `grep -rn '<브릿지_함수>'`로 running 프로세스부터 저장소 writer까지 import/call 경로 확인
  4. **Store layer**: 공통 DB에서 `source_type` 또는 `source`별로 concepts/relations 생성 여부 및 `max(created_at)`로 최근 활동 확인
  5. **Execution proof**: `journalctl --user -u <서비스> --since '<기간>'`으로 최근 성공 저장 로그 확인 (예: `news→5435 saved: event=X concept=CON-...`)

### 핵심 원칙
**파일 존재 ≠ 루프 닫힘.** 브릿지 스크립트 파일이 디스크에 있어도 실제 실행 경로에서 호출되지 않으면 닫힘이 아니다. 전체 체인: service → process → import → DB write → 최근 타임스탬프를 반드시 확인.

### 0건 카운트의 거짓 음성
- 파이프라인이 정상 작동해도 특정 메트릭이 0일 수 있음 (예: relations=0).
- **조건 미달 정상 0** vs **실행 경로 단절 비정상 0** 구분:
  - `concepts > 0` 이고 `relations = 0` → 추출 조건이 없어서 정상 0 가능
  - 둘 다 `0` → 실행 경로 단절 의심
- 부모 메트릭을 먼저 확인하고 세부 메트릭을 해석한다.

### 크론 no_agent 경고 ≠ 실행 실패
- `Blocked: script path resolves outside the scripts directory` 경고가 나와도 `workdir` + 상대 경로로 실행에 성공하면 정상이다.
- 판단 기준:
  1. `jobs.json`의 `script` 값이 상대 경로인지 확인
  2. `workdir`이 설정되어 있는지 확인
  3. `last_status`와 `last_run_at` 확인 — `ok` + 최근 실행이면 경고와 무관하게 정상 운영

## 비활성 자동화 정리 패턴
- 운영 경로에서 사용되지 않는 systemd service/timer는 **삭제하지 않고 disabled**로 전환한다.
- 전환 순서:
  1. `systemctl --user disable --now <timer> <service>`로 자동 실행 차단
  2. `systemctl --user is-enabled` / `is-active`로 disabled/inactive 검증
  3. `cron/registry.yaml`의 해당 job에 `disable_reason`, `disable_date`를 추가하고 `status`를 `disabled`로 변경
- unit 파일은 보존한다. 나중에 재활성화할 경우 unit 복원 비용이 거의 0이 된다.
- registry에 disable 사유를 남기는 이유는, 추후 사용자가 unit 파일만 보고 상태를 오해하지 않도록 하기 위해서다.
- 대상 판단 기준: 활성 timer 목록에 없고, `systemctl --user status`가 `inactive (dead)`이며, 현재 실행 경로에서 호출자가 0개인 서비스.
- **registry 메타데이터 보강**: disable 시 `systemd_timer`/`systemd_service`에 실제 파일 확장자를 정확히 적는다. 예: `systemd_timer: bridge-raw-news.timer`, `systemd_service: bridge-raw-news.service`. `.service`만 적으면 timer가 생략된 오해가 생길 수 있다.
- 검증: disable 후 `systemctl --user list-timers --all`에서 해당 timer가 더 이상 트리거되지 않는지 확인한다.
- **고아 크론 자동 정리**: `script=None` ghost job이 반등하면 수동 정리 대신 `cleanup_ghost_jobs.py` 같은 정리 스크립트를 매일 자동 실행하는 크론을 추가해 복리 구조로 만든다. `jobs.json` 직접 수정은 비가역이므로, 스크립트 기반 자동화가 우선이다.
