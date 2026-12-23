---
name: cron-operations
description: 크론 정책, 빈도, 수정 실패 대체 경로, 알림 통일 규칙
index_description: '크론 운영 표준: 알림 정책, LLM 호출 빈도, 수동/자동 크론 구분, 도구 실패 시 JSON 직접 편집'
trigger:
- 크론
- rate limit
category: ops
metadata_version: 2
status: L2 (Production Ready)
related_skills:
- gateway-restart-with-verification
- local-llm-script-integration
- db-canonical-role-separation
- systemd-operational-verification
- youtube-pipeline-runtime-verification
- news-knowledge-pipeline-operations
- service-restart-loop-investigation
- telegram-operational-verification
---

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

### 5. 해결책은 임시방편보다 구조적 해결을 우선한다
다음과 같은 방식으로 문제를 덮지 않는다.
- 단순 재시도만 추가
- 오류를 무시
- 예외를 무조건 통과 처리
- 중복 파일 생성
- 중복 크론 생성
- 새로운 설정 파일을 임시로 생성
- 기존 정본을 복사해서 별도 관리
- 경로 문제를 심링크로 은폐
- 실패한 작업을 백로그에만 기록

이미 존재하는 정본·실행 경로·설정·서비스를 먼저 활용한다.

### 6. 크론 실행 결과는 상세하게 기록한다
모든 신규 크론은 최소한 다음 정보를 남긴다.
- 작업명: 무엇을 하는 작업인지
- 실행 목적: 왜 필요한지
- 실행 주기: 언제 실행되는지
- 실행 대상: 어떤 데이터·파일·서비스를 대상으로 하는지
- 현재 상황: 정상 / 일부 실패 / 전체 실패 / 대기 등
- 발견된 문제: 실제로 무엇이 잘못되었는지
- 직접 원인: 바로 실패하게 만든 원인
- 근본원인: 왜 그런 상태가 발생했는지
- 해결책: 무엇을 어떻게 고칠 것인지
- 수정 내용: 실제로 무엇을 변경했는지
- 검증 결과: 실제 실행 결과, 데이터 변화, 프로세스 상태, 오류 재발 여부
- 남은 문제: 실제로 해결되지 않은 문제가 있을 때만 기록

### 7. "완료"의 기준을 엄격하게 적용한다
파일을 만들었거나 크론 등록에 성공한 것만으로 완료라고 하지 않는다.
다음까지 확인해야 한다.
1. 크론 등록 확인
2. 실제 실행 확인
3. 실행 로그 확인
4. 정상 종료 확인
5. 예상한 데이터 변화 확인
6. 중복 실행 여부 확인
7. 기존 작업과 충돌 여부 확인
8. 문제가 있었다면 수정 후 재실행하여 해결 여부 확인

실제 실행 검증이 되지 않았다면 상태를 "완료"로 표시하지 않는다.

### 8. 최종 보고 형식도 한글 중심으로 통일한다
크론 작업이 끝나면 다음 형식으로 보고한다.

```
[크론 작업 결과]

작업:
- ○○ 작업

목적:
- ○○을 자동 처리

실행 주기:
- 매일 ○○시

현재 상황:
- 정상 / 부분 정상 / 실패

확인된 문제:
- ○○

직접 원인:
- ○○

근본원인:
- ○○

해결책:
- ○○

실제 수정:
- ○○

검증:
- 실제 실행: 통과
- 데이터 확인: 통과
- 오류 재발: 없음

최종 상태:
- 정상 운영

남은 문제:
- 없음
```

단순히 "크론 생성 완료"라고 보고하지 말고,
왜 만들었는지 → 무엇을 확인했는지 → 문제가 무엇이었는지 → 근본원인이 무엇인지 → 어떻게 해결했는지 → 실제로 해결됐는지가 한 번에 보이도록 보고한다.

## 크론 스크립트 심링크/경로 검증
- `script`이 설정된 크론은 `supervisor_bot/scripts/` 내 심링크 또는 실제 파일이어야 한다.
- `Blocked: script path resolves outside the scripts directory` 오류 발생 시:
  1. `jobs.json`의 `script` 값 확인.
  2. `profiles/<profile>/scripts/<script>` 존재 여부 확인.
  3. 누락 시 `/home/fred9303/.hermes/scripts/<script>`로 심링크 생성.
  4. **필수**: `jobs.json` 해당 job에 `"workdir": "/home/fred9303/.hermes"` 추가.
