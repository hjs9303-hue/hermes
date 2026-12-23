#!/usr/bin/env python3
"""0444 잠금 파일 안전 수정 도우미 (백업 0644 + 문법검사 + 자동 롤백 + 재잠금)"""
import argparse, os, shutil, subprocess, sys
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("target")
ap.add_argument("--old", required=True)
ap.add_argument("--new", required=True)
ap.add_argument("--tag", default="safe")
a = ap.parse_args()

p = Path(a.target).expanduser().resolve()
if not p.exists():
    sys.exit(f"ERR: 파일 없음 {p}")

was_ro = (p.stat().st_mode & 0o222) == 0
bak = p.with_name(f"{p.name}.bak_{a.tag}")
if bak.exists():
    os.chmod(bak, 0o644)
shutil.copy2(p, bak)
os.chmod(bak, 0o644)

os.chmod(p, 0o644)
txt = p.read_text(encoding="utf-8")
if a.old not in txt:
    if was_ro:
        os.chmod(p, 0o444)
    sys.exit("ERR: --old 문자열을 찾지 못해 변경하지 않음")

p.write_text(txt.replace(a.old, a.new, 1), encoding="utf-8")
if p.suffix == ".py":
    r = subprocess.run(["python3", "-m", "py_compile", str(p)], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        shutil.copy2(bak, p)
        if was_ro:
            os.chmod(p, 0o444)
        sys.exit(f"ERR: 문법 오류로 자동 롤백됨\n{r.stderr}")

if was_ro:
    os.chmod(p, 0o444)
print(f"SAFE_EDIT_OK {p.name} (bak={bak.name})")
