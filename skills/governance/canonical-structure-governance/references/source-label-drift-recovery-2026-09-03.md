# Source Label Drift Recovery — 2026-09-03 Session

## 문제
- DB 5435 `personalos` concepts + relations에 non-canonical source가 13개 존재
- 코드의 source 라벨 변경 시 DB 기존 데이터 정리 절차 부재
- 허용집합(`_CANONICAL_RELATION_SOURCES`)과 DB source 집합 불일치

## 해결
### 1. 영향도 조사
각 source별로 concepts/relations 개수, knowledge_objects 참조, 생성 코드 여부, 마지막 생성 시점 확인.

### 2. 5Why + 개별 결정
- **마이그레이션 완료**: `investment_pipeline_v1`, `news_consumer_v2`, `telegram_chatexport`, `investment_decision_replay`, `investment_experience_v1`, `investment_replay_v1`, `investment_replay_v2`, `telegram_channel_01`, `judgment_session_v1`
- **삭제**: `pattern_analysis` (concepts 3건, 참조 없음)
- **legacy 보존**: `e2e-test`, `investment_image_e2e` → `unknown_legacy`
- **unknown_legacy**: telegram chart analysis 2건 → `telegram_chatexport`, test-e2e-1 → `news_consumer_v2`

### 3. 구조 교정
- `_CANONICAL_RELATION_SOURCES`에 `news_consumer_v2`, `telegram_chatexport`, `unknown_legacy` 추가
- `source_label_migration.py` 스크립트 생성 (detect + migrate CLI)
- `source-label-change-procedure.md` 정책 문서 작성

### 4. 자동화
- 매월 구조 검증 cron 등록
- 매월 격리 폐기 cron 등록

## 검증 결과
- 런타임 구조 검증: 6/6 PASS
- non-canonical sources: 0
- orphaned relations: 0
- orphaned knowledge_objects: 0
- 활성 코드에서 old source 생성 경로: 0

## 교훈
- concepts source 변경 시 `jsonb_set`보다 `quality = quality || '{"source":"new_name"}'::jsonb` 패턴이 더 예측 가능
- relations source 변경은 단일 컬럼 업데이트로 안전
- NULL/empty source는 `unknown_legacy`로 통일 관리