- **cronjob update이 실패하면 jobs.json 직접 편집으로 우회한다.** 심링크만으로는 부족하고, workdir 설정도 같이 필요하다.
- jobs.json에서 해당 job을 삭제한 뒤 동일 내용으로 재등록하면 `last_status`/`last_error`가 초기화되는 경우가 있다. 도구 수정이 불가능할 때 고려하라.

## 중복 실행 경로 검증 (Dual-Path Trap)
- Hermes 크론 외에 **시스템 crontab**에도 동일 스크립트가 등록되어 있으면, Hermes 크론만 정지해도 시스템 crontab이 계속 실행한다.
- 크론 관련 작업 시 다음 두 경로를 반드시 함께 확인한다:
  1. `cronjob action=list` — Hermes 내부 크론
  2. `crontab -l | grep <스크립트명>` — 시스템 crontab
- 둘 중 하나라도 발견되면 **둘 다 수정**해야 완전 차단/변경이 된다.
- 일부 크론은 `/home/fred9303/.hermes/resources/cron/jobs.json` 등 외부 파일에서 참조될 수 있으므로 `search_files`로 추가 경로를 확인하는 것이 안전하다.

## 아침 투자 리포트 스크립트 위치 규칙
- `cronjob create`의 `script` 필드는 `~/.hermes/scripts/` 내부 상대 경로만 허용한다.
- `~/.hermes/scripts/investment/` 하위에 둔 스크립트는 **절대 경로로 참조할 수 없다**.
- 해결: 스크립트를 `~/.hermes/scripts/` 최상위로 복사한 뒤 `script: morning_investment_report.py` 형태로 등록한다.
- 이 규칙은 투자 리포트에 한정되지 않고, 모든 자동 실행 스크립트에 적용된다.

## 제공자 정상화 멀티파일 패턴
- `provider=nvidia` 레거시 드리프트는 단일 `jobs.json`에만 있지 않다.
- 다음 경로의 jobs.json을 **전수** 확인하고 동일하게 정상화해야 한다:
  - `/home/fred9303/.hermes/resources/cron/jobs.json`
  - `/home/fred9303/.hermes/profiles/<profile>/cron/jobs.json`
- 각 job의 `model`/`provider`/`base_url` 뿐 아니라 `model_snapshot`/`provider_snapshot`도 함께 갱신하지 않으면 다음 실행에서 fail-closed가 발생한다.
- 현재 정상 환경 키값: `provider=nous`, `model=stepfun/step-3.7-flash:free`, `base_url`는 null/기본값 사용.
- `cronjob` 도구로 일괄 변경이 불가능하면, 각 jobs.json을 직접 편집한다.

## 크론 정책: systemd timer 우선, crontab 잔재 정리
- Hermes 크론은 **systemd user timer**를 정책 기본으로 운영한다.
- 시스템 `crontab -l`에 동일 스크립트가 있으면 **레거시 잔재**로 분류해 정리 대상으로 삼는다.
- 정리 순서:
  1. `crontab -l` 출력에서 Hermes 크론과 중복되는 라인을 식별한다.
  2. 해당 라인만 제거한 새 crontab을 설치한다.
  3. `systemctl --user list-timers`로 timer 활성 상태를 최종 확인한다.
- `cron.yaml`에 등록된 스크립트가 crontab에도 있으면 **이중 실행 위험**이므로 우선 crontab 잔재를 제거한다.
- 단, 완전히 동일하지 않은 보조 스크립트는 개별 판단 후 유지한다.

