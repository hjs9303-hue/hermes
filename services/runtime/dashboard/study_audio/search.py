"""study_audio.search — 검색 순위·미리 받기(warmup)

261213-18 모듈화: 원래 study_audio_api.py 한 파일이던 것을 기능별로 나눴습니다.
함수 본문은 원문 그대로이고, 패키지 __init__ 이 한 이름공간에 이어 붙여 실행합니다.
"""
from datetime import datetime
from zoneinfo import ZoneInfo
import json
import re
import subprocess
import threading
import time
def _warmup_state_file(date):
    return DASHBOARD_DIR / "data" / ("music_warmup_%s.json" % date)


def _warmup_load(date):
    try:
        raw = json.loads(_warmup_state_file(date).read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("items"), list):
            return raw
    except (OSError, ValueError):
        pass
    return {"date": date, "items": [], "started": "", "updated": ""}


def _warmup_save(date, st):
    try:
        st["updated"] = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M:%S")
        _warmup_state_file(date).write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _is_music_result(title, channel):
    # 노래가 아닌 것(뉴스·그리팅·인터뷰)은 빼요
    if _BAD_CHANNEL.search(channel or ""):
        return False
    if _BAD_TITLE.search(title or ""):
        return False
    return True


def _warmup_search_results(q):
    # _yt_search와 같은 검색을 안쪽에서 바로 써요 (60분 기억장 공유, 실패하면 빈 목록)
    key = (q or "").strip()[:120].lower()
    hit = _SEARCH_CACHE.get(key)
    if hit and time.time() - hit[0] < _SEARCH_TTL:
        # 기억장에 남은 옛날 제목도 깨끗한 제목·태그로 다시 붙여요 (60분 지나면 새로 받아요).
        return _yt_meta_rows(hit[1])
    cmd = [YTDLP] + _yt_base() + ["--flat-playlist", "--dump-single-json", "ytsearch20:%s" % q]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        data = json.loads(out.stdout or "{}")
    except (subprocess.SubprocessError, ValueError, OSError):
        return []
    results = []
    for e in (data.get("entries") or []):
        if not e or not e.get("id"):
            continue
        dur = int(e.get("duration") or 0)
        if e.get("live_status") in ("is_live", "is_upcoming"):
            continue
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
        # 거른 뒤 아무것도 안 남으면 원래 목록을 그대로 써요 (검색이 비지 않게)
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
    _SEARCH_CACHE[key] = (time.time(), _yt_meta_rows(results))
    _nas_cache_save_search()
    return results


def _channel_is_official(ch):
    # 가수 본인 채널·공식 레이블 채널인지 봐요. ([MV] 제목 보너스는 이런 채널에만 줘요.)
    ch = (ch or "").lower()
    if ch.endswith(" - topic"):
        return True
    if "official" in ch:
        return True
    return any(o in ch for o in _SEARCH_OFFICIAL_LABELS)


def _search_score(r, query=""):
    t = str(r.get("title") or "")
    ch = str(r.get("channel") or "").lower()
    score = 0
    if _FAN_SUB_TITLE_RE.search(t):
        score -= 70
    elif r.get("official"):
        score += 100
    if _SEARCH_OFFICIAL_TITLE_RE.search(t):
        # 제목에 [MV]만 달고 채널이 공식이 아니면 팬·리메이크일 수 있어요. 보너스 없음. (빅뱅 빼빼 7080 버전)
        if "[MV]" in t.upper() and "OFFICIAL" not in t.upper() and not _channel_is_official(ch):
            pass
        else:
            score += 80
    if any(o in ch for o in _SEARCH_OFFICIAL_LABELS):
        score += 40
    if ch.endswith(" - topic"):
        # 유튜브 공식 가수 채널(Topic)이에요. 공식 음원이에요.
        score += 100
    if "official" in ch:
        score += 40
    q = (query or "").strip().lower()
    if q and ch and (ch == q or ch.startswith(q)):
        # 가수 본인 채널에 올라온 영상이에요. (박기영 채널의 공식 음원)
        # 방송 영상도 같은 채널에 있을 수 있는데, 방송 감점으로 상쇄돼요.
        score += 30
    if r.get("cached"):
        score += 10
    if _SEARCH_BROADCAST_RE.search(t):
        score -= 40
    if _SEARCH_COMPILATION_RE.search(t):
        score -= 40
    if _SEARCH_LYRICS_COVER_RE.search(t):
        score -= 30
    if _MR_RE.search(t):
        score -= 40
    if t.count("#") >= 2:
        score -= 40
    if re.search(r"이유\s*$", t):
        score -= 30
    d = int(r.get("duration") or 0)
    if d > 900 or d <= 0:
        score -= 40
    elif d > 600:
        score -= 20
    elif d < 90:
        score -= 20
    return score


