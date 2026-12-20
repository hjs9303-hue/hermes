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

# Infinite Buying Canonical Comparison & Live Order Engine

> V2.2/V3.0/V4.0 정본 대조와 공통 실전 주문 엔진 구현
> 상태: 정본 대조 완료, 공통 엔진 구현 완료, V2.2 테스트 17/17 통과

## 범위
- `/home/fred9303/.hermes/knowledge/infinite-buying/`

## 정본 대조 완료
- V2.2: 원문 PDF 직접 확인 + 정본 확정
- V3.0: 정본 문서 기반 확정
- V4.0: 정본 문서 기반 확정

## 공통 엔진 구현 완료
- `calculators/common-order-engine.py`: V22FormulaModule, V30FormulaModule, V40FormulaModule
- 런타임 검증 완료: V2.2/V3.0/V4.0 모두 정상 출력

## 남은 작업
- V4.0 T 계산 수정: 사건 가산식으로 변경 필요
- V3.0/V4.0 테스트 추가
- 스킬 참조 연결
- 원문 PDF 직접 확인 (V3.0/V4.0)

## 연결
- 정본: `knowledge/infinite-buying/canonical/`
- 계산: `knowledge/infinite-buying/calculators/`
- 스킬: `skills/investment/infinite-buying-methodology/`
