# profile-local cron workdir 패턴 (2026-09-03)

## 증거
- `jiwoo_investing_bot` 크론 잡 3개가 `Blocked: script path resolves outside the scripts directory` 오류로 `last_status=error` 발생.
- 해당 잡들의 `script`는 profile-local `scripts/` 내 심링크였고, canonical `/home/fred9303/.hermes/scripts/`를 가리켰다.
- `jobs.json`의 `workdir`가 `null`이어서 runner가 profile-local scripts 디렉터리 기준으로 경로 검증을 수행했고, 심링크 타겟이 canonical이라 `outside`로 판단한 것이 원인.
- `youtube_auto_processor`는 이미 `workdir: /home/fred9303/.hermes`가 설정되어 있었고 `last_status=ok`로 정상 작동 확인.

## 교정
- 3개 잡(`investment_watchdog`, `telegram_inbound_probe`, `5435-knowledge-quality-monitor`)에 `workdir` 추가.
- 결과: `last_status`는 아직 stale error 상태이나 다음 실행에서 정상化 예상.

## 규칙
- profile-local `scripts/` 심링크만으로는 부족하다.
- `Blocked: script path resolves outside` 발생 시:
  1. `jobs.json` 해당 job에 `workdir: /home/fred9303/.hermes` 추가.
  2. 심링크가 없으면 `/home/fred9303/.hermes/scripts/<script>`로 생성.
- `investment_watchdog.py`, `telegram_inbound_probe.sh`, `quality_check_5435.py` 등 모든 profile-local script에 적용.
