# Canonical Promotion Record

version_divergence 해소 시 사용하는 승격 기록 템플릿이다.

## 템플릿

```yaml
items:
  - file: <FILE.md>
    old_canonical:
      path: <ABSOLUTE_GLOBAL_PATH>
      hash: <SHA256>
    new_canonical_source:
      path: <ABSOLUTE_PROFILE_LOCAL_PATH>
      hash: <SHA256>
    reason: version_divergence_resolved
    change_type: korean_path_normalization | korean_link_normalization
    verification:
      content_change: false
      path_change: true
      runtime_impact: medium
      link_target_check_required: <bool>
      link_target: <LINK_TARGET_IF_ANY>
    promoted_at: YYYY-MM-DD
    promoted_by: cleanup_impact_inventory_phase_b
```

## 사용 시점

- `cleanup_impact_inventory.yaml`에서 `version_divergence` 대상이 확정된 후
- global canonical 업데이트 전
- `governance/evidence/ownership_diff/CANONICAL_PROMOTION-YYYYMMDD.yaml`에 저장

## 검증

- profile-local과 global canonical의 hash가 동일해야 한다.
- `session_start_verify.py` PASS 이후에 심링크 전환을 진행한다.