def _rank_search_results(rows, query=""):
    # 공식 먼저로 다시 줄 세워요. 동점이면 유튜브 순서를 그대로 둬요. (안정 정렬)
    rows = list(rows or [])
    rows.sort(key=lambda r: _search_score(r, query), reverse=True)
    return rows


def _pick_best_warmup(results):
    # 반주(MR) 영상은 골라내요 — ASMR은 반주가 아니에요
    pool = [r for r in (results or []) if not _MR_RE.search(r.get("title") or "")]
    if not pool:
        pool = results or []
    # 이미 받아둔 곡을 가장 먼저, 공식 영상 다음, 가사·라이브·모음은 뒤로
    bad = re.compile(r"1시간|반복|모음|1 hour|loop|playlist", re.I)
    _OFFICIAL = ("smtown", "hybe labels", "jyp entertainment", "jyp", "official yg",
                 "yg entertainment", "starship", "stone music", "1thek", "illit",
                 "aespa", "newjeans", "ador", "belift lab", "pledis", "source music",
                 "brave entertainment", "brave girls")
    best = None
    best_score = -1e9
    for r in pool:
        score = 0
        if r.get("cached"):
            score += 50
        _ch = (r.get("channel") or "").lower()
        if any(o in _ch for o in _OFFICIAL):
            score += 40
        if "official" in _ch:
            # 공식 채널 이름이에요. (예: officialbigbang)
            score += 40
        if _ch.endswith(" - topic"):
            # 유튜브 공식 가수 채널(Topic)이에요. 공식 음원이에요.
            score += 40
        if re.search(r"official\s*(audio|mv|video)", (r.get("title") or ""), re.I):
            score += 20
        if re.search(r"\[MV\]", (r.get("title") or ""), re.I):
            # [MV] 보너스는 공식 채널에만 줘요. (빅뱅 빼빼 7080 버전)
            if _channel_is_official(_ch):
                score += 15
        if re.search(r"lyrics|가사", (r.get("title") or ""), re.I):
            score -= 10
        if bad.search(r.get("title") or ""):
            score -= 30
        d = int(r.get("duration") or 0)
        if d > 600 or d <= 0:
            score -= 20
        if score > best_score:
            best_score, best = score, r
    return best


def _norm_title(s):
    return re.sub(r"[^0-9a-z가-힣]+", " ", str(s or "").lower()).strip()

def _title_matches(want_title, got_title):
    # 261219-SPEED2: 미리 만든 연결이 다른 곡을 집지 않게 제목 핵심이 겹칠 때만 통과
    w=_norm_title(re.sub(r"\(.*?\)|\[.*?\]", " ", str(want_title or "")))
    g=_norm_title(got_title)
    if not w or not g:
        return False
    if w in g or g in w:
        return True
    toks=[t for t in w.split() if len(t)>=2]
    return bool(toks) and all(t in g for t in toks)

def _pick_best_warmup_verified(results, title, artist):
    pool=[r for r in (results or []) if _title_matches(title, r.get("title"))]
    if not pool:
        return None
    return _pick_best_warmup(pool)

def _warmup_prebuilt_lookup(q):
    # 261219-SPEED2: 차트 상위·급상승 미리 만든 연결을 검색보다 먼저 찾는다
    qn=_norm_title(q)
    if not qn:
        return None
    today=datetime.now(ZoneInfo("Asia/Seoul")).date()
    from datetime import timedelta as _td
    for back in (0,1):
        date=(today-_td(days=back)).strftime("%Y%m%d")
        st=_warmup_load(date)
        for r in st.get("items",[]):
            if r.get("state")!="done" or not r.get("videoId"):
                continue
            want=_norm_title((r.get("title") or "")+" "+(r.get("artist") or ""))
            if want!=qn:
                continue
            yt_title=r.get("ytTitle") or ""
            meta={}
            try:
                meta=json.loads((YT_DIR/(str(r["videoId"])+".json")).read_text(encoding="utf-8"))
            except Exception:
                meta={}
            if not yt_title:
                yt_title=meta.get("title") or ""
            if yt_title and not _title_matches(r.get("title"), yt_title):
                continue
            # AA068: 미리 만든 연결에 길이·채널이 비면 재생 판정이 흔들려요. 받은 곡 정보로 채워요.
            return {"id": r["videoId"], "title": yt_title or r.get("title") or "",
                    "channel": r.get("channel") or meta.get("artist") or r.get("artist") or "",
                    "duration": r.get("duration") or meta.get("duration") or meta.get("clip_sec") or 0,
                    "thumbnail": "https://i.ytimg.com/vi/"+str(r["videoId"])+"/hqdefault.jpg",
                    "url": "https://www.youtube.com/watch?v="+str(r["videoId"]),
                    "cached": True, "prebuilt": True}
    return None


