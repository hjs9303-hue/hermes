---
name: complaint-bug-scan
description: N100 전팀 공용 0토큰 불만함·락 검사기(공유/불만함/ 동일 사례 2회+ P1 자동 승격 감시, finalizing 600초 락 누락 감시).
---

# complaint-bug-scan (전팀 공용 표준 · 불만함 1종)

## 실행 명령
- 빠른 점검: `python3 ~/.hermes/scripts/complaint_bug_scan.py`
- JSON 출력: `python3 ~/.hermes/scripts/complaint_bug_scan.py --json`

## 탐지 패턴
1) `complaint_dup_p1_escalation` — `공유/불만함/` 동일 사례 2회 이상 누적 시 P1 자동 승격 대상 감시
2) `finalizing_600s_lock_missing` — `finalizing` 600초 락(`finalizing_leases.json` 및 `ENTRY4_FINALIZE_V1`) 누락·만료 감시
