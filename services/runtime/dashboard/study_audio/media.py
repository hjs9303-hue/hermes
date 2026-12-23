"""study_audio.media — 스트림·업로드·삭제·다운로드

261213-18 모듈화: 원래 study_audio_api.py 한 파일이던 것을 기능별로 나눴습니다.
함수 본문은 원문 그대로이고, 패키지 __init__ 이 한 이름공간에 이어 붙여 실행합니다.
"""
from pathlib import Path
import hashlib
import json
import mimetypes
import music_meta as _music_meta_lib  # AP083: 노래 정보(제목·가수·태그·공식) 정리
import os
import re
import shutil
import threading
import time
import urllib.request

_HOTCACHE_LOCK = threading.Lock()
_HOTCACHE_INFLIGHT = set()


def _is_nas_audio(fp):
    return str(fp).startswith("/mnt/nas_10tb/")


def _hotcache_evict():
    try:
        HOT_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        now = time.time()
        items = []
        total = 0
        for p in HOT_CACHE_DIR.iterdir():
            if not p.is_file():
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            if ".tmp." in p.name or p.name.endswith(".tmp"):
                if now - st.st_mtime > 300:
                    try:
                        p.unlink()
                    except OSError:
                        pass
                continue
            items.append((st.st_mtime, st.st_size, p))
            total += st.st_size
        items.sort(key=lambda x: x[0])
        while items and (len(items) > HOT_CACHE_MAX_FILES or total > HOT_CACHE_MAX_BYTES):
            _, sz, old_p = items.pop(0)
            try:
                old_p.unlink()
                total -= sz
            except OSError:
                pass
    except Exception:
        pass


def _hotcache_fill_async(src_fp, cache_fp, expected_size):
    key = cache_fp.name
    with _HOTCACHE_LOCK:
        if key in _HOTCACHE_INFLIGHT:
            return
        _HOTCACHE_INFLIGHT.add(key)

    def _worker():
        tmp = cache_fp.with_name(f"{cache_fp.name}.tmp.{threading.get_ident()}")
        try:
            HOT_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src_fp, tmp)
            if tmp.stat().st_size == expected_size:
                os.replace(tmp, cache_fp)
                with _HOTCACHE_LOCK:
                    _hotcache_evict()
            else:
                tmp.unlink(missing_ok=True)
        except Exception:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
        finally:
            with _HOTCACHE_LOCK:
                _HOTCACHE_INFLIGHT.discard(key)

    threading.Thread(target=_worker, daemon=True).start()


def _hotcache_resolve(tid, fp):
    if not _is_nas_audio(fp):
        return fp, False
    try:
        st = fp.stat()
    except OSError:
        return fp, False
    key = hashlib.md5(f"{tid}:{st.st_size}:{int(st.st_mtime)}".encode("utf-8")).hexdigest()[:16] + fp.suffix.lower()
    cache_fp = HOT_CACHE_DIR / key
    try:
        if cache_fp.is_file() and cache_fp.stat().st_size == st.st_size:
            os.utime(cache_fp, None)
            return cache_fp, True
    except OSError:
        pass
    _hotcache_fill_async(fp, cache_fp, st.st_size)
    return fp, False
def _mirror_to_synology_music(src_path):
    try:
        dst_dir = Path("/mnt/nas_10tb/music")
        dst_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_path, dst_dir / Path(src_path).name)
    except Exception:
        pass


def _dl_clean(s):
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", str(s or "")).strip()
    s = re.sub(r"\s+", " ", s)
    return s[:80]


def _dl_filename(track, path):
    t = track or {}
    title = _dl_clean(t.get("title") or t.get("name") or path.stem)
    artist = _dl_clean(t.get("artist") or t.get("channel") or "")
    if not title:
        title = "track"
    base = (artist + " - " + title) if artist else title
    if base.endswith(path.suffix):
        base = base[: -len(path.suffix)]
    return base + path.suffix.lower()


