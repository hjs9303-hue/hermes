#!/usr/bin/env python3
"""내 음악 가수들의 새 앨범을 매일 확인해요 (261213 새 앨범 알림).

- 읽는 것: data/my_artists.json (앱이 하루 1번 보내요. 없으면 오늘 멜론 차트 가수로 씨를 뿌려요)
- 확인하는 곳: 아이튠즈 검색 (키 없이 쓸 수 있어요. 나라를 정하지 않으면 미국 가게에서 찾아요)
- 남기는 것: data/music_new_albums.json (14일 안에 나온 앨범만)
- 부르는 곳: 매일 09:00 music_chart_daily_sync.py가 불러요. 손으로 돌릴 수도 있어요.
"""
import glob
import sys
import json
import os
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

DASH = Path("/home/fred9303/.hermes/services/runtime/dashboard")
DATA = DASH / "data"
ARTISTS_FILE = DATA / "my_artists.json"
ALIASES_FILE = DATA / "music_artist_aliases.json"
OUT_FILE = DATA / "music_new_albums.json"
WINDOW_DAYS = 14
MAX_ARTISTS = 200
ITUNES = "https://itunes.apple.com/search"


def _norm(s):
    return " ".join(str(s or "").split()).lower()


def _query_names(artist):
    """가수 이름에서 검색어를 뽑아요: 본이름 + 괄호 안 영문명 + 괄호 앞 이름."""
    names = [artist]
    names.extend(re.findall(r"\(([^)]+)\)", artist))
    base = re.sub(r"\([^)]*\)", "", artist).strip()
    if base:
        names.append(base)
    out, seen = [], set()
    for n in names:
        n = " ".join(str(n).split())
        if n and _norm(n) not in seen:
            seen.add(_norm(n))
            out.append(n)
    return out


def _alias_names(artist):
    """별명 표(한글 이름 → 공식 영문명)에서 검색어를 더 가져와요."""
    try:
        raw = json.loads(ALIASES_FILE.read_text(encoding="utf-8"))
        table = raw.get("artists") if isinstance(raw, dict) else None
        if not isinstance(table, dict):
            return []
        for ko, info in table.items():
            if not isinstance(info, dict):
                info = {}
            aliases = info.get("aliases")
            if isinstance(aliases, str):
                aliases = [aliases]
            elif not isinstance(aliases, list):
                aliases = []
            names = [ko, info.get("official") or ""] + aliases
            names = [x for x in names if isinstance(x, str) and x.strip()]
            if _norm(artist) in {_norm(x) for x in names}:
                return names
    except (OSError, ValueError):
        pass
    return []


def _itunes_search(term, limit=5):
    q = {"term": term, "entity": "album", "limit": str(limit)}
    url = ITUNES + "?" + urllib.parse.urlencode(q)
    req = urllib.request.Request(url, headers={"User-Agent": "MuseWave/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8", "ignore"))


def _load_artists():
    try:
        raw = json.loads(ARTISTS_FILE.read_text(encoding="utf-8"))
        arts = raw.get("artists") if isinstance(raw, dict) else None
        if isinstance(arts, list):
            out = []
            for a in arts:
                s = " ".join(str(a or "").split())
                if s and s != "가수 미상" and s not in out:
                    out.append(s)
            if out:
                return out
    except (OSError, ValueError):
        pass
    # 씨 뿌리기: 최신 멜론 차트 가수 (앱이 아직 가수를 안 보냈을 때)
    files = sorted(glob.glob(str(DATA / "music_chart_20*.json")))
    for fp in reversed(files):
        try:
            d = json.loads(Path(fp).read_text(encoding="utf-8"))
            items = d.get("items") if isinstance(d, dict) else None
            if not isinstance(items, list):
                continue
            out = []
            for it in items:
                if not isinstance(it, dict):
                    continue  # 261220-167: 깨진 차트 항목 때문에 새앨범 확인이 죽지 않게
                s = " ".join(str(it.get("artist") or "").split())
                if s and s != "가수 미상" and s not in out:
                    out.append(s)
            if out:
                return out
        except (OSError, ValueError):
            continue
    return []


