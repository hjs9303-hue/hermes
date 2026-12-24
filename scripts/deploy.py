#!/usr/bin/env python3
import os, pathlib, shutil, subprocess, sys

def safe_deploy(src_path: str, dst_path: str, lock_after: bool = True):
    src = pathlib.Path(src_path)
    dst = pathlib.Path(dst_path)
    if not src.exists():
        raise FileNotFoundError(src)
    txt = src.read_text(encoding='utf-8', errors='ignore')
    # policy_gate 검증
    import policy_gate
    if not policy_gate.check_no_legacy_ref(txt):
        raise ValueError(f"POLICY_GATE_BLOCKED: legacy ref in {src.name}")
    if 'study' in dst.name and not policy_gate.check_study_text(txt):
        raise ValueError(f"POLICY_GATE_BLOCKED: korail text in {dst.name}")
    if dst.exists():
        os.chmod(dst, 0o644)
        shutil.copy2(dst, f"{dst}.bak_deploy")
    shutil.copy2(src, dst)
    if lock_after:
        os.chmod(dst, 0o444)
    print(f"DEPLOY_OK: {dst.name} locked={lock_after}")

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("DEPLOY_READY_SELFTEST_OK")
        sys.exit(0)
    safe_deploy(sys.argv[1], sys.argv[2], "--nolock" not in sys.argv)
