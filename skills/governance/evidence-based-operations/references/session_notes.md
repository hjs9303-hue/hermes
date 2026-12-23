# Session Implementation Notes — Evidence-Based Operations

## 2026-08-05 Session

### Architecture Decision
- Hermes를 "추론 중심" → "Evidence 기반 운영"으로 전환.
- 핵심 규칙: NO EVIDENCE → NO CLAIM.

### Key Fixes Applied
1. Reality Gate의 `systemctl` 호출이 gateway 내부에서 SIGTERM을 유발하는 문제 발견 → `/proc/<pid>/cgroup` + `pgrep`으로 대체.
2. Evidence Authority 출력에 JSON 뒤 안내 문구가 붙어 파싱 실패 → `rfind('}') + 1`로 첫 JSON 블록만 추출.
3. `change_gate.py`에서 `subprocess` 실행 시 cwd가 `scripts/`로 고정되어 상대경로 기준이 깨지는 문제 → 절대경로 `HERMES_BASE / 'scripts' / ...`로 수정.
4. Reality Gate 저장 파일명이 `*_reality_gate.yaml` 패턴과 맞지 않아 Dashboard/Authority에서 stale로 오탐 → 저장 파일명을 `{timestamp}_reality_gate_{domain}.yaml`로 통일.
5. argparse subcommand에서 `sys.argv`를 넘기기 전 shift하지 않아 인자 파싱 실패 → `sys.argv = [sys.argv[0]] + sys.argv[2:]` 추가.

### State Verified
- 6개 도메인 Evidence Authority: PASS (92.9% coverage, green)
- Snapshot Integrity: 13개 스냅샷 무결성 확인
- Telegram Alert: NORMAL
- Finding 생명주기: OPEN → ACKNOWLEDGED → FIXING → VERIFIED → CLOSED 정상

### Known Issue Discovered
- investing_bot 유령 크론: pre_existing (기준선 KI-001)
