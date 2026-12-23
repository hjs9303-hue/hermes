# Skill Registry Change Safety

Session-derived additions for `hermes-structure-stewardship`.

## Skills Distribution SSOT

- Canonical: `~/.hermes/skills/`
- Profile-local: `~/.hermes/profiles/<profile>/skills/`
- Policy: profile-local은 런타임 mirror이다. 표준 수정이 profile-local에 자동 반영되지 않는다. 모든 품질 검사는 SSOT 기준으로 실행한다.
- Future: global SSOT → symlink → profile-local 구조로 전환 검토. 지금은 실파일 복사본이므로 드리프트 발생 가능성이 있다.

## Architecture Freeze

건드리면 안 되는 연결:
- 스킬 metadata field 이름: `name`, `metadata_version`, `index_description`, `trigger`, `description`
- 표준 path: `~/.hermes/skills/`
- `.usage.json` 위치: `~/.hermes/skills/.usage.json`
- `tools.skill_usage` 주요 API 시그니처

허용:
- 필드 값 보강: `trigger` 키워드 추가, `index_description` 문장 개선
- 신규 검증 스크립트 추가
- profile-local 심링크 전환

## Change Safety Flow

모든 L2 이상 변경은 다음을 통과한다:
1. 변경 요청 문서화
2. Pre-change Snapshot
3. 변경 실행 (작은 단위)
4. Post-change Verification
5. Evidence 저장

Tools:
- `snapshot_then_patch.py` — snapshot + post_check + 자동 롤백
- `golden_skill_test.py` — 대표 스킬 기준선 diff
- `change_impact.py` — 변경 영향 분석
- `skill_change_lock.py` — advisory write lock
- `path_guard.py` — profile-local vs global 경로 검증
