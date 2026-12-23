# Phase 1 Routing Verification — 2026-08-07

Use this checklist after any routing registry change.

Checks:
- runtime_registry.yaml parses as dict
- routing.profiles length == 6
- lifecycle.units length == 6
- policy.routing_authority == runtime/registry/runtime_registry.yaml
- compatibility.supervisor_config_route set
- SSOT_REGISTRY routing_builder.status == active
- SSOT_REGISTRY routing_builder.canonical_path points to runtime/registry/runtime_registry.yaml
- governance/registry/runtime_registry.yaml exists and is untouched
- supervisor_bot/config.yaml still contains profile_routes
- /tmp ad-hoc script removed after use

Notes:
- New canonical: runtime/registry/runtime_registry.yaml
- Budget/injection canonical: governance/registry/runtime_registry.yaml
- Fallback: supervisor_bot/config.yaml#gateway/profile_routes
