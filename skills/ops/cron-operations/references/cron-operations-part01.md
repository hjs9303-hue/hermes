# cron-operations — 상세 1/7

> 원본 SKILL.md(2026-12-21 분할, 삭제 0건)에서 옮긴 상세 본문입니다.


skill_view(name='5435-knowledge-quality-monitoring')
# 크론 운영 표준

## notify_on 정책
- `null`은 알림 정책이 **미정**이다. 크론 생성 시 `failure`로 명시적으로 설정한다.
- 전체 크론의 `notify_on`을 통일하지 않으면, 실패해도 사용자가 알지 못한다.
- 정상 실행 시 알림을 보내지 않으려면 `notify_on: failure`가 정답이다.
- **no_agent watchdog 패턴**: `no_agent: true` + 스크립트 직접 실행 크론은 **stdout을 메시지로 전달**한다.
  - 성공 시 조용히 종료하려면 스크립트에서 **stdout을 비우고 exit 0**으로 종료한다.
  - 실패 시에만 `print()`로 실패 내용을 출력하고 **exit 1**로 종료하면 Telegram으로 전송된다.
  - logger 출력만 있고 stdout이 비어 있으면 전송 메시지도 비어서 silent 성공으로 처리된다.

## LLM 의존 크론 빈도
- LLM 1회 호출이 필요한 크론은 최소 **6시간** 간격을 권장한다.
- 2~3시간 간격은 요금 한도에 걸릴 가능성이 높다.
- 텔레그램 연결 체크처럼 빠른 감지가 필요한 경우만 예외로 더 짧은 간격을 허용한다.

## 수동 실행 전용 크론
- `schedule: {}` + `script` + `no_agent: true` 조합은 **수동 실행 전용** 크론이다.
- 자동 실행 누락과 "왜 실행 안 되는가" 혼란을 막으려면, 크론 생성 시 이 용도를 프롬프트에 명시한다.
- 자동 실행이 필요한 크론은 생성 즉시 `schedule.expr`을 채운다.

## 크론 수정 도구 실패 시 대체 경로
- `cronjob` 도구가 `'str' object has no attribute 'get'` 등으로 실패할 수 있다.
- 이 경우 **직접 JSON 편집**으로 대체한다:
  1. 대상 프로파일의 `cron/jobs.json`을 읽는다.
  2. 대상 `id` job의 필드를 수정한다.
  3. `json.dump(data, f, ensure_ascii=False, indent=2)`로 저장한다.
- 편집 전후로 전체 jobs.json을 재읽어서, 다른 job이 덮어쓴 내용을 잃지 않도록 한다.
- `notify_on`을 통일할 때는 10개 job 전체를 순회하며 `null` → `failure`로 변경한다.

## cronjob update 모델/공급자 핀 — jobs.json 직접 편집 (2026-09-21)

`cronjob action=update job_id=<id> model=<m> provider=<p>` 를 전달해도 **"No updates provided."** 오류가 발생할 수 있다.

**우회 경로**:
1. `cronjob list`로 job_id 확인
2. 실제 jobs.json 경로를 특정: `~/.hermes/profiles/<profile>/cron/jobs.json`
3. 해당 job의 `model`, `provider`, `model_snapshot`, `provider_snapshot`을 직접 편집
4. `json.dump(data, f, ensure_ascii=False, indent=2)`로 저장
5. `cronjob list`로 최종 상태 재확인

**주의**: snapshot 필드(`model_snapshot`, `provider_snapshot`)도 같이 갱신하지 않으면 다음 실행에서 fail-closed 드리프트 감지가 발생한다. 편집 전후로 jobs.json을 재읽어 다른 job이 덮어쓴 내용이 없는지 확인한다.

