# 2026-08-07 Policy Real-File Recovery + Self-Ref Symlink Elimination

## 문제
`ssot_symlink_enforce.py`가 정책 파일(`governance/RULE/*`, `runtime/registry/*`, `scripts/*`)을 심링크로 전환하는 과정에서 원본 내용이 사라지고, 자기 자신을 가리키는 깨진 심링크(self-ref)가 다수 생성됐다.

## 증거
- `governance/RULE/` 94개 항목 중 18개가 자체참조 깨진 심링크.
- `governance/HERMES_PERSISTENT_EXECUTION_PROTOCOL.md` → 자기 자신 심링크, `exists=False`.
- 원본 내용은 `/home/fred9303/.hermes/runtime/snapshots/skills/20260805_131858_chaos_rollback/governance/RULE/` 에만 존재.

## 원인
enforcement 로직이 심링크 드리프트만 검사하고, 원본 내용 보존/백업 확인을 하지 않음. canonical 내부에 심링크를 생성하는 규칙이 코드에 없어서 운영자가 구조를 잠그는 과정에서 self-ref loop가 생김.

## 해결
1. snapshot에서 원본 91개 파일을 `governance/RULE/` 실제 파일로 복원.
2. self-ref 심링크 27개를 모두 제거 → 실제 파일 94개, 심링크 0개.
3. `ssot_symlink_enforce.py`에 `REAL_FILE_PREFIXES` 추가:
   - `governance/RULE/`, `runtime/registry/`, `scripts/` 아래는 심링크 생성 금지.
   - 해당 경로의 profile-local 파일이 심링크/실제 파일이든 무조건 제거하고 (정책 상) enforcement 생략.
4. `session_start_verify.py`에 self-ref 심링크 감지 추가:
   - `governance/RULE/`, `runtime/registry/`, `scripts/` 에서 `readlink == path` 인 항목을 FAIL로 보고.

## 5년 유지 원칙
- 정책 파일 디렉터리는 실제 파일만 허용. 심링크로 대체 금지.
- quarantine canonical은 `runtime/quarantine` 실제 디렉터리.
- profile-local quarantine은 `runtime/quarantine` 심링크.
- enforcement 코드가 content 보존을 보장하지 못하면 검증 코드가 먼저 감지해야 한다.