def _warmup_ensure(vid):
    # 이미 있으면 끝, 없으면 받고 끝날 때까지 기다려요 (최대 5분)
    f = YT_DIR / (vid + ".m4a")
    if f.is_file() and f.stat().st_size > 20000:
        return True, ""
    job = _JOBS.get(vid)
    if not job or job.get("state") in ("done", "error"):
        _JOBS[vid] = {"state": "starting", "pct": 0, "started": time.time()}
        threading.Thread(target=_yt_worker, args=(vid,), daemon=True).start()
    t0 = time.time()
    while time.time() - t0 < 300:
        j = _JOBS.get(vid) or {}
        if j.get("state") == "done":
            return True, ""
        if j.get("state") == "error":
            return False, str(j.get("error") or "")[:120]
        if f.is_file() and f.stat().st_size > 20000:
            return True, ""
        time.sleep(1.0)
    return False, "timeout"


def _warmup_enqueue(date, items):
    st = _warmup_load(date)
    done_keys = {(date, r.get("rank"), r.get("kind")) for r in st["items"] if r.get("state") == "done"}
    with _WARMUP_LOCK:
        queued_keys = {(i.get("date"), i.get("rank"), i.get("kind")) for i in _WARMUP["queue"]}
        added = 0
        for it in items:
            key = (date, it.get("rank"), it.get("kind"))
            if key in done_keys or key in queued_keys:
                continue
            _row={"date": date, "rank": it.get("rank"), "kind": it.get("kind"),
                  "title": it.get("title", ""), "artist": it.get("artist", ""),
                  "videoId": it.get("videoId") or ""}
            # 261219-SPEED2: 급상승·차트 상위 20곡은 줄 맨 앞
            if it.get("kind")=="trending" or (isinstance(it.get("rank"), int) and it.get("rank")<=20 and it.get("kind")=="chart"):
                _pos=sum(1 for _q in _WARMUP["queue"] if _q.get("kind") in ("trending","chart") and isinstance(_q.get("rank"), int) and _q.get("rank") < (it.get("rank") or 999))
                _WARMUP["queue"].insert(_pos, _row)
            else:
                _WARMUP["queue"].append(_row)
            added += 1
        if _WARMUP["queue"] and not _WARMUP["running"]:
            _WARMUP["running"] = True
            threading.Thread(target=_warmup_worker, daemon=True).start()
    return added


def _warmup_worker():
    while True:
        with _WARMUP_LOCK:
            if not _WARMUP["queue"]:
                _WARMUP["running"] = False
                return
            item = _WARMUP["queue"].pop(0)
        date = item["date"]
        st = _warmup_load(date)
        rec = None
        for r in st["items"]:
            if r.get("rank") == item.get("rank") and r.get("kind") == item.get("kind"):
                rec = r
                break
        if rec is None:
            rec = {"rank": item.get("rank"), "kind": item.get("kind"), "title": item.get("title", ""),
                   "artist": item.get("artist", ""), "videoId": item.get("videoId") or "",
                   "state": "queued", "error": ""}
            st["items"].append(rec)
        if rec.get("state") == "done":
            _warmup_save(date, st)
            continue
        rec["state"] = "working"
        _warmup_save(date, st)
        vid = item.get("videoId") or rec.get("videoId") or ""
        if not vid:
            q = ((item.get("title") or "") + " " + (item.get("artist") or "")).strip()
            best = _pick_best_warmup_verified(_warmup_search_results(q), item.get("title"), item.get("artist"))
            vid = (best or {}).get("id") or ""
            if vid:
                rec["videoId"] = vid
                rec["ytTitle"] = (best or {}).get("title") or ""
                rec["channel"] = (best or {}).get("channel") or ""
                rec["duration"] = (best or {}).get("duration") or 0
                rec["verified"] = True
        if not vid:
            rec["state"] = "failed"
            rec["error"] = "not found"
            _warmup_save(date, st)
            continue
        ok, err = _warmup_ensure(vid)
        rec["state"] = "done" if ok else "failed"
        rec["error"] = "" if ok else err
        _warmup_save(date, st)


