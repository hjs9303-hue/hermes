# Bulk Replace with Lifecycle Pattern

개별 수정이 아니라 전체 inventory를 lifecycle 상태 머신으로 일괄 전환하는 패턴.

## 적용 조건
- 동일 문제가 2회 이상 반복될 때
- 개별 수정해도 다시 발생할 때
- root cause가 "개별 요소 오류"가 아니라 "관리 프로세스 부재"일 때

## 실행 순서
1. inventory-first: 전체 목록 조사 후 분류
2. 상태 머신 기반 lifecycle 적용
3. evidence-backed decision: 분류 전/후 증거 저장
4. backup before bulk action: 일괄 분류 전 백업 생성

## 예시: Cron jobs.json
- 개별 수정: broken job 17개 일일이 고치기 → 다시 누적됨
- 메타 분석: jobs.json을 목록이 아니라 생애주기 관리 객체로 전환
- 결과: BROKEN 17 → 0, Health Score 35→76

## 핵심 규칙
- 단일 관측으로 상태 확정 금지
- inventory-first 원칙: 일부만 수정하는 부분 적용은 stale entry를 남김
- 상태 전환은 evidence 파일로 기록
- archive-only: 삭제 대신 상태 전환
