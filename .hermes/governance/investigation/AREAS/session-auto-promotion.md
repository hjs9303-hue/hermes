---
유형: area
상태: 확정
검증상태: 검증완료
마지막검증일: 2026-09-01
재검증조건: []
다음행동: ""
근거: []
영향: []
관련조사: []
관련의사결정: []
관련문제사건:
조사결론: "자동 승격 정책 확정. 기본 비활성화, 품질 게이트 70점 이상만 허용."
확정내용: ['AUTO_PROMOTION_ENABLED 정책', '품질 게이트 70점']
미확인내용: ['자동 라우팅 실제 호출 여부']
조사방법: "설정 파일, 코드 로직 분석"
재조사범위: 승격 정책 변경 시
재조사필요성: 불필요
---


# 세션 자동 승격 정책

## 상태: 확정
## 범위
- `session_harvest.py` 자동 승격 로직
- `knowledge_router.py` 자동 라우팅 로직
- `AUTO_PROMOTION_ENABLED` 환경변수 정책

## 설계 의도
세션 종료 findings 중에서 **품질이 높고 지식으로서 가치 있는 항목만** 자동으로 Knowledge Core에 승격시킨다.
자동 라우팅은 기본 비활성화되어 있으며, 사람이 명시적으로 활성화할 때만 동작한다.

## 품질 게이트
- 최소 품질점수: 70점
- 허용 타입: `decision`, `lesson`만 자동 승격
- 차단 타입: `incident`, `task`는 자동 승격하지 않음
- 일일 상한: 5개
- 중복 제거: `(source_section, message)` exact-duplicate guard

## 활성화 조건
환경변수 `AUTO_PROMOTION_ENABLED`가 `1`, `true`, `yes` 중 하나일 때만 동작한다.
기본값은 비활성화이다.

## 검증
- `python3 scripts/session_harvest.py ...` 실행 시 `[AUTO_PROMOTION]` 로그 확인
- `knowledge_router.py` 동일 파라미터로 라우팅 결과 확인
- `governance/knowledge/DECISION|LESSON`에 승격 파일 생성 확인