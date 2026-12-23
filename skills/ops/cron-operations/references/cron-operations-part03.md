# cron-operations — 상세 3/7

> 원본 SKILL.md(2026-12-21 분할, 삭제 0건)에서 옮긴 상세 본문입니다.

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

