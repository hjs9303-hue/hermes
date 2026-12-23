"""study_audio.artist — 가수·앨범·위키

261213-18 모듈화: 원래 study_audio_api.py 한 파일이던 것을 기능별로 나눴습니다.
함수 본문은 원문 그대로이고, 패키지 __init__ 이 한 이름공간에 이어 붙여 실행합니다.
"""
import json
import math
import os
import re
import subprocess
import time
import urllib.request
def _artist_cache_get(key):
    try:
        p = _ARTIST_CACHE_DIR / (key + ".json")
        if not p.is_file():
            return None
        raw = json.loads(p.read_text(encoding="utf-8"))
        if time.time() - float(raw.get("at") or 0) > _ARTIST_TTL:
            return None
        return raw.get("data")
    except Exception:
        return None


def _artist_cache_put(key, data):
    try:
        _ARTIST_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = _ARTIST_CACHE_DIR / (key + ".tmp")
        tmp.write_text(json.dumps({"at": time.time(), "data": data}, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, _ARTIST_CACHE_DIR / (key + ".json"))
    except Exception:
        pass


# --- 가수 신뢰도: 메타데이터·태그 점수제 (261213) ---
# 이름만으로 고르지 않아요. 한글-공식 이름 연결, 사진, 구독자 수, 월간 청취자를
# 태그로 나눠 점수를 매기고, 소개·대표곡은 선택된 가수와 같은 사람일 때만 붙여요.
def _artist_alias_table():
    try:
        raw = json.loads((DASHBOARD_DIR / "data" / "music_artist_aliases.json").read_text(encoding="utf-8"))
        table = raw.get("artists") if isinstance(raw, dict) else None
        return table if isinstance(table, dict) else {}
    except Exception:
        return {}


def _alias_names(ko, info):
    names = [ko, (info or {}).get("official") or ""] + list((info or {}).get("aliases") or [])
    return [x for x in names if str(x).strip()]


def _artist_alias_entry(name="", q=""):
    # (한글 이름, 정보, 선택된 이름이 목록과 맞는가) 를 돌려줘요.
    # 검색어만 맞고 선택된 이름이 다르면 소개·대표곡 확인에는 쓰지 않아요.
    nn, nq = _norm_name(name), _norm_name(q)
    by_query = None
    for ko, info in _artist_alias_table().items():
        norms = {_norm_name(x) for x in _alias_names(ko, info)}
        if nn and nn in norms:
            return ko, info or {}, True
        if nq and nq in norms and by_query is None:
            by_query = (ko, info or {}, False)
    return by_query or ("", {}, False)


def _artist_identity(name, q=""):
    ko, info, matched = _artist_alias_entry(name, q)
    songs = {_norm_name(name)} if _norm_name(name) else set()
    bio = set(songs)
    if matched:
        songs.update(_norm_name(x) for x in _alias_names(ko, info))
        bio.update(songs)
        for extra in [info.get("group") or ""] + list(info.get("tags") or []):
            if _norm_name(extra):
                bio.add(_norm_name(extra))
    return {"ko": ko if matched else "", "info": info if matched else {},
            "matched": matched, "songs": {x for x in songs if x}, "bio": {x for x in bio if x}}


def _parse_count(v):
    if isinstance(v, (int, float)):
        return int(v)
    text = str(v or "").strip().lower().replace(",", "").replace(" ", "")
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)(억|만|천|k|m|b)?", text)
    if not m:
        return 0
    mult = {"억": 100000000, "만": 10000, "천": 1000, "k": 1000, "m": 1000000, "b": 1000000000}.get(m.group(2) or "", 1)
    return int(float(m.group(1)) * mult)


def _popularity_score(count, cap=30):
    if count <= 0:
        return 0.0
    return min(float(cap), math.log10(count + 1) * cap / 7.5)


