# Session Output Policy — 한국어 출력 규칙

> 사용자에게 보이는 모든 세션 정리/하베스트 출력은 한국어로 작성한다.
> 파일 경로, 시스템 ID, 스크립트 파일명은 그대로 둔다.

## 적용 범위

- `SESSION_RESUME.md` 표/라벨
- `session_harvest.py` stdout
- 세션 종료 정리 메시지
- 운영규칙/운영설명서/헌법 문서의 사용자-facing 라벨

## 한국어 매핑

| 영어 | 한국어 |
|------|--------|
| harvest_findings | 하베스트 결과 |
| events_appended | 이벤트 기록 |
| promoted_from_harvest | 승인후보 등록 |
| harvest_complete | 하베스트 완료 |
| harvested | 완료 |
| knowledge_promotion_candidate | 지식승인후보 |
| WAITING_REVIEW | 검토대기 |
| Calibration | 보정 |
| Golden Test | 검증테스트 |
| 결정 이력 | 결정기록 |
| Outcome | 결과기록 |
| Recovery Test | 복구 테스트 |
| Prevention Policy | 예방 정책 |
| 사용 중지 | 사용중단 |
| import 경로 | 가져오기 경로 |
| pending outcome | 미완료 결과 |
| WHAT/WHEN | 무엇을/언제 |
| HOW | 어떻게 |
| WHY | 왜 |

## 유지 항목

- 시스템 ID: `TRACE-001`, `PREV-OBS-001`, `TASK-PREV-001`
- 파일 경로: `거버넌스/RULE/HERMES_OPERATION_RULES.md`
- 스크립트 파일명: `change_gate.py`, `session_harvest.py`
- 코드 내부 키: `표준_path`, `trace_id`, `findings`

## 금지

- 운영/투자/리포트 공통: 영어 filler, 이모지, 특수문자 장식
- 시스템 ID를 설명문에서 한국어로 풀어쓰지 않는다. 괄호 병기는 허용.
- 파일 경로를 한국어로 번역하지 않는다.
