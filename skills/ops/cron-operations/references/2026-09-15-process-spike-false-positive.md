# 프로세스 폭증 알람 오탐 패턴 (2026-09-15)

## 증상
- 알람: "중복 프로세스 폭증 (python: 11개 실행 중)"
- 실제로는 11개가 전혀 다른 서비스 (jiwoo_hermes_bot, hermes_gpt12_bot, jiwoo_investing_bot, hermes_gpt3_bot, hermes_gpt4_bot, supervisor_bot, dispatch_bot, hermes_codex_bot, hermes_antigravity_bot, pipeline_meta_loop, dashboard)

## 원인
`system_resource_monitor.py` `detect_process_spikes()`가 `ps` 출력 첫 단어를 키로 사용.
모든 게이트웨이 프로세스가 `/home/fred9303/.../bin/python`로 시작 → 키가 전부 `python`으로 통일 → 11개가 한 그룹 → 임계치 10 초과 알람.

## 수정
1. `system_resource_monitor.py` — 2단계 임계치: ≥20=실제 폭증, 10-19=주의 (알림만)
2. `detect_process_spikes()` 키 추출 개선: `.py`가 아니면 Path(first).name 대신 전체 cmd에서 스크립트명 추력 시도

## 검증
- ps 출력에서 python 프로세스 11개 모두 독립 서비스 확인
- 수정 후 임계치 ≥20이어야 알람 발생

## 교훈
- `ps -eo cmd`의 첫 단어는 경로이므로 명령어 식별자로 사용 불가
- Python 프로세스는 `sys.argv[0]` 또는 스크립트 경로로 그룹화해야 정확
- 모니터링 임계치는 "동일 서비스 중복"과 "다수 서비스共存"을 구분해야 함