def _artist_candidate_score(q, r, detail=None, rank=0):
    name = str((detail or {}).get("name") or r.get("artist") or r.get("name") or "")
    nn, nq = _norm_name(name), _norm_name(q)
    # 점수는 검색어에 해당하는 연결 목록으로만 매겨요. (슈가 검색에 BTS가 공식 연결로 뜨면 안 돼요.)
    ko, info = "", {}
    for _ko, _info in _artist_alias_table().items():
        if nq and nq in {_norm_name(x) for x in _alias_names(_ko, _info)}:
            ko, info = _ko, _info or {}
            break
    alias_norms = {_norm_name(x) for x in _alias_names(ko, info)} if ko else set()
    score, tags = 0.0, []
    name_matched = False
    if nn and nn == nq:
        score += 40; tags.append("이름 정확"); name_matched = True
    elif nn and nn in alias_norms:
        score += 45; tags.append("공식 이름 연결"); name_matched = True
    elif nn and any(a and (a in nn or nn in a) for a in alias_norms):
        score += 18; tags.append("공식 이름 부분 일치"); name_matched = True
    elif nn and nq and (nq in nn or nn in nq):
        score += 12; tags.append("이름 부분 일치"); name_matched = True
    if not name_matched:
        score -= 30; tags.append("이름 안 맞음")
    th = _thumb_pick(r.get("thumbnails") or (detail or {}).get("thumbnails") or [])
    if th and not _is_generic_avatar(th):
        score += 10; tags.append("사진 있음")
    if r.get("shuffleId") or r.get("radioId") or (detail or {}).get("shuffleId"):
        score += 5; tags.append("셔플 있음")
    score += max(0, 10 - rank * 2)
    if re.search(r"피아노|커버|cover|tribute|노래방|karaoke|팬\s*채널|fan\s*channel", name, re.I):
        score -= 20; tags.append("커버·팬 채널 의심")
    subs_raw = (detail or {}).get("subscribers", r.get("subscribers"))
    monthly_raw = (detail or {}).get("monthlyListeners", r.get("monthlyListeners"))
    subs, monthly = _parse_count(subs_raw), _parse_count(monthly_raw)
    if detail is not None or subs_raw is not None or monthly_raw is not None:
        score += _popularity_score(subs, 30) + _popularity_score(monthly, 30)
        if subs:
            tags.append("구독자 %s" % subs_raw)
        if monthly:
            tags.append("월간 청취자 %s" % monthly_raw)
        if subs < 100 and monthly < 1000:
            score -= 15; tags.append("구독자 적음")
    if info.get("group"):
        tags.append(str(info["group"]))
    return score, tags, subs_raw, monthly_raw


def _artist_search_impl(q):
    yt = _ytm_client()
    # 한글 이름만으로 못 찾는 가수는 공식 영어 이름으로도 함께 찾아요.
    # (민지→Minji, 태연→TAEYEON처럼요. 그룹 이름으로는 찾지 않아요.)
    queries = [q]
    for _ko, _info in _artist_alias_table().items():
        if _norm_name(q) in {_norm_name(x) for x in _alias_names(_ko, _info)}:
            _official = str((_info or {}).get("official") or "").strip()
            if _official and _norm_name(_official) != _norm_name(q):
                queries.append(_official)
            break
    cands = []
    _seen_ids = set()
    for _sq in queries:
        try:
            res = yt.search(_sq, filter="artists", limit=10) or []
        except Exception:
            res = []
        for rank, r in enumerate(res[:10]):
            if not r.get("browseId") or r["browseId"] in _seen_ids:
                continue
            _seen_ids.add(r["browseId"])
            prelim, _t, _s, _m = _artist_candidate_score(q, r, None, rank)
            cands.append((prelim, rank, r))
    cands.sort(key=lambda x: x[0], reverse=True)
    scored = []
    for _prelim, rank, r in cands[:6]:
        detail = None
        try:
            detail = yt.get_artist(r["browseId"]) or None
        except Exception:
            detail = None
        score, tags, subs, monthly = _artist_candidate_score(q, r, detail, rank)
        scored.append((score, rank, r, detail, tags, subs, monthly))
    scored.sort(key=lambda x: x[0], reverse=True)
    best = scored[0] if scored else None
    # 이름이 정확히 맞거나 공식 이름과 연결된 후보가 없을 때만 곡 검색으로 보완해요.
    # 보완 후보도 같은 점수제를 통과해야 해요.
    if not best or best[0] < 45 or "이름 안 맞음" in best[4]:
        try:
            sres = []
            for _sq in queries:
                try:
                    sres += yt.search(_sq, filter="songs", limit=5) or []
                except Exception:
                    pass
            for sr in sres:
                sarts = sr.get("artists") or []
                if not sarts or not sarts[0].get("id"):
                    continue
                aid, aname = sarts[0]["id"], sarts[0].get("name") or ""
                detail = None
                try:
                    detail = yt.get_artist(aid) or None
                except Exception:
                    pass
                fake = {"artist": (detail or {}).get("name") or aname, "browseId": aid,
                        "thumbnails": (detail or {}).get("thumbnails") or sr.get("thumbnails") or [],
                        "shuffleId": (detail or {}).get("shuffleId")}
                score, tags, subs, monthly = _artist_candidate_score(q, fake, detail, 3)
                if score >= 45 and "이름 안 맞음" not in tags and (not best or score > best[0] or "이름 안 맞음" in best[4]):
                    best = (score, 3, fake, detail, tags + ["곡에서 찾음"], subs, monthly)
                    break
        except Exception:
            pass
    if not best or best[0] < 45 or "이름 안 맞음" in best[4]:
        return None
    score, _rank, r, detail, tags, subs, monthly = best
    name = str((detail or {}).get("name") or r.get("artist") or r.get("name") or "")
    ko, info, matched = _artist_alias_entry(name, q)
    if matched and _norm_name(q) not in {_norm_name(x) for x in _alias_names(ko, info)}:
        ko, info, matched = "", {}, False
    level = "신뢰도 높음" if score >= 90 else ("신뢰도 보통" if score >= 60 else "신뢰도 낮음")
    return {"browseId": r.get("browseId") or "", "name": name,
            "thumb": _thumb_pick(r.get("thumbnails") or (detail or {}).get("thumbnails") or []),
            "trustScore": round(score), "trustTags": tags + [level],
            "subscribers": subs, "monthlyListeners": monthly,
            "koreanName": ko if matched else "", "officialName": info.get("official") or name}


