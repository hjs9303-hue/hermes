# Routing Registry Separation

> 2026-08-07 audit finding

## Problem

`governance/registry/runtime_registry.yaml`은 injection/budget용 정본이다.
그런데 routing/lifecycle 역할도 같은 파일에 넣으면 역할 혼란과 duplicate candidate가 된다.

또 `runtime/registry/runtime_registry.yaml`을 새로 만들려다가
이미 같은 이름의 canonical 파일이 `governance/registry/runtime_registry.yaml`로 존재하는 것을 모르고
중복 생성하는 실수가 반복될 수 있다.

## Rule

- routing/lifecycle 정본은 `runtime/registry/runtime_registry.yaml`로 분리한다.
- injection/budget 정본은 `governance/registry/runtime_registry.yaml`로 유지한다.
- supervisor_bot/config.yaml의 `gateway.profile_routes`는 호환성 fallback으로 유지한다.
- 생성 전 SSOT_REGISTRY.yaml에 routing registry로 등록한다.
- 역할이 다른 정본이 이미 존재하면 중복 생성하지 말고 역할만 분리 문서화한다.

## Verification

- `runtime/registry/runtime_registry.yaml` YAML parse OK
- `runtime/registry/` 디렉터리에 runtime_registry 관련 파일은 1개만 존재
- `governance/registry/runtime_registry.yaml` 존재 및 크기 0 초과
- supervisor_bot/config.yaml profile_routes 보존
- routing profile count == 6, lifecycle units count == 6
