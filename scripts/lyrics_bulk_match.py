#!/usr/bin/env python3
"""MuseWave 가사 미연결 곡 일괄 매칭 (261217-9917, 0원).

- /music-app/api/audio/list 의 곡 목록과 /mnt/nas_10tb/music/cache/lyrics_cache.json 을 견준다.
- 가사 캐시에 없는 곡만 /music-app/api/audio/lyrics 를 불러 캐시를 채운다.
- 야간 창(02~05시) 안에서만 돈다: 낮에 부르면 바로 끝낸다(nightly_window_guard 규칙).
- 상태: /mnt/nas_10tb/music/lyrics_bulk_match_state.json
- 쓰는 법: python3 lyrics_bulk_match.py [--budget-sec 100] [--workers 3] [--limit 400] [--force] [--dry-run]
"""
import argparse, json, os, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta

BASE = "http://127.0.0.1:8082"
CACHE = "/mnt/nas_10tb/music/cache/lyrics_cache.json"
STATE = "/mnt/nas_10tb/music/lyrics_bulk_match_state.json"
KST = timezone(timedelta(hours=9))


def _in_night():
    h = datetime.now(KST).hour
    return 2 <= h < 5


def _load_json(p, default):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _norm(s):
    return str(s or "").strip().lower()


def _key(artist, title):
    return _norm(artist) + " - " + _norm(title)


def _missing():
    d = json.loads(urllib.request.urlopen(BASE + "/music-app/api/audio/list", timeout=15).read())
    # 261220-445: 곡목록·캐시 모양이 깨져도 정상 곡은 이어서 본다
    rows = d.get("tracks", []) if isinstance(d, dict) else []
    tracks = [t for t in rows if isinstance(t, dict) and t.get("scope") != "b" and t.get("origin") != "기본"] if isinstance(rows, list) else []
    lc = _load_json(CACHE, [])
    have = set()
    for e in lc if isinstance(lc, list) else []:
        if not isinstance(e, dict):
            continue
        _data = e.get("data")
        if isinstance(_data, dict) and _data.get("miss"):
            continue
        a = e.get("artist")
        t = e.get("title")
        if not t and "|" in str(e.get("track_id") or ""):
            a, t = str(e["track_id"]).split("|", 1)
        if t:
            have.add(_key(a, t))
    out = []
    for t in tracks:
        k = _key(t.get("artist"), t.get("title"))
        if k not in have:
            out.append((t.get("artist") or "", t.get("title") or "", t.get("duration") or 0, k))
    return out, len(tracks)


def _fetch(a, t, dur):
    try:
        _dur = int(float(dur or 0))
    except (TypeError, ValueError):
        _dur = 0
    q = urllib.parse.urlencode({"artist": a, "title": t, "duration": _dur})
    try:
        r = json.loads(urllib.request.urlopen(BASE + "/music-app/api/audio/lyrics?" + q, timeout=25).read())
        if not isinstance(r, dict):
            return False, "깨진 응답"
        _ok=r.get("ok"); return (_ok is True or (isinstance(_ok,str) and _ok.strip().lower() in ('true','1','yes'))), r.get("error") or ""  # 261220-1738D 문자열 false 방어
    except Exception as e:
        return False, str(e)[:80]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget-sec", type=int, default=90)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--limit", type=int, default=400)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    # 261220-445: 음수·0 작업자는 조용히 성공으로 끝내지 않는다
    if a.budget_sec < 0 or a.workers < 1 or a.limit < 0:
        print(json.dumps({"ok": False, "error": "--budget-sec·--limit는 0 이상, --workers는 1 이상이어야 해요"}, ensure_ascii=False))
        return 2
    st = _load_json(STATE, {})
    if not isinstance(st, dict):
        st = {}
    if not _in_night() and not a.force:
        st.update({"last_check": time.strftime("%Y-%m-%d %H:%M:%S"), "decision": "defer_to_nightly_02_05"})
        try:
            json.dump(st, open(STATE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
        print(json.dumps({"ok": True, "decision": "defer_to_nightly_02_05"}, ensure_ascii=False))
        return 0

    t0 = time.time()
    try:
        miss, total = _missing()
    except Exception as e:
        print(json.dumps({"ok": False, "error": "list_fail:" + str(e)[:100]}, ensure_ascii=False))
        return 1
    # 261220-1738D: 곡목록 0건은 성공이 아니다
    if total <= 0:
        print(json.dumps({"ok": False, "error": "total_songs 0", "total": total, "missing": len(miss)}, ensure_ascii=False)); return 1
    st["total_songs"] = total
    st["missing_before"] = len(miss)
    if a.dry_run:
        print(json.dumps({"ok": True, "dry_run": True, "total": total, "missing": len(miss), "sample": miss[:3]}, ensure_ascii=False))
        return 0

    todo = miss[: a.limit]
    ok = fail = 0
    done = 0
    with ThreadPoolExecutor(max_workers=max(1, a.workers)) as ex:
        it = iter(todo)
        futs = {}
        while True:
            while len(futs) < a.workers and (time.time() - t0) < a.budget_sec:
                try:
                    a_, t_, d_, k_ = next(it)
                except StopIteration:
                    break
                futs[ex.submit(_fetch, a_, t_, d_)] = k_
            if not futs:
                break
            for f in list(futs):
                if f.done():
                    k_ = futs.pop(f)
                    try:
                        good, _err = f.result()
                    except Exception:
                        good = False
                    ok += 1 if good else 0
                    fail += 0 if good else 1
                    done += 1
            if (time.time() - t0) >= a.budget_sec:
                break
            time.sleep(0.05)
        for f in list(futs):
            try:
                good, _ = f.result(timeout=25)
            except Exception:
                good = False
            ok += 1 if good else 0
            fail += 0 if good else 1
            done += 1

    st.update({
        "last_run": time.strftime("%Y-%m-%d %H:%M:%S"),
        "decision": "ran",
        "tried": done, "ok": ok, "fail": fail,
        "elapsed_sec": round(time.time() - t0, 1),
        "missing_after_estimate": len(miss) - ok,
    })
    try:
        json.dump(st, open(STATE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    _success = not (miss and done == 0) and not (done > 0 and ok == 0)  # 261220-1738D 시도0·전부실패 성공위장 방어
    print(json.dumps({"ok": _success, "total": total, "missing_before": len(miss), "tried": done, "ok_count": ok, "fail": fail,
                      "elapsed_sec": round(time.time() - t0, 1)}, ensure_ascii=False))
    return 0 if _success else 1


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main() or 0)
