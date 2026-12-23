# Routing Registry Ownership Transfer

supervisor_bot/config.yaml의 routing authority를
runtime/registry/runtime_registry.yaml로 이전할 때 사용한다.

## 원칙

- routing/lifecycle 정본: runtime/registry/runtime_registry.yaml
- injection/budget 정본: governance/registry/runtime_registry.yaml
- supervisor_bot/config.yaml: 호환성 fallback
- 새 경로 create 전 uniqueness 검증 필수

## 순서

1. governance/registry/runtime_registry.yaml 역할 주석 추가
2. runtime/registry/runtime_registry.yaml routing/lifecycle section 생성
3. SSOT_REGISTRY.yaml routing_builder entry를 CONCEPT_ONLY → active registry로 전환
4. SESSION_RESUME.md/ARCHITECTURE_3TIER.md 업데이트
5. sync_systemd_units.sh 생성/검증
6. systemd overlay unit 템플릿 생성, enable/start는 사용자 확인 후
7. profile-local duplicate는 archive 이동, 심링크 금지

## overlay-first 실행

- enable/start/런타임 코드 직접 수정 금지
- overlay 스크립트/unit 템플릿/문서화로 제한
- canary 적용 후 사용자 확인이 필요하면 코드 연결
