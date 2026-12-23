#!/usr/bin/env python3
"""music_auto_meta_zero.py — 0토큰 음악 메타 자동 보정 (261223-MUSIC-010)

1) music_warmup_<date>.json 의 title 이 빈 자리표시자 줄(search:/playlist: 대기 행)을
   data/study_yt/<videoId>.json 의 실제 제목·아티스트로 채운다.
2) 그래도 메타가 없는 빈 줄은 지우지 않고 data/warmup_orphans.json 으로 옮긴다(delete=0).
3) music_metadata.json(NAS) 은 읽기만 해서 빈 아티스트·중복 제목+아티스트·커버 원천
   (youtube_id) 현황을 보고한다(자동 기입 없음 — 채널명은 아티스트가 아니므로).
사용: python3 music_auto_meta_zero.py [--dry-run] [--apply]
"""
import argparse
import datetime
import glob
import json
import os
import shutil

HOME = "/home/fred9303"
DASH = HOME + "/.hermes/services/runtime/dashboard"
DATA = DASH + "/data"
NAS_META = "/mnt/nas_10tb/music/music_metadata.json"
ORPHAN = DATA + "/warmup_orphans.json"


def _read(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def _write(p, obj, backup_tag="kr3_mauto"):
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    if os.path.exists(p):
        shutil.copy2(p, p + ".bak_" + backup_tag + "_" + ts)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(tmp, p)


def _yt_meta(vid):
    if not vid:
        return {}
    try:
        return _read(DATA + "/study_yt/" + vid + ".json")
    except (OSError, ValueError):
        return {}


def fix_warmup(apply=False):
    stats = {"files_changed": 0, "filled": 0, "orphaned": 0, "empty_before": 0}
    try:
        orphans = _read(ORPHAN).get("items", [])
    except (OSError, ValueError):
        orphans = []
    for p in sorted(glob.glob(DATA + "/music_warmup_*.json")):
        st = _read(p)
        items = st.get("items") or []
        changed = False
        keep = []
        for it in items:
            if str(it.get("title") or "").strip():
                keep.append(it)
                continue
            stats["empty_before"] += 1
            vid = it.get("videoId") or ""
            m = _yt_meta(vid)
            t = str(m.get("title") or "").strip()
            if t:
                it["title"] = t
                if not str(it.get("artist") or "").strip():
                    it["artist"] = str(m.get("artist") or "").strip()
                it["meta_filled"] = "study_yt"
                stats["filled"] += 1
                changed = True
                keep.append(it)
                continue
            orphans.append({"file": os.path.basename(p), "moved_at":
                            datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "item": it})
            stats["orphaned"] += 1
            changed = True
        if changed:
            stats["files_changed"] += 1
            if apply:
                st["items"] = keep
                _write(p, st)
    if apply and stats["orphaned"]:
        _write(ORPHAN, {"updated": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "note": "title 없는 빈 자리표시자 줄(메타 없음). 삭제 아님, 보관.",
                        "items": orphans})
    return stats


def report_metadata():
    try:
        songs = _read(NAS_META).get("songs", [])
    except (OSError, ValueError):
        return {"error": "metadata unreadable"}
    from collections import Counter
    no_artist = sum(1 for s in songs if not str(s.get("artist") or "").strip())
    no_title = sum(1 for s in songs if not str(s.get("title") or "").strip())
    no_cover_src = sum(1 for s in songs if not str(s.get("youtube_id") or s.get("id") or "").strip())
    c = Counter((str(s.get("title", "")).strip().lower(), str(s.get("artist", "")).strip().lower()) for s in songs)
    dups = [k for k, v in c.items() if v > 1]
    return {"songs": len(songs), "no_title": no_title, "no_artist": no_artist,
            "no_cover_source": no_cover_src, "dup_title_artist_groups": len(dups),
            "dup_samples": dups[:5]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    st = fix_warmup(apply=a.apply)
    print(json.dumps({"mode": "apply" if a.apply else "dry-run", "warmup": st,
                      "metadata": report_metadata()}, ensure_ascii=False))


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