## 크론 구조 5년 유지보수 체크리스트
- [ ] 모든 크론 `notify_on`이 `failure`로 명시되어 있는가?
- [ ] LLM 호출 크론의 간격이 6h 이상인가?
- [ ] 수동 실행 전용 크론은 `schedule: {}`인가?
- [ ] **크론 수정 시 Hermes 크론과 시스템 crontab 양쪽을 확인했는가?**
- [ ] `cronjob` 도구 실패 시 JSON 직접 편집 경로가 문서화되어 있는가?
- [ ] provider drift 정리 시 `resources/cron/jobs.json`과 모든 `profiles/*/cron/jobs.json`을 전수 확인했는가?
- [ ] snapshot 필드(`model_snapshot`, `provider_snapshot`)도 함께 갱신했는가?
- [ ] Error Sentinel 경보 시 `lines_scanned` 확인 → 0이면 로그 회전 허위 양성 가능성 검토
- [ ] 백업/타이머 서비스 "실패" 보고 시 `systemctl status`로 실제 타이머 상태 먼저 확인

## 제공자 집중 429 연쇄실패 대응
- 여러 크론이 같은 provider/model에 몰려 있으면, **개별 수정보다 전체 전환**이 빠르다.
- triage: `hermes cron list`로 429 실패 job들을 모아 **공통 provider/model**을 확인하라.
- 해결 순서:
  1. 실패 크론을 일시정지해 알람 차단
  2. 기본 모델/공급자를 안정값으로 변경
  3. 각 크론의 model/provider snapshot을 새 값으로 핀
  4. 다음 실행에서 실제 성공 확인

## Error Sentinel 로그 회전 허위 양성 패턴 (2026-09-14)
- `errors.log`가 로테이션되어 0바이트가 되면, sentinel이 이전 세션의 오류를 "재발"로 재탐지
- `lines_scanned: 0`인데 `recurring_errors`에 항목이 있으면 **허위 양성**
- 텔레그램 알림 발송 명령이 떨어지더라도, 실제 현재 장애가 아니라 과거 이력이면 무시 가능
- 참조: [2026-09-14 Error Sentinel 로그 회전 허위 양성](references/2026-09-14-error-sentinel-log-rotation-false-positive.md)
- 백업 타이머가 `active (waiting)` 상태인데 "실패"로 보고되면 **타이머 상태 먼저 확인**하라

## Telegram Health Check 통합 스크립트 (2026-09-15)

### telegram_health_check.sh
- 경로: `/home/fred9303/.hermes/scripts/telegram_health_check.sh`
- 9개 Telegram 서비스 동시 점검 (gateway 7봇 + Antigravity + Codex)
- JSON 출력: `ts`, `multiplex_active`, `total_services`, `up`, `unmanaged`, `down`, `checks[]`
- 상태 분류: OK / UNMANAGED / NO_PROCESS / DOWN
- 실행: `bash /home/fred9303/.hermes/scripts/telegram_health_check.sh`
- 크론 연동: `dispatch_health_alarm` (`*/5 * * * *`, `no_agent: true`, `alert_on: [DOWN, NO_PROCESS]`, `cooldown: 15min`)
- 정상이면 알림 없이 실패 시에만 dispatch_bot으로 전송
- `system_resource_monitor.py`의 `detect_process_spikes()`가 `ps` 출력 첫 단어를 키로 사용
- 모든 게이트웨이 프로세스가 `/home/fred9303/.../bin/python`로 시작 → 키가 전부 `python`으로 통일 → 다수 서비스共存을 "폭증"으로 오판
- **수정**: 2단계 임계치 적용 (≥20=실제 폭증, 10-19=주의 알림만)
- **참조**: [2026-09-15 프로세스 폭증 오탐](references/2026-09-15-process-spike-false-positive.md)
- Python 프로세스 그룹화 시 `ps -eo cmd` 첫 단어(경로)가 아닌 스크립트명으로 식별해야 함

## 기본 모델 변경 주의점
- `hermes config set model.*`는 **활성 프로파일**에 쓴다. supervisor_bot이 아니다.
- supervisor_bot 기본값 변경은 반드시 `--profile supervisor_bot`을 붙인다.
- 변경 후 `hermes config get --profile supervisor_bot model`으로 실제 저장 경로와 값을 확인하라.
- `hermes config set` 후 경고로 뜨는 unpinned cron snapshot은 반드시 핀까지 마무리해야 다음 실행에서 fail-closed가 발생하지 않는다.

