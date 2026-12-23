#!/usr/bin/env python3
"""music_fts_build.py — 음악 검색용 SQLite FTS5 색인 (261217-DB02).

- 곡 정보 /mnt/nas_10tb/music/music_metadata.json (972곡)
- 가사   /mnt/nas_10tb/music/cache/lyrics_cache.json (254곡)
 둘을 한 표(songs, FTS5: title/artist/lyrics)로 합쳐 ~/.hermes/services/runtime/dashboard/music_search.db 에 쓴다.
--check 로 건수 대조.
"""
import json, os, re, sqlite3, sys, time
from pathlib import Path

META = Path("/mnt/nas_10tb/music/music_metadata.json")
LYR = Path("/mnt/nas_10tb/music/cache/lyrics_cache.json")
DB = Path("/home/fred9303/.hermes/services/runtime/dashboard/music_search.db")

def norm(s):
    return " ".join(str(s or "").split()).lower()

_PUNCT = re.compile(r"[\s\-_.,'\"()\[\]!?·~&]+")


def ckey(s):
    """261220-1054: 띄어쓰기·문장부호 차이를 없앤 가사 연결 키."""
    return _PUNCT.sub("", str(s or "")).lower()


def load():
    try:
        meta = json.loads(META.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        # 261220-372: 곡 자료가 없거나 깨지면 traceback 대신 또렷한 FAIL
        print(f"VERDICT FAIL 곡 자료를 읽지 못함: {META} ({e})", file=sys.stderr)
        raise SystemExit(1)
    songs = meta.get("songs") if isinstance(meta, dict) else None
    # 261220-183: 깨진 곡 항목 때문에 색인을 지운 뒤 죽지 않게 정상 곡만 남긴다
    songs = [s for s in songs if isinstance(s, dict)] if isinstance(songs, list) else []
    # 261220-1467: 제목 없는 곡은 검색 색인과 건수 대조 양쪽에서 제외
    # 261220-1807H: 숫자·bool 제목은 곡으로 세지 않는다
    songs = [s for s in songs if isinstance(s.get("title"), str) and norm(s.get("title"))]
    by_full, by_title = {}, {}
    try:
        rows = json.loads(LYR.read_text(encoding="utf-8"))
        for r in rows if isinstance(rows, list) else []:
            if not isinstance(r, dict): continue
            d = r.get("data")
            if not isinstance(d, dict): continue
            ly = d.get("lyrics")
            if not (isinstance(ly, str) and ly): continue
            ca, ct = ckey(r.get("artist")), ckey(r.get("title"))
            by_full[ca + "|" + ct] = ly
            by_title.setdefault(ct, []).append((ca, ly))
    except Exception as e:
        print("lyrics load err", e, file=sys.stderr)
    return songs, (by_full, by_title)


def lyric_for(song, lyr_idx):
    """261220-1054: 띄어쓰기·문장부호를 뺀 키로 가사를 찾는다.
    ① 아티스트+제목 compact 키 ② 같은 제목에 아티스트가 서로 포함(도경수 vs 도경수(D.O.))"""
    by_full, by_title = lyr_idx
    ca = ckey(song.get("artist")) if isinstance(song.get("artist"), str) else ""
    ct = ckey(song.get("title"))
    ly = by_full.get(ca + "|" + ct)
    if ly: return ly
    for ra, ly2 in by_title.get(ct, []):
        if ca and ra and (ca in ra or ra in ca) and min(len(ca), len(ra)) >= 3:
            return ly2
    return ""


def build():
    songs, lyrs = load()
    if not songs:
        print("VERDICT FAIL 곡 0건 — 기존 색인 보존", file=sys.stderr)
        return 1
    if not lyrs[0]:
        print("VERDICT FAIL 가사 0건 — 기존 색인 보존", file=sys.stderr)
        return 1
    DB.parent.mkdir(parents=True, exist_ok=True)
    tmp_db = DB.with_name(DB.name + ".tmp")
    if tmp_db.exists(): tmp_db.unlink()
    try:
        return _build_write(songs, lyrs, tmp_db)
    except (sqlite3.Error, OSError) as e:
        print(f"VERDICT FAIL 색인 쓰기 실패: {e} — 기존 색인 보존", file=sys.stderr)
        try:
            if tmp_db.exists(): tmp_db.unlink()
        except OSError:
            pass
        return 1

def _build_write(songs, lyrs, tmp_db):
    conn = sqlite3.connect(tmp_db, timeout=15)
    conn.execute("""CREATE VIRTUAL TABLE songs USING fts5(
        id UNINDEXED, title, artist, album, lyrics, tokenize='unicode61 remove_diacritics 2')""")
    n = ln = 0
    for s in songs:
        t = norm(s.get("title"))
        a = norm(s.get("artist")) if isinstance(s.get("artist"), str) else ""
        al = norm(s.get("album")) if isinstance(s.get("album"), str) else  ""
        ly = lyric_for(s, lyrs)
        if ly: ln += 1
        conn.execute("INSERT INTO songs (id,title,artist,album,lyrics) VALUES (?,?,?,?,?)",
                     (str(s.get("id") or s.get("youtube_id") or "") if isinstance(s.get("id") or s.get("youtube_id"), (str, int)) and not isinstance(s.get("id") or s.get("youtube_id"), bool) else "", t, a, al, norm(ly)))
        n += 1
    if ln == 0:
        # 261220-1467: 가사가 하나도 안 붙은 색인으로 옛 색인을 덮지 않는다
        conn.close()
        try:
            tmp_db.unlink()
        except OSError:
            pass
        print("VERDICT FAIL 가사 연결 0건 — 기존 색인 보존", file=sys.stderr)
        return 1
    conn.commit()
    conn.execute("INSERT INTO songs(songs) VALUES ('optimize')")
    conn.commit()
    conn.close()
    os.replace(tmp_db, DB)  # 261220-372: 다 만든 뒤 바꿔 옛 색인을 먼저 지우지 않음
    print(json.dumps({"songs": n, "with_lyrics": ln, "db": str(DB), "bytes": DB.stat().st_size}, ensure_ascii=False))
    return 0

def search(q, limit=10):
    if not DB.exists():
        raise FileNotFoundError(f"색인 파일 없음: {DB}")
    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=15)
    cur = conn.execute("SELECT id,title,artist,album, snippet(songs,4,'','','…',12) FROM songs WHERE songs MATCH ? LIMIT ?", (q, limit))
    rows = cur.fetchall(); conn.close(); return rows

