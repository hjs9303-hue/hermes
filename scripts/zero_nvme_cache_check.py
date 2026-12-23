#!/usr/bin/env python3
"""261220-NVME2/NVME5: 5대 앱 정적·JSON 캐시와 음악 색인·썸네일이 로컬 NVMe에 있는지 0토큰으로 확인한다.
NAS 원본은 지우지 않고, 미러 표본 해시가 원본과 같은지만 본다."""
import hashlib, json, os, subprocess, sys, tempfile
from pathlib import Path
HOME = Path.home()
DASH = HOME / ".hermes/services/runtime/dashboard"
TARGETS = {
    "대시보드": DASH,
    "hot_cache미러": HOME / "hot_cache/nas_mirror",
    "음악검색색인": DASH / "music_search.db",
    "음악표지캐시": DASH / "data/cover_cache",
    "차트신선도JSON": DASH / "data/chart_freshness.json",
}
APPS = ["music.html", "collab.html", "study.html", "invest.html", "aptech.html"]
MIRROR_SAMPLE = (HOME / "hot_cache/nas_mirror/study/study_corp_info.json",
                 Path("/mnt/nas_10tb/hermes/01_부산교통공사_운전직/study_corp_info.json"))

def fs_of(path):
    r = subprocess.run(["df", "-T", str(path)], capture_output=True, text=True, timeout=10)
    lines = r.stdout.strip().splitlines()
    if r.returncode or len(lines) < 2:
        return "", ""
    parts = lines[-1].split()
    return (parts[0], parts[1]) if len(parts) >= 2 else ("", "")

def is_local(device, fstype):
    return device.startswith("/dev/nvme") and fstype not in ("cifs", "nfs", "nfs4", "smb3")

def md5_of(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()

def check():
    fails, rows = [], []
    for name, path in TARGETS.items():
        if not path.exists():
            fails.append(f"{name} 없음"); rows.append((name, "없음")); continue
        dev, fst = fs_of(path)
        ok = is_local(dev, fst)
        rows.append((name, f"{dev} {fst}"))
        if not ok:
            fails.append(f"{name} 로컬 NVMe 아님({dev} {fst})")
    for app in APPS:
        p = DASH / app
        if not p.is_file() or p.stat().st_size == 0:
            fails.append(f"{app} 없거나 비었음")
    mirror, origin = MIRROR_SAMPLE
    if mirror.is_file() and origin.is_file():
        same = md5_of(mirror) == md5_of(origin)
        rows.append(("미러표본해시", "같음" if same else "다름"))
        if not same:
            fails.append("미러 표본 해시가 NAS 원본과 다름")
    else:
        fails.append("미러 표본 또는 NAS 원본 없음")
    cover = TARGETS["음악표지캐시"]
    n_cover = len([p for p in cover.rglob("*") if p.is_file()]) if cover.exists() else 0
    rows.append(("표지캐시파일", str(n_cover)))
    if n_cover == 0:
        fails.append("표지 캐시가 비었음")
    return rows, fails

def self_test():
    assert is_local("/dev/nvme0n1p2", "ext4")
    assert not is_local("//192.0.2.1/share", "cifs")
    assert not is_local("/dev/sda1", "ext4")
    with tempfile.TemporaryDirectory() as d:
        a, b = Path(d) / "a", Path(d) / "b"
        a.write_bytes(b"same"); b.write_bytes(b"same")
        assert md5_of(a) == md5_of(b)
        b.write_bytes(b"diff")
        assert md5_of(a) != md5_of(b)
    print("self-test ok")

def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["-h"], ["--help"]):
        print("사용법: zero_nvme_cache_check.py [--self-test]  (인자 없음: NVMe 캐시·미러 해시 확인)")
        return 0
    if args == ["--self-test"]:
        self_test(); return 0
    if args:
        print("사용법: zero_nvme_cache_check.py [--self-test]", file=sys.stderr); return 2
    rows, fails = check()
    for name, detail in rows:
        print(name, detail)
    if fails:
        print("NVMe 캐시 검사 FAIL:", "; ".join(fails), file=sys.stderr)
        return 1
    print("NVMe 캐시 검사 ok: 5대 앱 파일 있음, 캐시·색인 로컬, 미러 해시 같음")
    return 0

if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_nvme_cache_check', 1, True)
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    raise SystemExit(main())
