---
name: ticket-bug-scan
description: N100 전팀 공용 0토큰 티켓·큐 위생 검사기(1초 이내). 기완료 ID/제목 중복 아카이브, 동일 target_file·유사 제목 병합 후보 탐지, 선행대기 완료 시 대기 자동 승격, frontmatter 필수 필드 및 intake_sig 정합성 검사·복구를 수행한다.
---

# ticket-bug-scan (전팀 공용 표준 · 0토큰 티켓 위생)

## 실행 명령
- 빠른 점검(읽기 전용): `python3 ~/.hermes/scripts/ticket_bug_scan.py`
- JSON 출력(1초 이내): `python3 ~/.hermes/scripts/ticket_bug_scan.py --json`
- 자동 정리 적용(`delete=0`, 아카이브 이동·승격·서명 복구): `python3 ~/.hermes/scripts/ticket_bug_scan.py --apply`
- 적용 + JSON 출력: `python3 ~/.hermes/scripts/ticket_bug_scan.py --apply --json`

## 10대 점검 항목 (기존 5종 + 실전 5종)
1) `done_dup` — `대기`/`보류` 티켓 중 `queue.db` 기준 이미 `완료`된 ID 또는 제목과 중복인 건(`--apply` 시 `보류_중복정리/`로 이동, 삭제 0건)
2) `nested_archive` — `보류/_아카이브`, `보류/아카이브`에 남아 보류 건수를 부풀리는 잔여 파일(`--apply` 시 `아카이브/보류_정리/`로 이동)
3) `merge_candidates` — 활성(`대기`/`보류`) 티켓 중 동일 `target_file` 또는 유사 제목(토큰 겹침 ≥ 75%) 병합 후보
4) `prereq_unblock` — `보류/선행대기` 등 선행 티켓(`depends_on` / `선행 미완료`)이 이미 `완료`된 건(`--apply` 시 `대기/`로 자동 승격)
5) `fm_issues` / `missing_intake_sig` / `intake_bypass_quarantine` — 필수 frontmatter(`id`, `title`, `status`) 누락, `INTAKE_GUARD_V1` 서명 누락 및 `보류/입구우회` 격리 건
6) `advisory_only_misassigned` — 자문 전용(`gemini_agent`·`gemini_web`) 오배정 탐지
7) `hold_ready_mismatch` — `보류/` 내 `ready: true` 상태 불일치 탐지
8) `legacy_blocked_by_stuck` — 구형 `blocked_by` 필드로 인한 선행 고착 탐지
9) `broken_verify_cmd_escape` — 깨진 이스케이프(`\"` 등 따옴표 불일치) `verify_cmd` 무한 재선점 차단
10) `missing_team_relay_memo` — 인수인계 티켓 내 `## 팀 릴레이 메모` 누락 탐지
