"""study_audio.library — 음원 목록·스캔·커버·태그·재생목록

261213-18 모듈화: 원래 study_audio_api.py 한 파일이던 것을 기능별로 나눴습니다.
함수 본문은 원문 그대로이고, 패키지 __init__ 이 한 이름공간에 이어 붙여 실행합니다.
"""
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import json
import music_meta as _music_meta_lib  # AP083: 노래 정보(제목·가수·태그·공식) 정리
import os
import re
import subprocess
import threading
import time
import urllib.request
def _yt_meta_rows(rows):
    """AP083: 검색 결과 목록에도 노래 정보(제목·가수·소속사 태그·공식)를 붙여요."""
    try:
        for r in rows or []:
            if not isinstance(r, dict):
                continue
            m = _music_meta_lib.apply_row({"video_id": r.get("id"), "title": r.get("title"),
                                           "channel": r.get("channel")})
            if m:
                # 이미 깨끗해진 줄을 다시 정리해도 태그·공식이 사라지지 않게, 있는 값은 지켜요.
                r.setdefault("tag", "")
                r.setdefault("tags", [])
                r["title"] = m.get("title") or r.get("title")
                r["channel"] = m.get("artist") or r.get("channel")
                if m.get("tag"):
                    r["tag"] = m.get("tag")
                if m.get("tags"):
                    r["tags"] = m.get("tags")
                r["official"] = bool(m.get("official")) or bool(r.get("official"))
    except Exception:
        pass
    return rows


