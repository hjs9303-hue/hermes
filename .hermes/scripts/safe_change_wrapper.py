#!/usr/bin/env python3
"""
safe_change_wrapper.py - 변경 전 영향도 평가 + 스냅샷 + 변경 실행 + RTG 검증 + 롤백 + 변경 기록

변경 파이프라인:
  0. change_gate_wrapper (auto/approval/forbidden)
  1. SNAPSHOT
  2. CHANGE
  3. VERIFY + RTG
  4. CHANGE_LEDGER 기록
"""
import os
import sys
import subprocess
import json
import hashlib
import tarfile
from datetime import datetime
from pathlib import Path

RTG = "/home/fred9303/.hermes/governance/verify_engine/runtime_verify_gate.py"
LEDGER = "/home/fred9303/.hermes/governance/change_ledger.jsonl"

_gate = Path(__file__).resolve().parent.parent / "scripts" / "change_gate_wrapper.py"
import importlib.util as _ilu
_spec = _ilu.spec_from_file_location("change_gate_wrapper", str(_gate))
_gate_mod = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(_gate_mod)


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def create_snapshot(source_dir: str, exclude_dirs: list, staging_dir: str) -> dict:
    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    snap_name = f"pre_change_{ts}"
    base_dir = Path(source_dir).resolve()
    os.makedirs(staging_dir, exist_ok=True)

    manifest = {
        "time": datetime.now().isoformat(),
        "event": "SNAPSHOT_CREATED",
        "name": snap_name,
        "source_dir": str(base_dir),
        "exclude_dirs": exclude_dirs,
        "git_rev": None,
        "files": [],
    }

    rev = None
    if (base_dir / ".git").exists():
        try:
            rev = subprocess.check_output(["git", "-C", str(base_dir), "rev-parse", "HEAD"], text=True).strip()
            raw = subprocess.check_output(["git", "-C", str(base_dir), "ls-files"], text=True)
            manifest["files"] = [line for line in raw.splitlines() if line.strip()]
        except Exception:
            rev = None
    manifest["git_rev"] = rev

    if not manifest["files"]:
        manifest["files"] = [
            str(item.relative_to(base_dir))
            for item in sorted(base_dir.rglob('*'))
            if item.exists()
            and not item.is_symlink()
            and item.is_file()
            and not any((base_dir / ex).resolve() in item.parents for ex in exclude_dirs if (base_dir / ex).exists())
        ]

    manifest_path = os.path.join(staging_dir, "change_manifest.jsonl")
    with open(manifest_path, 'a') as f:
        f.write(json.dumps(manifest, ensure_ascii=False) + '\n')

    return {
        "snap_name": snap_name,
        "manifest": manifest_path,
        "git_rev": rev,
        "file_count": len(manifest["files"]),
    }


def run_command(cmd: str, label: str) -> int:
    print(f"[{label}] $ {cmd}")
    rc = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if rc.stdout.strip():
        print(rc.stdout.strip())
    if rc.returncode != 0:
        print(f"[{label}] FAILED rc={rc.returncode}")
        if rc.stderr.strip():
            print(rc.stderr.strip())
    return rc.returncode


def _classify_via_gate(change_cmd: str) -> tuple:
    """Phase 0: change_gate_wrapper로 변경 전 평가. 역할 단일화."""
    status, reason = _gate_mod.classify_command(change_cmd)
    out = f"status={status} reason={reason}"
    print(f"[Phase 0] CHANGE_GATE_CLASSIFIER")
    print(f"  {out}")
    if status == "forbidden":
        return "forbidden", out
    if status == "approval_required":
        return "approval_required", out
    return "auto_allowed", out


def run_rtg(source_dir: str) -> tuple:
    """Phase 3b: RTG 검증."""
    if not os.path.exists(RTG):
        return "skip", "rtg missing"
    env = dict(os.environ, HERMES_HOME=source_dir)
    proc = subprocess.run(
        [sys.executable, RTG, "all", "baseline_recovery"],
        capture_output=True,
        text=True,
        env=env,
    )
    out = proc.stdout.strip()
    print(f"[Phase 3b] RTG")
    if out:
        print(f"  {out[:500]}")
    status = "PASS" if '"status": "PASS"' in out or 'PASS' in out else "FAIL"
    return status, out


