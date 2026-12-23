#!/usr/bin/env python3
"""
프로파일 경계 검사기 (Phase 3-A/B 검증용)
- skills/, scripts/ 은 심링크 허용 (비어있으면 더욱 허용)
- runtime/ 은 ownership 기반으로 분류, profile-local 허용
- BLOCKED_DIRS: skills, scripts 만 검사 (실제 파일이 있는 경우만 위반)
"""
from pathlib import Path
import json
import sys
from datetime import datetime, timezone

HERMES = Path.home() / ".hermes"
RUNTIME = HERMES / "runtime"
BASELINE_FILE = RUNTIME / "evidence" / "verification" / "profile_boundary_baseline_20260806.json"
FROZEN_INTENT = RUNTIME / "evidence" / "changes" / "MIGRATION_FREEZE-20260806.yaml"

BLOCKED_DIRS = {"skills", "scripts"}


def load_freeze():
    if not FROZEN_INTENT.exists():
        return False
    try:
        text = FROZEN_INTENT.read_text()
        return "status: 활성" in text or "status: ACTIVE" in text
    except Exception:
        return False


def check_profile_boundary(profile_dir: Path) -> list:
    violations = []
    for blocked in BLOCKED_DIRS:
        target = profile_dir / blocked
        if not target.exists() or not target.is_dir():
            continue
        files = list(target.rglob("*"))
        if not files:
            continue
        violations.append({
            "check": "BLOCKED_DIR",
            "path": str(target),
            "profile": profile_dir.name,
            "detail": f"{blocked}/ has real files under profile-local"
        })
    return violations


def scan_all() -> list:
    findings = []
    profiles_dir = HERMES / "profiles"
    if not profiles_dir.exists():
        return findings
    for profile in sorted(profiles_dir.iterdir()):
        if not profile.is_dir():
            continue
        if profile.name in {"shared", "runtime", "governance"}:
            continue
        findings.extend(check_profile_boundary(profile))
    return findings


def cmd_baseline_create():
    findings = scan_all()
    payload = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "count": len(findings),
        "violations": findings,
    }
    BASELINE_FILE.parent.mkdir(parents=True, exist_ok=True)
    BASELINE_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    print(f"기준선 생성 완료: {len(findings)}건 -> {BASELINE_FILE}")


def cmd_baseline_check():
    if not BASELINE_FILE.exists():
        print("기준선 파일 없음")
        sys.exit(2)
    baseline = json.loads(BASELINE_FILE.read_text())
    baseline_paths = {v["path"] for v in baseline.get("violations", [])}
    current = scan_all()
    current_paths = {v["path"] for v in current}
    new = [v for v in current if v["path"] not in baseline_paths]
    print(f"Baseline: {baseline.get('count')}건")
    print(f"현재: {len(current)}건")
    print(f"신규 위반: {len(new)}건")
    if new:
        print("WARNING: 신규 위반 발생!")
        for v in new:
            print(f" - {v['path']}")
        sys.exit(1)
    print("PASS: 신규 위반 없음")


def cmd_check():
    findings = scan_all()
    if findings:
        print(f"FAIL: 프로파일 경계 위반 {len(findings)}건 발견")
        for v in findings:
            print(f" - {v['path']}")
        if load_freeze():
            print("구조변경동결(MIGRATION_FREEZE-20260806)이 활성화되어 있습니다.")
            print("위반 항목은 변경의도(Intent) 기반으로 정리해야 합니다.")
        sys.exit(2)
    print("PASS: 위반 없음")


def main():
    if len(sys.argv) < 2:
        print("Usage: profile_boundary_check.py {check|baseline-create|baseline-check}")
        sys.exit(1)
    action = sys.argv[1]
    if action == "check":
        cmd_check()
    elif action == "baseline-create":
        cmd_baseline_create()
    elif action == "baseline-check":
        cmd_baseline_check()
    else:
        print("Usage: profile_boundary_check.py {check|baseline-create|baseline-check}")
        sys.exit(1)


if __name__ == "__main__":
    main()
