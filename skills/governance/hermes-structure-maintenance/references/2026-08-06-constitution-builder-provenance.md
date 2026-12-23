# 2026-08-06 Constitution Builder Provenance

보완: constitution 생성물에 provenance 메타데이터를 강화하고,
manifest로 생성 이력을 추적하는 구조로 개선.

## 변경 전
- constitution.md 헤더: `<!-- AUTO-GENERATED. DO NOT EDIT. Source: governance/constitution/*.md -->`
- manifest 없음

## 변경 후
- constitution.md 헤더에 다음 필드 추가:
  - Source
  - Builder
  - Generated
  - Source Hash
- build_manifest.json 생성:
  - source_hash
  - output_hash
  - generated_at
  - generator
  - version
  - build_hash
  - last_changed_module
  - change_type
  - status

## 검증
- VERIFY PASS: header + manifest + 6개 봇 constitution propagation

## 5년 유지성
- 생성 후 수정 감지 가능
- 오래된 생성물 식별 가능
- Builder 버전 추적 가능