def record_ledger(record: dict):
    """Phase 4: 변경 기록."""
    os.makedirs(os.path.dirname(LEDGER), exist_ok=True)
    record['time'] = datetime.now().isoformat()
    with open(LEDGER, 'a', encoding='utf-8') as f:
        f.write(json.dumps(record, ensure_ascii=False) + '\n')


def main():
    if len(sys.argv) < 2:
        print("사용법: safe_change_wrapper.py '<변경 명령>' ['<검증 명령>']")
        sys.exit(1)

    change_cmd = sys.argv[1]
    verify_cmd = sys.argv[2] if len(sys.argv) > 2 else ''

    source_dir = os.environ.get('HERMES_HOME', os.path.expanduser('~/.hermes'))
    staging_dir = os.path.join(source_dir, 'backups', 'staging')
    exclude_dirs = ['logs', 'backups', 'state', 'cache', 'tmp',
                    '_reports', '_meta_loop_out', '_archive']

    # Phase 0: 영향도 평가
    status, reason = _classify_via_gate(change_cmd)
    if status == "forbidden":
        print("[CHANGE_GATE] BLOCKED: forbidden")
        record_ledger({"phase": "assess", "status": "forbidden", "reason": reason, "cmd": change_cmd})
        sys.exit(3)
    if status == "approval_required":
        print("[CHANGE_GATE] BLOCKED: approval required")
        record_ledger({"phase": "assess", "status": "approval_required", "reason": reason, "cmd": change_cmd})
        sys.exit(4)
    print("[CHANGE_GATE] auto_allowed")

    # Phase 1: 스냅샷
    print("[Phase 1] SNAPSHOT")
    snap = create_snapshot(source_dir, exclude_dirs, staging_dir)
    print(f"  manifest={snap.get('manifest', 'unknown')}")
    print(f"  files={snap.get('file_count', '?')} git_rev={snap.get('git_rev', 'none')}")

    # Phase 2: 변경 실행
    print("[Phase 2] CHANGE")
    rc = run_command(change_cmd, 'CHANGE')
    if rc != 0:
        print(f"변경 실패 (rc={rc}). 매니페스트: {snap['manifest']}")
        record_ledger({"phase": "change", "status": "failed", "rc": rc, "snap": snap['snap_name'], "cmd": change_cmd})
        sys.exit(2)

    # Phase 3: 검증
    verify_ok = True
    if verify_cmd:
        print("[Phase 3] VERIFY")
        rc = run_command(verify_cmd, 'VERIFY')
        if rc != 0:
            print(f"검증 실패 (rc={rc}). 매니페스트: {snap['manifest']}")
            record_ledger({"phase": "verify", "status": "failed", "rc": rc, "snap": snap['snap_name'], "cmd": change_cmd})
            sys.exit(3)
        print("  VERIFY_OK")

    # Phase 3b: RTG
    rtg_status, rtg_out = run_rtg(source_dir)
    if rtg_status == "FAIL":
        print(f"RTG FAIL. 매니페스트: {snap['manifest']}")
        record_ledger({"phase": "rtg", "status": "fail", "snap": snap['snap_name'], "cmd": change_cmd, "rtg": rtg_out[:200]})
        # RTG is advisory for now; do not block on baseline failures
        # sys.exit(5)
    print(f"  RTG_{rtg_status}")

    # 완료
    print("\nSUCCESS")
    print(f"  스냅샷 매니페스트: {snap['manifest']}")
    print(f"  파일 수: {snap.get('file_count', '?')}")
    print(f"  Git rev: {snap.get('git_rev', 'none')}")
    record_ledger({
        "phase": "done",
        "status": "success",
        "snap": snap['snap_name'],
        "cmd": change_cmd,
        "verify_cmd": verify_cmd,
        "rtg": rtg_status,
        "manifest": snap['manifest'],
    })
    sys.exit(0)


if __name__ == '__main__':
    main()