## 크론 model/provider 핀 직접 편집
- `cronjob`/`hermes cron edit` 도구는 현재 model/provider 핀 설정을 지원하지 않거나 job을 찾지 못한다.
- 신뢀할 수 있는 대체 경로:
  1. `profiles/<profile>/cron/jobs.json`을 읽는다.
  2. 대상 `id` job의 `model`, `provider`, `base_url` 필드를 직접 쓴다.
  3. `json.dump(data, f, ensure_ascii=False, indent=2)`로 저장한다.
- snapshot 필드(`model_snapshot`, `provider_snapshot`)도 같이 갱신하지 않으면 다음 실행에서 스냅샷 불일치로 fail-closed가 발생한다.
- 편집 전후로 전체 jobs.json을 재읿어 다른 job이 덮어쓴 내용을 잃지 않도록 한다.

## Gateway 재시작 제한
- **gateway 내부에서 `hermes gateway restart`를 실행할 수 없다.**
- 현재 실행 중인 gateway 프로세스 내의 명령은 `Blocked: command or referenced script cannot restart or stop the gateway from inside the gateway process`로 거부된다.
- 재시작은 별도 셸/세션에서 실행하라.
- 단, 재시작 없이도 config 파일만 변경되면 다음 cron 실행부터 새 기본값을 읽는다. 재시작은 즉시 반영이 필요한 경우에만 고려한다.

## 크론 v2 마이그레이션 패턴
- 레거시 크론을 개선된 크론으로 교체할 때는 **기존 job을 먼저 삭제하지 말고** 새 v2 job을 생성한 뒤 상태를 확인한 다음 기존 job을 삭제한다.
- 투자 아침 리포트의 개선 포맷은 `telegram_formatter.format_detailed_report()` 단일 진입점을 사용한다.
- `cronjob create`에 `workdir`를 전달하면 `'<=' not supported between instances of 'str' and 'int'` 오류가 발생한다.
  - `workdir`를 생략하고 `script`만 지정한 뒤 생성한다.
- 생성 후 `next_run_at`과 `state=scheduled`로 스케줄이 실제 등록되었는지 확인한다.
- **사용자가 기존 크론 이름 유지를 요청하면 v2 이름을 쓰지 않는다.** 기존 job을 삭제한 뒤 같은 이름으로 recreate한다.
- recreate 후 run history는 사라지므로 필요하면 별도 백업한다.

## cronjob 도구 repeat/script 경로 우회 규칙
- `cronjob update`에서 `repeat='forever'`를 전달하면 `'<=' not supported between instances of 'str' and 'int'` 오류가 발생한다. 이 오류는 도구 내부에서 문자열 `repeat`와 정수 비교가 섞여 발생하는 **타입 드리프트 버그**다.
- **우회**: `cronjob` 도구로는 수정하지 않고, 실제 jobs.json을 직접 편집한다.
  1. 수정 대상 경로 특정: `cronjob list`로 job_id 확인 후, 실제 jobs.json 경로를 확인한다.
  2. 동일 id가 여러 jobs.json에 흩어져 있을 수 있으니, 다음 경로를 **전수** 확인한다:
     - `/home/fred9303/.hermes/resources/cron/jobs.json`
     - `/home/fred9303/.hermes/profiles/<profile>/cron/jobs.json`
     - `/home/fred9303/.hermes/state/<profile>/cron/jobs.json`
  3. 대상 job의 `repeat` 필드를 정상 dict로 기록한다: `{"times": null, "completed": 0}`.
  4. `enabled`/`state`도 함께 정상화한다: `enabled=true`, `state="scheduled"`.
  5. 저장 후 재읽기 검증으로 덮어쓴 항목이 없는지 확인한다.
- **script 경로 이중 접두사 버그**: profile-local `jobs.json`에 `script: scripts/xxx.py`로 저장한 뒤 도구가 로드할 때 `scripts/scripts/xxx.py`로 이중화되는 사례가 확인됐다.
  - 편집 전 `script` 값이 이미 절대 경로인지, 이중 접두사가 있는지 확인하고 정정한다.
  - runner가 workdir 기반으로 절대 경로를 재구성할 때 생기므로, **실제 실행할 파일 경로와 jobs.json의 script 필드가 실제로 일치하는지** 반드시 검증한다.