def _nas_cache_load_search():
    try:
        raw = json.loads(_SEARCH_CACHE_FILE.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return
        now = time.time()
        for k, v in raw.items():
            if not isinstance(v, list) or len(v) != 2:
                continue
            ts, results = v
            if now - float(ts) < _SEARCH_TTL and isinstance(results, list):
                _SEARCH_CACHE[str(k)] = (float(ts), results)
    except (OSError, ValueError, TypeError):
        pass


def _nas_cache_save_search():
    try:
        now = time.time()
        if now - _SEARCH_SAVE_AT[0] < 30:
            return
        _SEARCH_SAVE_AT[0] = now
        NAS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = _SEARCH_CACHE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(_SEARCH_CACHE, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, _SEARCH_CACHE_FILE)
    except (OSError, ValueError, TypeError):
        pass


def _load_dur_cache():
    global _DUR_CACHE
    try:
        _DUR_CACHE = json.loads(_DUR_FILE.read_text(encoding="utf-8"))
        if not isinstance(_DUR_CACHE, dict):
            _DUR_CACHE = {}
    except (OSError, ValueError):
        _DUR_CACHE = {}


def _save_dur_cache():
    try:
        _DUR_FILE.parent.mkdir(parents=True, exist_ok=True)
        _DUR_FILE.write_text(json.dumps(_DUR_CACHE, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _probe_duration(path: Path) -> float:
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-analyzeduration", "500000", "-probesize", "500000",
             "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
            capture_output=True, text=True, timeout=6)
        return round(float((out.stdout or "0").strip() or 0), 1)
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0.0


def duration_of(path: Path):
    """길이를 지금 바로 알아낸다(업로드·받기처럼 기다릴 수 있는 곳에서만)."""
    key = "%s|%d" % (path, int(path.stat().st_mtime))
    with _DUR_LOCK:
        if key in _DUR_CACHE:
            return _DUR_CACHE[key]
    dur = _probe_duration(path)
    with _DUR_LOCK:
        _DUR_CACHE[key] = dur
    return dur


def duration_fast(path: Path):
    """목록 응답은 절대 기다리지 않는다 — 모르면 0을 주고 백그라운드에서 알아낸다."""
    try:
        key = "%s|%d" % (path, int(path.stat().st_mtime))
    except OSError:
        return 0
    with _DUR_LOCK:
        if key in _DUR_CACHE:
            return _DUR_CACHE[key]
        if key in _PENDING:
            return 0
        _PENDING.add(key)
    threading.Thread(target=_probe_bg, args=(path, key), daemon=True).start()
    return 0


def _probe_bg(path: Path, key: str):
    try:
        dur = _probe_duration(path)
        with _DUR_LOCK:
            _DUR_CACHE[key] = dur
            _save_dur_cache()
    finally:
        with _DUR_LOCK:
            _PENDING.discard(key)


def _scan(directory: Path, scope: str, origin: str, deletable: bool, prefix_meta=None):
    out = []
    try:
        entries = sorted(directory.iterdir(), key=lambda p: p.name.lower())
    except (OSError, FileNotFoundError):
        return out
    for p in entries:
        if not _usable(p):
            continue
        meta = {}
        stem = p.stem
        # AP052: 옆에 붙은 .json(유튜브 원본·표지 정보)을 먼저 읽고,
        # 기본 곡처럼 미리 정한 정보(prefix_meta)는 제목·가수만 덮어써요.
        # 이렇게 해야 기본 곡도 video_id(앨범 표지)를 잃지 않습니다.
        side = p.with_suffix(".json")
        if side.is_file():
            try:
                extra = json.loads(side.read_text(encoding="utf-8"))
                if isinstance(extra, dict):
                    meta.update(extra)
            except (OSError, ValueError):
                pass
        if prefix_meta and stem in prefix_meta:
            meta.update(dict(prefix_meta[stem]))
        title = meta.get("title") or stem.replace("_", " ").strip()
        row = {
            "id": _track_id(scope, p),
            "scope": scope,
            "kind": meta.get("kind") or ("custom" if scope != "b" else "ambient"),
            "origin": origin,
            "title": title[:90],
            "name": p.name,
            "artist": (meta.get("artist") or "")[:90],
            "video_id": meta.get("video_id") or "",
            "thumb": (meta.get("thumb") or meta.get("thumbnail") or "")[:400],
            "icon": meta.get("icon") or ("🎧" if scope != "b" else "🎵"),
            "duration": (meta.get("duration") if meta.get("duration") else duration_fast(p)),
            "size": p.stat().st_size,
            "deletable": deletable,
            "url": "/api/study/audio/stream?id=" + urllib.parse.quote(_track_id(scope, p)),
        }
        if scope != "b":
            # AP083 + 백필 파일: 받은 곡·내 음악·NAS·인기곡도 깨끗한 제목·가수·태그·공식을 붙여요.
            # 기본 소리(빗소리·피아노)는 노래가 아니라서 그대로 둬요.
            try:
                row.update(_music_meta_lib.apply_row(row))
            except Exception:
                pass
        out.append(row)
    return out


def _cover_index_load():
    global _COVER_INDEX
    try:
        d = json.loads(_COVER_INDEX_FILE.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            _COVER_INDEX = d
    except (OSError, ValueError):
        _COVER_INDEX = {}


def _cover_index_save():
    try:
        _COVER_INDEX_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _COVER_INDEX_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(_COVER_INDEX, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, _COVER_INDEX_FILE)
    except OSError:
        pass


def _cover_key(scope, path):
    try:
        return "%s|%s|%d" % (scope, path.name, int(path.stat().st_mtime))
    except OSError:
        return "%s|%s" % (scope, path.name)


def _cover_query(title, artist):
    t = re.sub(r"\([^)]*\)|\[[^\]]*\]|\b\d{1,2}\s*분\b|\b\d{1,2}\s*hour\b", " ", title or "")
    t = re.sub(r"\s+", " ", t).strip()
    a = re.sub(r"\s+", " ", (artist or "")).strip()
    q = (a + " " + t).strip() if a and a not in ("", "MuseWave") else t
    return q[:120]


def _cover_search(query):
    if not query:
        return ""
    cmd = [YTDLP] + _yt_base() + ["--flat-playlist", "--dump-single-json", "ytsearch3:%s" % query]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
        data = json.loads(out.stdout or "{}")
    except (subprocess.SubprocessError, ValueError, OSError):
        return ""
    best = _pick_best_warmup([
        {"id": e.get("id"), "title": e.get("title") or "",
         "channel": e.get("channel") or e.get("uploader") or "",
         "duration": int(e.get("duration") or 0), "cached": False}
        for e in (data.get("entries") or []) if e and e.get("id")
    ])
    return (best or {}).get("id") or ""


def _cover_write_sidecar(path, vid, title):
    side = path.with_suffix(".json")
    meta = {}
    if side.is_file():
        try:
            d = json.loads(side.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                meta = d
        except (OSError, ValueError):
            meta = {}
    if meta.get("video_id"):
        return False
    meta["video_id"] = vid
    meta["thumb"] = "https://i.ytimg.com/vi/%s/hqdefault.jpg" % vid
    meta.setdefault("title", title)
    meta["cover_source"] = "youtube-search"
    meta["cover_filled_at"] = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M")
    try:
        tmp = side.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, side)
        return True
    except OSError:
        return False


def cover_backfill(force=False):
    """표지 없는 내 음악·NAS 곡 몇 곡만 한 번에 채워요 (백그라운드)."""
    with _COVER_LOCK:
        if _COVER_BUSY["running"]:
            return 0
        _COVER_BUSY["running"] = True
    filled = 0
    try:
        _cover_index_load()
        now = time.time()
        jobs = []
        for directory, scope in ((UPLOAD_DIR, "u"), (NAS_DIR, "n")):
            try:
                entries = sorted(directory.iterdir(), key=lambda p: p.name.lower())
            except (OSError, FileNotFoundError):
                continue
            for p in entries:
                if not _usable(p):
                    continue
                side = p.with_suffix(".json")
                has = False
                if side.is_file():
                    try:
                        d = json.loads(side.read_text(encoding="utf-8"))
                        has = bool(isinstance(d, dict) and (d.get("video_id") or d.get("thumb") or d.get("thumbnail")))
                    except (OSError, ValueError):
                        has = False
                if has:
                    continue
                key = _cover_key(scope, p)
                hit = _COVER_INDEX.get(key)
                if hit and not force and now - float(hit.get("at") or 0) < _COVER_MISS_TTL:
                    continue
                meta = {}
                if side.is_file():
                    try:
                        meta = json.loads(side.read_text(encoding="utf-8")) or {}
                    except (OSError, ValueError):
                        meta = {}
                jobs.append((p, scope, key, meta))
                if len(jobs) >= _COVER_PER_RUN:
                    break
            if len(jobs) >= _COVER_PER_RUN:
                break
        for p, scope, key, meta in jobs:
            title = meta.get("title") or p.stem.replace("_", " ")
            artist = meta.get("artist") or ""
            try:
                # 표지 찾을 때도 깨끗한 제목·가수로 물어봐요 (백필 파일 값 우선).
                _cm = _music_meta_lib.apply_row({"video_id": meta.get("video_id") or "",
                                                 "title": title, "channel": artist, "name": p.name})
                title = _cm.get("title") or title
                artist = _cm.get("artist") or artist
            except Exception:
                pass
            q = _cover_query(title, artist)
            vid = _cover_search(q)
            if vid and _cover_write_sidecar(p, vid, title):
                filled += 1
                _COVER_INDEX[key] = {"at": now, "video_id": vid, "ok": True}
            else:
                _COVER_INDEX[key] = {"at": now, "ok": False}
        if jobs:
            _cover_index_save()
            if filled:
                _invalidate()
        _COVER_LAST["filled"] = filled
        _COVER_LAST["at"] = time.time()
    finally:
        with _COVER_LOCK:
            _COVER_BUSY["running"] = False
    return filled


def cover_backfill_async(force=False):
    """화면이 기다리지 않게 보충은 뒤에서 돌려요."""
    if _COVER_BUSY["running"]:
        return False
    try:
        threading.Thread(target=cover_backfill, kwargs={"force": bool(force)}, daemon=True).start()
        return True
    except Exception:
        return False


def _local_tag_load():
    if _LOCAL_TAG_LOADED[0]:
        return
    _LOCAL_TAG_LOADED[0] = True
    global _LOCAL_TAG_CACHE
    try:
        raw = json.loads(_LOCAL_TAG_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            _LOCAL_TAG_CACHE = raw
    except (OSError, ValueError):
        pass


def _local_tag_save():
    try:
        _LOCAL_TAG_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _LOCAL_TAG_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(_LOCAL_TAG_CACHE, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, _LOCAL_TAG_FILE)
    except OSError:
        pass


def _probe_tags(path: Path):
    """파일 안에 박힌 제목·가수·길이를 ffprobe 로 읽어요."""
    info = {}
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries",
             "format=duration:format_tags=title,artist,album",
             "-of", "default=nw=1", str(path)],
            capture_output=True, text=True, timeout=8)
        for line in (out.stdout or "").splitlines():
            if "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip().lower(), v.strip()
            if not v:
                continue
            if k == "duration":
                try:
                    info["duration"] = round(float(v), 1)
                except ValueError:
                    pass
            elif k in ("title", "artist", "album"):
                info[k] = v[:120]
    except (OSError, subprocess.SubprocessError):
        pass
    return info


def _yt_oembed_title(vid: str):
    """AP055c: 태그도 사이드카도 없는 유튜브 ID 파일명 곡의 제목을 oEmbed 로 한 번만 조회."""
    try:
        url = "https://www.youtube.com/oembed?format=json&url=" + urllib.parse.quote(
            "https://www.youtube.com/watch?v=" + vid, safe="")
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=6) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
        return (data.get("title") or "")[:120], (data.get("author_name") or "")[:120]
    except Exception:  # noqa: BLE001
        return "", ""


def _yt_oembed_bg(path: Path, key: str, vid: str):
    title, artist = _yt_oembed_title(vid)
    try:
        tkey = "%s|%d" % (path, int(path.stat().st_mtime))
    except OSError:
        tkey = key
    with _LOCAL_TAG_LOCK:
        cur = dict(_LOCAL_TAG_CACHE.get(tkey) or _LOCAL_TAG_CACHE.get(key) or {})
        if title:
            cur["title"] = title
        if artist:
            cur["artist"] = artist
        if cur:
            _LOCAL_TAG_CACHE[tkey] = cur
            _LOCAL_TAG_CACHE.pop(key, None)
        _OEMBED_PENDING.discard(key)
    if title or artist:
        _local_tag_save()
        # AP055d/e: 제목이 새로 붙었으니 스캔·목록 캐시를 비워 다음 요청에 바로 반영
        with _LOCK:
            _LOCAL_SCAN_CACHE.update({"at": 0.0, "key": "", "rows": []})
            try:
                _LIST_CACHE["ts"] = 0.0
            except Exception:  # noqa: BLE001
                pass


def _local_tag_bg(path: Path, key: str):
    try:
        info = _probe_tags(path)
    except Exception:  # noqa: BLE001
        info = {}
    with _LOCAL_TAG_LOCK:
        _LOCAL_TAG_CACHE[key] = info
        _LOCAL_TAG_PENDING.discard(key)
        _local_tag_save()


def local_tag(path: Path):
    """목록 응답은 기다리지 않아요 — 모르면 빈 값 주고 뒤에서 읽어 둬요."""
    _local_tag_load()
    try:
        key = "%s|%d" % (path, int(path.stat().st_mtime))
    except OSError:
        return {}
    with _LOCAL_TAG_LOCK:
        if key in _LOCAL_TAG_CACHE:
            return _LOCAL_TAG_CACHE[key] or {}
        if key in _LOCAL_TAG_PENDING:
            return {}
        _LOCAL_TAG_PENDING.add(key)
    threading.Thread(target=_local_tag_bg, args=(path, key), daemon=True).start()
    return {}


def _yt_stems():
    try:
        return {p.stem for p in YT_DIR.glob("*") if p.suffix.lower() in AUDIO_EXT}
    except OSError:
        return set()


def _yt_meta_by_stem():
    """AP055b: 시놀로지 폴더에 유튜브 ID 파일명으로 들어온 곡의 제목·가수를
    유튜브 폴더의 같은 stem 곡에서 가져온다. 파일에 태그가 없어 ID 가 제목으로 보이던 문제.
    AP055f: 1,222곡을 매 요청 스캔하면 40초씩 걸리므로 10분 캐시."""
    now = time.time()
    if _YTMETA_CACHE["rows"] and now - _YTMETA_CACHE["at"] < _YTMETA_TTL:
        return dict(_YTMETA_CACHE["rows"])
    out = {}
    try:
        rows = _scan(YT_DIR, "y", "YouTube", True)
    except Exception:  # noqa: BLE001
        return out
    for r in rows:
        stem = str(r.get("name") or "").rsplit(".", 1)[0]
        if not stem:
            continue
        out[stem] = {
            "title": r.get("title") or "",
            "artist": r.get("artist") or "",
            "thumb": r.get("thumb") or "",
            "video_id": r.get("video_id") or "",
        }
    _YTMETA_CACHE.update({"at": now, "rows": dict(out)})
    return out


def _scan_local():
    """시놀로지 음악 폴더에서 '직접 넣은 곡'만 골라요. (유튜브 받은 곡 사본은 빼요)"""
    try:
        st = LOCAL_MUSIC_DIR.stat()
        key = "%d:%d" % (int(st.st_mtime), int(st.st_size))
    except OSError:
        return []
    now = time.time()
    with _LOCK:
        c = _LOCAL_SCAN_CACHE
        if c["rows"] and c["key"] == key and now - c["at"] < _LOCAL_SCAN_TTL:
            return list(c["rows"])
    yt = _yt_stems()
    ytmeta = _yt_meta_by_stem()
    out = []
    for p in _walk_audio(LOCAL_MUSIC_DIR, 3):
        if p.stem in yt:
            continue  # 유튜브로 이미 받아 둔 곡 — 같은 파일이 두 번 보이지 않게
        meta = {}
        side = p.with_suffix(".json")
        if side.is_file():
            try:
                extra = json.loads(side.read_text(encoding="utf-8"))
                if isinstance(extra, dict):
                    meta.update(extra)
            except (OSError, ValueError):
                pass
        title = meta.get("title") or ""
        artist = meta.get("artist") or ""
        dur = meta.get("duration") or 0
        if not title or not artist or not dur:
            tag = local_tag(p)
            title = title or tag.get("title") or ""
            artist = artist or tag.get("artist") or ""
            dur = dur or tag.get("duration") or 0
        # AP055b: 태그도 사이드카도 없으면 유튜브 폴더의 같은 stem 곡에서 제목·가수를 빌린다
        if (not title or not artist) and p.stem in ytmeta:
            ym = ytmeta[p.stem]
            title = title or ym.get("title") or ""
            artist = artist or ym.get("artist") or ""
            if not meta.get("thumb") and ym.get("thumb"):
                meta["thumb"] = ym["thumb"]
            if not meta.get("video_id") and ym.get("video_id"):
                meta["video_id"] = ym["video_id"]
        # AP055c: 제목이 없고 파일명이 유튜브 영상 ID 면 oEmbed 로 제목을 채운다
        if not title and _YTID_RE.match(p.stem):
            tag2 = local_tag(p)
            if tag2.get("title"):
                title = tag2["title"]
                artist = artist or tag2.get("artist") or ""
                if not dur:
                    dur = tag2.get("duration") or 0
            else:
                with _LOCAL_TAG_LOCK:
                    if p.stem not in _OEMBED_PENDING:
                        _OEMBED_PENDING.add(p.stem)
                        threading.Thread(target=_yt_oembed_bg,
                                         args=(p, p.stem, p.stem), daemon=True).start()
        try:
            size = p.stat().st_size
        except OSError:
            continue
        row = {
            "id": _track_id("l", p),
            "scope": "l",
            "kind": "custom",
            "origin": "시놀로지",
            "title": (title or p.stem.replace("_", " ").strip())[:90],
            "name": p.name,
            "artist": artist[:90],
            "video_id": meta.get("video_id") or "",
            "thumb": (meta.get("thumb") or meta.get("thumbnail") or "")[:400],
            "icon": "\U0001F3A7",
            "duration": dur or duration_fast(p),
            "size": size,
            "deletable": False,
            "url": "/api/study/audio/stream?id=" + urllib.parse.quote(_track_id("l", p)),
        }
        try:
            row.update(_music_meta_lib.apply_row(row))
        except Exception:  # noqa: BLE001
            pass
        out.append(row)
    with _LOCK:
        _LOCAL_SCAN_CACHE.update({"at": now, "key": key, "rows": list(out)})
    return out


def list_tracks():
    order = {"rain": 0, "piano": 1, "lofi": 2, "fire": 3}
    builtin = _scan(BUILTIN_DIR, "b", "기본", False, BUILTIN_META)
    builtin.sort(key=lambda t: order.get(Path(t.get("name", "")).stem, 9))
    yt_rows = _scan(YT_DIR, "y", "YouTube", True)
    yt_dedup = {}
    for _r in yt_rows:
        _nt = re.sub(r"\s+", " ", re.sub(r"\(.*?\)|\[.*?\]", "", str(_r.get("title") or ""))).strip().lower()
        _na = re.sub(r"\s+", " ", str(_r.get("artist") or "")).strip().lower()
        _k = (_nt, _na) if _nt else (_r.get("id"), "")
        _cur = yt_dedup.get(_k)
        if _cur is None:
            yt_dedup[_k] = _r
        else:
            def _trk_rank(x):
                d = float(x.get("duration") or 0)
                good_d = 1 if (120 <= d <= 360) else 0
                return (1 if x.get("official") else 0, good_d, -abs(d - 200))
            if _trk_rank(_r) > _trk_rank(_cur):
                yt_dedup[_k] = _r
    return (builtin, _scan(UPLOAD_DIR, "u", "내 음악", True),
            _scan(NAS_DIR, "n", "NAS", True) + _scan_local(),
            list(yt_dedup.values()),
            _scan(BGM_DIR, "g", "추천 BGM", True), _scan(CHART_DIR, "c", "인기곡", True))


def list_tracks_cached():
    now = time.time()
    with _LOCK:
        data = _LIST_CACHE["data"]
        ts = _LIST_CACHE["ts"]
        refreshing = _LIST_CACHE.get("refreshing")
    if data is None:
        data = _load_list_disk()
        if data is not None:
            with _LOCK:
                _LIST_CACHE["data"] = data
                _LIST_CACHE["ts"] = now - 120  # 곰 바로 새로 고침 유도
            ts = now - 120
    if data is not None:
        if now - ts > 60 and not refreshing:
            with _LOCK:
                _LIST_CACHE["refreshing"] = True
            threading.Thread(target=_refresh_list_bg, daemon=True).start()
        return data
    return _refresh_list_bg()


def _refresh_list_bg():
    try:
        tracks = list_tracks()
        with _LOCK:
            _LIST_CACHE["ts"] = time.time()
            _LIST_CACHE["data"] = tracks
        try:
            _LIST_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
            _LIST_CACHE_FILE.write_text(json.dumps(list(tracks), ensure_ascii=False), encoding="utf-8")
        except (OSError, TypeError):
            pass
        return tracks
    finally:
        with _LOCK:
            _LIST_CACHE["refreshing"] = False
        try:
            threading.Thread(target=cover_backfill, daemon=True).start()
        except Exception:
            pass


def _load_list_disk():
    try:
        raw = json.loads(_LIST_CACHE_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, list) and len(raw) == 6:
            return tuple(raw)
    except (OSError, ValueError):
        pass
    return None


def _invalidate():
    with _LOCK:
        _LIST_CACHE["data"] = None
        _LIST_CACHE["ts"] = 0.0


def _all_tracks():
    b, u, n, y, g, c = list_tracks_cached()
    return b + u + n + y + g + c


def _find_track(tid: str):
    for t in _all_tracks():
        if t["id"] == tid:
            return t
    return None


def _resolve_in(tracks, tid):
    for t in tracks:
        if t["id"] != tid:
            continue
        d = {"b": BUILTIN_DIR, "u": UPLOAD_DIR, "n": NAS_DIR, "y": YT_DIR,
             "g": BGM_DIR, "c": CHART_DIR, "l": LOCAL_MUSIC_DIR}.get(t["scope"])
        if not d:
            continue
        if t["scope"] == "l":
            for p in _walk_audio(d, 3):
                if _track_id(t["scope"], p) == tid:
                    return p, t
            continue
        for p in d.glob("*"):
            if p.is_file() and p.suffix.lower() in AUDIO_EXT and _track_id(t["scope"], p) == tid:
                return p, t
    return None, None


def _resolve_path(tid: str):
    found = _resolve_in(_all_tracks(), tid)
    if found[0] is not None:
        return found
    # 목록에 아직 안 오른 따끈한 곡은 그 곡 폴더만 바로 다시 훑어요 (받자마자 틀 수 있게)
    scope = (tid or "").split(":")[0]
    sdir = {"b": BUILTIN_DIR, "u": UPLOAD_DIR, "n": NAS_DIR, "y": YT_DIR,
            "g": BGM_DIR, "c": CHART_DIR, "l": LOCAL_MUSIC_DIR}.get(scope)
    if not sdir:
        return None, None
    try:
        fresh = _scan_local() if scope == "l" else _scan(sdir, scope, "", True)
    except Exception:
        return None, None
    return _resolve_in(fresh, tid)


def _playlist_load():
    try:
        d = json.loads(PLAYLIST_FILE.read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("items"), list):
            return d
    except (OSError, ValueError):
        pass
    return {"items": []}


def _playlist_save(d):
    PLAYLIST_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = PLAYLIST_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, PLAYLIST_FILE)


