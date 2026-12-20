유형: area
상태: 확정
검증상태: 미검증
마지막검증일: 2026-08-30
재검증조건: []
다음행동: ""
근거: []
영향: []
관련조사: []
관련의사결정: []
관련문제사건:

# Session Backlog Redesign 2026-08-25

## 상태: 확정
## 범위: SESSION_RESUME.md 220줄 → 22줄 현재 상태 대시보드 + governance/worklog/ 역할 분리
## 결정: governance/SESSION_RESUME.md 정본, profile-local은 심링크만 사용

### 구조
- governance/SESSION_RESUME.md: 현재 상태 포인터 (≤50줄)
- governance/worklog/tasks/{active,completed,paused}: 작업 단위
- governance/worklog/sessions/YYYY-MM-DD/: append-only 세션 기록
- governance/worklog/decisions/: 구조적 결정 (DEC- IDs)
- governance/worklog/reviews/: 교정/회고 (REV- IDs)

### 검증
- test_session_memory_injection.py PASS
- session_end_verify.py 새 구조 PASS
- session_harvest.py source=governance/SESSION_RESUME.md PASS
- extract_resume_point() 새 헤더 PASS

### 영향
- 세션 시작 시 컨텍스트 비용 90% 감소
- 5년 유지: 역할 분리 + ID 기반 추적 + 심링크 SSOT
