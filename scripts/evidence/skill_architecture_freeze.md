# Hermes Skill Registry — Architecture Freeze

Date: 2026-08-05
Status: Active

## Purpose

이 문서는 Hermes 스킬 생태계에서 **건드리면 안 되는 핵심 연결**을 명시한다.
목표: 변경으로 인한 연쇄 파괴를 방지하고, 5년 유지 가능한 구조를 보장한다.

---

## 1. Frozen Contracts (변경 금지)

아래 항목은 **사전 동의 없이 절대 변경하지 않는다.**

### 1.1 Skill Metadata Schema

- 금지: 필드 이름 변경
  - `name`, `metadata_version`, `index_description`, `trigger`, `description`
- 금지: 필드 타입 변경
  - `trigger`: array | dict | string 허용, 구조 변경 금지
- 금지: frontmatter 구분자 변경
  - `---` delimited YAML block
- 허용: 필드 값 보강
  - `trigger` 키워드 추가
  - `index_description` 문장 개선
  - `description` 내용 확장

### 1.2 Canonical Paths

- 금지: `~/.hermes/skills/` canonical 경로 변경
- 금지: profile-local `~/.hermes/profiles/<profile>/skills/` 경로 패턴 변경
- 금지: `.usage.json` 위치 변경 (`~/.hermes/skills/.usage.json`)
- 허용: evidence/report 파일 위치 추가

### 1.3 Runtime Interfaces

- 금지: `tools.skill_usage` 주요 API 시그니처 변경
  - `load_usage()`, `save_usage()`, `bump_use()`, `bump_view()`, `bump_patch()`
- 금지: `skill_view()` 반환 구조 변경
  - `index_description`, `trigger`, `description` 필드 노출 유지
- 허용: 내부 최적화 (성능, lock 방식)

### 1.4 Registry Verification Output

- 금지: `skill_registry_verify.py` / `skill_registry_strong_verify.py` 출력 형식 변경
  - `총 N개`, `스키마 오류 N개`, `중복 이름 N개`, `품질 이슈 N개`
- 허용: 추가 검사 라인 추가

---

## 2. Controlled Changes (제어된 변경)

아래 변경은 **변경 요청 → 영향 분석 → 검증 → 적용** 절차를 거친다.

### 2.1 New Fields

- `metadata_version` 추가 허용
- 기타 새 field 추가 시 schema version bump 필요

### 2.2 Path Migrations

- profile-local 심링크 전환 허용
  - 단, canonical 우선, read-only 보호와 함께

### 2.3 Script Additions

- 신규 검증 스크립트 추가 허용
- 기존 스크립트 인자 추가는 minor change로 허용

---

## 3. Forbidden Patterns (금지 패턴)

아래 패턴은 **어떤 경우에도 허용하지 않는다.**

- mass deletion: skill 또는 profile bulk 삭제
- mass rename: 이름 일괄 변경
- field rename: metadata field 이름 변경
- silent migration: 검증/롤백 없이 대량 변환
- cross-profile write: 다른 profile의 skills/plugins/cron/memories 직접 수정
- bypass lock: `skill_change.lock` 강제 삭제 후 작업

---

## 4. Change Gate (변경 게이트)

모든 L2 이상 변경은 다음을 통과해야 한다.

```
1. 변경 요청 문서화
   - 변경 대상
   - 영향 범위
   - 롤백 방법

2. Pre-change Snapshot
   - snapshot_<timestamp>_<label>
   - files, hashes, verify output

3. 변경 실행
   - 작은 단위로 분할
   - 매 단계 검증

4. Post-change Verification
   - schema PASS
   - drift 0
   - quality issue 증가 없음

5. Evidence 저장
   - 변경 전/후 diff
   - 검증 결과
   - 롤백 가능 여부
```

---

## 5. Dependency Map

핵심 구성요소 간 연결 관계:

```
SKILL.md (canonical)
    |
    +--> skill_utils.py (parsing)
    +--> skill_registry_verify.py (schema)
    +--> skill_registry_strong_verify.py (quality)
    +--> skill_view (exposes index_description, trigger, description)
    +--> prompt_builder (system prompt assembly)
    +--> LLM routing (selection)
    +--> skill execution
    +--> skill_usage.py (telemetry)
    +--> skill_routing_feedback.py (outcome)
    +--> snapshot_then_patch.py (rollback)
    +--> skill_change_lock.py (concurrency)
```

변경 전 반드시 위 map에서 영향 범위를 확인한다.

---

## 6. Emergency Override

긴급 장애 시:
- `EMERGENCY_FIX=true`로 변경 가능
- 24시간 내 사후 검증 의무
- snapshot → 변경 → 검증 → evidence 저장 필수

---

## 7. Versioning

- Schema: `metadata_version: 2`
- Registry: runtime/registry/*.json
- Evidence: scripts/evidence/skill_health/YYYY-MM-DD/
- Snapshot: runtime/snapshots/skills/YYYYMMDD_HHMMSS_<label>/

---

## 8. Review Cadence

- 매일: registry verify (schema/drift)
- 매주: quality harness + routing report + snapshot
- 매월: Architecture Freeze 준수 여부 감사
- 분기별: Dependency Map 재검토
