# Intent Registry Samples

Date: 2026-08-06
Session: Phase 1 완료

## INTENT-20260806-001

event_log 디렉터리 표준 경로 정리.

```yaml
intent_id: INTENT-20260806-001
purpose: "event_log 디렉터리 표준 경로 정리"
affected:
  - 런타임/event_log/
  - 런타임/events/
expected_result:
  - event_log 내용을 events로 마이그레이션
  - event_log 디렉터리 제거
  - session_start_verify가 events 경로 참조하도록 수정
status: COMPLETED
created_at: "2026-08-06T00:00:00+09:00"
completed_at: "2026-08-06T00:00:00+09:00"
증거:
  - 런타임/증거/changes/INTENT-20260806-001.yaml
  - 런타임/events/.migration_note_20260806.md
```

## INTENT-20260806-002

event_log 표준 경로 드리프트 정리.

```yaml
intent_id: INTENT-20260806-002
purpose: "event_log 표준 경로 드리프트 정리"
affected:
  - 런타임/event_log/
  - 런타임/events/
  - 런타임/event_log/.사용 중지
expected_result:
  - 런타임/event_log를 표준로 선정
  - 런타임/events를 alias/symlink로 생성
  - registry에 표준 + alias 기록
  - .사용 중지 파일 내용을 실제 정책과 일치시킴
status: PENDING
created_at: "2026-08-06T00:00:00+09:00"
completed_at: null
증거:
  - 런타임/증거/changes/INTENT-20260806-002.yaml
  - 런타임/증거/검증/verify_event_log_표준_20260806.json
decision_trace:
  - 2026-08-06: 런타임/event_log/.사용 중지에서 "표준은 런타임/events" 확인
  - 2026-08-06: 실제 운영 경로는 런타임/event_log인 것 확인
  - 2026-08-06: 표준 드리프트 = Intent 없는 migration 패턴으로 판단
  - 2026-08-06: 운영 경로를 표준로 유지하고 events를 alias로 전환 결정
  - 2026-08-06: MIGRATION_FREEZE 하에서 Intent 기반으로 처리 예정
```

## MIGRATION_FREEZE-20260806

```yaml
id: MIGRATION-FREEZE-20260806
purpose: "Prevent uncontrolled structural migration"
status: ACTIVE
created_at: "2026-08-06T00:00:00+09:00"
rules:
  - no directory move without Intent ID
  - no 표준 change without 레지스트리 update
  - no 사용 중지 move without README
  - no cleanup that creates new assets
  - no profile-local skills/거버넌스/scripts creation without Intent
exemptions:
  - INTENT-20260806-001
  - INTENT-20260806-002
freeze_scope:
  - 런타임/ 디렉터리 구조 변경
  - profile-local skills/거버넌스/scripts 생성
  - 표준 경로 변경
  - 사용 중지/archive 이동
lift_conditions:
  - All registered Intents in this freeze are COMPLETED or CANCELLED
  - change_gate.py reports FREEZE_CLEAR
  - No new boundary violations for 24 hours
```