- 글로벌 `cronjob list`에 잡이 보여도, 해당 job이 profile jobs.json에 없으면 **별도 등록 필요**가 있는 상태로 판단한다. 목록 노출과 실제 저장 위치를 혼동하지 않는다.

## 크론 스크립트 심링크/경로 검증
- `script`이 설정된 크론은 `supervisor_bot/scripts/` 내 심링크 또는 실제 파일이어야 한다.
- `Blocked: script path resolves outside the scripts directory` 오류 발생 시:
  1. `jobs.json`의 `script` 값 확인.
  2. `profiles/<profile>/scripts/<script>` 존재 여부 확인.
  3. 누락 시 `/home/fred9303/.hermes/scripts/<script>`로 심링크 생성.

## 크론 레거시 리포트 포맷 교체 패턴

- `investment_morning_briefing.py`는 `telegram_formatter.py`를 직접 호출하지 않는다.
- 실제 경로: `portfolio_checker.build_portfolio_briefing()` + `state_tracker.build_state_tracking()`
- 레거시 출력이 보이면 이 두 모듈의 포맷 함수를 신규 `format_detailed_report(result=latest)`로 교체한다.
- 교체 후 반드시 `build_state_tracking("TQQQ")`가 None이 아닌 실제 리포트 문자열을 반환하는지 검증한다.
- DB에 분석 정본이 없으면 None이 정상이다.
- 동일 변경은 `libs/analysis/...`와 `bot/libs/analysis/...` 양쪽 경로에 동일하게 적용한다. 양쪽을 `diff`로 검증해 0줄 차이를 확인한다.
- `__pycache__` stale bytecode로 레거시 포맷이 노출될 수 있다. 교체 후 전체 `__pycache__` 삭제를 규칙으로 포함한다.

## 레거시 자동 발송 정지 패턴

- 사용자가 레거시 리포트 자동 발송을 정지 요청하면 다음 두 크론을 우선 확인한다:
  1. `investment_morning_briefing` — 매일 아침 투자 리포트
  2. `telegram-image-knowledge-bridge` — 이미지/지식 브릿지 자동 발송
- `cronjob action=pause job_id=<id>`로 각각 정지한다.
- 정지 후에도 시스템 crontab이나 systemd timer에 같은 스크립트가 등록되어 있을 수 있다. `crontab -l | grep <스크립트>`와 `systemctl list-timers --all | grep <키워드>`로 추가 경로를 확인한다.
- 크론 수정 시 Hermes 크론과 시스템 crontab 양쪽을 반드시 함께 확인한다.

## 크론 리포트 포맷 마이그레이션 패턴
- `investment_morning_briefing.py`는 `telegram_formatter.py`를 직접 호출하지 않는다.
- 실제 경로: `portfolio_checker.build_portfolio_briefing()` + `state_tracker.build_state_tracking()`
- 레거시 출력이 보이면 이 두 모듈의 포맷 함수를 신규 `format_detailed_report(result=latest)`로 교체한다.
- 교체 후 반드시 `build_state_tracking("TQQQ")`가 None이 아닌 실제 리포트 문자열을 반환하는지 검증한다.
- DB에 분석 정본이 없으면 None이 정상이다.

## 크론 이름 변경 요청 패턴
- 개선된 크론으로 교체 시 사용자가 "기존 이름 유지"를 요청하면 **v2 이름을 쓰지 않고 기존 job을 삭제한 뒤 같은 이름으로 recreate한다.**
- 동일 schedule/script/deliver로 recreate 후 `next_run_at`과 `state=scheduled`를 확인한다.
- 이 때 기존 job의 run history는 사라지므로, 필요하면 기록을 별도로 백업한다.

## bot/libs 심링크 규칙
- `/home/fred9303/.hermes/bot/libs`는 `/home/fred9303/.hermes/libs`로 연결된 심볼릭 링크이다.
- 두 경로 중 한쪽만 수정해도 런타임 로드 결과는 같다.
- `import bot.libs.analysis.technical.telegram_formatter`와 `import libs.analysis.technical.telegram_formatter`는 같은 파일을 가리킨다.
- 경로 불일치 문제를 해결할 때는 심링크 구조를 먼저 확인한 뒤, 실제 로드된 `__file__`로 검증한다.

