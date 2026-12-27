#!/usr/bin/env python3
"""AP058 — N100 SSD 핫캐시 ← 시놀로지 NAS 비동기 미러 (읽기 전용 데이터).

공부앱(8082 /study-app)이 읽는 학습 자료 JSON·MD·TXT·CSV를 NAS(SMB)에서
N100 SSD(~/.hermes/hot_cache 미러)로 미리 복사해 두고, 웹서버는 SSD 사본을 먼저 읽는다.
NAS가 느려지거나 끊겨도 앱 응답은 SSD 속도(수 ms)로 유지되고, 원본이 바뀐 것은
다음 타이머 실행(2분)에서 조용히 따라온다. 쓰기는 하지 않는다(단방향).

- 원본: /mnt/nas_10tb/hermes/01_부산교통공사_운전직
- 사본: /home/fred9303/hot_cache/nas_mirror/study
- 상태: /home/fred9303/hot_cache/nas_mirror/state.json (ok·경과·파일수·용량·검증 결과)
- 실행: systemd --user nas-mirror.timer (2분)

rsync 옵션 요약
  -a            : 시각·권한 보존
  --delay-updates --delete-delay : 바뀐 파일은 임시 이름으로 받은 뒤 한 번에 교체
                  (서버가 반쯤 쓰인 JSON을 읽는 일을 막는다)
  --max-size=8m : 큰 PDF·영상은 대상 아님(원본에서 스트리밍)
  필터          : *.json *.md *.txt *.csv 만, *.bak* 제외, 학습기록_백업(쓰기 폴더) 제외
"""
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HOME = Path("/home/fred9303")
SRC = Path("/mnt/nas_10tb/hermes/01_부산교통공사_운전직")
MIRROR_BASE = HOME / "hot_cache" / "nas_mirror"
DST = MIRROR_BASE / "study"
STATE = MIRROR_BASE / "state.json"
LOCK = HOME / ".hermes" / "hot_cache" / "nas_mirror.lock"
LOG = HOME / ".hermes" / "logs" / "nas_mirror.log"
RSYNC = "/usr/bin/rsync"

FILTERS = [
    "--exclude=학습기록_백업/",
    "--exclude=_build_study_json/",
    "--exclude=*.bak*",
    "--exclude=*_bak_*",
    "--include=*/",
    "--include=*.json",
    "--include=*.md",
    "--include=*.txt",
    "--include=*.csv",
    "--exclude=*",
]


def log(msg):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    line = "%s %s" % (datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"), msg)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def sha256(path, limit_mb=16):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(1 << 20)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def write_state(d):
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, STATE)


def nas_reachable():
    """마운트가 살아 있고 목록이 읽히는지 (2초 안에)."""
    if not SRC.is_dir():
        return False
    try:
        with os.scandir(SRC) as it:
            next(it, None)
        return True
    except OSError:
        return False


def mirror_files():
    out = []
    for root, dirs, files in os.walk(DST):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for fn in files:
            p = Path(root) / fn
            try:
                out.append((p, p.stat().st_size))
            except OSError:
                pass
    return out


def main():
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    lock_f = open(LOCK, "w")
    try:
        fcntl.flock(lock_f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("SKIP: 이전 실행이 아직 돌고 있음")
        return 0

    # 261215-53: 부하 10 이상이면 NAS 스캔 신규 시작 연기 (이미 돌고 있는 것은 위 flock으로 보호)
    if os.environ.get("HERMES_IGNORE_LOAD") != "1":
        try:
            if "/home/fred9303/.hermes/scripts" not in sys.path:
                sys.path.insert(0, "/home/fred9303/.hermes/scripts")
            from server_lock_guard import should_defer_heavy_job
            defer, l1 = should_defer_heavy_job("nas_mirror_sync")
            if defer:
                print(f"DEFER nas_mirror_sync: load1={l1} >= 10.0 (신규 시작 연기)")
                return 0
        except Exception:
            pass

    # 261227-LOAD-CAP1: 무거운 동기화(sync) 종류별 동시상한 2
    try:
        if "/home/fred9303/.hermes/scripts" not in sys.path:
            sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        import lane_cap as _lc_hs
        _hs = _lc_hs.heavy_acquire("sync", who="nas_mirror_sync",
                                   wait_sec=float(os.environ.get("NAS_MIRROR_HEAVY_WAIT_SEC", "0") or 0))
        if not _hs.get("ok") and not _hs.get("skipped"):
            print(f"DEFER nas_mirror_sync: {_hs.get('reason')} (무거운 동기화 동시상한)"); return 0
        if _hs.get("slot"):
            import atexit as _atexit_hs
            _atexit_hs.register(_lc_hs.heavy_release, "sync", _hs.get("slot"))
    except Exception:
        pass

    MIRROR_BASE.mkdir(parents=True, exist_ok=True)
    DST.mkdir(parents=True, exist_ok=True)
    started = time.time()
    prev = {}
    try:
        prev = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass

    state = {
        "ts": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),
        "source": str(SRC),
        "dest": str(DST),
    }

    if not nas_reachable():
        # NAS가 없어도 앱은 SSD 사본으로 계속 돈다. 사본은 지우지 않는다.
        files = mirror_files()
        state.update({
            "ok": False,
            "error": "nas_unreachable",
            "stale": True,
            "files": len(files),
            "bytes": sum(s for _, s in files),
            "last_ok_ts": prev.get("last_ok_ts") or prev.get("ts"),
            "duration_s": round(time.time() - started, 2),
        })
        write_state(state)
        log("NAS 접속 불가 — SSD 사본 유지 (%d개 파일)" % len(files))
        print("STALE: nas_unreachable, SSD 사본 %d개 유지" % len(files))
        return 0

    cmd = [RSYNC, "-a", "--max-size=8m", "--delay-updates", "--delete-delay",
           "--timeout=180", "--stats"] + FILTERS + [str(SRC) + "/", str(DST) + "/"]
    t0 = time.time()
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    elapsed = round(time.time() - t0, 2)

    files = mirror_files()
    total_bytes = sum(s for _, s in files)

    # 검증: 사본에서 가장 큰 파일 3개의 sha256을 원본과 대조한다.
    verified, mismatch = [], 0
    for p, size in sorted(files, key=lambda x: -x[1])[:3]:
        rel = p.relative_to(DST)
        src_p = SRC / rel
        try:
            a, b = sha256(p), sha256(src_p)
            same = a == b
            mismatch += 0 if same else 1
            verified.append({"file": str(rel), "size": size, "match": same})
        except OSError as e:
            verified.append({"file": str(rel), "size": size, "match": None, "error": str(e)[:120]})

    ok = proc.returncode == 0 and mismatch == 0
    state.update({
        "ok": ok,
        "stale": False,
        "rsync_rc": proc.returncode,
        "files": len(files),
        "bytes": total_bytes,
        "rsync_s": elapsed,
        "duration_s": round(time.time() - started, 2),
        "verified": verified,
        "last_ok_ts": state["ts"] if ok else (prev.get("last_ok_ts") or None),
    })
    if not ok:
        state["error"] = (proc.stderr or proc.stdout or "rsync_failed").strip()[-400:]
    write_state(state)

    msg = "OK" if ok else "FAIL"
    log("%s files=%d bytes=%d rsync=%ss %s" % (msg, len(files), total_bytes, elapsed,
                                               "" if ok else state.get("error", "")[:200]))
    print("%s files=%d bytes=%d rsync=%ss verified=%s" %
          (msg, len(files), total_bytes, elapsed,
           "".join("O" if v.get("match") else "X" for v in verified)))
    return 0 if ok else 1


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
