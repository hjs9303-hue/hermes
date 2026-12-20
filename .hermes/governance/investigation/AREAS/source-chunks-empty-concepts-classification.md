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

# source_chunks 비어있는 concept 분류·교정 기준

> `source_type` 미기재 문제 해결 이후, 잔여 WARN인 `source_chunks` 비어있는 concept의 분류와 교정 기준을 문서화한다.
> 5년 유지보수 가능한 구조를 위해, 상태별로 자동 분류 기준을 두고 불필요 데이터는 정리, 필요한 데이터는 보강한다.

## 1. 현재 상태
- 전체 concepts: 7,070건
- `source_chunks` 비어있는 concept: 90건
- 이 중 `investment | asset` 21건, `investment_knowledge | concept` 77건, 그 외 12건

## 2. 분류 기준

### 2.1 제외 대상 (원문 없어도 허용)
- `domain='test'`: 테스트 데이터
- `current_status='보류'` 또는 `current_status='폐기'`: 검증/사용 중지 컨셉트
- `judgment_element`: 판단 규칙 자체는 원문보다 evidence로 검증되므로, evidence가 있으면 허용
- `judgment_session` 중 `current_status='result_revealed'`: 결과만 있으면 원문 없이도 운영 가능
- 자동 생성 asset 컨셉트 중 `evidence`가 있고 `current_status`가 정상이면 허용

### 2.2 보강 대상 (원문 연결 필요)
- `youtube | educational_material`: 유튜브 원문/자막 연결 필요
- `investment | pattern_candidate`: 패턴 후보는 원문 없으면 검증 불가 → 보류 또는 원문 보강
- `investment_knowledge | concept`: 투자 지식 컨셉트는 원문 필수 → 원문 보강 또는 삭제
- `investment | asset` 중 `current_status`가 비어 있거나 `운영`이지만 원문이 없는 경우: 자산 뉴스/차트 원문 연결 필요

### 2.3 삭제 대상
- `CON-abs-*`, `CON-acc-*`, `CON-NONEXISTENT-*`: 추상 컨셉트 또는 테스트 더미
- `current_status='폐기'` 또는 `current_status='보류'`
- 생성일이 2026-08-21 이전이고 source_chunks가 비어 있으며 evidence도 비어 있는 컨셉트

## 3. 자동 분류 쿼리

```sql
-- 1. 제외 대상 카운트
SELECT COUNT(*) FROM concepts
WHERE jsonb_array_length(source_chunks) = 0
  AND (
    domain = 'test'
    OR current_status IN ('보류', '폐기')
    OR (type = 'judgment_element' AND jsonb_array_length(evidence) > 0)
    OR (type = 'judgment_session' AND current_status = 'result_revealed')
  );

-- 2. 보강 대상
SELECT COUNT(*) FROM concepts
WHERE jsonb_array_length(source_chunks) = 0
  AND (
    (domain = 'youtube' AND type = 'educational_material')
    OR (type = 'pattern_candidate')
    OR (domain = 'investment_knowledge' AND type = 'concept')
    OR (type = 'asset' AND (current_status IS NULL OR current_status = '' OR current_status = '운영'))
  );

-- 3. 삭제 대상
SELECT COUNT(*) FROM concepts
WHERE jsonb_array_length(source_chunks) = 0
  AND (
    concept_id ILIKE 'CON-abs-%'
    OR concept_id ILIKE 'CON-acc-%'
    OR concept_id ILIKE 'CON-NONEXISTENT-%'
    OR current_status IN ('폐기', '보류')
    OR (created_at < '2026-08-21' AND jsonb_array_length(evidence) = 0)
  );
```

## 4. 교정 계획
1. `meta-loop-minimal.service` 측정 로직에 예외 기준 반영
2. 보강 대상은 각 파이프라인에서 원문 재수집 후 source_chunks 채움
3. 삭제 대상은 안전 삭제 절차 후 정리
4. 완료 후 `source_chunks` 비어있는 concept이 0이 되도록 유지
