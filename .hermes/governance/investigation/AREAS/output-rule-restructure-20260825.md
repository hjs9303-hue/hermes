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
조사결론: "HERMES_LANGUAGE_RULES.md 단일 정본화 완료. 영어 19개 한국어 대체."
확정내용: ['단일 정본: HERMES_LANGUAGE_RULES.md', '런타임 자동생성 검증']
미확인내용: []
조사방법: "파일 비교, source_hash 검증"
재조사범위: 출력 규칙 변경 시
재조사필요성: 불필요
---


# output-rule-restructure-20260825

## 상태
완료

## 범위
- governance/RULE/HERMES_LANGUAGE_RULES.md 단일 정본화
- zero-risk 영어 19개 한국어 대체
- runtime 자동생성 스크립트 검증
- test_coding_prompt_preserves_legacy_workspace_order 복구
- source_hash 자동 동기화 스크립트 생성

## 정본 해시
45c7d5b9d305ea3328019c7a6f5af4944ca2ef552fe7c8d3b4830525be3d3f4f

## 결과
- 10/10 pytest 통과
- 런타임 재생성 정상
- 스킬 source_hash 동기화 완료
- output-rule-survey 스킬 신규 생성