def _download(h, tid, query=None):
    """노래를 파일로 내려줘요. NAS·내 음악은 원본 파일, 유튜브는 받아 둔 소리 파일."""
    if not _mw_admin_ok(h):
        return _send_json(h, {"ok": False, "error": "admin_required"}, 403)
    tid = (tid or "").strip()
    if not tid:
        return _send_json(h, {"ok": False, "error": "bad_id"}, 400)
    fp, track = _resolve_path(tid)
    if not fp or not fp.is_file():
        return _send_json(h, {"ok": False, "error": "not_cached"}, 404)
    # 261212-227: 다운로드도 고른 음질로 (못 만들면 원본 파일)
    _q = quality_key(_qval(query, "q"))
    _norm = quality_norm(_qval(query, "norm"))
    if _q != "high" or _norm:
        _q_fp = quality_transcode(fp, _q, _norm, wait=None)
        if _q_fp is not None:
            fp = _q_fp
    try:
        size = fp.stat().st_size
    except OSError:
        return _send_json(h, {"ok": False, "error": "gone"}, 404)
    if size <= 0:
        return _send_json(h, {"ok": False, "error": "empty"}, 404)
    try:
        _mi_dl = _music_meta_lib.apply_row({"video_id": (track or {}).get("video_id") or "",
                                           "title": (track or {}).get("title") or fp.stem,
                                           "channel": (track or {}).get("artist") or ""})
    except Exception:
        _mi_dl = {}
    if _mi_dl and not (track or {}).get("artist"):
        track = dict(track or {})
        track["artist"] = _mi_dl.get("artist") or track.get("artist") or ""
        if _mi_dl.get("title"):
            track["title"] = _mi_dl["title"]
    name = _dl_filename(track, fp)
    ascii_name = name.encode("ascii", "ignore").decode("ascii") or ("track" + fp.suffix.lower())
    ctype = MIME.get(fp.suffix.lower()) or mimetypes.guess_type(fp.name)[0] or "application/octet-stream"
    h.send_response(200)
    h.send_header("Content-Type", ctype)
    h.send_header("Content-Length", str(size))
    h.send_header("Content-Disposition",
                  'attachment; filename="%s"; filename*=UTF-8\'\'%s'
                  % (ascii_name.replace('"', ""), urllib.parse.quote(name)))
    h.send_header("Cache-Control", "no-store")
    h.send_header("X-Content-Type-Options", "nosniff")
    h.end_headers()
    try:
        with fp.open("rb") as fh:
            left = size
            while left > 0:
                chunk = fh.read(min(262144, left))
                if not chunk:
                    break
                h.wfile.write(chunk)
                left -= len(chunk)
    except (BrokenPipeError, ConnectionResetError):
        pass


def _stream(h, tid, query=None):
    if _qval(query, "dl") == "1" and not _mw_admin_ok(h):
        return _send_json(h, {"ok": False, "error": "admin_required"}, 403)
    if (tid or "").split(":")[0] in ("n", "l") and not _mw_admin_ok(h):
        return _send_json(h, {"ok": False, "error": "admin_required"}, 403)

    fp, _track = _resolve_path(tid)
    if not fp:
        return _send_json(h, {"ok": False, "error": "track not found"}, 404)
    # 261212-227: 고른 음질로 내보내요. 못 만들면 원본 그대로 (재생이 멈추지 않게)
    _q = quality_key(_qval(query, "q"))
    _norm = quality_norm(_qval(query, "norm"))
    if _qval(query, "warm"):
        # 다음 곡 미리 만들기: 기다리지 않고 바로 응답(204)
        fp, _ = _hotcache_resolve(tid, fp)
        if _q != "high" or _norm:
            quality_transcode(fp, _q, _norm, wait=0)
        h.send_response(204)
        h.send_header("Content-Length", "0")
        h.end_headers()
        return
    fp, _hot_hit = _hotcache_resolve(tid, fp)
    if _q != "high" or _norm:
        _q_fp = quality_transcode(fp, _q, _norm, wait=1.2)
        if _q_fp is not None:
            fp = _q_fp
    try:
        size = fp.stat().st_size
        mtime = int(fp.stat().st_mtime)
    except OSError:
        return _send_json(h, {"ok": False, "error": "gone"}, 404)
    etag = '"%x-%x"' % (mtime, size)
    ctype = MIME.get(fp.suffix.lower()) or mimetypes.guess_type(fp.name)[0] or "application/octet-stream"
    start, end = 0, size - 1
    rng = h.headers.get("Range", "") if hasattr(h, "headers") else ""
    partial = False
    m = re.match(r"bytes=(\d*)-(\d*)", rng or "")
    if m and (m.group(1) or m.group(2)):
        partial = True
        if m.group(1):
            start = int(m.group(1))
            if m.group(2):
                end = min(int(m.group(2)), size - 1)
        else:  # suffix range: bytes=-5000
            n = int(m.group(2) or 0)
            start = max(0, size - n)
        if start > end or start >= size:
            h.send_response(416)
            h.send_header("Content-Range", "bytes */%d" % size)
            h.send_header("Content-Length", "0")
            h.end_headers()
            return
    length = end - start + 1
    h.send_response(206 if partial else 200)
    h.send_header("Content-Type", ctype)
    h.send_header("Accept-Ranges", "bytes")
    h.send_header("Content-Length", str(length))
    if partial:
        h.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
    h.send_header("ETag", etag)
    h.send_header("Last-Modified", time.strftime("%a, %d %b %Y %H:%M:%S GMT", time.gmtime(mtime)))
    h.send_header("Cache-Control", "private, max-age=86400")
    h.send_header("X-Content-Type-Options", "nosniff")
    h.send_header("X-MW-Cache", "nvme-hit" if _hot_hit else ("nas-miss" if _is_nas_audio(fp) else "local"))
    h.end_headers()
    if getattr(h.command, "upper", lambda: "")() == "HEAD":
        return
    try:
        with fp.open("rb") as f:
            f.seek(start)
            left = length
            while left > 0:
                chunk = f.read(min(262144, left))
                if not chunk:
                    break
                h.wfile.write(chunk)
                left -= len(chunk)
    except (BrokenPipeError, ConnectionResetError):
        pass