def check():
    if not DB.exists():
        print("VERDICT FAIL", json.dumps({"why": "색인 파일 없음", "db": str(DB)}, ensure_ascii=False))
        return 1
    try:
        conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=15)
        n = conn.execute("SELECT count(*) FROM songs").fetchone()[0]
        nl = conn.execute("SELECT count(*) FROM songs WHERE length(lyrics)>0").fetchone()[0]
        # 261220-1807H: 같은 곡 번호가 두 번 들어간 색인은 통과 아님
        dup = conn.execute("SELECT count(*) FROM (SELECT id FROM songs WHERE id<>'' GROUP BY id HAVING count(*)>1)").fetchone()[0]
        conn.close()
    except sqlite3.Error as e:
        print("VERDICT FAIL", json.dumps({"why": f"색인 읽기 실패: {e}", "db": str(DB)}, ensure_ascii=False))
        return 1
    songs, lyrs = load()  # 261220-183: 색인과 같은 정상 곡 수로 대조
    meta_songs = len(songs)
    # 261220-1807H: 가사 연결이 기대보다 줄면 실패 (가사 자료 자체를 못 읽으면 기존 기준)
    expected = sum(1 for s in songs if lyric_for(s, lyrs))
    lyrics_ok = (nl == expected) if lyrs[0] else (nl > 0)
    ok = n == meta_songs and nl > 0 and lyrics_ok and dup == 0
    print("VERDICT", "OK" if ok else "FAIL", json.dumps({"db_songs": n, "meta_songs": meta_songs, "with_lyrics": nl, "expected_lyrics": expected, "dup_ids": dup}, ensure_ascii=False))
    return 0 if ok else 1

USAGE = "사용법: music_fts_build.py [--check | --search 질의]  (인자 없음: 색인 다시 쓰기)"

if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    args = sys.argv[1:]
    if args in (["-h"], ["--help"]):
        print(USAGE); sys.exit(0)
    if args == ["--check"]:
        sys.exit(check())
    if len(args) == 2 and args[0] == "--search":
        # 261220-200: 깨진 FTS 검색어는 traceback 대신 형식 안내 후 rc2
        try:
            t0=time.time(); rows=search(args[1])
        except FileNotFoundError as e:
            print("VERDICT FAIL", e, file=sys.stderr); sys.exit(1)
        except sqlite3.OperationalError as e:
            print("검색어 형식이 올바르지 않습니다:", e, file=sys.stderr); sys.exit(2)
        print("ms", round((time.time()-t0)*1000,2)); [print(r) for r in rows]; sys.exit(0)
    if not args:
        sys.exit(build())
    print(USAGE, file=sys.stderr); sys.exit(2)
