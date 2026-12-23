# Governance Migration Compatibility 2026-08-06

## TL;DR
거버넌스 마이그레이션은 파일 이동보다 **호환성 유지**가 우선이다.  
profile-local 심링크는 drift가 아니다. 옮기고 나서 심링크를 갱신하지 않으면 다른 세션 봇이 규칙을 읽지 못해 오동작한다.

## Findings from this session

### 1. profile-local 거버넌스 심링크는 호환성 장치
- 각 profile-local 거버넌스 아래 `RULE/`, `운영설명서/`, `constitution.md` 등은 대부분 심링크
- 이걸 drift로 오인하고 제거하면 세션 시작 시 규칙 로드 실패
- 마이그레이션 후 반드시 재연결 필요

### 2. skills 경로 참조는 수동/자동 업데이트 필요
- `skills/` 내 10건 이상이 `거버넌스/RULE/`, `거버넌스/DESIGN/`, `거버넌스/정책/` 참조
- 문서 내 경로 언급 수준도 있고, 코드에서 직접 읽는 경우도 있음
- 이동만 하고 skills 참조를 안 고치면 스킬 실행 실패

### 3. 운영 데이터 보존 정책
- `.snapshot/`, `session/close_reports/`, `실행기-cycle/`는 operational data
- 마이그레이션 대상이 아님
- 이걸 정책 정리 대상으로 넣으면 운영 데이터 손실

### 4. Governance 마이그레이션은 디렉터리 이동이 아니라 의미 정규화다
- 디렉터리 이름만 보고 분류하면 충돌이 발생한다.
- 예: `거버넌스/RULE/` 안에 POLICY 성격 파일이 24건 존재.
- companion script는 단순 이동 대신 분류 기반 상태 모델을 사용해야 한다.

### 5. Migration 상태 model
- `AUTO_APPROVED`: 자동 이동 확정
- `AUTO_MOVE`: 이동 대상
- `KEEP`: 원위치 유지
- `MANUAL_REVIEW_REQUIRED`: 수동 검토 필요
- `REVIEW_QUEUE`: 재분류 대기
- `BLOCKED`: 안전하지 않은 작업 감지, 실행 차단

### 6. Reference type 분류
- `PATH`: 실제 파일 시스템 경로로 사용되는 참조 → 자동 치환
- `DOCUMENTATION`: 설명 문서 내 경로 예시 → 검토 후 필요시 치환
- `TEST_FIXTURE`: 테스트 데이터 → 제외
- `ARCHIVE`: 과거 기록 → 제외

### 7. preflight는 읽기 전용이어야 한다
- 파일 이동, 심링크 변경, 큐 생성 등을 하면 안 된다.
- 결과만 생성하고 종료한다.

### 8. Golden snapshot 비교
- Migration 전 `migration_snapshot_before.yaml` 생성
- Migration 후 `migration_snapshot_after.yaml` 생성
- expected_changes only → unexpected_change = 0 이어야 PASS

## Semantic normalization workflow

```text
current 거버넌스
        │
        ▼
classify_governance_file()
        │
        ├── AUTO_MOVE ──▶ move to 표준 target
        ├── KEEP ────────▶ leave in place
        ├── REVIEW_QUEUE ─▶ reclassification_queue/
        └── BLOCKED ──────▶ abort + report
```

### classification criteria

**RULE candidates** — filename or content contains:
`rule`, `rules`, `validation`, `gate`, `constraint`, `limit`, `check`, `language`, `security`, `operation`, `execution`

**POLICY candidates** — filename or content contains:
`정책`, `design`, `process`, `management`, `거버넌스`, `approval`, `procedure`, `생명주기`

If both rule and 정책 signals appear, classify as REVIEW instead of moving automatically.

### migration 상태 transitions

```text
BLOCKED ──(resolve conflict)──▶ MANUAL_REVIEW_REQUIRED
MANUAL_REVIEW_REQUIRED ──(approve)──▶ AUTO_MOVE
REVIEW_QUEUE ──(운영설명서 classify)──▶ AUTO_MOVE / KEEP
AUTO_MOVE ──(execute)──▶ KEEP
```

## companion script 계약

- preflight: read-only, no lock, no side effects, only artifact generation
- dry-run: requires lock, produces plan, does not mutate files
- execute: requires lock, mutates files, produces 검증 artifacts
- verify: read-only, validates post-migration 상태
- companion script path: `tools/governance_migration_companion.py`

## Compatibility checklist

Before moving any 거버넌스 file:
1. `find profiles -path "*/거버넌스/*" -type l` 로 심링크 목록 확보
2. `grep -rln "거버넌스/RULE/\|거버넌스/DESIGN/\|거버넌스/정책/" skills/ 거버넌스/ scripts/` 로 참조 위치 확보
3. 이동 후:
   - 모든 profile-local 심링크 재연결
   - skills 참조 경로 업데이트
   - `.snapshot`, `close_reports`, `실행기-cycle` 보존 확인

## Migration companion script pattern

```bash
# 1. 옛 경로 심링크 찾기
find profiles -path "*/거버넌스/*" -type l -exec readlink -f {} \; | grep "OLD_PATH"

# 2. skills 참조 찾기
grep -rln "거버넌스/OLD_PATH" skills/ 거버넌스/ scripts/

# 3. 심링크 재연결
for link in $(find profiles -path "*/거버넌스/*" -type l); do
  target=$(readlink -f "$link")
  if [[ "$target" == *"OLD_PATH"* ]]; then
    new_target="${target/OLD_PATH/NEW_PATH}"
    ln -sf "$new_target" "$link"
  fi
done

# 4. skills 경로 치환
sed -i 's|거버넌스/OLD_PATH|거버넌스/NEW_PATH|g' skills/**/*.md

# 5. 검증
find profiles -path "*/거버넌스/*" -type l | while read link; do
  readlink -f "$link" || echo "BROKEN: $link"
done
```

## Pitfalls

- `shutil.move()`는 심링크를 따라간다. profile-local 심링크에 쓰면 실제 global 내용이 이동됨 → 반드시 `unlink()` + `symlink_to()` 사용
- profile-local governance에 real file이 있으면 정책 정리 전에 operational data인지 확인하라
- skills 참조는 문서뿐 아니라 코드에서도 읽을 수 있으니 `.py`, `.sh`까지 전수 검색
- 마이그레이션은 한 번에 전체를 옮기지 말고, 역할별로 나눠서 검증하면서 진행

## Related

- `hermes-structure-stewardship` — 거버넌스 3-role 구조, 마이그레이션 호환성 규칙
- `hermes-path-드리프트-discipline` — 심링크 안전 이동, profile-local real file 정책
- `검증-discipline` — 변경 후 검증 필수