def _artist_search(h, q):
    q = (q or "").strip()[:80]
    if not q:
        return _send_json(h, {"ok": False, "error": "empty_query"}, 400)
    key = "search_v3_" + re.sub(r"[^A-Za-z0-9가-힣]+", "_", q.lower()).strip("_")
    hit = _artist_cache_get(key)
    if hit is not None:
        return _send_json(h, {"ok": True, "query": q, "artist": hit, "cached": True})
    try:
        found = _artist_search_impl(q)
    except Exception as exc:
        return _send_json(h, {"ok": False, "error": "artist_failed: %s" % str(exc)[:90]}, 502)
    if not found:
        return _send_json(h, {"ok": False, "error": "no_artist", "code": "no_artist"})
    _artist_cache_put(key, found)
    return _send_json(h, {"ok": True, "query": q, "artist": found, "cached": False})


def _artist_is_official_audio(title, channel, artist_name):
    # 공식 음원인지 봐요. (공식 오디오 제목, 가수 본인 채널, 공식 레이블 채널)
    t = title or ""
    ch = (channel or "").lower()
    if re.search(r"official\s*audio", t, re.I):
        return True
    q = (artist_name or "").strip().lower()
    if q and ch and (ch == q or ch.startswith(q)):
        return True
    if any(o in ch for o in _SEARCH_OFFICIAL_LABELS):
        return True
    return False