## script 경로 이중 접두사 버그 (2026-09-20)
- `cronjob create` 시 `script` 필드에 `scripts/xxx.py` (상대 경로 + `scripts/` 접두사)로 저장하면, runner의 `_run_job_script()`가 `HERMES_HOME/scripts/` 기준으로 resolve하면서 **`scripts/scripts/xxx.py`로 이중 접두사**가 발생한다.
- canonical 파일은 `~/.hermes/scripts/xxx.py`에 있지만 runner는 `~/.hermes/scripts/scripts/xxx.py`를 탐색 → `Script not found` 또는 `shared ... missing` 에러 반복.
- **근본 원인**: runner 코드에서 `path = (scripts_dir / raw).resolve()` — `raw`가 이미 `scripts/` 접두사를 포함하면 중복됨.
- **교정**: `script` 필드에는 `scripts/` 접두사를 제거하고 `investment/voice_briefing.py` 형태로 저장. 또는 `workdir`에 실제 디렉터리(`/home/fred9303/.hermes/scripts/investment`)를 지정하고 `script`은 basename만 사용.
- **탐지**: `cronjob list`에서 `script` 필드가 `scripts/`로 시작하는지 확인. runner 코드의 `scripts_dir / raw` 경로 구성 확인.
- **검증**: `cronjob action=run job_id=<id>` 후 `last_status=ok` 확인.
- 관련 경로 확인: `python3 -c "from pathlib import Path; p=Path('scripts/investment/voice_briefing.py'); print((Path.home()/'.hermes/scripts'/p).resolve())"` 로 실제 resolve 경로 확인

## jobs.json repeat 필드 타입 드리프트 방어
- 실패 원인은 runner 코드 결함이 아니다. `jobs.json`의 `repeat` 필드가 문자열(`"forever"`, `"once"`)로 저장되면 scheduler와 `cronjob` tool 모두 `repeat.get("times")` 호출 시 `'str' object has no attribute 'get'`로 깨진다.
- **triage 순서**: cron 실패 시 runner 코드 분석보다 먼저 `jobs.json`의 `repeat` 필드 타입을 확인하라.
- 코드 방어:
  - `hermes-agent/cron/jobs.py`: `load_jobs()`에서 `_normalize_job_repeat()`로 문자열→dict 정규화. dict인 경우 `completed`가 None/비정수이면 0으로 보정.
  - `hermes-agent/tools/cronjob_tools.py`: `_repeat_display()`에서 dict 아닌 repeat은 `"forever"`로 폴백. `completed`가 None/비정수이면 0으로 보정.
- 수동 편집이나 마이그레이션 후에는 `repeat` 필드가 dict인지 전수 검증한다.
- `_normalize_job_repeat()` 정규화 규칙:
  - `"forever"` → `{"times": None, "completed": 0}`
  - `"once"` → `{"times": 1, "completed": 0}`
  - dict → `times`/`completed` 키 보완, `completed`는 int로 강제
  - None/기타 → `{"times": None, "completed": 0}`

## profile-local cron workdir 패턴 (2026-09-03)
- `script path resolves outside` 오류는 profile-local scripts 심링크가 canonical을 가리켜도 발생한다.
- **해결**: `jobs.json` 해당 job에 `"workdir": "/home/fred9303/.hermes"`를 추가한다.
- `youtube_auto_processor`에 `workdir` 설정되어 있고 `last_status=ok`로 검증됐다.
- 심링크 생성과 `workdir` 설정을 **둘 다** 적용해야 한다. 심링크만으로는 부족하다.
- **코드 드리프트(2026-09-03)**: 스킬 규칙은 있지만 `cron/jobs.py:create_job()`의 `workdir` 기본값이 `None`이라, `cronjob create`로 생성한 job에는 `workdir`가 자동 주입되지 않는다. `_normalize_workdir(None)` → `None` 반환. 결과적으로 jobs.json에 `workdir: null`로 저장되어 이후 `script path resolves outside` 오류가 반복 발생한다.
- **근본 교정 위치**: `cron/jobs.py:create_job()` 내 `normalized_workdir = _normalize_workdir(workdir)` 뒤, `None`일 때 canonical workdir를 기본 삽입하도록 수정하면, 스킬 규칙과 코드가 일치하게 된다. 스킬 규칙만 있고 코드가 따르지 않는 상태를 방치하지 않는다.
- **script 경로 absolute-path 사용**: `cronjob create` 시 `script` 필드에 상대 경로(basename)만 적으면, runner가 프로필 기본 경로(`profiles/<profile>/scripts/`)에서 파일을 찾으려 시도한다. 정본 스크립트가 `scripts/investment/` 등 서브디렉터리에 있는 경우 `Blocked: script path resolves outside the scripts directory` 오류가 발생하거나 파일을 찾지 못한다.
  - **해결**: `script` 필드에 `/home/fred9303/.hermes/scripts/investment/price_alert.py`와 같이 **절대 경로**를 직접 지정한다.
  - **검증**: `jobs.json`에 절대 경로가 정확히 기록되었는지 확인하고, 실제 실행 결과(`last_status=ok`)를 검증한다.
