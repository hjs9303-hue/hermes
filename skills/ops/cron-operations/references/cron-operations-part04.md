# cron-operations — 상세 4/7

> 원본 SKILL.md(2026-12-21 분할, 삭제 0건)에서 옮긴 상세 본문입니다.

## 메타루프-런타임-검증 특화 규칙
- 이 크론은 3h → **6h**로 변경 완료 (2026-09-01).
- 실패 원인: 외부 LLM 제공자 **요금제 한도**. 코드 결함이 아니다.
- 재시도 정책/모니터링이 우선. 코드 수정은 마지막이다.

## 크론 상태 보고 검증 게이트 (완료 선언 기준)
- **보고된 구조 변경이 디스크에 실제 존재하는지 읽기 검증 없이 완료로 선언하지 않는다.**
- 다음 3가지를 모두 확인하기 전에는 `완료`, `적용됨`, `반영됨` 표현을 사용하지 않는다:
  1. **정본 jobs.json 경로 특정**: 여러 jobs.json이 있으면 실제 런타임이 사용하는 정본 경로를 먼저 확인한다.
  2. **필드 실측 존재 확인**: 보고된 필드(`worker_id`, `role`, `lifecycle_status`, `impacted_services` 등)가 실제 JSON에 key로 존재하는지 `json.load()` 후 `key in job`으로 확인한다.
  3. **값 분포 검증**: 필드가 존재해도 기본값/빈 값이 아닌 실제 의미있는 값이 들어있는지 최소 1개 샘플로 확인한다.
- 검증 실패 시: `미검증`으로 표기하고, 추가 조사/수정을 계속한다. 검증되지 않은 항목은 완료에 포함하지 않는다.

## Decision → Execution 연결성 검증 체크리스트
- Decision 스키마 확장(`impacted_services`, `related_cron_jobs`, `canonical_env_keys`)을 보고한 뒤에는 반드시 다음을 확인한다:
  1. `governance/DECISION/*.json` 파일을 전수 읽어 새 필드가 실제 존재하는지 확인.
  2. 최소 1개 파일에서 새 필드의 non-empty 값을 확인.
  3. Decision과 jobs.json의 실제 연결(필드 값이 jobs.json의 id/name과 대응)을 확인.
- Decision 스키마 변경은 **별도 마이그레이션/스크립트 없이 보고만 되지 않는다**. 실제 파일 변경이 확인되어야 진행으로 인정한다.

## 환경별 크론 정본 경로
- 환경에 따라 canonical jobs.json 경로가 다르다. 다음 경로를 **전수 확인**하고 실제 런타임 경로를 특정한다:
  - `/home/fred9303/.hermes/resources/cron/jobs.json`
  - `/home/fred9303/.hermes/profiles/<profile>/cron/jobs.json`
  - `/home/fred9303/.hermes/state/<profile>/cron/jobs.json`
  - `/home/fred9303/.hermes/config/cron.yaml`
- `cronjob list`에 보이는 job_id가 반드시 위 경로 중 하나에만 있는 것은 아니다. 여러 경로에 흩어져 있을 수 있으니 경로 특정 후 해당 파일만 수정한다.

## 실제 크론 실행 주체 패턴 (2026-09-05)
- Hermes 크론의 실제 실행 주체는 **각 프로필의 gateway 프로세스**다:
  - `ps aux | grep 'hermes_cli.main --profile <profile> gateway run'`
- 별도의 `svc-scheduler`나 `cron` 시스템 서비스가 크론 잡을 실행하는 것이 아니다.
- `s6-supervise svc-scheduler`는 존재할 수 있으나 실제 job dispatch는 gateway 프로세스가 담당한다.
- **Implication**: jobs.json 경로를 특정한 뒤, 실제 실행 중인 gateway 프로세스와 연결된 profile의 jobs.json인지 확인해야 한다.