## 크론 Python 경로/환경 이슈
- 크론은 최소 환경으로 실행되므로, 사용자 site-packages(`~/.local/lib/python3.x/site-packages/`)가 `PYTHONPATH`에 없을 수 있다.
- 스크립트를 수동으로 실행하면 정상인데 cron에서 `ModuleNotFoundError` 또는 `fe_sendauth: no password supplied` 같은 오류가 발생하면, 먼저 Python 경로를 의심하라.
- 특히 `psycopg2` 등 사용자 설치 패키지는 시스템 Python의 기본 경로에 없다.
- **triple check 순서**:
  1. cron 실패 로그에서 `ModuleNotFoundError` 또는 DB 인증 오류 확인.
  2. 수동 실행과 cron 실행의 Python interpreter가 같은지 확인: `which python3` vs cron 환경.
  3. `~/.local/lib/python3.x/site-packages/`에 필요한 패키지가 있는지 확인.
- **fix**:
  - cron job 설정에 `PYTHONPATH=/home/fred9303/.local/lib/python3.14/site-packages` 환경변수를 추가하거나,
  - 스크립트 상단에 `sys.path.insert(0, '/home/fred9303/.local/lib/python3.14/site-packages')`를 추가한다.
- **검증**: cron과 동일한 명령을 터미널에서 `env -i HOME=/home/fred9303 PATH=/usr/bin:/bin PYTHONPATH=/home/fred9303/.local/lib/python3.14/site-packages python3 <스크립트>` 형태로 모의 실행해본다.

## voice_briefing.py 드리프트 방지 패턴 (2026-09-18)
- root(`/home/fred9303/.hermes/scripts/investment/voice_briefing.py`)와 profile-local(`/home/fred9303/.hermes/profiles/jiwoo_investing_bot/scripts/voice_briefing.py`)이 별도로 발전하면 드리프트가 발생한다.
- **근본 교정**: profile-local을 삭제하고 root를 가리키는 symlink로 통일한다.
  ```bash
  cp root/voice_briefing.py profile-local/
  rm profile-local/voice_briefing.py
  ln -s /home/fred9303/.hermes/scripts/investment/voice_briefing.py /home/fred9303/.hermes/profiles/jiwoo_investing_bot/scripts/voice_briefing.py
  ```
- **검증**: `diff root/profile-local` 결과가 IDENTICAL인지, `readlink profile-local`이 root를 가리키는지 확인.
- **주의**: `cron_wrapper.sh`의 `find_script`는 `profiles/<profile>/scripts/`를 먼저 검색하므로, 심링크가 깨지면 cron에서 파일을 못 찾는다. 심링크 대상이 반드시 존재하는 실제 파일이어야 한다.
- **TTL**: 30일마다 `diff`로 드리프트 여부를 자동 검증하는 cron을 추가 고려.

## TTS 폴백 체인 표준화 (2026-09-18)
- `voice_briefing.py`와 `voice_delivery.py`에서 TTS 폴백 로직이 중복된다.
- **공통 유틸리티**: `scripts/tts/voice_tts_utils.py`에 `generate_voice()` 함수를 만들어 두 스크립트에서 공유한다.
- 폴백 순서: `edge_tts` → `gTTS` → `espeak`
- **속도 클램핑**: `generate_voice(speed=...)` 내부에서 `max(0.5, min(2.0, speed))`로 범위 [0.5, 2.0]을 강제한다.
- **rate 파라미터**: edge_tts는 반드시 `+0%`, `-20%`, `+50%` 부호 형식. `"100%"`(부호 없음)은 `Invalid rate` 에러.
- 검증: `TTS_SPEED=2.0 python3 voice_tts_utils.py --test`