def _artist_top_songs(name, query=""):
    # 대표곡: 공식 음원만. (공연·뮤직비디오·브이로그·리액션·방송·모음은 빼요.)
    # 조회수·날짜·길이도 같이 줘서, 화면에서 인기순·최신순·제목순·길이순으로 바꿀 수 있어요.
    q = (name or "").strip()
    if not q:
        return []
    cmd = [YTDLP] + _yt_base() + ["--flat-playlist", "--dump-single-json", "ytsearch40:%s" % q]
    data = {}
    for _try in range(3):
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            data = json.loads(out.stdout or "{}")
        except Exception:
            data = {}
        if (data.get("entries") or []):
            break
        time.sleep(1.5)
    if not (data.get("entries") or []):
        return []
    rows = []
    for e in (data.get("entries") or []):
        if not e or not e.get("id"):
            continue
        dur = int(e.get("duration") or 0)
        if e.get("live_status") in ("is_live", "is_upcoming"):
            continue
        title = e.get("title") or ""
        channel = e.get("channel") or e.get("uploader") or ""
        if not _is_music_result(title, channel):
            continue
        if dur > 600 or (0 < dur < 60):
            continue
        if _ARTIST_TOP_NOAUDIO_RE.search(title):
            continue
        thumbs = e.get("thumbnails") or []
        thumb = ""
        if thumbs:
            thumb = thumbs[len(thumbs) // 2].get("url") or thumbs[-1].get("url") or ""
        ts = e.get("release_timestamp") or e.get("timestamp") or 0
        date = ""
        try:
            if ts:
                date = time.strftime("%Y-%m-%d", time.gmtime(int(ts)))
        except Exception:
            date = ""
        rows.append({
            "id": e.get("id"),
            "title": (e.get("title") or "")[:120],
            "channel": (channel or "")[:80],
            "duration": dur,
            "views": int(e.get("view_count") or 0),
            "date": date,
            "thumbnail": thumb,
            "url": "https://www.youtube.com/watch?v=" + str(e.get("id")),
            "cached": (YT_DIR / (str(e.get("id")) + ".m4a")).is_file(),
            "official": _artist_is_official_audio(title, channel, q),
        })
    rows = _rank_search_results(rows, q)
    _ids = _artist_identity(name, query)["songs"]
    def _same_artist(row):
        hay = _norm_name((row.get("title") or "") + " " + (row.get("channel") or ""))
        return _norm_name(row.get("channel")) in _ids or any(len(i) >= 2 and i in hay for i in _ids)
    rows = [r for r in rows if _same_artist(r)]
    # 공식 음원 먼저. 공식이 20곡이 안 되면, 영상 종류가 아닌 깨끗한 곡 제목으로 채워요. (공식 딱지는 안 붙여요.)
    strict = [r for r in rows if r.get("official")]
    _nm = (name or "").strip().lower()
    rest = [r for r in rows if not r.get("official") and (r.get("views") or 0) >= 1000
            and _nm and (_nm in (r.get("title") or "").lower()[:60]
                         or _nm in (r.get("channel") or "").lower())]
    out_rows = []
    for r in (strict + rest)[:20]:
        sc = _search_score(r, q)
        out_rows.append({
            "id": r.get("id"), "videoId": r.get("id"),
            "title": r.get("title"), "artist": name,
            "channel": r.get("channel"), "duration": r.get("duration"),
            "views": r.get("views") or 0, "date": r.get("date") or "",
            "thumbnail": r.get("thumbnail") or "",
            "official": bool(r.get("official") or sc >= 40),
        })
    # 마지막 수단: 공식도 채우기도 0곡이면, 음악 결과 중 조회수 순으로 10곡을 채워요. (0곡은 안 돼요.)
    if not out_rows and rows:
        for r in sorted(rows, key=lambda x: (x.get("views") or 0), reverse=True)[:10]:
            out_rows.append({
                "id": r.get("id"), "videoId": r.get("id"),
                "title": r.get("title"), "artist": name,
                "channel": r.get("channel"), "duration": r.get("duration"),
                "views": r.get("views") or 0, "date": r.get("date") or "",
                "thumbnail": r.get("thumbnail") or "",
                "official": False,
            })
    return out_rows


def _wiki_get_json(url):
    req = urllib.request.Request(url, headers=_WIKI_UA)
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))


def _wiki_summary_ko(title):
    # 한글 위키백과 글 요약을 가져와요. (가수 글일 때만 써요.)
    u = ("https://ko.wikipedia.org/api/rest_v1/page/summary/"
         + urllib.parse.quote(title))
    d = _wiki_get_json(u)
    if d.get("type") != "standard":
        return ""
    ex = (d.get("extract") or "").strip()
    if not ex or not any(w in ex[:200] for w in _WIKI_MUSIC_WORDS):
        return ""
    return _short_ko(ex)


