# 2026-09-03 cron cross-profile edit + stale-error diagnosis

## investment_morning_briefing module 오류 실lesson
- `last_error`: `ModuleNotFoundError: No module named 'analysis.technical.portfolio_checker'`
- 실제 원인: 현재 `investment_morning_briefing.py` 파일에는 해당 import 문이 없었다. `last_error`는 이전 버전의 증상이 그대로 남아 있었음.
- 실제 장애: `libs.core.notification.send_message_safe` → `telebot` 패키지 누락
- 시스템 Python에 `pytelegrambotapi` 설치 후 직접 실행 성공: `브리핑 전송 완료`

## 교훈
1. `last_error`가 가리키는 모듈이 현재 코드에 실제 존재하는지 먼저 확인한다.
2. 크론 스크립트 오류의 원인은 `last_error` 메시지보다 현재 파일 상태가 정확하다.
3. 시스템 Python에 telebot 설치: `pip3 install pytelegrambotapi --break-system-packages`
4. `last_error` 수동 초기화: jobs.json의 해당 job `last_error=null`, `last_status=null` 설정

## cross-profile cron jobs.json 편집 패턴
- supervisor_bot에서 jiwoo_investing_bot의 `cron/jobs.json`을 수정할 때 `patch` 툴에 `cross_profile=True`를 반드시 전달한다.
- cross-profile write guard가 기본으로 차단한다.
- 수정 전 파일을 전체 읽은 뒤 patch를 적용한다.

## system Python 패키지 누락 패턴
- 크론이 system python3로 실행되는데 venv에만 패키지가 있는 경우 `ModuleNotFoundError`가 발생한다.
- `pip3 install <패키지> --break-system-packages`로 시스템 site-packages에 설치한다.
- 필요시 `cron_wrapper.sh`나 jobs.json 환경변수로 `PYTHONPATH`를 보강하는 대안도 있다.