- **`cronjob create` script 경로 제약**: `script` 필드에 절대 경로를 사용하면 `Blocked: script path resolves outside the scripts directory` 오류가 발생한다.
  - **해결**: `script` 필드에는 **파일 이름(basename)**만 적고, `workdir`에 스크립트가 위치한 **정확한 디렉터리 경로**를 지정한다.
  - 예: `/home/fred9303/.hermes/scripts/investment/price_alert.py`를 실행하려면:
    - `script: \"price_alert.py\"`
    - `workdir: \"/home/fred9303/.hermes/scripts/investment\"`
  - 이 방식이 절대 경로 지정보다 우선하며, 런타임 경로 검증을 통과하는 유일한 방법이다.

## cron 패키지 이중화 드리프트 (2026-09-03)
- `cron` 패키지가 site-packages와 hermes-agent에 **동시에 존재**하면, `cronjob create` 등에서 예상과 다른 코드 경로가 실행될 수 있다.
- 특히 site-packages에 설치된 독립 `cron` 패키지가 hermes-agent 내부 `cron`보다 우선 로드되면, 최신 코드 변경(예: workdir 자동 주입)이 반영되지 않는다.
- **탐지**:
  1. `python3 -c "import cron; print(cron.__file__)"`로 실제 로드된 `cron/__init__.py` 경로 확인
  2. `/home/fred9303/.local/lib/python3.14/site-packages/cron/` 와 `/home/fred9303/.hermes/hermes-agent/cron/` **모두 존재**하는지 확인
  3. 두 경로의 `jobs.py`를 비교해 workdir 자동 주입 등 핵심 변경이 site-packages 쪽에 있는지 확인
- **교정**: site-packages의 `cron` 디렉터리를 **제거 또는 hermes-agent 심링크로 대체**한다. 제거 전 원본은 `cron.bak.<타임스탬프>`로 백업.
- **gateway 재시작 필수**: 실행 중인 gateway 프로세스는 이미 구버전 모듈을 캐시하므로 파일 시스템 변경만으로는 반영되지 않는다. site-packages 경로를 변경한 뒤에는 **반드시 gateway 재시작**이 필요하다.
- **주의**: `cronjob_tools.py`의 `sys.path.insert(0, ...)`가 있더라도, 이미 메모리에 로드된 `cron` 모듈이 우선되므로 파일 시스템 변경만으로는 반영되지 않는다.
- **검증**:
  1. `cronjob create`로 테스트 잡 생성 → jobs.json의 `workdir` 필드 확인
  2. `python3 -c "import cron; print(cron.__file__)"`가 hermes-agent 경로를 가리키는지 확인

## 테스트 크론 생성·검증·정리 패턴
- 코드 변경 검증 시 `repeat=1` + `deliver=local` 테스트 잡을 사용한다.
- 검증 후 **즉시 삭제**해 운영 환경을 오염시키지 않는다.
- 검증는 tool 응답이 아니라 **jobs.json 실제 저장값**으로 판단한다.
- gateway 코드 변경 후에는 반드시 **gateway 재시작**을 동반한다.

