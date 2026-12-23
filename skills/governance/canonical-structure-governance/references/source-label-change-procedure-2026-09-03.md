# Source Label Change Procedure - Session Reference
> 2026-09-03 structural cleanup session. 코드의 source 라벨 변경 → DB 영향 탐지 → 마이그레이션 → 런타임 검증까지 한 절차로 고정.

## 허용집합 현재 상태
- 파일: `scripts/knowledge_base/save_to_5435.py::_CANONICAL_RELATION_SOURCES`
- 추가됨: `news_consumer_v2`, `telegram_chatexport`, `unknown_legacy`
- 정본 DB: 5435 `personalos` concepts + relations

## 이번 세션 마이그레이션 완료 항목
- `investment_pipeline_v1` → `nas_investment_chart_pipeline`
  - concepts 4,208건은 이미 0건, relations 1,235건 마이그레이션
- `news_consumer_v2` → canonical 추가
  - concepts 5,652건 → `news_consumer_v2`
- `chat_export` + `chat_export_case` → `telegram_chatexport`
  - concepts 2,200건, relations 1건
- `telegram_channel_01` → `telegram_chatexport`
  - concepts 59건, relations 16건
- `investment_decision_replay` → `investment_replay_v3`
  - concepts 11건
- `investment_experience_v1` → `investment_replay_v3`
  - concepts 66건
- `investment_replay_v1` → `investment_replay_v3`
  - relations 0건
- `investment_replay_v2` → `investment_replay_v3`
  - relations 0건
- `youtube_pipeline` → `youtube_knowledge_bridge`
  - relations 21건
- `youtube_pipeline_test` → `youtube_knowledge_bridge`
  - relations 1건 (test data)
- `batch-cross-input` → `batch_image_04_sample_v3`
  - relations 297건
- `investment_experience_migration` → `investment_replay_v3`
  - relations 202건
- `test` relations 1건 삭제
- `cross-input-verify` relations 3건 삭제
- NULL/empty source 165건 → `unknown_legacy`

## 보존 항목 (unknown_legacy)
- concepts 3건: telegram chart 분석 2건, test-e2e-1 1건
- relations 170건: 원천 미확인 데이터, 참조 무결성 유지

## 금지 사항
- 영향도 조사 없이 일괄 삭제하거나 임의로 합치지 않는다
- `unknown_legacy`는 삭제하지 않고 보존 (참조 관계 보호)
- `e2e-test`는 knowledge_objects에 참조되어 있으므로 삭제 불가 → `unknown_legacy`로 마이그레이션

## 자동화
- 스크립트: `scripts/knowledge_base/source_label_migration.py`
  - `detect_drift()`: non-canonical source 탐지
  - `migrate <old> <new> [--apply]`: 마이그레이션 실행
- 매월 1일 03:00: 런타임 구조 검증 cron
- 매월 1일 04:00: 격리 폐기 cron (`runtime/quarantine/` 30일 이상 파일 삭제)
