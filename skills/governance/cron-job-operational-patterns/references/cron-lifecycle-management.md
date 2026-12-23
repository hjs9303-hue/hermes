# Cron Lifecycle Management Reference

## 상태 머신

```
PROPOSED
   ↓
ACTIVE
   ↓
WARNING
   ↓
BROKEN
   ↓
RESTORE_CANDIDATE
   ↓
ARCHIVE
```

## 상태 전환 조건

| 전환 | 조건 |
|------|------|
| ACTIVE → WARNING | 연속 실패 3회 |
| WARNING → BROKEN | 실패 7회 |
| BROKEN → RESTORE_CANDIDATE | 대체 경로 발견 |
| BROKEN → ARCHIVE | 30일 미사용 |
| RESTORE_CANDIDATE → ACTIVE | 실행 성공 |

## 분류 기준

- ACTIVE: `last_status == ok`
- BROKEN: `last_status == error` 또는 script empty
- RESTORE_CANDIDATE: `last_status == None`, 조사 필요
- ARCHIVE_CANDIDATE: script empty, 30일 관찰 후 아카이브

## jobs.json 필드

각 job에 다음 필드를 추가한다:
- `lifecycle_status`: ACTIVE, BROKEN, RESTORE_CANDIDATE, ARCHIVE_CANDIDATE
- `lifecycle_reason`: 상태 변경 이유
- `lifecycle_review_date`: 다음 검토일

## Health Score 연동

Cron Reliability 점수는 `lifecycle_status` 기반으로 계산한다:
- BROKEN 비율 50% 감점
- RESTORE_CANDIDATE 30% 감점
- ARCHIVE_CANDIDATE 0.5점/개 감점
- 직접 실행 오류 3점/개 감점

## 분류 예시

- ACTIVE: 22개
- BROKEN: 4개 (error 상태 10개 중 실제 운영 영향 있는 것)
- RESTORE_CANDIDATE: 6개
- ARCHIVE_CANDIDATE: 13개 (script empty)
