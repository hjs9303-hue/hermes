"""study_audio.http_api — HTTP 라우터(handle_get·handle_post)

261213-18 모듈화: 원래 study_audio_api.py 한 파일이던 것을 기능별로 나눴습니다.
함수 본문은 원문 그대로이고, 패키지 __init__ 이 한 이름공간에 이어 붙여 실행합니다.
"""
from datetime import datetime
from zoneinfo import ZoneInfo
import json
import re
import threading
import time
def handle_get(h, path, query):
    _load_dur_cache()
    if path in ("/api/study/audio/list", "/api/study/audio/list/"):
        b, u, n, y, g, c = list_tracks_cached()
        if not _mw_admin_ok(h):
            n = []
        return _send_json(h, {
            "ok": True,
            "builtin": b, "upload": u, "nas": n, "youtube": y,
            "bgm": g, "chart": c, "playlist": playlist_items(),
            "tracks": b + u + n + y + g + c,
            "count": len(b) + len(u) + len(n) + len(y) + len(g) + len(c),
        })
    if path in ("/api/study/audio/videos", "/api/study/audio/videos/"):
        # 유명한 가수 공식 뮤직비디오 자료(data/music_videos.json)를 그대로 돌려줘요.
        # 자료는 scripts/collect_music_videos.py가 만들어요.
        try:
            _videos = json.loads((DASHBOARD_DIR / "data" / "music_videos.json").read_text(encoding="utf-8"))
            if not isinstance(_videos, dict) or not isinstance(_videos.get("videos"), list):
                raise ValueError("bad music_videos")
        except (OSError, ValueError):
            _videos = {"updated": "", "count": 0, "videos": []}
        return _send_json(h, _videos)

    if path in ("/api/study/audio/stage-videos", "/api/study/audio/stage-videos/"):
        # 무대영상 자료(data/stage_videos.json)를 돌려줘요.
        # 쇼미더머니 시즌별 + 아이돌 직캠/공식무대 + 킬링보이스. 조회수 전부 실제 값이에요.
        # 261213-1032: 품질 관문에서 떨어진 영상(quality_pass: false)은 화면이 어차피 거르므로
        #   내려줄 때 빼요(전송량 약 1/3 감소). 자료 파일은 원본 그대로 둡니다.
        #   count 는 실제 내려주는 건수와 맞춰요.
        try:
            _stage = json.loads((DASHBOARD_DIR / "data" / "stage_videos.json").read_text(encoding="utf-8"))
            if not isinstance(_stage, dict) or not isinstance(_stage.get("videos"), list):
                raise ValueError("bad stage_videos")
        except (OSError, ValueError):
            _stage = {"updated": "", "count": 0, "videos": []}
        _vs = [v for v in _stage.get("videos") or []
               if not (isinstance(v, dict) and v.get("quality_pass") is False)]
        if len(_vs) != len(_stage.get("videos") or []):
            _stage = dict(_stage, videos=_vs, count=len(_vs))
        elif _stage.get("count") != len(_vs):
            _stage = dict(_stage, count=len(_vs))
        return _send_json(h, _stage)
    if path.startswith("/api/study/audio/playlist"):
        return _send_json(h, {"ok": True, "items": playlist_items()})
    if path.startswith("/api/study/audio/quality"):
        return _send_json(h, {"ok": True, "presets": QUALITY_PRESETS,
                              "norm": {"lufs": QUALITY_TARGET_I, "true_peak": -2.0},
                              "cache": quality_stats()})
    if path.startswith("/api/study/audio/stream"):
        return _stream(h, (query.get("id") or [""])[0], query)
    if path.startswith("/api/study/audio/yt-search"):
        return _yt_search(h, (query.get("q") or [""])[0])
    if path.startswith("/api/study/audio/video-stats"):
        return _video_stats(h, (query.get("ids") or [""])[0])
    if path.startswith("/api/study/audio/yt-save"):
        return _yt_save(h, (query.get("id") or [""])[0])
    if path.startswith("/api/study/audio/yt-status"):
        return _yt_status(h, (query.get("id") or [""])[0])
    if path.startswith("/api/study/audio/warmup-chart"):
        if not _same_site(h):
            return _send_json(h, {"ok": False, "error": "auth_required"}, 403)
        return _warmup_chart(h, (query.get("date") or [""])[0])
    if path.startswith("/api/study/audio/warmup-quick"):
        if not _same_site(h):
            return _send_json(h, {"ok": False, "error": "auth_required"}, 403)
        try:
            return _send_json(h, {"ok": True, "quick": _warmup_quick()})
        except Exception as exc:  # noqa: BLE001
            return _send_json(h, {"ok": False, "error": str(exc)[:120]}, 500)
    if path.startswith("/api/study/audio/warmup-search"):
        if not _same_site(h):
            return _send_json(h, {"ok": False, "error": "auth_required"}, 403)
        return _warmup_search(h, query)
    if path.startswith("/api/study/audio/warmup-status"):
        return _warmup_status(h, (query.get("date") or [""])[0])
    if path.startswith("/api/study/audio/cover-backfill"):
        raw_path = h.path or ""
        if "status=1" in raw_path:
            return _send_json(h, {"ok": True, "running": bool(_COVER_BUSY["running"]),
                                  "filled": _COVER_LAST["filled"], "at": _COVER_LAST["at"]})
        if not _same_site(h):
            return _send_json(h, {"ok": False, "error": "auth_required"}, 403)
        started = cover_backfill_async(force=("force=1" in raw_path))
        return _send_json(h, {"ok": True, "started": bool(started), "running": True})
    if path.startswith("/api/study/audio/lyrics"):
        return _lyrics(h, (query.get("artist") or [""])[0], (query.get("title") or [""])[0], (query.get("duration") or [""])[0])
    if path.startswith("/api/study/audio/artist-search"):
        return _artist_search(h, (query.get("q") or [""])[0])
    if path.startswith("/api/study/audio/artist"):
        return _artist_page(h, (query.get("id") or [""])[0], (query.get("q") or [""])[0])
    if path.startswith("/api/study/audio/album"):
        return _album(h, (query.get("id") or [""])[0])
    if path.startswith("/api/study/audio/download"):
        return _download(h, (query.get("id") or [""])[0], query)
    if path.startswith("/api/study/audio/new-albums"):
        # 새 앨범 알림 (261213): 매일 확인해 둔 목록(data/music_new_albums.json)을 그대로 돌려줘요.
        try:
            _na = json.loads((DASHBOARD_DIR / "data" / "music_new_albums.json").read_text(encoding="utf-8"))
            if not isinstance(_na, dict) or not isinstance(_na.get("albums"), list):
                raise ValueError("bad new-albums")
        except (OSError, ValueError):
            _na = {"ok": True, "checked_at": None, "albums": []}
        return _send_json(h, _na)
    return _send_json(h, {"ok": False, "error": "not found"}, 404)


