#!/usr/bin/env python3
"""zero_snapshot: 파일 1개 즉시 스냅샷/되돌리기. 비밀 파일은 코드로 제외. 261217-81"""
import hashlib, json, os, re, shutil, sys
from datetime import datetime
from pathlib import Path
SNAP_DIR = Path(os.environ.get("ZERO_SNAP_DIR", "/mnt/nas_10tb/hermes/99_시스템_운영_백업/스냅샷"))
SECRET = re.compile(r"(?i)(\.env($|\.)|secret|token|credential|passwd|password|\.pem$|\.key$|id_rsa|id_ed25519|\.netrc|auth\.json|cookie)")
def sha(p):
    h = hashlib.sha256()
    h.update(Path(p).read_bytes()); return h.hexdigest()
def snap(src):
    src = Path(src).resolve()
    if SECRET.search(src.name):
        print(json.dumps({"ok": False, "reason": "비밀 파일 제외", "file": src.name}, ensure_ascii=False)); return 2
    if not src.is_file():
        print(json.dumps({"ok": False, "reason": "파일 없음"}, ensure_ascii=False)); return 2
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    dst_dir = SNAP_DIR / ts[:8]; dst_dir.mkdir(parents=True, exist_ok=True)
    dst = dst_dir / (src.name + "." + ts + ".snap")
    shutil.copy2(src, dst)
    meta = {"src": str(src), "snap": str(dst), "sha256": sha(dst), "bytes": dst.stat().st_size, "at": ts}
    (dst_dir / "index.jsonl").open("a", encoding="utf-8").write(json.dumps(meta, ensure_ascii=False) + "\n")
    print(json.dumps({"ok": True, **meta}, ensure_ascii=False)); return 0
def restore(snap_path, dest):
    snap_path, dest = Path(snap_path), Path(dest)
    if SECRET.search(dest.name):
        print(json.dumps({"ok": False, "reason": "비밀 파일 제외"}, ensure_ascii=False)); return 2
    if not snap_path.is_file():
        print(json.dumps({"ok": False, "reason": "스냅샷 없음"}, ensure_ascii=False)); return 2
    if dest.exists(): snap(dest)
    shutil.copy2(snap_path, dest)
    print(json.dumps({"ok": True, "restored": str(dest), "sha256": sha(dest)}, ensure_ascii=False)); return 0
def main():
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    if len(sys.argv) >= 3 and sys.argv[1] == "snap": return snap(sys.argv[2])
    if len(sys.argv) >= 4 and sys.argv[1] == "restore": return restore(sys.argv[2], sys.argv[3])
    print("사용법: zero_snapshot.py snap <파일> | restore <스냅샷> <대상>"); return 2
if __name__ == "__main__": sys.exit(main())
