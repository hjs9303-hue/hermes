#!/usr/bin/env python3
"""music_fts_build.py — MuseWave 검색용 SQLite FTS5 색인 (261217-DB02 / 261225-MW-FTS-100).

- 곡 목록: 라이브 오디오 목록 `/music-app/api/audio/list` 의 youtube(내 라이브러리) 전체.
  (예전에는 NAS /mnt/nas_10tb/music/music_metadata.json (1,287곡)만 읽어, 라이브러리 2,305곡 중
   1,231곡(54%)만 색인되고 나머지 곡은 검색에 안 잡혔다 → 261225-MW-FTS-100)
- 가사: /mnt/nas_10tb/music/cache/lyrics_cache.json (띄어쓰기·문장부호를 뺀 키로 연결)
 둘을 한 표(songs, FTS5: title/artist/album/lyrics)로 합쳐
 ~/.hermes/services/runtime/dashboard/music_search.db 에 쓴다.
--check 로 건수 대조, --search 질의.
롤백: music_search.db.bak_mwfts100_261227 복원 (원본 색인 그대로).
"""
import json, os, re, sqlite3, sys, time, urllib.request
from pathlib import Path

API = "http://127.0.0.1:8082/music-app/api/audio/list"
LYR = Path("/mnt/nas_10tb/music/cache/lyrics_cache.json")
DB = Path("/home/fred9303/.hermes/services/runtime/dashboard/music_search.db")


def norm(s):
    return " ".join(str(s or "").split()).lower()


_PUNCT = re.compile(r"[\s\-_.,'\"()\[\]!?·~&]+")


def ckey(s):
    """261220-1054: 띄어쓰기·문장부호 차이를 없앤 가사 연결 키."""
    return _PUNCT.sub("", str(s or "")).lower()


def fetch_catalog():
    """라이브 내 라이브러리(youtube) 목록을 받아 FTS 행 재료로 정리한다."""
    try:
        req = urllib.request.Request(API, headers={"Cache-Control": "no-cache"})
        with urllib.request.urlopen(req, timeout=30) as r:
            j = json.loads(r.read().decode("utf-8"))
    except Exception as e:
        print(f"VERDICT FAIL 곡 목록을 받지 못함: {API} ({e})", file=sys.stderr)
        raise SystemExit(1)
    yt = j.get("youtube") if isinstance(j, dict) else None
    if not isinstance(yt, list) or not yt:
        print(f"VERDICT FAIL 곡 목록 응답에 youtube 없음: {API}", file=sys.stderr)
        raise SystemExit(1)
    songs, seen = [], set()
    for r in yt:
        if not isinstance(r, dict):
            continue
        vid = str(r.get("video_id") or "").strip()
        title = norm(r.get("title"))
        if not vid or not title or vid in seen:
            continue
        seen.add(vid)
        songs.append({
            "id": vid,
            "title": title,
            "artist": norm(r.get("artist")),
            "album": norm(r.get("album") or ""),
        })
    return songs, len(yt)


def load_lyrics():
    by_full, by_title = {}, {}
    try:
        rows = json.loads(LYR.read_text(encoding="utf-8"))
    except Exception as e:
        print("lyrics load err", e, file=sys.stderr)
        return by_full, by_title
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict):
            continue
        d = r.get("data")
        if not isinstance(d, dict):
            continue
        ly = d.get("lyrics")
        if not (isinstance(ly, str) and ly):
            continue
        ca, ct = ckey(r.get("artist")), ckey(r.get("title"))
        by_full[ca + "|" + ct] = ly
        by_title.setdefault(ct, []).append((ca, ly))
    return by_full, by_title


def lyric_for(song, lyr_idx):
    """261220-1054: 띄어쓰기·문장부호를 뺀 키로 가사를 찾는다.
    ① 아티스트+제목 compact 키 ② 같은 제목에 아티스트가 서로 포함(도경수 vs 도경수(D.O.))"""
    by_full, by_title = lyr_idx
    ca = ckey(song.get("artist")) if isinstance(song.get("artist"), str) else ""
    ct = ckey(song.get("title"))
    ly = by_full.get(ca + "|" + ct)
    if ly:
        return ly
    for ra, ly2 in by_title.get(ct, []):
        if ca and ra and (ca in ra or ra in ca) and min(len(ca), len(ra)) >= 3:
            return ly2
    return ""


def build():
    songs, lib_total = fetch_catalog()
    if not songs:
        print("VERDICT FAIL 곡 0건 — 기존 색인 보존", file=sys.stderr)
        return 1
    lyrs = load_lyrics()
    DB.parent.mkdir(parents=True, exist_ok=True)
    tmp_db = DB.with_name(DB.name + ".tmp")
    if tmp_db.exists():
        tmp_db.unlink()
    try:
        return _build_write(songs, lyrs, tmp_db, lib_total)
    except (sqlite3.Error, OSError) as e:
        print(f"VERDICT FAIL 색인 쓰기 실패: {e} — 기존 색인 보존", file=sys.stderr)
        try:
            if tmp_db.exists():
                tmp_db.unlink()
        except OSError:
            pass
        return 1


