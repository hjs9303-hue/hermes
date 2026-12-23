---
name: ast-bug-scan
description: N100 전팀 공용 0토큰 14패턴 AST 코드 검사기. 파이썬 수정·완료 보고 전에 실행해 잠복 버그(문법·sys.path·죽은 경로·bare except·중복 def·가변 기본값·timeout 누락·IO 예외 삼킴·폴더 glob 큐 오집계·LOAD_MAX<15·선형 seen.values 스캔·평문 비밀값)를 사전 차단한다.
---

# ast-bug-scan (전팀 공용 표준 · 16대 패턴)

## 실행 명령
- 전체 스캔: `python3 ~/.hermes/scripts/ast_bug_scan.py`
- JSON 출력: `python3 ~/.hermes/scripts/ast_bug_scan.py --json`
- 단일 파일 게이트: `python3 ~/.hermes/scripts/ast_bug_scan.py <수정파일.py>`

## 16대 탐지 패턴
1~9) `syntax_error` · `libs_no_syspath` · `dead_board_path` · `bare_except_pass` · `duplicate_top_def` · `mutable_default_arg` · `requests_no_timeout` · `subprocess_no_timeout` · `sqlite_no_timeout`
10) `silent_except_io` — `sqlite3`/`queue.db`/`open`이 든 `try`에서 `except ...: pass`로 조용히 실패 숨김
11) `dead_nas_glob_board` — `queue.db` 대신 폴더 `glob("*.md")`로 티켓 수를 세는 오집계
12) `load_max_below_15` — 옛 기준선 `LOAD_MAX`/`LOAD_HARD_MAX < 15.0` 하드코딩
13) `linear_seen_values` — `in seen.values()` 대용량 O(N) 선형 스캔
14) `plain_secret_literal` — 평문 API/토큰 리터럴 노출 차단(파일:줄만 출력, 값 비노출)
15) `quota_lock_over_4h` — 한도 잠금 4시간(14400초) 상한 위반(자정 24:00 장기 잠금 회귀 차단)
16) `empty_agent_unhandled` — `EMPTY_AGENT` 빈 응답 미처리/방치 탐지
