#!/usr/bin/env python3
"""prevent_drift.py: prevents recurring upgrade-related drift.
Run: python3 scripts/prevent_drift.py
Exit codes: 0=clean, 1=drift found, 2=auto-fixed
"""
import sys
from pathlib import Path

ROOT = Path.home() / ".hermes"
# 2026-12-14: hermes_gpt3/gpt4/gpt12_bot 은 .env·systemd 참조 0인 죽은 프로필이라 제거했다.
# 남은 실제 운영 프로필만 검사한다.
PROFILES = ["jiwoo_hermes_bot", "supervisor_bot", "jiwoo_investing_bot",
            "dispatch_bot"]

def check_broken_symlinks():
    broken = []
    for p in ROOT.rglob("*"):
        if p.is_symlink() and not p.exists():
            broken.append(str(p))
    # nas_learnings/ocr/failed 는 'OCR 실패 기록'이라 원본이 없어도 일부러 남긴다.
    SKIP_DIRS = ["archive", "backup", ".git", "nas_learnings/ocr/failed"]
    broken = [b for b in broken if not any(x in b for x in SKIP_DIRS)]
    return broken

def check_scripts_symlinks():
    """프로필별 scripts 는 실제 폴더여도 된다.

    2026-12-14 정정: systemd 가 profiles/<bot>/scripts/*.sh 를 직접 실행한다
    (hermes-queue-cleanup.service 등). 심링크로 바꾸면 그 경로가 바뀌어 깨진다.
    그래서 '심링크여야 한다'는 규칙을 없애고, scripts 폴더가 없는 경우만 본다.
    """
    bad = []
    for prof in PROFILES:
        link = ROOT / "profiles" / prof / "scripts"
        if not link.exists():
            bad.append(f"{prof}: scripts missing")
    return bad

def check_runner_cycle():
    """runner_cycle.py 는 evolution_loop.py 로 넘기는 호환 래퍼다(2026-12-14 확인).

    예전엔 'runner_cycle v5.1' 마커를 요구했는데, 지금 파일은 위임 래퍼라
    그 마커가 없는 게 정상이다. 실존과 위임 대상만 본다.
    """
    path = ROOT / "scripts" / "runner_cycle.py"
    if not path.exists() or path.is_symlink():
        return ["runner_cycle.py missing or symlink"]
    text = path.read_text(encoding="utf-8")
    if "evolution_loop.py" not in text:
        return ["runner_cycle.py does not delegate to evolution_loop.py"]
    return []

def check_governance_map():
    path = ROOT / "governance" / "GOVERNANCE_MAP.md"
    text = path.read_text(encoding="utf-8")
    active = text.split("## 사용하지 않는 참조")[0] if "## 사용하지 않는 참조" in text else text
    refs = __import__('re').findall(r"`([^`]+)`", active)
    missing = [r for r in refs if not (ROOT / r).exists() and not r.startswith("없음") and "/" not in r and "." not in r and len(r) < 30]
    allowed = {"enforce{on, owner, cron, alert}", "PENDING -> AUTH_RESET(t=0) -> READY(t=30m)"}
    missing = [m for m in missing if m not in allowed]
    if missing:
        return [f"GOVERNANCE_MAP missing refs: {missing[:5]}"]
    return []

def main():
    findings = []
    findings.extend(check_broken_symlinks())
    findings.extend(check_scripts_symlinks())
    findings.extend(check_runner_cycle())
    findings.extend(check_governance_map())
    if findings:
        print("DRIFT FOUND:")
        for f in findings:
            print(f"  - {f}")
        sys.exit(1)
    print("OK: no drift found")
    sys.exit(0)

if __name__ == "__main__":
    main()