## Telegram dispatcher unit 부재 패턴 (2026-09-05)
- `systemctl --user list-unit-files 'telegram*'`에서 `hermes-telegram-dispatcher.service`가 없을 수 있다.
- **그렇다고 Telegram이 작동하지 않는 것이 아니다.** 각 gateway 프로세스가 직접 Telegram 발송을 처리한다.
- L1 health check 등에서 dispatcher unit을 검사할 때는 `check_unit_if_present`로 conditional 체크해야 한다.
- unit 자체를 추가 생성하지 말고, 실제 발송 경로를 gateway 프로세스로 확정한다.

## Redis 운영 사용 여부 확인 패턴 (2026-09-05)
- "Redis가 설치되어 있다"는 사실만으로 Health-Check에 Redis ping을 넣지 않는다.
- **운영 코드에서 실제 Redis를 사용하는지 먼저 확인**한다:
  - `.venv`, `tests`, `cache`를 제외한 운영 코드에서 `redis`, `6379` 키워드 검색
  - `redact.py`의 redis URL 패턴 마스킹, `hermes_path.py`의 lambda stub 등은 "사용"이 아니다
- 실제 운영 사용이 0건이면 L1 health check에서 Redis ping을 제거한다.
- 필요성이 확인된 뒤에야 Redis 설치/자동 시작 구조를 논의한다.

## 이중 jobs.json 구조 패턴 → 심링크 전환 (2026-09-06)

**변경 전 (회고 시점의 문제):**
- **실행 정본**: `~/.hermes/cron/jobs.json` — 스케줄러가 실제로 읽는 유일한 파일
- **관리 목록**: `~/.hermes/resources/cron/jobs.json` — 감사/보조 기록용 (별도 파일)
- **치명적 실수**: `resources/cron/jobs.json`을 정본으로 착각하고 잡을 추가하면, 실제 실행되지 않는다.
- **5년 리스크**: 수동 `cp` 동기화 누락 시 드리프트 발생. 미래 세션에서 동일 실수 재현 가능.

**변경 후 (구조 개선 완료):**
- **실행 정본**: `~/.hermes/cron/jobs.json` — 물리적으로 유일한 파일
- **관리 경로**: `~/.hermes/resources/cron/jobs.json` → 심링크 → `../../cron/jobs.json`
- **효과**: 동기화 불필요. 파일이 물리적으로 1개이므로 "엉뚱한 파일 편집" 원천 불가.
- **검증**: `readlink ~/.hermes/resources/cron/jobs.json` → `../../cron/jobs.json`
- **문서화**: `governance/DECISION/cron_jobs_canonical_source.md`에 심링크 구조 반영 완료.

**심링크 전환 영향도 조사 결과:**
- 읽기 호출자 2건: `change_impact_analyzer.py`, `verify_model_consistency.py` (모두 분석/검증 도구, 실행 경로 아님)
- 쓰기 호출자: 0건
- → 심링크 전환 안전 확인 후 실행.

## Health-Check Suite 등록 패턴 (2026-09-06)
- L1(5분)/L2(1시간)/L3(08:00) Health-Check Suite를 실제 cron 정본에 등록.
- 스크립트 경로: `~/.hermes/scripts/health_suite_l{1,2,3}_*.sh`
- L1은 systemd unit 조건부 체크만 수행 (Redis 체크는 운영 코드 미사용으로 제거).
- **검증**: `bash <script>` 직접 실행으로 exit 0 확인 후 등록.

## cron_path_verify WARN ≠ 실패 패턴 (2026-09-06)
- `cron_path_verify.py`는 `no_agent=True` 잡이 `cron_wrapper.sh`를 사용하지 않으면 WARN을 발생시킴
- **그러나 실제 스케줄러(`_run_job_script()`)는 wrapper 없이도 직접 스크립트를 실행하므로, WARN이 나와도 정상 실행될 수 있음**
- `textbook-verify-daily`가 대표적 사례: `script=run_runtime_verify.py`, `cron_wrapper.sh` 미사용, 그러나 정상 실행
- **판단 기준**:
  1. `last_status`와 `last_run_at`이 최신이면 정상 실행으로 판단
  2. `cron_path_verify.py`의 WARN은 "wrapper 누락"이지 "실행 불가"가 아님
  3. 실제 오류는 `last_error`에서 확인 (`Script exited with code N`)