def playlist_items():
    d = _playlist_load()
    out = []
    for it in d.get("items", []):
        vid = re.sub(r"[^A-Za-z0-9_-]", "", str(it.get("video_id") or ""))
        if not vid:
            continue
        f = YT_DIR / (vid + ".m4a")
        cached = f.is_file() and f.stat().st_size > 20000
        row = {"video_id": vid, "title": (it.get("title") or vid)[:120],
               "channel": (it.get("channel") or "")[:80],
               "duration": int(it.get("duration") or 0),
               "thumbnail": it.get("thumbnail") or "", "cached": cached}
        try:
            _mi = _music_meta_lib.apply_row({"video_id": vid, "title": row["title"],
                                             "channel": row["channel"]})
            row["title"] = _mi.get("title") or row["title"]
            row["channel"] = _mi.get("artist") or row["channel"]
            row["tag"] = _mi.get("tag") or ""
            row["tags"] = _mi.get("tags") or []
            row["official"] = bool(_mi.get("official"))
        except Exception:
            _mi = {}
        if cached:
            row["track"] = {
                "id": _track_id("y", f), "scope": "y", "origin": "YouTube", "kind": "yt",
                "title": (_mi.get("title") or it.get("title") or vid)[:90],
                "artist": (_mi.get("artist") or it.get("channel") or "YouTube")[:90],
                "tag": _mi.get("tag") or "", "official": bool(_mi.get("official")),
                "tags": _mi.get("tags") or [],
                "icon": "▶️", "duration": duration_of(f), "size": f.stat().st_size,
                "video_id": vid, "deletable": True,
                "url": "/api/study/audio/stream?id=" + urllib.parse.quote(_track_id("y", f))}
        out.append(row)
    return out
