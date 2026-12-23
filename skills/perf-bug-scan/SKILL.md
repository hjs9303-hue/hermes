---
name: perf-bug-scan
description: N100 전팀 공용 0토큰 성능·부하 검사기(load 과부하, 대용량 /exec 전송, 100MB+ 비대 로그·캐시, 7일+ 미사용 tmp_* 정리 후보, 느린 SQLite/API 응답 탐지).
---

# perf-bug-scan (전팀 공용 표준 · 성능·부하 5종)

## 실행 명령
- 빠른 점검: `python3 ~/.hermes/scripts/perf_bug_scan.py`
- JSON 출력: `python3 ~/.hermes/scripts/perf_bug_scan.py --json`

## 탐지 패턴
1) `sustained_high_load` — `load` 과부하 지속(`load5 >= 15.0`)
2) `large_file_exec_transfer` — 대용량(50MB+) 파일 `/exec` 전송 시도(대신 `rclone` 직결 권장)
3) `bloated_log_or_cache_100mb` — 100MB 이상 비대 로그·캐시 파일 탐지 및 로테이션/아카이브 제안
4) `stale_tmp_7d` — `~/.hermes/tmp_*` 7일 이상 미사용 정리 후보 추출(삭제 없음)
5) `slow_sqlite_or_api` — 느린 SQLite/API 응답(`>=500ms`) 및 잠금 감시