def _warmup_chart(h, date):
    date = re.sub(r"[^0-9]", "", date or "")[:8]
    if not re.fullmatch(r"\d{8}", date):
        return _send_json(h, {"ok": False, "error": "bad date"}, 400)
    chart_file = DASHBOARD_DIR / "data" / ("music_chart_%s.json" % date)
    items = []
    try:
        d = json.loads(chart_file.read_text(encoding="utf-8"))
        for it in (d.get("items") or []):
            items.append({"rank": it.get("rank"), "kind": "chart",
                          "title": it.get("title", ""), "artist": it.get("artist", "")})
    except (OSError, ValueError):
        return _send_json(h, {"ok": False, "error": "no chart file"}, 404)
    added = _warmup_enqueue(date, items)
    # 261219-SPEED2: 급상승 곡도 같은 길로 미리 만든다 (새 타이머 없음)
    try:
        _tf = DASHBOARD_DIR / "data" / "music_chart_trending.json"
        _td = json.loads(_tf.read_text(encoding="utf-8"))
        _titems = [{"rank": i+1, "kind": "trending", "title": it.get("title",""), "artist": it.get("artist","")}
                   for i, it in enumerate(_td.get("items") or [])]
        if _titems:
            added += _warmup_enqueue(date, _titems)
    except Exception:
        pass
    try:
        _warmup_quick()
    except Exception:  # noqa: BLE001
        pass
    return _send_json(h, {"ok": True, "date": date, "queued": added, "total": len(items)})


def _warmup_quick():
    # 빨리 가기 날짜(저번주·저번달·작년) + 내 플리 곡을 뒤에서 미리 받아둬요.
    # 차트 탭을 열 때마다 같이 돌려서, 저번주·저번달을 눌렀을 때 딜레이가 없어요.
    import calendar as _cal
    from datetime import timedelta
    today = datetime.now(ZoneInfo("Asia/Seoul")).date()
    dates = []
    dates.append((today - timedelta(days=7)).strftime("%Y%m%d"))
    try:
        y, m = today.year, today.month - 1
        if m < 1:
            y, m = y - 1, 12
        d = min(today.day, _cal.monthrange(y, m)[1])
        dates.append("%04d%02d%02d" % (y, m, d))
    except (ValueError, OverflowError):
        pass
    try:
        dates.append(today.replace(year=today.year - 1).strftime("%Y%m%d"))
    except ValueError:
        pass
    out = {"dates": {}, "playlist": 0}
    for dt in dates:
        chart_file = DASHBOARD_DIR / "data" / ("music_chart_%s.json" % dt)
        items = []
        try:
            d = json.loads(chart_file.read_text(encoding="utf-8"))
            for it in (d.get("items") or []):
                items.append({"rank": it.get("rank"), "kind": "chart",
                              "title": it.get("title", ""), "artist": it.get("artist", "")})
        except (OSError, ValueError):
            out["dates"][dt] = {"ok": False, "error": "no chart file"}
            continue
        added = _warmup_enqueue(dt, items)
        out["dates"][dt] = {"ok": True, "queued": added, "total": len(items)}
    try:
        vids = []
        for it in _playlist_load().get("items", []):
            vid = re.sub(r"[^A-Za-z0-9_-]", "", str(it.get("video_id") or ""))
            if vid:
                vids.append(vid)
        if vids:
            items = [{"rank": None, "kind": "playlist:" + v, "title": "", "artist": "", "videoId": v} for v in vids]
            out["playlist"] = _warmup_enqueue(today.strftime("%Y%m%d"), items)
    except (OSError, ValueError):
        pass
    return out


def _warmup_search(h, query):
    ids = [re.sub(r"[^A-Za-z0-9_-]", "", v) for v in (query.get("ids") or [""])[0].split(",")]
    ids = [v for v in ids if v][:5]
    if not ids:
        return _send_json(h, {"ok": False, "error": "no ids"}, 400)
    today = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y%m%d")
    items = [{"rank": None, "kind": "search:" + v, "title": "", "artist": "", "videoId": v} for v in ids]
    added = _warmup_enqueue(today, items)
    return _send_json(h, {"ok": True, "queued": added})


def _warmup_status(h, date):
    date = re.sub(r"[^0-9]", "", date or "")[:8]
    if not re.fullmatch(r"\d{8}", date):
        return _send_json(h, {"ok": False, "error": "bad date"}, 400)
    st = _warmup_load(date)
    with _WARMUP_LOCK:
        queued = len(_WARMUP["queue"])
        running = _WARMUP["running"]
    # 차트 탭에 보여주는 숫자예요. 검색으로 받아둔 곡(search:...)은 차트 곡이 아니라서 빼고 세요.
    _chart_rows = [r for r in st["items"] if r.get("kind") == "chart"]
    done = sum(1 for r in _chart_rows if r.get("state") == "done")
    failed = [r for r in _chart_rows if r.get("state") == "failed"]
    working = [r for r in _chart_rows if r.get("state") == "working"]
    _resolved = {}
    for _r in _chart_rows:
        if _r.get("state") == "done" and _r.get("videoId") and _r.get("rank") is not None:
            _resolved[str(_r.get("rank"))] = _r.get("videoId")
    return _send_json(h, {"ok": True, "date": date, "total": len(_chart_rows),
                          "done": done, "failed": len(failed), "queued": queued,
                          "running": running, "working": working, "failed_items": failed,
                          "resolved": _resolved})
