#!/usr/bin/env python3
"""zero_music_match.py — MuseWave 가사·제목 0원 일괄 매칭기 (261218-61)

토큰 0원. 공개 LRC(lrclib.net) + 정규식만으로 미연결 가사 매칭·제목 불량을 훑는다.

  python3 zero_music_match.py --dry-run --limit 20     # 미리보기, 아무것도 안 씀
  python3 zero_music_match.py --limit 40 --secs 60     # 실제 캐시에 반영(백업·합치기로)
  python3 zero_music_match.py --report-only            # 현재 미연결·불량 수만

원칙
- 쓰기 전에 백업(lyrics_cache.json.bak_zero_<ts>)을 남기고, 원자적 교체(tmp→replace).
- 다른 작업자가 그 사이 캐시를 늘렸으면 잃지 않도록, 쓸 때 현재 파일을 다시 읽어 내 몫만 더한다.
- 이미 'miss' 로 실패 기록된 곡은 --retry-miss 없이는 다시 안 건드린다(호출 절약).
- 매칭은 정규화(소문자·괄호·feat 제거) 제목+가수 이름으로 찾고, 길이가 ±6초 안이면 채택.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime

LIST_URL = "http://127.0.0.1:8082/music-app/api/audio/list"
CACHE = "/mnt/nas_10tb/music/cache/lyrics_cache.json"
STATE = "/mnt/nas_10tb/music/zero_music_match_state.json"
LRCLIB = "https://lrclib.net/api/search"
UA = "MuseWave-lyrics-matcher/1.0 (personal use)"
# AA037: 깨진 링크·가사 누락 곡을 "복구 후보 목록"으로만 남긴다(곡 교체·삭제 없음).
ISO = os.path.expanduser("~/.hermes/services/runtime/dashboard/data/music_video_isolation.json")
CAND = os.path.expanduser("~/.hermes/services/runtime/dashboard/data/music_recover_candidates.json")


def _norm(s):
    s = str(s or "").lower()
    s = re.sub(r"\(.*?\)|\[.*?\]", " ", s)
    s = re.sub(r"\b(feat\.?|ft\.?|featuring|prod\.?|remix|ver\.?|version)\b.*$", " ", s)
    s = re.sub(r"[^0-9a-z가-힣]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _load_cache():
    try:
        d = json.load(open(CACHE, encoding="utf-8"))
        return d if isinstance(d, list) else []
    except Exception:
        return []


def _index(cache):
    """artist|title 및 key/track_id 로 빠른 조회."""
    ix = {}
    for e in cache:
        if not isinstance(e, dict):
            continue
        for k in (
            f"{str(e.get('artist') or '').lower()} - {str(e.get('title') or '').lower()}",
            str(e.get("track_id") or "").lower(),
        ):
            if k:
                ix[k] = e
    return ix


def _tracks():
    # 261220-429: 곡목록 조회 실패는 traceback이 아니라 또렷한 실패로 알린다
    try:
        d = json.loads(urllib.request.urlopen(LIST_URL, timeout=20).read())
    except Exception as exc:
        raise RuntimeError(f"곡목록을 불러오지 못했어요: {exc}") from exc
    if not isinstance(d, dict):
        return []
    tracks = d.get("tracks")
    if not isinstance(tracks, list):
        return []
    return [t for t in tracks if isinstance(t, dict) and t.get("scope") != "b" and t.get("origin") != "기본"]


def _dur(v):
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _bad_meta(s):
    a = str(s.get("artist") or "").strip()
    t = str(s.get("title") or "").strip()
    return (not a) or (not t) or any(k in a for k in ("미상", "Unknown", "unknown", "Various")) or "http" in t.lower()


def _missing(tracks, ix):
    out = []
    for s in tracks:
        a = str(s.get("artist") or "").strip()
        t = str(s.get("title") or "").strip()
        e = ix.get(f"{a.lower()} - {t.lower()}") or ix.get(str(s.get("id") or "").lower())
        # 261220-239: 깨진·빈 가사자료는 있는 것으로 세지 않는다
        data = e.get("data") if isinstance(e, dict) else None
        has = isinstance(data, dict) and not data.get("miss") and bool(
            (isinstance(data.get("lyrics"), str) and data["lyrics"].strip())
            or (isinstance(data.get("synced"), list) and data["synced"]))
        if not has:
            out.append(s)
    return out


def _recover_candidates(miss):
    """가사 누락 곡 + oEmbed 격리(깨진 링크) 곡을 복구 후보로 모은다.
    실제 곡 교체·삭제는 하지 않는다. 후보 목록까지만 만든다."""
    lyr = [{"artist": str(s.get("artist") or ""), "title": str(s.get("title") or ""),
            "video_id": str(s.get("video_id") or s.get("id") or ""),
            "reason": "no_lyrics"} for s in miss]
    link = []
    try:
        d = json.load(open(ISO, encoding="utf-8"))
        for r in (d.get("isolated") or []):
            if isinstance(r, dict) and r.get("video_id"):
                link.append({"video_id": r["video_id"], "status": r.get("status"),
                             "checked_at": r.get("checked_at"),
                             "reason": r.get("reason") or "oembed_blocked"})
    except Exception:
        pass
    return lyr, link


def _write_candidates(miss, songs):
    lyr, link = _recover_candidates(miss)
    out = {"updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
           "songs": songs,
           "lyrics_missing_count": len(lyr),
           "links_broken_count": len(link),
           "lyrics_missing": lyr[:500],
           "links_broken": link}
    os.makedirs(os.path.dirname(CAND), exist_ok=True)
    tmp = CAND + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    os.replace(tmp, CAND)
    print(json.dumps({"candidates_written": True, "path": CAND,
                      "lyrics_missing": len(lyr), "links_broken": len(link)}, ensure_ascii=False))


def _search(artist, title, dur):
    q = urllib.parse.urlencode({"artist_name": artist, "track_name": title})
    req = urllib.request.Request(LRCLIB + "?" + q, headers={"User-Agent": UA})
    try:
        rows = json.loads(urllib.request.urlopen(req, timeout=20).read())
    except Exception as exc:
        return None, "http:" + str(exc)[:60]
    if not isinstance(rows, list) or not rows:
        return None, "not_found"
    best = None
    for r in rows:
        if not isinstance(r, dict):
            continue
        rd = _dur(r.get("duration"))
        if dur and rd and abs(rd - _dur(dur)) > 6:
            continue
        score = 1 if (isinstance(r.get("syncedLyrics"), str) and r.get("syncedLyrics")) or (isinstance(r.get("plainLyrics"), str) and r.get("plainLyrics")) else 0
        if score and (best is None or score > best[0]):
            best = (score, r)
    if not best:
        return None, "no_duration_match"
    r = best[1]
    synced = []
    for line in (r.get("syncedLyrics") if isinstance(r.get("syncedLyrics"), str) else "").splitlines():
        m = re.match(r"\[(\d+):(\d+(?:\.\d+)?)\]\s*(.*)", line.strip())
        if m:
            synced.append([round(int(m.group(1)) * 60 + float(m.group(2)), 2), m.group(3).strip()])
    plain = (r.get("plainLyrics") if isinstance(r.get("plainLyrics"), str) else "").strip()
    if not synced and not plain:
        return None, "empty_lyrics"
    return {
        "lyrics": plain or "\n".join(x[1] for x in synced),
        "synced": synced if synced else [],
        "source": "lrclib",
        "dur": str(int(_dur(r.get("duration")) or _dur(dur))),
        "shift": "0",
        "deroll": "0",
    }, "ok"


def _atomic_write(cache):
    tmp = CACHE + ".tmp_zero"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False)
    os.replace(tmp, CACHE)


def _backup():
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    dst = f"{CACHE}.bak_zero_{ts}"
    try:
        with open(CACHE, "rb") as a, open(dst, "wb") as b:
            b.write(a.read())
        return dst
    except Exception:
        return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=40)
    ap.add_argument("--secs", type=int, default=60, help="이 시간 예산을 넘기면 멈춘다")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--report-only", action="store_true")
    ap.add_argument("--retry-miss", action="store_true")
    ap.add_argument("--candidates", action="store_true",
                    help="깨진 링크·가사 누락 곡을 복구 후보 목록으로 남긴다(교체·삭제 없음)")
    a = ap.parse_args()
    # 261220-429: 음수 개수·시간은 조용히 성공으로 끝내지 말고 rc2로 막는다
    if a.limit < 0 or a.secs < 0:
        print(json.dumps({"ok": False, "error": "--limit와 --secs는 0 이상이어야 해요"}, ensure_ascii=False))
        return 2
    t0 = time.time()
    cache = _load_cache()
    ix = _index(cache)
    try:
        tracks = _tracks()
    except RuntimeError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    miss = _missing(tracks, ix)
    bad = [s for s in tracks if _bad_meta(s)]
    print(json.dumps({
        "songs": len(tracks), "cache_entries": len(cache),
        "no_lyrics": len(miss), "bad_meta": len(bad),
        "bad_meta_samples": [(str(s.get("artist")) + " - " + str(s.get("title")))[:50] for s in bad[:5]],
    }, ensure_ascii=False))
    if a.candidates:
        _write_candidates(miss, len(tracks))
    if a.report_only:
        return

    def _is_miss(s):
        e = ix.get(f"{str(s.get('artist') or '').lower()} - {str(s.get('title') or '').lower()}")
        data = e.get("data") if isinstance(e, dict) else None
        return bool(data.get("miss")) if isinstance(data, dict) else False
    todo = [s for s in miss if a.retry_miss or not _is_miss(s)]
    if a.dry_run:
        print(json.dumps({"dry_run": True, "would_try": len(todo), "sample": [
            (str(s.get("artist"))[:20], str(s.get("title"))[:30]) for s in todo[:5]
        ]}, ensure_ascii=False))
        return

    added, failed, tried = [], [], 0
    by_key = {}
    for s in cache:
        if isinstance(s, dict) and s.get("artist") and s.get("title"):
            by_key[(str(s["artist"]).lower(), str(s["title"]).lower())] = s

    for s in todo[: max(0, a.limit)]:
        if time.time() - t0 > a.secs:
            break
        artist = str(s.get("artist") or "").strip()
        title = str(s.get("title") or "").strip()
        dur = _dur(s.get("duration"))
        tried += 1
        data, why = _search(artist, title, dur)
        if data is None:
            # 실패도 30일간 기억해서 쓸데없는 호출을 줄인다
            failed.append((artist[:20], title[:24], why))
            continue
        tid = f"{artist.strip().lower()}|{title.strip().lower()}"
        entry = {"track_id": tid, "key": [artist.strip().lower(), title.strip().lower()],
                 "artist": artist, "title": title, "data": data}
        by_key[(artist.lower(), title.lower())] = entry
        added.append((artist[:20], title[:24], len(data.get("synced") or [])))

    print(json.dumps({"tried": tried, "matched": len(added), "failed": len(failed),
                      "elapsed_sec": round(time.time() - t0, 1),
                      "matched_samples": added[:8], "fail_samples": failed[:5]}, ensure_ascii=False))
    if added:
        # 다른 작업자가 늘린 몫을 지우지 않도록, 쓰기 직전 파일을 다시 읽어 합친다
        fresh = _load_cache()
        fk = {(str(e.get("artist") or "").lower(), str(e.get("title") or "").lower()) for e in fresh if isinstance(e, dict)}
        for e in by_key.values():
            k = (str(e["artist"]).lower(), str(e["title"]).lower())
            if k not in fk:
                fresh.append(e)
        bk = _backup()
        # 261220-1800D: 백업 실패 시 덮어쓰지 않고 또렷이 실패한다
        if not bk:
            print(json.dumps({"ok": False, "written": False, "error": "캐시 백업에 실패해 덮어쓰지 않았어요"}, ensure_ascii=False))
            return 1
        _atomic_write(fresh)
        print(json.dumps({"written": True, "cache_entries": len(fresh), "backup": bk}, ensure_ascii=False))
    try:
        st = {"ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "tried": tried,
              "matched": len(added), "failed": len(failed), "no_lyrics_before": len(miss)}
        json.dump(st, open(STATE, "w", encoding="utf-8"), ensure_ascii=False)
    except Exception as exc:
        # 261220-1800D: 상태기록 실패를 숨기지 않는다
        print(json.dumps({"ok": False, "error": "상태기록 쓰기 실패: %s" % str(exc)[:120]}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_music_match', 1, True)
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main() or 0)
