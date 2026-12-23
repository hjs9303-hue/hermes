# Cron Lifecycle Classification Pattern

Cron jobs를 정적 목록이 아니라 생애주기 관리 객체로 운영하는 표준.

## 상태 모델

- ACTIVE
- BROKEN
- RESTORE_CANDIDATE
- ARCHIVE_CANDIDATE

## jobs.json 필드

- lifecycle_status
- lifecycle_reason
- lifecycle_review_date

## 분류 규칙

- script empty → ARCHIVE_CANDIDATE
- last_status error → BROKEN
- last_status ok → ACTIVE
- last_status None → RESTORE_CANDIDATE

## Health Score 연동

Cron Reliability 점수는 lifecycle_status 비율로 계산한다.

## 백업

변경 전 jobs.json.bak 생성.