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
import re
import shutil
import unicodedata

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
            src = "study_yt"
            artist_new = str(m.get("artist") or "").strip()
            if not t:
                # beets fromfilename 패턴: ytTitle("아티스트 - 제목")에서 뽑는다
                cand = str(it.get("ytTitle") or "").strip()
                pf = parse_filename(cand) if cand else {}
                if pf.get("title"):
                    t = pf["title"]
                    src = "ytTitle_pattern"
                    if not artist_new:
                        artist_new = pf.get("artist", "")
                elif cand:
                    t = cand
                    src = "ytTitle"
            if t:
                it["title"] = t
                if not str(it.get("artist") or "").strip() and artist_new:
                    it["artist"] = normalize_artist(artist_new)
                it["meta_filled"] = src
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


# --- beets 패턴 흡수 (261223-OSS-005) ---
# 참고: external_oss/beets beetsplug/fromfilename.py PATTERNS · beets/util CHAR_REPLACE ·
#       beetsplug/fetchart.py 소스 우선순위(로컬 → 외부). 보고 전용, 자동 기입 없음.
FILENAME_PATTERNS = [
    r"^(?P<track>\d+)\.?\s*-\s*(?P<artist>.+?)\s*-\s*(?P<title>.+?)(\s*-\s*(?P<tag>.*))?$",
    r"^(?P<artist>.+?)\s*-\s*(?P<title>.+?)(\s*-\s*(?P<tag>.*))?$",
    r"^(?P<track>\d+)\.?[\s_-]+(?P<title>.+)$",
    r"^(?P<title>.+) by (?P<artist>.+)$",
    r"^(?P<title>.+)$",
]
CHANNEL_SUFFIX_RE = re.compile(r"\s*-\s*Topic\s*$", re.I)
CHANNEL_NAME_RE = re.compile(r"(Official|1theK|Mnet|원더케이|Jellyfish|STARSHIP|MBC|SBS|KBS)", re.I)


def parse_filename(name):
    """파일명(또는 ytTitle)에서 artist/title 후보를 뽑는다(beets fromfilename PATTERNS)."""
    stem = os.path.splitext(os.path.basename(str(name or "")))[0].strip()
    if not stem:
        return {}
    for pat in FILENAME_PATTERNS:
        m = re.match(pat, stem, re.I)
        if m and m.groupdict().get("title"):
            return {k: v.strip() for k, v in m.groupdict().items() if v}
    return {}


def normalize_artist(a):
    """'아티스트 - Topic' 같은 채널 꼬리를 떼고 공백을 정리한다."""
    a = str(a or "").strip()
    a = CHANNEL_SUFFIX_RE.sub("", a)
    return " ".join(a.split())


def is_channel_artist(a):
    """아티스트 칸이 채널명으로 보이는지(자동 기입 금지 후보)."""
    a = str(a or "").strip()
    return bool(a) and (bool(CHANNEL_SUFFIX_RE.search(a)) or bool(CHANNEL_NAME_RE.search(a)))


def norm_key(s):
    s = unicodedata.normalize("NFKC", str(s or "")).casefold()
    s = re.sub(r"[^\w가-힣]+", " ", s)
    return " ".join(s.split())


def cover_candidates(song):
    """커버 후보 우선순위(보고용): 로컬 곁파일 → youtube 썸네일."""
    cands = []
    fp = str(song.get("file_path") or "")
    if fp:
        side = os.path.splitext(fp)[0] + ".jpg"
        if os.path.exists(side):
            cands.append({"source": "local_sidecar", "url": side})
    vid = str(song.get("youtube_id") or song.get("id") or "").strip()
    if vid:
        cands.append({"source": "youtube_thumb", "url": "https://i.ytimg.com/vi/%s/hqdefault.jpg" % vid})
    return cands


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
    cn = Counter((norm_key(s.get("title")), norm_key(s.get("artist"))) for s in songs)
    ndups = [k for k, v in cn.items() if v > 1]
    channel_artists = sum(1 for s in songs if is_channel_artist(s.get("artist")))
    tag_artist_cand = sum(1 for s in songs
                          if not str(s.get("artist") or "").strip()
                          and any(t for t in (s.get("tags") or [])
                                  if str(t).strip() and "가수확인필요" not in str(t)))
    local_cover = sum(1 for s in songs
                      if str(s.get("file_path") or "") and
                      os.path.exists(os.path.splitext(str(s.get("file_path")))[0] + ".jpg"))
    cand_total = sum(len(cover_candidates(s)) for s in songs)
    return {"songs": len(songs), "no_title": no_title, "no_artist": no_artist,
            "no_cover_source": no_cover_src, "dup_title_artist_groups": len(dups),
            "dup_samples": dups[:5],
            "norm_dup_groups": len(ndups), "norm_dup_samples": ndups[:5],
            "channel_name_artists": channel_artists, "tag_artist_candidates": tag_artist_cand,
            "local_cover_sidecar": local_cover, "cover_candidates": cand_total}


def _fts_append(fts):
    import sqlite3
    from contextlib import closing
    songs, total = fts.fetch_catalog()
    by_id = {row["id"]: row for row in songs}
    if not by_id or len(by_id) != total or "" in by_id:
        raise ValueError("invalid catalog")
    path = fts.DB
    identity = path.stat()
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=3)) as db:
        def missing():
            return by_id.keys() - {r[0] for r in db.execute("SELECT id FROM songs")}
        fresh = missing()
        if not fresh:
            return {"added": 0, "total": total}
        lyrics = fts.load_lyrics()
        with db:
            db.execute("BEGIN IMMEDIATE")
            if not os.path.samestat(identity, path.stat()):
                raise RuntimeError("index changed")
            fresh = missing()
            for vid in sorted(fresh):
                song = by_id[vid]
                db.execute("INSERT INTO songs(id,title,artist,album,lyrics) VALUES (?,?,?,?,?)",
                           (vid, song["title"], song["artist"], song["album"],
                            fts.norm(fts.lyric_for(song, lyrics))))
            if missing() or not os.path.samestat(identity, path.stat()):
                raise RuntimeError("index verification failed")
        return {"added": len(fresh), "total": total}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    apply = a.apply and not a.dry_run
    st = fix_warmup(apply=apply)
    if apply and os.getenv("MUSIC_FTS_INCREMENTAL_V1", "1") != "0":
        try:
            import music_fts_build
            result = _fts_append(music_fts_build)
        except (Exception, SystemExit) as exc:
            print(json.dumps({"fts_error": type(exc).__name__}))
            raise SystemExit(1)
        import sys
        print(json.dumps({"fts": result}), file=sys.stderr)
    print(json.dumps({"mode": "apply" if apply else "dry-run", "warmup": st,
                      "metadata": report_metadata()}, ensure_ascii=False))


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
