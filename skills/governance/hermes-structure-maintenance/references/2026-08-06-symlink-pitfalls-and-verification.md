# 2026-08-06 Symlink Pitfalls and Verification

## Issue 1: Relative Path Depth Error
- `profiles/<name>/governance/RULE`에서 `../../governance/RULE`으로 심링크 생성
- 실제 target: `profiles/governance/RULE` (존재하지 않음)
- 결과: broken 심링크 5개, session_start_verify FAIL
- 올바른 상대경로: `../../../governance/RULE`
- 검증: `readlink -f <link>` 또는 `ls -la <link>`로 즉시 확인

## Issue 2: Archive Symlink Masks Real Directory
- `/home/fred9303/.hermes/scripts/validation`이 archive로 연결된 심링크였음
- 내부 파일: `profile_boundary_check.py` 없음
- 결과: baseline-create/check 실행 불가, skills 참조와 실제 경로 불일치
- 교정: 심링크 제거 후 실제 디렉터리 생성 + 파일 재작성
- 검증: 변경 전 `ls -la <path>`로 심링크 여부 확인

## Issue 3: Empty skills/ Directory
- `jiwoo_investing_bot`의 `skills/`가 0개 파일
- profile_boundary_check.py가 위반으로 오탐
- 교정: 검증기에 "비어있으면 허용" 예외 추가
- 기준: `rglob("*")` 결과가 비어있으면 위반 아님

## Issue 4: event_log Canonical Drift
- `runtime/event_log` vs `runtime/events` 양립 상태
- `.deprecated` 파일 내용과 실제 운영 경로 불일치
- 교정: event_log → events 심링크로 정리
- Intent-20260806-002 상태 COMPLETED로 변경

## Issue 5: Enforcement Registry 경로
- `write_guard.py`의 `GOVERNANCE_ROOT`가 `~/.hermes/governance`로 resolve되면
  `ENFORCEMENT_REG_PATH`가 `~/.hermes/governance/governance/runtime/enforcement_registry.json`이 됨
- 올바른 경로: `~/.hermes/governance/runtime/enforcement_registry.json`
- registry가 없으면 `reason=no_registry`로 warn 단계 유지

## Verification Pattern
```bash
# 심링크 생성 전
readlink -f <link_target>
ls -ld <link_target>

# 심링크 생성 후
ls -la <link_path>
readlink -f <link_path>

# 전체 검증
python3 scripts/validation/profile_boundary_check.py --baseline-create
python3 scripts/validation/profile_boundary_check.py --baseline-check
python3 scripts/session_start_verify.py
```

## Meta Loop Takeaway
- 심링크 변경 후 반드시 `session_start_verify.py`로 broken_symlinks_non_quarantine 검증
- baseline 대비 신규 위반 0건 확인 후 다음 profile 진행
- PENDING Intent는 실제 완료 후 즉시 COMPLETED로 변경