## cronjob create workdir 자동 주입 검증 (도구-코드 드리프트)
- `cronjob create` 응답에 `workdir` 필드가 보여도 실제 `jobs.json`에 저장된 값으로 판단한다.
- `create_job()` 코드 내부 기본값과 `cronjob create` 도구 경로의 저장 결과가 다를 수 있다. 코드 변경 후에는 반드시 **실제 생성 → 조회 → jobs.json 직접 읽기** 3단계로 검증한다.
- “함수가 존재한다”와 “함수가 실제 호출된다”를 구분한다. 코드에 로직이 있어도 도구 경로를 거쳐 저장되지 않으면 런타임에서 동작하지 않는다.
- `cronjob list` 출력 노출과 실제 저장 위치를 혼동하지 않는다. 목록에 보이는 job_id가 실제 저장 경로와 일치하는지 별도로 확인한다.
- **workdir 경로 불일치 치명적 버그 (2026-09-16)**: `cronjob create`로 workdir을 정통해도 `/home/fred9303/.hermes/profiles/jiwoo_investing_bot/scripts/` 경로에서 실행하려는 **레거시 고스트 잡**이 병렬로 존재할 수 있다. `cronjob list`에 동일 이름의 job이 둘 이상 있으면 삭제 후 재등록한다.
- **검증**: `cronjob list` 출력에서 해당 job의 `workdir`이 `/home/fred9303/.hermes/scripts/investment`로 정확히 설정되었는지 확인. 그 후 실제 텔레그램 오류 메시지가 더 이상 오지 않는지 대기 확인.

## 신규 크론 생성·수정 강제 규칙

크론 작업을 신규 생성하거나 기존 크론을 수정할 때는 아래 규칙을 반드시 적용한다.

### 1. 크론 이름과 상태를 한글화한다
- 크론의 이름, 설명, 실행 목적, 상태 표시를 사람이 바로 이해할 수 있는 한글로 작성한다.
- 영어 이름이 필요한 경우에도 한글 설명을 반드시 함께 둔다.
- 실행 결과에서 `pass`, `fail`, `success`, `error`, `running` 같은 영어 상태만 표시하지 않는다.
  - pass → 통과
  - fail → 실패
  - success → 성공
  - error → 오류
  - running → 실행 중
  - pending → 대기
  - skipped → 건너뜀
- 크론 목록만 봐도 "무엇을 / 왜 / 언제 / 어떤 조건으로 실행하는지" 알 수 있어야 한다.

### 2. 신규 크론을 만들기 전에 기존 실행 경로를 조사한다
새 크론을 만들기 전에 반드시 다음을 확인한다.
- 기존에 같은 목적의 크론이 있는가?
- 기존 스크립트나 서비스로 대체할 수 있는가?
- 같은 작업을 다른 스케줄러가 이미 실행하고 있는가?
- 동일 데이터에 중복으로 접근하는 작업이 있는가?
- 기존 크론과 실행 시간이 충돌하는가?
- 실패 시 중복 실행이나 데이터 중복이 발생하는가?
- 이 작업이 실제로 필요한가?

기존 구조로 해결할 수 있다면 새 크론을 만들지 않는다.

### 3. 문제가 발생하면 현상만 기록하지 않는다
크론 실행 중 오류나 이상 현상이 발견되면 단순히
"오류 발생", "재시도 필요", "다음에 확인"으로 끝내지 않는다.

반드시 다음 순서로 조사한다.
- 현상 → 직접 원인 → 근본원인 → 영향 범위 → 해결책 → 수정 → 검증

### 4. 근본원인을 반드시 확정한다
가능성이나 추측을 근본원인이라고 기록하지 않는다.
실제 코드, 설정, 실행 명령, 환경변수, 프로세스, 데이터, 로그 및 참조 관계를 확인하여 원인을 확정한다.

예:
- 현상: 크론 실행 실패
- 직접 원인: 데이터베이스 연결 실패
- 근본원인: 크론 실행 환경에서 데이터베이스 인증정보가 주입되지 않음
- 해결책: 크론 자체에 비밀번호를 하드코딩하지 않고 기존 정본 환경 설정을 실행 경로에 연결
- 검증: 동일 크론을 실제 실행하여 정상 연결 및 작업 완료 확인