def _wiki_bio_ko(name, q):
    # 한글 위키백과에서 가수 소개를 찾아요. (진짜 한글 글이에요.)
    ident = _artist_identity(name, q)
    queries = []
    cands = [name]
    if ident["matched"]:
        cands += [ident["ko"], ident["info"].get("official") or ""]
    for cand in cands:
        cand = (cand or "").strip()
        if cand and cand not in queries:
            queries.append(cand)
    nnames = ident["bio"]
    for query in queries:
        try:
            u = ("https://ko.wikipedia.org/w/api.php?action=query&list=search"
                 "&srsearch=" + urllib.parse.quote(query) + "&format=json&srlimit=3")
            data = _wiki_get_json(u)
            titles = [r.get("title", "") for r in
                      (data.get("query", {}).get("search", []) or [])]
        except Exception:
            continue
        for title in titles:
            if not title:
                continue
            try:
                time.sleep(0.3)
                ex = _wiki_summary_ko(title)
                if not ex:
                    continue
                nex = _norm_name(ex[:300])
                ntitle = _norm_name(title)
                if nnames and any(n in nex or n in ntitle for n in nnames):
                    return ex
            except Exception:
                continue
    # 영어 위키백과에서 한글 문서로 넘어가요. (한국 가수를 영어로 찾을 때 써요.)
    for query in queries:
        try:
            u = ("https://en.wikipedia.org/w/api.php?action=query&list=search"
                 "&srsearch=" + urllib.parse.quote(query) + "&format=json&srlimit=3")
            data = _wiki_get_json(u)
            results = (data.get("query", {}).get("search", []) or [])
        except Exception:
            continue
        for r in results:
            en_title = r.get("title", "")
            if not en_title or _norm_name(en_title) != _norm_name(query):
                continue
            try:
                time.sleep(0.3)
                u = ("https://en.wikipedia.org/w/api.php?action=query&prop=langlinks"
                     "&titles=" + urllib.parse.quote(en_title)
                     + "&lllang=ko&format=json")
                d2 = _wiki_get_json(u)
                ko_title = ""
                for page in (d2.get("query", {}).get("pages", {}) or {}).values():
                    for ll in page.get("langlinks", []) or []:
                        if ll.get("lang") == "ko":
                            ko_title = ll.get("*") or ""
                if not ko_title:
                    continue
                time.sleep(0.3)
                ex = _wiki_summary_ko(ko_title)
                if ex:
                    return ex
            except Exception:
                continue
    return ""


def _gtrans_en_ko(text):
    # 영어 소개를 한글로 바꿔요. (위키백과에 없을 때만 써요.)
    text = (text or "").strip()
    if not text:
        return ""
    try:
        u = ("https://translate.googleapis.com/translate_a/single?client=gtx"
             "&sl=en&tl=ko&dt=t&q=" + urllib.parse.quote(text[:500]))
        req = urllib.request.Request(u, headers=_WIKI_UA)
        with urllib.request.urlopen(req, timeout=10) as r:
            d = json.loads(r.read().decode("utf-8"))
        return "".join(x[0] for x in (d[0] if d else []) if x and x[0]).strip()
    except Exception:
        return ""


def _artist_bio_ko(name, q, desc_en):
    # 가수 소개를 한글로 구해요. 위키백과가 먼저, 없으면 영어 소개를 번역해요.
    if desc_en and _has_hangul(desc_en):
        return _short_ko(desc_en)
    try:
        ko = _wiki_bio_ko(name, q)
    except Exception:
        ko = ""
    if ko:
        return ko
    try:
        ko = _gtrans_en_ko(desc_en)
    except Exception:
        ko = ""
    return ko


def _artist_page_impl(browse_id, q):
    yt = _ytm_client()
    a = yt.get_artist(browse_id)
    name = a.get("name") or ""
    albums = {}
    for sec in ("albums", "singles"):
        for r in ((a.get(sec) or {}).get("results") or []):
            bid = r.get("browseId") or ""
            if not bid or bid in albums:
                continue
            albums[bid] = {
                "id": bid, "title": r.get("title") or "",
                "type": r.get("type") or ("Single" if sec == "singles" else "Album"),
                "year": str(r.get("year") or ""),
                "thumb": _thumb_pick(r.get("thumbnails") or []),
            }
    try:
        for r in (yt.search(q or name, filter="albums", limit=20) or []):
            bid = r.get("browseId") or ""
            if not bid or bid in albums:
                continue
            arts = r.get("artists") or []
            if not any((x.get("id") or "") == browse_id for x in arts):
                continue
            albums[bid] = {
                "id": bid, "title": r.get("title") or "",
                "type": r.get("type") or "Album",
                "year": str(r.get("year") or ""),
                "thumb": _thumb_pick(r.get("thumbnails") or []),
            }
    except Exception:
        pass
    album_list = sorted(albums.values(), key=lambda x: (x.get("year") or "9999", x.get("title") or ""))
    desc = ""
    try:
        runs = a.get("descriptionRuns") or []
        desc = "".join(str(x.get("text") or "") for x in runs)[:500]
    except Exception:
        desc = ""
    thumbs = a.get("thumbnails") or []
    banner = ""
    for t in thumbs:
        if int(t.get("width") or 0) >= 1000:
            banner = t.get("url") or ""
    desc_ko = _artist_bio_ko(name, q, desc)
    _ident = _artist_identity(name, q)
    _score, _tags, _subs, _monthly = _artist_candidate_score(q or name, {"artist": name, "thumbnails": thumbs, "shuffleId": a.get("shuffleId")}, a, 0)
    return {
        "trustVersion": 2, "trustScore": round(_score), "trustTags": _tags,
        "koreanName": _ident["ko"], "officialName": _ident["info"].get("official") or name,
        "browseId": browse_id, "name": name,
        "thumb": _thumb_pick(thumbs),
        "banner": banner or _thumb_pick(thumbs),
        "subscribers": a.get("subscribers"),
        "monthlyListeners": a.get("monthlyListeners"),
        "views": a.get("views"),
        "description": desc_ko or desc,
        "description_en": desc,
        "description_ko": desc_ko,
        "albums": album_list,
        "songs": _artist_top_songs(name, q),
    }