## 교과서 검증 계약 불일치 패턴 (2026-09-05)
- `textbook_verify_suite.py`는 서브스크립트 출력에 `PASS 0`을 기대한다.
- 서브스크립트가 `PASS`만 출력하고 `0`을 생략하면 suite가 `rc=1`로 FAIL을 낸다.
- **규칙**: 서브스크립트의 `main()` 마지막 줄은 `print("PASS 0")` / `print("FAIL <n>")` 계약을 지킨다.
- suite 자체의 `missing='PASS 0'` reporting은 서브스크립트 rc가 0이어도 발생할 수 있다. 서브스크립트 단독 실행으로 먼저 확인한다.

## 교과서 규칙 버전 드리프트 패턴 (2026-09-05)
- `TEXTBOOK_RULES.md`의 `규칙 버전`, `textbook_prompt.py`의 반환 버전, 실제 교재 파일의 `rule_version`이 서로 달라서는 안 된다.
- 정본은 `TEXTBOOK_RULES.md`다. prompt와 교재 파일을 정본 기준으로 일괄 정렬한다.
- 버전 불일치는 `generate_prompt_sync_check.py`에서 `FAIL`을 유발하고, `run_runtime_verify.py` 전체 실패로 이어진다.
- **교정 순서**:
  1. `TEXTBOOK_RULES.md`의 규칙 버전을 현재 desired 버전으로 업데이트
  2. `textbook_prompt.py`의 반환 문자열을 정본 버전으로 변경
  3. `knowledge/textbooks/**/*.md`의 `rule_version:`을 정본 버전으로 일괄 변경
  4. `generate_prompt_sync_check.py` standalone으로 검증

## jobs.json worker_id/role/lifecycle_status 검증
- `resources/cron/jobs.json`은 worker_id, role, lifecycle_status 필드를 가질 수 있다.
- 정리 작업 후 반드시 다음을 확인한다:
  1. `lifecycle_status` 분포: ARCHIVE_CANDIDATE/None이 남아있지 않은지.
  2. `worker_id` 누락 여부: None 또는 빈 문자열인 job이 없는지.
  3. `role` 분포: investment_worker / learning_worker / supervisor_worker 외 다른 값이 없는지.
- 검증 명령:
  ```bash
  python3 -c "import json; jobs=json.load(open('/home/fred9303/.hermes/resources/cron/jobs.json')).get('jobs',[]); print('total',len(jobs),'lifecycle',{j.get('lifecycle_status') for j in jobs},'workers',{j.get('worker_id') for j in jobs},'roles',{j.get('role') for j in jobs})"
  ```

## cron.yaml 구문 오류 패턴
- `/home/fred9303/.hermes/config/cron.yaml`이 존재해도 YAML parse 오류가 나면, 해당 파일은 **운영 불가**로 분류한다.
- 오류 메시지에 `expected <block end>, but found '-'` 가 있으면 list item 경계 오류다.
- **우선순위**: parse 가능한 jobs.json을 먼저 정본으로 사용하고, cron.yaml은 별도로 수정/검증한다.

## 5년 유지 크론 거버넌스 구조
- 단일 evidence 디렉터리: `governance/evidence/cron/`
  - `runs/` — job 실행별 증거 JSON
  - `cron_health_latest.json` — 건강검증 최신 결과
  - `runtime_verify_latest.json` — 런타임 경로 검증 결과
- 표준 검증 스크립트 2개:
  - `scripts/cron_health_verify.py` — jobs.json + filesystem + evidence 일치 검증
  - `scripts/runtime_path_verify.py` — 실제 실행 경로 존재/import/evidence 확인
- 자가유지보수 스크립트 1개:
  - `scripts/cron_maintenance_loop.sh` — 매일 03:00 실행, 건강점수 <70시 Telegram 알림
- **원칙**: 상태값(`last_status`)을 신뢰하지 않고 evidence 파일로 재판단한다.

