#!/usr/bin/env python3
"""앱별 접속 카운터 (261221 단순화 담당A, muse_4) — 무토큰 계측.
server.py do_GET 이 인증 게이트 통과 후 record() 를 부른다. 실패해도 서빙을 막지 않는다.
저장: ~/.hermes/state/app_access_counts.json (원자 교체, 3초 스로틀)
조회: GET /api/app-access-counts 또는 scripts/app_access_report.py
구분: external=X-Forwarded-For 있음(퍼널 경유 실사용), internal=로컬 브라우저,
      bot=urllib/curl 등 자동 점검(총계에서 제외해 건강검진이 숫자를 부풀리지 않음)
"""
import json, os, threading, time
from datetime import datetime
STATE = os.path.expanduser("~/.hermes/state/app_access_counts.json")
_ALIAS = {"/": "index", "/index.html": "index", "/home3.html": "home3",
          "/music-app": "music", "/study-app": "study", "/shift-app": "shift",
          "/invest-app": "invest", "/aptech-app": "aptech", "/work-app": "work",
          "/news": "news", "/news2": "news", "/news2.html": "news",
          "/invest2.html": "invest"}
_APPS = {"index","music","study","shift","invest","life","news","collab","team",
         "deck","aptech","bottleneck","bottleneck_board","depmap","ledger",
         "patchnote","skills","style_catalog","watch","watch-collab","yt2","home3"}
_lock = threading.Lock(); _data = None; _dirty = False; _last_flush = 0.0

def app_of(path):
    p = (path or "/").split("?")[0].rstrip("/") or "/"
    if p in _ALIAS: return _ALIAS[p]
    for pre, app in (("/music-app/", "music"), ("/study-app/", "study"),
                     ("/shift-app/", "shift"), ("/invest-app/", "invest")):
        if p.startswith(pre): return app
    stem = p.lstrip("/")
    if stem.endswith(".html"): stem = stem[:-5]
    return stem if stem in _APPS else None

def _load():
    global _data
    if _data is None:
        try: _data = json.load(open(STATE, encoding="utf-8"))
        except Exception:
            _data = {"since": datetime.now().isoformat(timespec="seconds"), "apps": {}}
    return _data

def _flush(force=False):
    global _dirty, _last_flush
    now = time.time()
    if not _dirty or (not force and now - _last_flush < 3): return
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        tmp = STATE + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(_data, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, STATE); _dirty = False; _last_flush = now
    except OSError:
        pass

def record(path, external=False, ua=""):
    """앱 페이지 접속 1건 기록. 앱이 아니면 None."""
    global _dirty
    app = app_of(path)
    if not app: return None
    u = (ua or "").lower()
    kind = "bot" if any(k in u for k in ("python-urllib", "curl/", "wget", "healthcheck")) \
        else ("external" if external else "internal")
    today = datetime.now().strftime("%Y-%m-%d")
    with _lock:
        d = _load(); a = d["apps"].setdefault(app, {"total": 0, "external": 0,
            "internal": 0, "bot": 0, "last": "", "days": {}})
        a[kind] += 1
        if kind != "bot":
            a["total"] += 1; a["days"][today] = a["days"].get(today, 0) + 1
            a["last"] = datetime.now().isoformat(timespec="seconds")
        _dirty = True; _flush()
    return app

def snapshot():
    with _lock:
        _load(); _flush(force=True)
        return json.loads(json.dumps(_data))
