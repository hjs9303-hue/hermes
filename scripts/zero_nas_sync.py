#!/usr/bin/env python3
"""zero_nas_sync.py — N100→NAS 1회 증분 백업 + 502 감시기 (261218-67)

토큰 0원(LLM 호출 없음). rsync --link-dest 로 하루 1회 증분 스냅샷, 그리고
브리지(8090)/대시보드(8082) 502·무응답을 상태 파일로 남긴다.

  python3 zero_nas_sync.py --status              # 지금 상태만(백업 안 함)
  python3 zero_nas_sync.py --dry-run             # 백업 미리보기(쓰기 0)
  python3 zero_nas_sync.py --apply               # 실제 증분 백업 1회
  python3 zero_nas_sync.py --apply --force       # 야간 창(02~05시) 무시
  python3 zero_nas_sync.py --watch-only          # 502 감시만(백업 없음)

원칙
- 백업은 하루 1회(같은 날 이미 성공했으면 건너뛴다). 기본은 야간 창 밖에서 거부.
- 증분: 최신 스냅샷을 --link-dest 로 물려 바뀐 파일만 새로 쓴다.
- 대상은 'N100 로컬 이관 작업물' 화이트리스트만. NAS 쪽을 소스로 삼지 않는다.
- 성공 판정은 rsync 종료코드 0 + 파일 수 확인. 실패는 상태 파일에 남기고 2 재시작 안 함.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
STATE = "/home/fred9303/.hermes/runtime/state/zero_nas_sync.json"
DEST_ROOT = "/mnt/nas_10tb/hermes/99_시스템_운영_백업/n100_이관"
NAS_MOUNT = "/mnt/nas_10tb"
KEEP_DAYS = 7

# N100 로컬 이관 작업물(화이트리스트) — 경로 → 이름
SOURCES = [
    ("/home/fred9303/.hermes/scripts", "scripts", []),
    # data 전체는 7.3GB(study_yt 등)라 JSON/작은 파일만 담는다.
    ("/home/fred9303/.hermes/services/runtime/dashboard/data", "dashboard_data",
     ["--exclude=study_yt/", "--exclude=study_yt_nonmusic/", "--exclude=quality_cache/",
      "--exclude=cover_cache/", "--exclude=backups/"]),
]

PROBES = [
    ("bridge_ping", "http://127.0.0.1:8090/ping"),
    ("bridge_events", "http://127.0.0.1:8090/events?limit=1"),
    ("dashboard_health", "http://127.0.0.1:8082/health"),
]


def _kst_now():
    return datetime.now(KST)


def _in_night():
    return 2 <= _kst_now().hour < 5


def _load():
    try:
        return json.load(open(STATE, encoding="utf-8"))
    except Exception:
        return {}


def _save(st):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp = STATE + ".tmp"
    json.dump(st, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)


def probe(url, timeout=5):
    """(코드, 상태문자열). 401/404 도 '응답함'이다. 502/503·타임아웃만 이상."""
    try:
        r = urllib.request.urlopen(url, timeout=timeout)
        return r.status, "ok"
    except urllib.error.HTTPError as e:
        if e.code in (502, 503, 504):
            return e.code, f"http_{e.code}"
        return e.code, "ok_http_" + str(e.code)
    except Exception as exc:
        return 0, "down:" + str(exc)[:60]


def watch():
    out = {}
    bad = []
    for name, url in PROBES:
        code, st = probe(url)
        out[name] = {"code": code, "state": st}
        if st.startswith("http_5") or st.startswith("down"):
            bad.append(name)
    try:
        du = shutil.disk_usage("/")
        out["disk"] = {"used_pct": round(du.used * 100.0 / du.total, 1), "free_gb": round(du.free / 1e9, 1)}
    except Exception:
        pass
    return out, bad


def backup(apply_, force):
    day = _kst_now().strftime("%Y-%m-%d")
    st = _load()
    if not apply_:
        return {"mode": "dry_run", "day": day}
    if not os.path.ismount(NAS_MOUNT):
        return {"ok": False, "error": "nas_not_mounted"}
    if not _in_night() and not force:
        return {"ok": False, "error": "outside_night_window", "hint": "02~05시에 돌거나 --force"}
    if st.get("last_ok_day") == day and not force:
        return {"ok": True, "skipped": "already_done_today", "day": day}
    if not shutil.which("rsync"):
        return {"ok": False, "error": "rsync_missing"}

    today_dir = os.path.join(DEST_ROOT, day)
    os.makedirs(DEST_ROOT, exist_ok=True)
    # 이전 스냅샷(가장 최근)을 기준으로 증분
    prev = None
    try:
        snaps = sorted(d for d in os.listdir(DEST_ROOT) if d[:4] == "20" and d < day)
        if snaps:
            prev = os.path.join(DEST_ROOT, snaps[-1])
    except Exception:
        pass

    res = {"day": day, "dest": today_dir, "prev": prev, "rsync": []}
    rc_all = 0
    for src, name, excludes in SOURCES:
        if not os.path.isdir(src):
            res["rsync"].append({"src": src, "skipped": "missing"})
            continue
        dst = os.path.join(today_dir, name)
        os.makedirs(dst, exist_ok=True)
        cmd = ["rsync", "-a", "--delete", "--no-owner", "--no-group", "--stats"]
        cmd += list(excludes)
        if prev and os.path.isdir(os.path.join(prev, name)):
            cmd += ["--link-dest=" + os.path.join(prev, name)]
        cmd += [src + "/", dst + "/"]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
        nfiles = sum(len(fs) for _, _, fs in os.walk(dst))
        res["rsync"].append({"src": src, "rc": p.returncode, "files": nfiles, "tail": (p.stderr or p.stdout or "")[-300:]})
        rc_all = rc_all or p.returncode
        # 성공 판정: rc 0 + 파일이 1개 이상 실제로 있음
        if p.returncode == 0 and nfiles == 0:
            rc_all = rc_all or 3

    res["ok"] = rc_all == 0
    if res["ok"]:
        st["last_ok_day"] = day
        st["last_ok_ts"] = _kst_now().strftime("%Y-%m-%d %H:%M:%S")
        # 오래된 스냅샷 정리(7일)
        try:
            cutoff = (_kst_now() - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
            for d in os.listdir(DEST_ROOT):
                if d[:4] == "20" and d < cutoff:
                    shutil.rmtree(os.path.join(DEST_ROOT, d), ignore_errors=True)
                    res.setdefault("pruned", []).append(d)
        except Exception:
            pass
    else:
        st["last_fail_ts"] = _kst_now().strftime("%Y-%m-%d %H:%M:%S")
    st["last_backup"] = res
    _save(st)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--watch-only", action="store_true")
    a = ap.parse_args()

    st = _load()
    w, bad = watch()
    st["watch"] = w
    st["watch_ts"] = _kst_now().strftime("%Y-%m-%d %H:%M:%S")
    st["bad_probes"] = bad

    if a.status or a.watch_only:
        _save(st)
        print(json.dumps({"watch_ts": st["watch_ts"], "probes": w, "bad": bad,
                          "last_ok_day": st.get("last_ok_day")}, ensure_ascii=False))
        return 0 if not bad else 1

    r = backup(bool(a.apply) and not a.dry_run, a.force)
    # backup() 이 스스로 state 를 저장하므로(성공일 때 last_ok_day 를 남김) 다시 읽어 합친다.
    st2 = _load()
    st2["watch"] = w
    st2["watch_ts"] = st["watch_ts"]
    st2["bad_probes"] = bad
    st2["last_backup"] = r
    st = st2
    _save(st)
    print(json.dumps({"watch": w, "bad": bad, "backup": r}, ensure_ascii=False)[:1500])
    if bad:
        return 1
    return 0 if r.get("ok", True) else 1


if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_nas_sync', 1, True)
    sys.exit(main())
