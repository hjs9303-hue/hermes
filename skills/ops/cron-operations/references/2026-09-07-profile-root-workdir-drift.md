# profile-root workdir drift 패턴 (2026-09-07)

## 증거
- `jiwoo_investing_bot` 크론 잡 4개(`investment_morning_briefing`, `investment_watchdog`, `youtube_auto_processor`, `telegram inbound probe`)가 `Blocked: script path resolves outside the scripts directory` 오류 반복 발생.
- 원인: `jobs.json`의 `workdir`이 `/home/fred9303/.hermes/profiles/jiwoo_investing_bot`(프로필 루트) 또는 `/home/fred9303/.hermes`(상위 디렉터리)로 설정되어 있었고, `script: investment_morning_briefing.py` 같은 basename이 runner에 의해 `workdir/<script>`으로 재구성되어 `profiles/jiwoo_investing_bot/investment_morning_briefing.py` 경로가 되었기 때문이다.
- 이 경로는 `scripts/` 서브디렉터리가 아니므로 스크립트 경로 검증에서 `outside the scripts directory`로 차단됨.
- **`cronjob` 도구는 현재 프로필(supervisor_bot)의 크론만 관리한다.** `jiwoo_investing_bot` 프로필의 잡을 수정하려면 직접 `jobs.json`을 편집해야 한다.

## 교정
- `jobs.json`에서 `workdir`을 `/home/fred9303/.hermes/profiles/jiwoo_investing_bot/scripts`로 설정.
- `cronjob update workdir=<path>`가 현재 프로필이 아닌 경우 실패 → `jobs.json` 직접 편집 우회.
- 직접 편집 시 `cross_profile=True`를 `patch` 툴에 전달해야 함.
- 수정 후 `cronjob list`로 `last_error`가 초기화되고 다음 실행에서 정상 동작 확인.

## 규칙
- **`workdir`은 반드시 `scripts/` 서브디렉터리를 가리켜야 한다.** 프로필 루트(`.../jiwoo_investing_bot`)나 상위 디렉터리(`.../hermes`)로 설정하면 `Blocked: script path resolves outside` 오류 발생.
- `cronjob` 도구는 현재 세션 프로필의 크론만 조작 가능. cross-profile 수정은 `jobs.json` 직접 편집 + `cross_profile=True`.
- **스크립트 존재 여부 확인**: `workdir`을 수정하기 전에, 해당 `workdir/scripts/<script>`에 실제 파일이 존재하는지 확인한다.
- 수정 전 `jobs.json` 전체를 재읽어 다른 잡이 덮어쓸 내용을 잃지 않도록 한다.

## `cronjob` 도구 vs `jobs.json` 직접 편집

| 상황 | 방법 |
|------|------|
| 현재 프로필의 잡 수정 | `cronjob action=update job_id=<id> workdir=<path>` |
| cross-profile 잡 수정 | `jobs.json` 직접 편집 + `cross_profile=True` |
| `cronjob update`가 필드 클리어에 실패할 때 | `jobs.json` 직접 편집 |
| `cronjob update`가 `'str' object has no attribute 'get'` 오류 | `jobs.json` 직접 편집 + `repeat` 필드 dict인지 확인 |

## 참고
- [2026-09-03 profile-local cron workdir](references/2026-09-03-profile-local-cron-workdir.md) — `workdir: null` 패턴 (이전 버전)
- [2026-09-03 cross-profile edit](references/2026-09-03-cron-stale-error-crossprofile-edit.md) — cross-profile 편집 패턴
