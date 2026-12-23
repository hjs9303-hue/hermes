"""study_audio.youtube — 유튜브 검색·저장·진행률

261213-18 모듈화: 원래 study_audio_api.py 한 파일이던 것을 기능별로 나눴습니다.
함수 본문은 원문 그대로이고, 패키지 __init__ 이 한 이름공간에 이어 붙여 실행합니다.
"""
from pathlib import Path
import json
import music_meta as _music_meta_lib  # AP083: 노래 정보(제목·가수·태그·공식) 정리
import os
import re
import subprocess
import threading
import time
import urllib.request
def _yt_base(fast=False):
    # fast=True: 첫 곡 재생처럼 급한 길에서는 node 런타임을 빼요.
    # 실측(2026-12-15): 검색 2.3~3.1초에서 2.1초, 직접 주소 2.6초에서 1.9~2.1초.
    # 실패하면 부르는 쪽에서 fast=False 로 한 번 더 시도해요.
    args = ["--no-warnings", "--no-playlist"]
    if not fast and Path(NODE).exists():
        args += ["--js-runtimes", "node:%s" % NODE]
    args += ["--extractor-args", "youtubepot-bgutilhttp:base_url=http://127.0.0.1:4416"]
    return args


def _yt_search(h, q):
    q = (q or "").strip()[:120]
    if not q:
        return _send_json(h, {"ok": False, "error": "empty_query"}, 400)
    key = q.lower()
    # 261219-SPEED2: 차트 상위·급상승 미리 만든 연결이 있으면 검색 없이 바로
    try:
        _pre = _warmup_prebuilt_lookup(q)
    except Exception:
        _pre = None
    if _pre:
        return _send_json(h, {"ok": True, "query": q, "results": _yt_meta_rows([_pre]), "cached": True, "prebuilt": True})
    hit = _SEARCH_CACHE.get(key)
    if hit and time.time() - hit[0] < _SEARCH_TTL:
        # 기억장에 남은 옛날 제목도 깨끗한 제목·태그로 다시 붙여요 (60분 지나면 새로 받아요).
        return _send_json(h, {"ok": True, "query": q, "results": _rank_search_results(_yt_meta_rows(hit[1]), q)[:20], "cached": True})
    data = None
    last_exc = None
    for _fast in (True, False):
        cmd = [YTDLP] + _yt_base(fast=_fast) + ["--flat-playlist", "--dump-single-json",
                                      "ytsearch30:%s" % q]
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            data = json.loads(out.stdout or "{}")
            if data.get("entries"):
                break
        except (subprocess.SubprocessError, ValueError, OSError) as exc:
            last_exc = exc
            data = None
    if not data or not data.get("entries"):
        return _send_json(h, {"ok": False, "error": "search_failed: %s" % str(last_exc or "empty")[:90]}, 502)
    results = []
    for e in (data.get("entries") or []):
        if not e or not e.get("id"):
            continue
        dur = int(e.get("duration") or 0)
        if e.get("live_status") in ("is_live", "is_upcoming"):
            continue
        if _music_meta_lib.is_isolated_video(e.get("id")):
            continue  # oEmbed 생존 체크에서 막힌 영상은 검색 결과에서 격리해요
        if not _is_music_result(e.get("title") or "", e.get("channel") or e.get("uploader") or ""):
            continue
        thumbs = e.get("thumbnails") or []
        thumb = ""
        if thumbs:
            thumb = thumbs[len(thumbs) // 2].get("url") or thumbs[-1].get("url") or ""
        results.append({
            "id": e.get("id"),
            "title": (e.get("title") or "")[:120],
            "channel": (e.get("channel") or e.get("uploader") or "")[:80],
            "duration": dur,
            "thumbnail": thumb,
            "url": "https://www.youtube.com/watch?v=" + str(e.get("id")),
            "cached": (YT_DIR / (str(e.get("id")) + ".m4a")).is_file(),
        })
        if len(results) >= 20:
            break
    if not results:
        for e in (data.get("entries") or []):
            if not e or not e.get("id"):
                continue
            dur = int(e.get("duration") or 0)
            if e.get("live_status") in ("is_live", "is_upcoming"):
                continue
            thumbs = e.get("thumbnails") or []
            thumb = ""
            if thumbs:
                thumb = thumbs[len(thumbs) // 2].get("url") or thumbs[-1].get("url") or ""
            results.append({
                "id": e.get("id"),
                "title": (e.get("title") or "")[:120],
                "channel": (e.get("channel") or e.get("uploader") or "")[:80],
                "duration": dur,
                "thumbnail": thumb,
                "url": "https://www.youtube.com/watch?v=" + str(e.get("id")),
                "cached": (YT_DIR / (str(e.get("id")) + ".m4a")).is_file(),
            })
            if len(results) >= 20:
                break
    for r in results:
        try:
            m = _music_meta_lib.apply_row({"video_id": r.get("id"), "title": r.get("title"), "channel": r.get("channel")})
            if _FAN_SUB_TITLE_RE.search(r.get("title") or ""):
                r["official"] = False
            elif m and m.get("official"):
                r["official"] = True
        except Exception:
            pass
    results = _rank_search_results(results, q)[:20]
    _SEARCH_CACHE[key] = (time.time(), _yt_meta_rows(results))
    _nas_cache_save_search()
    return _send_json(h, {"ok": True, "query": q, "results": results})


def _yt_status(h, vid):
    vid = re.sub(r"[^A-Za-z0-9_-]", "", vid or "")
    if not vid:
        return _send_json(h, {"ok": False, "error": "bad_id"}, 400)
    job = _JOBS.get(vid)
    side = YT_DIR / (vid + ".json")
    meta = {}
    if side.is_file():
        try:
            meta = json.loads(side.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
    f = YT_DIR / (vid + ".m4a")
    done = f.is_file() and f.stat().st_size > 20000
    pct = 100 if done else (job or {}).get("pct", 0)
    state = "done" if done else (job or {}).get("state", "idle")
    resp = {"ok": True, "id": vid, "state": state, "pct": pct,
            "title": meta.get("title", ""), "error": (job or {}).get("error", "")}
    _dc = _DIRECT_CACHE.get(vid)
    _dc_fresh = bool(_dc and time.time() - _dc[0] < _DIRECT_TTL)
    _direct = (job or {}).get("direct") or (_dc[1] if _dc_fresh else "")
    _dur = (job or {}).get("duration") or (_dc[2] if _dc_fresh else 0)
    resp["direct"] = _direct
    resp["duration"] = _dur
    resp["playable"] = bool(done or _direct)
    if done:
        _mi = {}
        try:
            _mi = _music_meta_lib.apply_row({"video_id": vid, "title": meta.get("title") or vid,
                                             "channel": meta.get("artist") or "YouTube"})
        except Exception:
            _mi = {}
        resp["track"] = {
            "id": _track_id("y", f), "scope": "y", "origin": "YouTube", "kind": "yt",
            "title": (_mi.get("title") or meta.get("title") or vid)[:90],
            "artist": (_mi.get("artist") or meta.get("artist") or "YouTube")[:90],
            "tag": _mi.get("tag") or "", "official": bool(_mi.get("official")),
            "tags": _mi.get("tags") or [],
            "icon": "▶️", "duration": duration_of(f), "size": f.stat().st_size,
            "video_id": vid, "deletable": True,
            "url": "/api/study/audio/stream?id=" + urllib.parse.quote(_track_id("y", f)),
        }
    return _send_json(h, resp)


def _yt_save(h, vid):
    # 261213-183 후속: 다운로드는 디스크·네트워크를 쓰는 상태 변경이라
    # 앱 화면에서 온 요청만 받는다(무인증 GET 으로 임의 영상 받기 차단).
    if not _same_site(h):
        return _send_json(h, {"ok": False, "error": "auth_required"}, 403)
    vid = re.sub(r"[^A-Za-z0-9_-]", "", vid or "")
    if not vid:
        return _send_json(h, {"ok": False, "error": "bad_id"}, 400)
    YT_DIR.mkdir(parents=True, exist_ok=True)
    f = YT_DIR / (vid + ".m4a")
    if f.is_file() and f.stat().st_size > 20000:
        return _yt_status(h, vid)
    job = _JOBS.get(vid)
    if not job or job.get("state") in ("done", "error"):
        _JOBS[vid] = {"state": "starting", "pct": 0, "started": time.time()}
        threading.Thread(target=_yt_worker, args=(vid,), daemon=True).start()
    _dc2 = _DIRECT_CACHE.get(vid)
    _direct2 = _dc2[1] if _dc2 and time.time() - _dc2[0] < _DIRECT_TTL else ""
    _dur2 = _dc2[2] if _dc2 and time.time() - _dc2[0] < _DIRECT_TTL else 0
    return _send_json(h, {"ok": True, "id": vid, "state": "downloading",
                          "pct": (_JOBS.get(vid) or {}).get("pct", 0),
                          "direct": _direct2, "duration": _dur2})


def _yt_worker(vid):
    """YouTube 오디오를 Range 요청으로 빠르게 받아 15분짜리 루프 파일로 만든다.

    googlevideo 는 Range 없는 요청을 30KB/s 로 조이지만 Range 요청은 30MB/s 로 준다.
    그래서 앞부분만 Range 로 받고 ffmpeg 으로 15분에서 자른다(공부용 반복 재생에 충분).
    Range 로 안 되면 yt-dlp 가 직접 받게 해요 (자체 재시도가 있어요).
    """
    job = _JOBS.setdefault(vid, {})
    tmp = YT_DIR / (vid + ".part")
    try:
        url = "https://www.youtube.com/watch?v=" + vid
        # 첫 소리까지가 급해요: 필요한 세 값만 뽑고 node 없이 먼저 시도해요.
        _fmt = "ba[acodec^=mp4a][abr<=144]/ba[acodec^=mp4a]/ba/bestaudio"
        meta_cmd = [YTDLP] + _yt_base() + ["-j", "-f", _fmt, url]
        direct = ""; title = vid; dur = 0.0; out = None; info = {}
        try:
            _fc = [YTDLP] + _yt_base(fast=True) + ["-f", _fmt, "--print",
                   "%(url)s\t%(duration)s\t%(title)s\t%(channel)s", url]
            _fo = subprocess.run(_fc, capture_output=True, text=True, timeout=90)
            _lines = (_fo.stdout or "").strip().splitlines()
            _parts = _lines[-1].split("\t") if _lines else []
            if len(_parts) >= 2 and _parts[0].startswith("http"):
                direct = _parts[0]
                try:
                    dur = float(_parts[1] or 0)
                except ValueError:
                    dur = 0.0
                if len(_parts) >= 3 and _parts[2]:
                    title = _parts[2]
                if len(_parts) >= 4 and _parts[3]:
                    info = {"channel": _parts[3], "uploader": _parts[3]}
        except Exception:
            direct = ""
        if not direct:
            out = subprocess.run(meta_cmd, capture_output=True, text=True, timeout=90)
            info = json.loads((out.stdout or "{}").strip().splitlines()[-1] if out.stdout.strip() else "{}")
            direct = info.get("url") or ""
            if not direct:
                raise RuntimeError(((out.stderr if out else "") or "no stream url")[-160:])
            title = info.get("title") or vid
            dur = float(info.get("duration") or 0)
        cap = 900 if (dur <= 0 or dur > 900) else int(dur)
        job.update({"direct": direct, "duration": dur, "title": title})
        _DIRECT_CACHE[vid] = (time.time(), direct, dur, title)
        want = int(cap * 18000) + 262144  # 128k 기준 여유 있게
        job.update({"state": "downloading", "pct": 1, "title": title})
        got = 0
        CH = 4 * 1024 * 1024  # googlevideo 는 4MB 씩 나눠 Range 로 받으면 30MB/s 로 준다
        refreshed = False
        range_ok = False
        try:
            with tmp.open("wb") as f:
                pos = 0
                while pos < want:
                    end = min(pos + CH, want) - 1
                    try:
                        req = urllib.request.Request(direct, headers={
                            "User-Agent": "Mozilla/5.0", "Range": "bytes=%d-%d" % (pos, end)})
                        with urllib.request.urlopen(req, timeout=45) as r:
                            got_chunk = 0
                            while True:
                                chunk = r.read(262144)
                                if not chunk:
                                    break
                                f.write(chunk)
                                got_chunk += len(chunk)
                    except Exception as herr:
                        code = getattr(herr, "code", None)
                        if code == 416:
                            break  # 파일 끝에 도달했어요
                        if code == 403 and not refreshed:
                            refreshed = True
                            out2 = subprocess.run(meta_cmd, capture_output=True, text=True, timeout=90)
                            info2 = json.loads((out2.stdout or "{}").strip().splitlines()[-1] if out2.stdout.strip() else "{}")
                            direct = info2.get("url") or ""
                            if not direct:
                                raise
                            continue
                        raise
                    got += got_chunk
                    pos += got_chunk  # 실제로 받은 만큼만 앞으로 가요
                    job["pct"] = max(1, min(90, int(got * 90 / want)))
                    if got_chunk < CH // 2:  # 파일 끝
                        break
                    if time.time() - job.get("started", time.time()) > 240:
                        raise RuntimeError("download timeout")
            range_ok = got >= 20000
        except Exception:
            range_ok = False
        if not range_ok:
            # Range 로 안 되면 yt-dlp 가 직접 받게 해요 (자체 재시도가 있어요)
            if tmp.is_file():
                tmp.unlink()
            dl = [YTDLP] + _yt_base() + ["-f", "ba[acodec^=mp4a][abr<=144]/ba[acodec^=mp4a]/ba/bestaudio",
                  "-o", str(tmp), "--no-part", url]
            subprocess.run(dl, capture_output=True, text=True, timeout=300)
            got = tmp.stat().st_size if tmp.is_file() else 0
        if got < 20000:
            raise RuntimeError("empty audio")
        job["pct"] = 93
        final = YT_DIR / (vid + ".m4a")
        ff = ["ffmpeg", "-y", "-v", "error", "-i", str(tmp), "-t", str(cap),
              "-vn", "-c:a", "copy", "-movflags", "+faststart", str(final) + ".cut.m4a"]
        cut = subprocess.run(ff, capture_output=True, text=True, timeout=180)
        cutf = Path(str(final) + ".cut.m4a")
        if cut.returncode != 0 or not cutf.is_file() or cutf.stat().st_size < 20000:
            ff2 = ["ffmpeg", "-y", "-v", "error", "-i", str(tmp), "-t", str(cap),
                   "-vn", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(final) + ".cut.m4a"]
            subprocess.run(ff2, capture_output=True, text=True, timeout=300)
        job["pct"] = 97
        if not cutf.is_file() or cutf.stat().st_size < 20000:
            raise RuntimeError("audio convert failed")
        side = YT_DIR / (vid + ".json")
        side.write_text(json.dumps({
            "title": title,
            "artist": info.get("uploader") or info.get("channel") or "YouTube",
            "video_id": vid, "source": url, "clip_sec": cap, "duration": cap,
            "kind": "yt", "icon": "▶️",
        }, ensure_ascii=False), encoding="utf-8")
        os.replace(str(cutf), str(final))
        _mirror_to_synology_music(final)  # 받은 곡을 시놀로지 음악 폴더에도 저장해요
        try:
            # 새로 받은 곡은 백필 파일에도 한 줄 적어요 (제목·가수 깨끗하게 정리해서).
            _music_meta_lib.record_song(video_id=vid, title=title,
                                        artist=info.get("uploader") or info.get("channel") or "",
                                        channel=info.get("uploader") or info.get("channel") or "",
                                        duration_sec=cap, file_path=str(final), source=url)
        except Exception:
            pass
        try:
            # 받은 곡의 가사 밀림을 뒤에서 재서 저장해요 (틀 때 저절로 맞게).
            threading.Thread(target=_lyr_measure_offset_bg,
                             args=(title, info.get("uploader") or info.get("channel") or "", cap),
                             daemon=True).start()
        except Exception:
            pass
        job.update({"state": "done", "pct": 100})
        _invalidate()
    except Exception as exc:  # noqa: BLE001
        job.update({"state": "error", "error": str(exc)[:200]})
    finally:
        for p in (tmp, Path(str(YT_DIR / (vid + ".m4a")) + ".cut.m4a")):
            try:
                p.unlink()
            except OSError:
                pass


# 261213: 영상 좋아요 수 — 좋아요순 정렬용. yt-dlp로 직접 받아요 (지어내지 않아요).
# 24시간 기억해두고, 없으면 그때 받아요. 못 받으면 없는 것만 빼고 돌려줘요.
_VIDEO_STATS_FILE = DASHBOARD_DIR / "data" / "video_stats.json"
_VIDEO_STATS_TTL = 24 * 3600
_VIDEO_STATS_CACHE = {}

def _video_stats_load():
    if _VIDEO_STATS_CACHE:
        return
    try:
        d = json.loads(_VIDEO_STATS_FILE.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            for k, v in d.items():
                if isinstance(v, dict) and isinstance(v.get("likes"), int):
                    _VIDEO_STATS_CACHE[k] = (float(v.get("at") or 0), int(v["likes"]), int(v.get("views") or 0))
    except (OSError, ValueError):
        pass

def _video_stats_save():
    try:
        _VIDEO_STATS_FILE.parent.mkdir(parents=True, exist_ok=True)
        d = {k: {"likes": v[1], "views": v[2], "at": v[0]} for k, v in _VIDEO_STATS_CACHE.items()}
        _VIDEO_STATS_FILE.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass

def _video_stats(h, ids_raw):
    ids = []
    for x in (ids_raw or "").split(","):
        x = re.sub(r"[^A-Za-z0-9_-]", "", x.strip())[:20]
        if x and x not in ids:
            ids.append(x)
    ids = ids[:20]
    if not ids:
        return _send_json(h, {"ok": False, "error": "empty_ids"}, 400)
    _video_stats_load()
    now = time.time()
    missing = [v for v in ids if v not in _VIDEO_STATS_CACHE or now - _VIDEO_STATS_CACHE[v][0] > _VIDEO_STATS_TTL]
    if missing:
        urls = ["https://www.youtube.com/watch?v=" + v for v in missing]
        cmd = [YTDLP] + _yt_base() + ["-j"] + urls
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
            for line in (out.stdout or "").splitlines():
                line = line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    info = json.loads(line)
                except ValueError:
                    continue
                vid = str(info.get("id") or "")
                likes = info.get("like_count")
                views = info.get("view_count")
                if vid and isinstance(likes, int):
                    _VIDEO_STATS_CACHE[vid] = (now, likes, int(views or 0))
        except (subprocess.SubprocessError, OSError):
            pass
        _video_stats_save()
    stats = {}
    for v in ids:
        hit = _VIDEO_STATS_CACHE.get(v)
        if hit and now - hit[0] <= _VIDEO_STATS_TTL:
            stats[v] = {"likes": hit[1], "views": hit[2]}
    return _send_json(h, {"ok": True, "stats": stats})

def ensure_dirs():
    for d in (BUILTIN_DIR, UPLOAD_DIR, YT_DIR, TRASH_DIR, PLAYLIST_FILE.parent):
        try:
            d.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
    for d in (NAS_DIR, BGM_DIR, CHART_DIR):
        try:
            d.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