def check():
    now = datetime.now(ZoneInfo("Asia/Seoul"))
    cutoff = (now - timedelta(days=WINDOW_DAYS)).date()
    artists = _load_artists()[:MAX_ARTISTS]
    search_ok = 0
    albums = []
    seen_keys = set()
    for artist in artists:
        variants = set()
        for qn in _query_names(artist) + _alias_names(artist):
            variants.add(_norm(qn))
        if not variants:
            continue
        found = []
        for qn in _query_names(artist) + _alias_names(artist):
            try:
                d = _itunes_search(qn, limit=5)
            except Exception:
                continue
            results = d.get("results") if isinstance(d, dict) else None
            if not isinstance(results, list):
                # 261220-1744B: 깨진 응답 모양은 조회 성공으로 세지 않는다
                continue
            search_ok += 1
            for r in results:
                if not isinstance(r, dict):
                    continue  # 261220-167: 깨진 앨범 항목만 건너뜀
                an = _norm(r.get("artistName"))
                # 261220-1088: 빈 가수명은 어느 이름에도 포함돼 통과하므로 건너뛴다
                if not an or (an not in variants and not any(v in an or an in v for v in variants)):
                    continue
                rel = str(r.get("releaseDate") or "")[:10]
                try:
                    rel_d = datetime.strptime(rel, "%Y-%m-%d").date()
                except ValueError:
                    continue
                if rel_d < cutoff or rel_d > now.date():
                    continue
                found.append({
                    "artist": artist,
                    "album": str(r.get("collectionName") or "").strip(),
                    "release_date": rel,
                    "artwork": str(r.get("artworkUrl100") or "").replace("100x100bb.jpg", "600x600bb.jpg"),
                    "collection_id": r.get("collectionId"),
                    "track_count": r.get("trackCount"),
                })
            time.sleep(0.15)
            if found:
                break
        found.sort(key=lambda x: x["release_date"], reverse=True)
        for f in found[:2]:
            k = (f["artist"], f["album"], f["release_date"])
            if k in seen_keys or not f["album"]:
                continue
            seen_keys.add(k)
            albums.append(f)
    albums.sort(key=lambda x: x["release_date"], reverse=True)
    # 확인할 가수가 없거나 조회가 전부 실패하면 빈 결과로 기존 파일을 덮지 않는다
    if not artists or search_ok == 0:
        why = "확인할 가수가 없어요" if not artists else "조회 전부 실패"
        print(why, file=sys.stderr)
        return {"ok": False, "error": why, "checked_at": now.isoformat(timespec="seconds"),
                "artists_checked": len(artists), "count": 0, "albums": []}
    payload = {
        "ok": True,
        "checked_at": now.isoformat(timespec="seconds"),
        "artists_checked": len(artists),
        "count": len(albums),
        "albums": albums,
    }
    try:
        OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = OUT_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, OUT_FILE)
    except OSError as e:
        # 261220-390: 저장 실패는 traceback 대신 ok 거짓으로 알린다
        payload["ok"] = False
        payload["error"] = f"결과 저장 실패: {OUT_FILE} ({e})"
        print(payload["error"], file=sys.stderr)
    return payload


USAGE = "사용법: music_new_album_check.py [--help]\n  인자 없이 실행하면 새 앨범을 확인해 music_new_albums.json에 반영합니다.\n  -h/--help: 이 도움말만 보여주고 조회·쓰기 없이 끝납니다."

def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["-h"], ["--help"]):
        print(USAGE); return 0
    if args:
        print(USAGE, file=sys.stderr); return 2
    r = check()
    print("checked_at=%s artists=%s new=%s" % (r.get("checked_at"), r.get("artists_checked"), r.get("count")))
    for a in r.get("albums", [])[:10]:
        print("  %s - %s (%s)" % (a["artist"], a["album"], a["release_date"]))
    return 0 if r.get("ok") else 1

if __name__ == "__main__":
    raise SystemExit(main())