def _lyrics_report(h):
    """가사 화면 "가사가 이상해요" 신고를 받아서 대기열 티켓을 만들어요.

    가사가 없으면 "가사가 없어요" 티켓, 가사가 있으면 "싱크가 안맞아요" 티켓으로
    만들어요. 같은 노래·같은 종류로 이미 대기 중인 티켓이 있으면 새로 안 만들고
    신고만 덧붙여요. (헤르메스가 부하 10 아래일 때 가져가서 고쳐요.)
    고친 뒤에는 검수해서 정상일 때만 완료로 보내고, 아니면 다시 고쳐요.
    """
    try:
        n = int(h.headers.get("Content-Length") or 0)
        body = json.loads(h.rfile.read(n).decode("utf-8")) if n else {}
    except (ValueError, OSError):
        return _send_json(h, {"ok": False, "error": "invalid body"}, 400)
    if not isinstance(body, dict):
        return _send_json(h, {"ok": False, "error": "invalid body"}, 400)
    title = str(body.get("title") or "").strip()[:120]
    artist = str(body.get("artist") or "").strip()[:80]
    if not title:
        return _send_json(h, {"ok": False, "error": "bad_request"}, 400)
    try:
        duration = int(float(body.get("duration") or 0))
    except (TypeError, ValueError):
        duration = 0
    try:
        pos = int(float(body.get("pos") or 0))
    except (TypeError, ValueError):
        pos = 0
    try:
        offset = round(float(body.get("offset") or 0), 1)
    except (TypeError, ValueError):
        offset = 0
    has_lyrics = bool(body.get("has_lyrics"))
    kind = "sync" if has_lyrics else "nolyrics"
    now = datetime.now(ZoneInfo("Asia/Seoul"))
    now_s = now.strftime("%Y-%m-%d %H:%M")
    rec = {"ts": now_s, "artist": artist, "title": title, "duration": duration,
           "pos": pos, "offset": offset, "has_lyrics": has_lyrics, "kind": kind}
    try:
        _LYR_REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(_LYR_REPORT_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass
    safe = re.sub(r"[^A-Za-z0-9가-힣]+", "_", (artist + "_" + title if artist else title)).strip("_")[:40] or "song"
    ticket_name = None
    dup = False
    try:
        with _LYR_REPORT_LOCK:
            wait_dir = QUEUE_DIR / "대기"
            prog_dirs = list((QUEUE_DIR / "진행중").glob("*")) if (QUEUE_DIR / "진행중").is_dir() else []
            existing = None
            for d in [wait_dir] + prog_dirs:
                try:
                    for p in d.glob("auto_lyr_*_%s.md" % safe):
                        if ("_%s_" % kind) in p.name:
                            existing = p
                            break
                except OSError:
                    continue
                if existing is not None:
                    break
            if existing is not None:
                ticket_name = existing.name
                dup = True
                try:
                    txt = existing.read_text(encoding="utf-8")
                    line = "- %s: %s, 위치 %s초, 싱크 %s초" % (now_s, "가사 있음" if has_lyrics else "가사 없음", pos, offset)
                    if "## 신고 기록" in txt:
                        txt = txt.rstrip() + "\n" + line + "\n"
                    else:
                        txt = txt.rstrip() + "\n\n## 신고 기록\n" + line + "\n"
                    existing.write_text(txt, encoding="utf-8")
                except OSError:
                    pass
            else:
                stamp = now.strftime("%Y%m%d_%H%M")
                ticket_name = "auto_lyr_%s_%s_%s.md" % (stamp, kind, safe)
                ttitle = ("가사가 없어요: %s - %s" % (artist, title)) if artist else ("가사가 없어요: %s" % title)
                if kind == "sync":
                    ttitle = ("싱크가 안맞아요: %s - %s" % (artist, title)) if artist else ("싱크가 안맞아요: %s" % title)
                todo = ("가사는 있는데 싱크가 안 맞아요. 자막이랑 가사 첫 줄을 비교해서 밀린 초를 재고, "
                        "노래 정보에 저장해 주세요.")
                if kind == "nolyrics":
                    todo = ("가사가 아예 없어요. 진짜 가사를 찾아서 넣어주세요. "
                            "(가사를 지어내지 말 것. 못 찾으면 못 찾았다고 적어요.)")
                ttitle_q = '"' + ttitle.replace('"', "'") + '"'
                body_md = (
                    "---\n"
                    "id: %s\n"
                    "owner: hermes\n"
                    "prio: 2\n"
                    "status: 대기\n"
                    "title: %s\n"
                    "---\n\n"
                    "## 신고\n"
                    "- 노래: %s - %s\n"
                    "- 길이: %s초, 신고한 위치: %s초, 지금 싱크: %s초\n"
                    "- 가사 있음: %s\n"
                    "- 신고 시간: %s\n\n"
                    "## 할 일\n"
                    "- %s\n"
                    "- 고친 뒤에는 다음에 틀 때 맞는지 확인해 주세요.\n"
                    "- 부하 10 아래일 때 가져가세요.\n\n"
                    "## 검수 (고친 뒤에 꼭 해요)\n"
                    "- 가사 API로 이 노래를 불러서 확인해요. (가사가 있으면 첫 줄 시간, 없으면 \"없어요\".)\n"
                    "- 밀린 초를 재서 노래 정보에 저장했는지 확인해요.\n"
                    "- 가사가 노래랑 맞으면 완료로 보내요. 안 맞으면 다시 고치고 또 확인해요.\n"
                    "- 정상이 아니면 완료로 보내지 말 것.\n\n"
                    "## 진행 기록\n"
                    "- %s: 신고로 티켓 자동 생성\n"
                ) % (ticket_name[:-3], ttitle_q, artist, title, duration, pos, offset,
                     "예" if has_lyrics else "아니요", now_s, todo, now_s)
                wait_dir.mkdir(parents=True, exist_ok=True)
                (wait_dir / ticket_name).write_text(body_md, encoding="utf-8")
    except Exception:
        ticket_name = None
    if ticket_name is None:
        return _send_json(h, {"ok": False, "error": "ticket_failed"}, 500)
    return _send_json(h, {"ok": True, "ticket": ticket_name, "dup": dup, "kind": kind})


def handle_post(h, path, query):
    _load_dur_cache()
    if path.startswith("/api/study/audio/upload"):
        return _upload(h, query)
    if path.startswith("/api/study/audio/delete"):
        return _delete(h)
    if path.startswith("/api/study/audio/lyrics-report"):
        return _lyrics_report(h)
    if path.startswith("/api/study/audio/playlist"):
        return _playlist_post(h)
    if path.startswith("/api/study/audio/my-artists"):
        return _my_artists_post(h)
    return _send_json(h, {"ok": False, "error": "not found"}, 404)


def _my_artists_post(h):
    """새 앨범 알림 (261213): 앱이 보낸 내 음악 가수 목록을 저장해요.

    앱 화면에서 온 요청만 받아요(같은 출처 확인). 바깥에서 부르면 403이에요.
    이미 있는 목록에 합쳐요(덮지 않아요). 가수는 500명까지만 저장해요.
    """
    if not _same_site(h):
        return _send_json(h, {"ok": False, "error": "auth_required"}, 403)
    try:
        n = int(h.headers.get("Content-Length") or 0)
        body = json.loads(h.rfile.read(n).decode("utf-8")) if n else {}
    except (ValueError, OSError):
        return _send_json(h, {"ok": False, "error": "invalid body"}, 400)
    arts = body.get("artists") if isinstance(body, dict) else None
    if not isinstance(arts, list):
        return _send_json(h, {"ok": False, "error": "bad_request"}, 400)
    clean = []
    seen = set()
    for a in arts:
        s = " ".join(str(a or "").split())
        if not s or s == "가수 미상" or len(s) > 80:
            continue
        k = s.lower()
        if k in seen:
            continue
        seen.add(k)
        clean.append(s)
    clean = clean[:500]
    try:
        import os
        fp = DASHBOARD_DIR / "data" / "my_artists.json"
        old = []
        try:
            old = json.loads(fp.read_text(encoding="utf-8")).get("artists") or []
        except (OSError, ValueError):
            old = []
        merged = list(old)
        have = {" ".join(str(x or "").split()).lower() for x in merged}
        for s in clean:
            if s.lower() not in have:
                merged.append(s)
                have.add(s.lower())
        merged = merged[:500]
        tmp = fp.with_suffix(".tmp")
        tmp.write_text(json.dumps({"updated": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"), "artists": merged}, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, fp)
    except OSError as exc:
        return _send_json(h, {"ok": False, "error": str(exc)[:120]}, 500)
    return _send_json(h, {"ok": True, "artists": len(merged)})


def _playlist_post(h):
    if not _authed(h):
        return _send_json(h, {"ok": False, "error": "auth_required"}, 401)
    try:
        n = int(h.headers.get("Content-Length") or 0)
        body = json.loads(h.rfile.read(n).decode("utf-8")) if n else {}
    except (ValueError, OSError):
        return _send_json(h, {"ok": False, "error": "invalid body"}, 400)
    action = str((body or {}).get("action") or "add").lower()
    d = _playlist_load()
    items = d.setdefault("items", [])
    if action == "add":
        vid = re.sub(r"[^A-Za-z0-9_-]", "", str(body.get("video_id") or ""))
        if not vid:
            return _send_json(h, {"ok": False, "error": "bad_id"}, 400)
        if not any(str(i.get("video_id")) == vid for i in items):
            items.append({"video_id": vid,
                          "title": str(body.get("title") or vid)[:120],
                          "channel": str(body.get("channel") or "")[:80],
                          "duration": int(body.get("duration") or 0),
                          "thumbnail": str(body.get("thumbnail") or "")[:400],
                          "added": datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M")})
            _playlist_save(d)
            YT_DIR.mkdir(parents=True, exist_ok=True)
            f = YT_DIR / (vid + ".m4a")
            if not (f.is_file() and f.stat().st_size > 20000):
                _JOBS[vid] = {"state": "starting", "pct": 0, "started": time.time()}
                threading.Thread(target=_yt_worker, args=(vid,), daemon=True).start()
    elif action == "remove":
        vid = re.sub(r"[^A-Za-z0-9_-]", "", str(body.get("video_id") or ""))
        d["items"] = [i for i in items if str(i.get("video_id")) != vid]
        _playlist_save(d)
    elif action == "clear":
        d["items"] = []
        _playlist_save(d)
    elif action == "move":
        vid = re.sub(r"[^A-Za-z0-9_-]", "", str(body.get("video_id") or ""))
        try:
            to = max(0, int(body.get("to") or 0))
        except (TypeError, ValueError):
            to = 0
        cur = [i for i in items if str(i.get("video_id")) == vid]
        if cur:
            rest = [i for i in items if str(i.get("video_id")) != vid]
            rest.insert(min(to, len(rest)), cur[0])
            d["items"] = rest
            _playlist_save(d)
    _invalidate()
    return _send_json(h, {"ok": True, "items": playlist_items()})
