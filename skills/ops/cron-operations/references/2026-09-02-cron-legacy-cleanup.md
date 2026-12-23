# 2026-09-02 크론 레거시 정리

## 배경
- Hermes 크론이 systemd user timer로 전환된 후에도 시스템 crontab에 동일 스크립트가 잔존하는 경우가 있다.
- 잔재 cron이 실행되면 중복 분석·중복 전송이 발생하고, 디버깅 시 어느 경로가 실행 주체인지 혼란스럽다.
- 이 문서는 레거시 crontab 잔재를 systemd timer 체계로 완전히 정리한 사례를 기록한다.

## 확인된 잔재 스크립트
- `run_technical_outcome_tracker.py`
  - 시스템 crontab: `30 5 * * * cd /home/fred9303/.hermes && PYTHONPATH=/home/fred9303/.hermes /home/fred9303/.hermes/hermes-agent/.venv/bin/python3.11 scripts/run_technical_outcome_tracker.py`
  - 실제 systemd timer: `hermes-session-harvest@<profile>.timer` + 운영 스크립트
- `investment_watchdog.py`
  - 시스템 crontab: `0 9 * * 1-5 ...`
  - 실제 systemd timer: `hermes-signal-generator.timer`
- `investigation_freshness_check.py`
  - 시스템 crontab: `0 4 * * * ...`
  - 실제 systemd timer: `hermes-investigation-maintenance.timer`
- `canonical_change_detector.py`
  - 시스템 crontab: `55 3 * * * ...`
  - 실제 systemd timer: `hermes-investigation-maintenance.timer`

## 정리 순서
1. `crontab -l`로 현재 잔재 라인 확인.
2. 잔재 라인을 제거한 새 crontab 설치.
3. `systemctl --user list-timers`로 timer 활성 상태 재확인.
4. 잔재 스크립트 중 python interpreter가 하드코딩된 경우:
   - `python3.11` → `python3` generic으로 변경.
   - venv 스크립트는 `.venv/bin/python3` 사용을 기본으로 한다.

## 제공자 정상화 병행
- 잔재 정리와 함께 provider drift도 함께 정리한다.
- `provider=nvidia` + `base_url=https://integrate.api.nvidia.com/v1` 조합이 있으면:
  - `provider=nous`
  - `model=stepfun/step-3.7-flash:free`
  - `base_url=null`
- 대상 파일:
  - `/home/fred9303/.hermes/resources/cron/jobs.json`
  - `/home/fred9303/.hermes/profiles/*/cron/jobs.json`
- `model_snapshot`, `provider_snapshot`도 함께 갱신한다.

## 검증
- `crontab -l`에 대상 스크립트 라인이 없음.
- `systemctl --user list-timers`에서 해당 timer가 `enabled active` 상태.
- `cronjob action=list`에서 provider drift가 없음.