## voice_briefing.py 드리프트 방지 — symlink 통일 (2026-09-18)
- root(`/home/fred9303/.hermes/scripts/investment/voice_briefing.py`)와 profile-local(`/home/fred9303/.hermes/profiles/jiwoo_investing_bot/scripts/voice_briefing.py`)이 별도로 발전하면 TTS 설정 불일치로 음성 실패가 반복된다.
- **근본 교정**: profile-local을 삭제하고 root를 가리키는 symlink로 통일한다.
  ```bash
  cp root/voice_briefing.py profile-local/
  rm profile-local/voice_briefing.py
  ln -s /home/fred9303/.hermes/scripts/investment/voice_briefing.py /home/fred9303/.hermes/profiles/jiwoo_investing_bot/scripts/voice_briefing.py
  ```
- **검증**: `diff root/profile-local` 결과가 IDENTICAL인지, `readlink profile-local`이 root를 가리키는지 확인.
- **주의**: `cron_wrapper.sh`의 `find_script`는 `profiles/<profile>/scripts/`를 먼저 검색하므로, 심링크가 깨지면 cron에서 파일을 못 찾는다. 심링크 대상이 반드시 존재하는 실제 파일이어야 한다.
- **TTL**: 30일마다 `diff`로 드리프트 여부를 자동 검증하는 cron을 추가 고려.

## jobs.json script 경로 정규화 규칙 (2026-09-19)
- `jobs.json`의 `script` 필드는 **항상 basename만** 사용한다. 절대 경로나 `python3 /path --args` 형태 금지.
- `scripts/` 접두사도 제거: `scripts/telegram_health_check.sh` → `telegram_health_check.sh`
- `python3 /path/to/script.py --args` → `script.py` (인자는 별도 필드나 workdir에서 처리)
- **경로 탐색 순서** (`session_start_verify.py` 기준):
  1. `HERMES/scripts/<basename>` — 글로벌 scripts
  2. `HERMES/governance/scripts/<basename>` — governance scripts
  3. `HERMES/profiles/<profile>/scripts/<basename>` — profile-local scripts
- **session_start_verify.py 경로 정규화 버그 수정 (2026-09-19)**: 기존 코드가 `Path(script).name`으로부터 basename만 추출하여 `chart/watch_checker.py` 같은 하위 디렉터리 경로를 `watch_checker.py`로 잘라서 탐색. 이로 인해 `phantom_cron: FAIL`이 잘못 보고됨. 수정한 코드는 `HERMES/scripts/<script>`로 전체 상대 경로를 그대로 탐색.
- **검증**: `session_start_verify.py` 실행 후 `phantom_cron: PASS` + 실제 크론 `last_status=ok` 확인.

## voice_briefing.py 드리프트 방지 — symlink 통일 (2026-09-18)
- root(`/home/fred9303/.hermes/scripts/investment/voice_briefing.py`)와 profile-local(`/home/fred9303/.hermes/profiles/jiwoo_investing_bot/scripts/voice_briefing.py`)이 별도로 발전하면 TTS 설정 불일치로 음성 실패가 반복된다.
- **근본 교정**: profile-local을 삭제하고 root를 가리키는 symlink로 통일한다.
  ```bash
  cp root/voice_briefing.py profile-local/
  rm profile-local/voice_briefing.py
  ln -s /home/fred9303/.hermes/scripts/investment/voice_briefing.py /home/fred9303/.hermes/profiles/jiwoo_investing_bot/scripts/voice_briefing.py
  ```
- **검증**: `diff root/profile-local` 결과가 IDENTICAL인지, `readlink profile-local`이 root를 가리키는지 확인.
- **주의**: `cron_wrapper.sh`의 `find_script`는 `profiles/<profile>/scripts/`를 먼저 검색하므로, 심링크가 깨지면 cron에서 파일을 못 찾는다. 심링크 대상이 반드시 존재하는 실제 파일이어야 한다.
- **TTL**: 30일마다 `diff`로 드리프트 여부를 자동 검증하는 cron을 추가 고려.