def _upload(h, query):
    if not _authed(h):
        return _send_json(h, {"ok": False, "error": "auth_required"}, 401)
    try:
        n = int(h.headers.get("Content-Length") or 0)
    except ValueError:
        n = 0
    if n <= 0:
        return _send_json(h, {"ok": False, "error": "empty_body"}, 400)
    if n > 220 * 1024 * 1024:
        return _send_json(h, {"ok": False, "error": "too_large"}, 413)
    name = _safe_name((query.get("name") or [h.headers.get("X-File-Name") or "upload.mp3"])[0])
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    target = UPLOAD_DIR / name
    if target.exists():
        target = UPLOAD_DIR / ("%s-%s%s" % (target.stem, time.strftime("%H%M%S"), target.suffix))
    tmp = target.with_suffix(target.suffix + ".part")
    read = 0
    try:
        with tmp.open("wb") as f:
            while read < n:
                chunk = h.rfile.read(min(262144, n - read))
                if not chunk:
                    break
                f.write(chunk)
                read += len(chunk)
        os.replace(tmp, target)
    except OSError as exc:
        try:
            tmp.unlink()
        except OSError:
            pass
        return _send_json(h, {"ok": False, "error": str(exc)[:120]}, 500)
    dur = duration_of(target)
    meta = {"title": target.stem.replace("_", " "), "artist": "내가 올린 음악", "icon": "🎵", "kind": "custom",
            "duration": dur}
    try:
        target.with_suffix(".json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    try:
        # 올린 곡도 백필 파일에 한 줄 적어요.
        _music_meta_lib.record_song(video_id="", title=meta["title"], artist=meta["artist"],
                                    channel=meta["artist"], duration_sec=dur,
                                    file_path=str(target), source="올림")
    except Exception:
        pass
    _invalidate()
    return _send_json(h, {"ok": True, "name": target.name, "size": target.stat().st_size,
                          "duration": dur,
                          "track": {"id": _track_id("u", target), "scope": "u", "origin": "내 음악",
                                    "title": meta["title"], "artist": meta["artist"], "icon": "🎵",
                                    "kind": "custom", "duration": dur, "size": target.stat().st_size,
                                    "deletable": True,
                                    "url": "/api/study/audio/stream?id=" + urllib.parse.quote(_track_id("u", target))}})


def _delete(h):
    if not _mw_admin_ok(h):
        return _send_json(h, {"ok": False, "error": "admin_required"}, 403)
    try:
        n = int(h.headers.get("Content-Length") or 0)
        body = json.loads(h.rfile.read(n).decode("utf-8")) if n else {}
    except (ValueError, OSError):
        return _send_json(h, {"ok": False, "error": "invalid body"}, 400)
    tid = str((body or {}).get("id") or "")
    fp, track = _resolve_path(tid)
    if not fp or not track:
        return _send_json(h, {"ok": False, "error": "not found"}, 404)
    if fp.parent == BUILTIN_DIR or fp.parent.resolve() == BUILTIN_DIR.resolve():
        return _send_json(h, {"ok": False, "error": "기본 음악은 삭제할 수 없어요."}, 400)
    TRASH_DIR.mkdir(parents=True, exist_ok=True)
    dest = TRASH_DIR / ("%s-%s" % (time.strftime("%Y%m%d%H%M%S"), fp.name))
    try:
        shutil.move(str(fp), str(dest))
        side = fp.with_suffix(".json")
        if side.is_file():
            try:
                shutil.move(str(side), str(TRASH_DIR / (dest.stem + ".json")))
            except OSError:
                pass
    except OSError as exc:
        return _send_json(h, {"ok": False, "error": str(exc)[:120]}, 500)
    return _send_json(h, {"ok": True, "id": tid, "trash": dest.name})