## 크론 건강점수 계산 규칙
- **script-driven jobs**만 점수 계산에 포함한다. LLM-driven jobs(`no_agent=False`, `script` 없음)는:
  - 검증 결과에는 표시하되 점수 계산에서 완전히 제외한다.
  - 상태가 `error`인 경우 `LLM_ERROR`로 별도 카운트한다.
- **비활성 jobs**(`enabled=False`)는 점수 계산에서 제외한다.
- 점수 = 100 × (HEALTHY + PENDING_FIRST_RUN × 0.5) / verifiable_total
- verifiable_total = HEALTHY + PENDING_FIRST_RUN + MISSING_SCRIPT + RUNTIME_ERROR + IMPORT_ERROR + NOT_EXECUTABLE + NOT_EXECUTABLE + NO_SCRIPT

## 크론 스크립트 경로 검증 규칙
- 스크립트는 `profiles/<profile>/scripts/` 내에 **실제 파일**로 존재해야 한다.
- 심링크는 런타임에 따라 `Blocked: script path resolves outside the scripts directory` 오류를 유발할 수 있다.
- 해결 순서:
  1. `jobs.json`의 `script` 값이 basename인지 확인.
  2. `profiles/<profile>/scripts/<basename>`에 실제 파일이 있는지 확인.
  3. 누락 시 글로벌 `scripts/`에서 복사해 넣는다.

## profile-local cron workdir 패턴 (2026-09-03)
- `session_start_verify.py` phantom_cron 체크는 `profiles/<profile>/scripts/<basename>` 실제 파일 존재 여부로 판단한다.
- 실제 스크립트가 `scripts/` 하위에 있으면 profile-local에 **프록시 스크립트**를 생성한다:
  - 내용은 `exec /home/fred9303/.hermes/scripts/<실제_경로> "$@"` 1줄이다.
  - chmod +x 적용.
- 또는 `jobs.json`의 `script` 필드를 실제 파일이 있는 위치로 수정한다.
- **구분**: `.sh` wrapper는 프로파일 scripts/에 프록시로 두고, Python 스크립트는 basename으로 둔다.
- **검증**: 수정 후 `session_start_verify.py`의 phantom_cron 체크가 PASS인지 확인한다.
- 상대 경로 스크립트(`investment/youtube_auto_run.sh` 등)는 `scripts/` 하위 서브디렉터리에서 검색한다.

## workdir 경로 불일치 치명적 버그 (2026-09-16)
- **증상**: `cronjob create`로 workdir을 정통해도 `/home/fred9303/.hermes/profiles/jiwoo_investing_bot/scripts/` 경로에서 실행하려는 **레거시 고스트 잡**이 병렬로 존재할 수 있다.
- **근본 원인**: Hermes 크론 스케줄러가 profile-local `jobs.json`과 전역 `jobs.json`을 동시에 읽어, **오래된 경로의 고스트 job이 살아있으면 두 경로를 번갈아 실행**한다. 특히 이전 세션에서 삭제+재생성한 job이 그렇다.
- **교정**:
  1. `cronjob list`로 모든 job_id를 확인하고, **잘못된 경로의 job은 반드시 `cronjob remove`로 삭제**한다.
  2. **정본 경로만 남기고** `workdir`을 명시적 지정하여 재등록한다.
  3. 재등록 후 `cronjob list`로 실제 저장된 `workdir` 값을 확인한다 (도구 응답이 아닌 jobs.json 직접 확인).
  4. profile-local `~/.hermes/profiles/jiwoo_investing_bot/scripts/`에 같은 이름의 스크립트가 남아있으면 모두 정리한다.
- **검증**: `cronjob list` 출력에서 해당 job의 `workdir`이 `/home/fred9303/.hermes/scripts/investment`로 정확히 설정되었는지 확인. 그 후 실제 텔레그램 오류 메시지가 더 이상 오지 않는지 대기 확인.
- **주의**: 이 버그는 cronjob 도구 자체가 아니라 **jobs.json에 동일 이름의 legacy job이 잔존**하는 구조적 문제이다. 따라서 단순 재등록이 아닌 **삭제 후 재등록**이 필수이다.
 