## stock_technical_report_engine.py 모듈화 (2026-09-18)
- 3000라인 단일 파일을 `engine/` 패키지로 분리 준비.
- **패키지 구조**:
  - `engine/data_fetcher.py` — 데이터 수집 (fetch_multi_tf_data)
  - `engine/analysis_runner.py` — 기술 분석 실행 (run_multi_tf_analysis)
  - `engine/chart_renderer.py` — 차트 PNG 생성 (render_weekly/daily/4h/monthly_chart)
  - `engine/pdf_generator.py` — PDF 리포트 생성 (generate_multi_tf_report_pdf)
  - `engine/engine.py` — 메인 오케스트레이터 (orchestrate)
- 기존 `stock_technical_report_engine.py`는 `engine.engine.orchestrate()` 호출로 전환.
- 실제 함수 이관은 플레이스홀더에서 시작, 다음 세션에 본 이관 완료.

## 크론 구조 5년 유지보수 체크리스트
- [ ] 모든 크론 `notify_on`이 `failure`로 명시되어 있는가?
- [ ] LLM 호출 크론의 간격이 6h 이상인가?
- [ ] 수동 실행 전용 크론은 `schedule: {}`인가?
- [ ] **크론 수정 시 Hermes 크론과 시스템 crontab 양쪽을 확인했는가?**
- [ ] `cronjob` 도구 실패 시 JSON 직접 편집 경로가 문서화되어 있는가?
- [ ] provider drift 정리 시 `resources/cron/jobs.json`과 모든 `profiles/*/cron/jobs.json`을 전수 확인했는가?
- [ ] snapshot 필드(`model_snapshot`, `provider_snapshot`)도 함께 갱신했는가?
- [ ] Error Sentinel 경보 시 `lines_scanned` 확인 → 0이면 로그 회전 허위 양성 가능성 검토
- [ ] 백업/타이머 서비스 "실패" 보고 시 `systemctl status`로 실제 타이머 상태 먼저 확인
- [ ] **voice_briefing.py 드리프트 방지 symlink 정상인가?** (2026-09-18 추가)
- [ ] **TTS 폴백 체인 voice_tts_utils.py 적용되었는가?** (2026-09-18 추가)
- [ ] **error_sentinel auto-heal 연동 검증됐는가?** (2026-11-17 추가) — 30분 주기 크론으로 실행되는 sentinel이 failed unit 자동 복구 시도 후 감사 로그 기록하는지 확인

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

## TTS rate 파라미터 형식 주의 (edge_tts)
- `edge_tts.Communicate`의 `rate` 파라미터는 **부호 필수** 형식: `+0%`, `-20%`, `+50%` 등
- 잘못된 예: `"100%"` → `Invalid rate` 에러 발생
- 올바른 변환 공식: `rate=f"{(TTS_SPEED - 1.0) * 100:+.0f}%"`
  - `TTS_SPEED=1.0` → `+0%` (정상 속도)
  - `TTS_SPEED=0.8` → `-20%` (느림)
  - `TTS_SPEED=1.2` → `+20%` (빠름)
- 스크립트 수정 후 반드시 `--test` 또는 `--dry_run`으로 실제 음성 파일 생성 확인
- **TTS_SPEED 범위 클램핑 필수**: `TTS_SPEED > 2.0`이면 `(TTS_SPEED - 1.0) * 100`이 `+100%`를 초과하여 edge_tts가 `Invalid rate` 오류를 발생시킨다. `voice_briefing.py`의 `_tts()` 함수에서 `speed = max(0.5, min(2.0, TTS_SPEED))`를 적용하여 범위 [0.5, 2.0]을 강제한다.
- **모든 voice_briefing.py 버전에 동일 적용**: hermes root(`/home/fred9303/.hermes/scripts/investment/voice_briefing.py`)와 profile-local(`/home/fred9303/.hermes/profiles/jiwoo_investing_bot/scripts/voice_briefing.py`) 둘 다 적용됨.
- **voice_delivery.py도 동일**: `/home/fred9303/.hermes/scripts/chart/voice_delivery.py`에 클램핑 적용됨.
- **TTS 폴백**: `scripts/tts/voice_tts_utils.py`에 `generate_voice()`로 중앙화. edge_tts → gTTS → espeak 폴백.
- **드리프트 방지**: profile-local은 root의 symlink로 통일. `diff root/profile-local` → IDENTICAL, `readlink profile-local` → root 경로 확인.
