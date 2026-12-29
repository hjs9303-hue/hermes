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

# 261229 WC3_PRE_EDIT_HOOK: 파일을 열기 전에 3단계 pre_edit 훅(중간 충돌 경보 + 자동 백업 1벌) 실행.
# 경고·백업 전용·예외 안전 — 편집을 막지 않는다. 롤백(1초): SAFE_EDIT_PRE_EDIT_V1=0 (또는 WORK_CORE_3STAGE_V1=0)
if os.environ.get("SAFE_EDIT_PRE_EDIT_V1", "1").strip().lower() not in ("0", "false", "off", "no"):
    try:
        _scripts = os.path.join(os.path.expanduser("~"), ".hermes", "scripts")
        if _scripts not in sys.path:
            sys.path.insert(0, _scripts)
        from zr_modules import work_core_3stage_v1 as _wc3
        _pe = _wc3.hook("pre_edit", target=str(p), ticket=os.environ.get("WORK_CORE_TICKET", ""), worker="safe_edit")
        if isinstance(_pe, dict) and not _pe.get("skipped"):
            _al = _pe.get("alerts") or []
            _bks = [b for b in (_pe.get("backup") or []) if isinstance(b, dict)]
            _bpath = next((b.get("path") for b in _bks if b.get("ok")), "-")
            _bdup = any(b.get("skipped_duplicate") for b in _bks)
            print("[WC3 pre_edit] %s | 경보 %d건%s | 백업 %s%s" % (
                ("⛔ " + str(_pe.get("block_reason"))) if _pe.get("write_blocked") else "ok",
                len(_al), (" :: " + " ; ".join(_al[:3])) if _al else "", _bpath,
                " (이미 같은 해시 백업 있음)" if _bdup else ""), file=sys.stderr)
    except Exception:
        pass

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
