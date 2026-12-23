# SSOT Drift Observer 설계 노트

## 문제
- SSOT Registry 정본은 `/home/fred9303/.hermes/runtime/registry/SSOT_REGISTRY.yaml`.
- profile-local 심링크가 깨지거나, canonical 경로가 drift해도 감시하는 시스템이 없었음.

## 해결
- 3가지 검사: broken symlink, canonical mismatch, orphaned deprecated directory.
- 자동 복구하지 않고 보고만.
- 결과를 `governance/observer/`와 `runtime/verification/` 양쪽에 저장.

## 검증 결과
- 현재 PASS: 심링크 정상, mismatch 없음, deprecated directory 없음.