def _build_write(songs, lyrs, tmp_db, lib_total):
    conn = sqlite3.connect(tmp_db, timeout=15)
    conn.execute("""CREATE VIRTUAL TABLE songs USING fts5(
        id UNINDEXED, title, artist, album, lyrics, tokenize='unicode61 remove_diacritics 2')""")
    n = ln = 0
    for s in songs:
        ly = lyric_for(s, lyrs)
        if ly:
            ln += 1
        conn.execute("INSERT INTO songs (id,title,artist,album,lyrics) VALUES (?,?,?,?,?)",
                     (s["id"], s["title"], s["artist"], s["album"], norm(ly)))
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
    if n < len(songs):
        conn.close()
        try:
            tmp_db.unlink()
        except OSError:
            pass
        print("VERDICT FAIL 곡 수가 원본보다 적음 — 기존 색인 보존", file=sys.stderr)
        return 1
    conn.commit()
    conn.execute("INSERT INTO songs(songs) VALUES ('optimize')")
    conn.commit()
    conn.close()
    os.replace(tmp_db, DB)  # 261220-372: 다 만든 뒤 바꿔 옛 색인을 먼저 지우지 않음
    print(json.dumps({"songs": n, "lib_youtube": lib_total, "with_lyrics": ln,
                      "coverage_pct": round(n / max(1, len(songs)) * 100, 1),
                      "db": str(DB), "bytes": DB.stat().st_size}, ensure_ascii=False))
    return 0


def search(q, limit=10):
    if not DB.exists():
        raise FileNotFoundError(f"색인 파일 없음: {DB}")
    toks = [t.replace('"', '') for t in q.split() if t.replace('"', '')]
    match = " ".join('"%s"' % t for t in toks) or q
    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=15)
    cur = conn.execute(
        "SELECT id,title,artist,album, snippet(songs,4,'','','…',12) FROM songs "
        "WHERE songs MATCH ? ORDER BY rank LIMIT ?", (match, limit))
    rows = cur.fetchall()
    conn.close()
    return rows


def check():
    if not DB.exists():
        print("VERDICT FAIL", json.dumps({"why": "색인 파일 없음", "db": str(DB)}, ensure_ascii=False))
        return 1
    try:
        conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=15)
        n = conn.execute("SELECT count(*) FROM songs").fetchone()[0]
        nl = conn.execute("SELECT count(*) FROM songs WHERE length(lyrics)>0").fetchone()[0]
        dup = conn.execute("SELECT count(*) FROM (SELECT id FROM songs WHERE id<>'' GROUP BY id HAVING count(*)>1)").fetchone()[0]
        ids = {r[0] for r in conn.execute("SELECT id FROM songs").fetchall()}
        conn.close()
    except sqlite3.Error as e:
        print("VERDICT FAIL", json.dumps({"why": f"색인 읽기 실패: {e}", "db": str(DB)}, ensure_ascii=False))
        return 1
    songs, lib_total = fetch_catalog()  # 라이브 목록과 대조
    expect = {s["id"] for s in songs}
    missing = len(expect - ids)
    extra = len(ids - expect)
    coverage = round(n / max(1, len(expect)) * 100, 1)
    ok = n == len(expect) and missing == 0 and extra == 0 and dup == 0 and nl > 0
    print("VERDICT", "OK" if ok else "FAIL", json.dumps({
        "db_songs": n, "lib_youtube": lib_total, "expected_songs": len(expect),
        "missing_ids": missing, "extra_ids": extra, "dup_ids": dup,
        "with_lyrics": nl, "coverage_pct": coverage}, ensure_ascii=False))
    return 0 if ok else 1


USAGE = "사용법: music_fts_build.py [--check | --search 질의]  (인자 없음: 색인 다시 쓰기)"

if __name__ == "__main__":
    args = sys.argv[1:]
    if args in (["-h"], ["--help"]):
        print(USAGE); sys.exit(0)
    if args == ["--check"]:
        sys.exit(check())
    if len(args) == 2 and args[0] == "--search":
        # 261220-200: 깨진 FTS 검색어는 traceback 대신 형식 안내 후 rc2
        try:
            t0 = time.time(); rows = search(args[1])
        except FileNotFoundError as e:
            print("VERDICT FAIL", e, file=sys.stderr); sys.exit(1)
        except sqlite3.OperationalError as e:
            print("검색어 형식이 올바르지 않습니다:", e, file=sys.stderr); sys.exit(2)
        print("ms", round((time.time() - t0) * 1000, 2)); [print(r) for r in rows]; sys.exit(0)
    if not args:
        sys.exit(build())
    print(USAGE, file=sys.stderr); sys.exit(2)