def _artist_page(h, browse_id, q):
    browse_id = re.sub(r"[^A-Za-z0-9_-]", "", browse_id or "")
    if not browse_id:
        return _send_json(h, {"ok": False, "error": "bad_id"}, 400)
    key = "artist_" + browse_id
    hit = _artist_cache_get(key)
    if isinstance(hit, dict) and hit.get("trustVersion") != 2:
        hit = None
    if hit is not None:
        if isinstance(hit, dict) and not hit.get("description_ko"):
            try:
                _ko = _artist_bio_ko(hit.get("name") or q or "", q,
                                     hit.get("description") or "")
            except Exception:
                _ko = ""
            if _ko:
                hit["description_ko"] = _ko
                hit["description"] = _ko
                _artist_cache_put(key, hit)
        if isinstance(hit, dict) and not (hit.get("songs") or []):
            try:
                fresh = _artist_top_songs(hit.get("name") or "", q)
            except Exception:
                fresh = []
            if fresh:
                hit["songs"] = fresh
                _artist_cache_put(key, hit)
        return _send_json(h, {"ok": True, "artist": hit, "cached": True})
    try:
        data = _artist_page_impl(browse_id, q)
    except Exception as exc:
        return _send_json(h, {"ok": False, "error": "artist_failed: %s" % str(exc)[:90]}, 502)
    if (data.get("songs") or []):
        _artist_cache_put(key, data)
    return _send_json(h, {"ok": True, "artist": data, "cached": False})


def _album_impl(browse_id):
    yt = _ytm_client()
    al = yt.get_album(browse_id)
    if len(al.get("tracks") or []) < int(al.get("trackCount") or 0):
        try:
            al2 = yt.get_album(browse_id)
            if len(al2.get("tracks") or []) > len(al.get("tracks") or []):
                al = al2
        except Exception:
            pass
    tracks = []
    for t in (al.get("tracks") or []):
        tracks.append({
            "title": t.get("title") or "",
            "duration": t.get("duration") or "",
            "duration_seconds": int(t.get("duration_seconds") or 0),
            "artists": [str(x.get("name") or "") for x in (t.get("artists") or []) if x.get("name")],
        })
    return {
        "id": browse_id, "title": al.get("title") or "",
        "year": str(al.get("year") or ""), "type": al.get("type") or "",
        "artists": [str(x.get("name") or "") for x in (al.get("artists") or []) if x.get("name")],
        "trackCount": int(al.get("trackCount") or len(tracks)),
        "duration": al.get("duration") or "",
        "thumb": _thumb_pick(al.get("thumbnails") or []),
        "tracks": tracks,
    }


def _album(h, browse_id):
    browse_id = re.sub(r"[^A-Za-z0-9_-]", "", browse_id or "")
    if not browse_id:
        return _send_json(h, {"ok": False, "error": "bad_id"}, 400)
    key = "album_" + browse_id
    hit = _artist_cache_get(key)
    if hit is not None:
        return _send_json(h, {"ok": True, "album": hit, "cached": True})
    try:
        data = _album_impl(browse_id)
    except Exception as exc:
        return _send_json(h, {"ok": False, "error": "album_failed: %s" % str(exc)[:90]}, 502)
    _artist_cache_put(key, data)
    return _send_json(h, {"ok": True, "album": data, "cached": False})
