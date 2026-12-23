"""교번표 앱 라우트: /shift-app · 이미지 · 데이터.

/music-app 과 같은 방식으로 대시보드(8082)에 붙는다.
  - /shift-app          → dashboard/shift.html
  - /shift-app/img/*.jpg → dashboard/shift_img/*.jpg
  - /shift-app/data.json → dashboard/shift_data.json
"""
from pathlib import Path as _sh_Path
def _shift_firebase_key():
    """261224-GHBACKUP1: 키 하드코딩 제거. 환경변수 SHIFT_FIREBASE_KEY →
    ~/.hermes/runtime/secrets/shift_firebase.env (저장소 밖, gitignore)."""
    import os as _os
    v = (_os.environ.get("SHIFT_FIREBASE_KEY") or "").strip()
    if v:
        return v
    try:
        for _ln in (_sh_Path.home() / ".hermes/runtime/secrets/shift_firebase.env").read_text(encoding="utf-8").splitlines():
            if _ln.strip().startswith("SHIFT_FIREBASE_KEY="):
                return _ln.split("=", 1)[1].strip().strip('"').strip("'")
    except Exception:
        pass
    return ""


_FIREBASE_KEY = _shift_firebase_key()
def _sh_dir():
    from server import DASHBOARD_DIR  # noqa
    return DASHBOARD_DIR


def _meals_manual_items(base, docid):
    """261219-921: Firebase 권한 거부(403) 때도 식단이 끊기지 않게 하는 수동 로컬 식단.
    dashboard/shift_meals_manual.json 에 {"docs": {"20261214_7": {"items": [{"d": "2026-12-14", "t": "중식", "m": "메뉴"}]}}}
    또는 {"20261214_7": [ ... ]} 모양으로 넣으면 그 주 식단으로 보여 준다. 없으면 None."""
    try:
        import json as _mj
        mp = _sh_Path(base) / "shift_meals_manual.json"
        if not mp.is_file():
            return None
        doc = _mj.loads(mp.read_text(encoding="utf-8"))
        entry = (doc.get("docs") or {}).get(docid) if isinstance(doc, dict) else None
        if entry is None and isinstance(doc, dict):
            entry = doc.get(docid)
        items = entry.get("items") if isinstance(entry, dict) else entry
        if isinstance(items, list) and items:
            out = []
            for it in items:
                if isinstance(it, dict) and (it.get("m") or it.get("menus")):
                    out.append({"d": str(it.get("d") or it.get("meal_date") or ""),
                                "t": str(it.get("t") or it.get("meal_type") or ""),
                                "m": str(it.get("m") or it.get("menus") or "")})
            return out or None
    except Exception:
        pass
    return None

class ShiftRoutes:
    def route_shift_get_get(self, path, query=None):
        try:
            base = _sh_dir()
        except Exception:
            return False

        # 261216-307: 시험 페이지 — staging 합본을 서빙한다. 라이브는 promote 로만 바뀐다.
        if path in ("/shift-app/test", "/shift-app/test/"):
            p_t = _sh_Path("/home/fred9303/work_staging/release/shift.html")
            if not p_t.is_file():
                self.send_error(404, "shift test bundle missing — run: release.py stage shift")
                return True
            raw = p_t.read_bytes()
            self._send_compressed(raw, "text/html; charset=utf-8", cache_control="no-store")
            return True

        if path in ("/shift-app", "/shift-app/"):
            p = base / "shift.html"
            if not p.is_file():
                self.send_error(404, "shift app missing")
                return True
            raw = p.read_bytes()
            self._send_compressed(raw, "text/html; charset=utf-8", cache_control="no-cache")
            return True

        if path == "/shift-app/data.json":
            p = base / "shift_data.json"
            if not p.is_file():
                self.send_error(404, "no data")
                return True
            raw = p.read_bytes()
            self._send_compressed(raw, "application/json; charset=utf-8",
                                  cache_control="public, max-age=300")
            return True

        # 261217-9913: 교번앱 0원 아침 브리핑(오늘 본다이아·교대역·출퇴근 시각)
        if path == "/shift-app/morning.json":
            p = base / "data" / "shift_morning.json"
            if not p.is_file():
                self.send_error(404, "no morning brief — run: python3 ~/.hermes/scripts/shift_morning_brief.py")
                return True
            raw = p.read_bytes()
            self._send_compressed(raw, "application/json; charset=utf-8",
                                  cache_control="no-cache")
            return True

        # 261217-9928: 교번앱 실시간 정보 1/3 — 부산 기상 위험(강풍·안개·강수) 자체 판정
        if path == "/shift-app/live.json":
            try:
                import json as _lj, subprocess as _sp, time as _tm, os as _os
                p_l = base / "data" / "shift_live.json"
                stale = True
                age = None
                if p_l.is_file():
                    age = _tm.time() - p_l.stat().st_mtime
                    stale = age > 1800
                if stale:
                    try:
                        _sp.Popen(["python3", _os.path.expanduser("~/.hermes/scripts/shift_live_sync.py")],
                                  stdout=_sp.DEVNULL, stderr=_sp.DEVNULL,
                                  start_new_session=True)
                    except Exception:
                        pass
                if not p_l.is_file():
                    self._send_compressed(b'{"ok":false,"why":"no live data"}',
                                          "application/json; charset=utf-8", 200)
                    return True
                raw = p_l.read_bytes()
                # 261220-1165: 낡은 기상자료를 ok로 보이지 않게 낡음을 표시한다
                try:
                    _doc = _lj.loads(raw.decode("utf-8"))
                    if isinstance(_doc, dict):
                        _doc["stale"] = bool(stale)
                        if stale:
                            _doc["ok"] = False
                            _doc["stale_age_sec"] = int(age) if age is not None else None
                            _doc["why"] = "기상자료가 낡아 동기화를 다시 띄웠어요"
                        raw = _lj.dumps(_doc, ensure_ascii=False).encode("utf-8")
                except Exception:
                    pass
                self._send_compressed(raw, "application/json; charset=utf-8",
                                      cache_control="no-cache")
                return True
            except Exception:
                self._send_compressed(b'{"ok":false,"why":"read error"}',
                                      "application/json; charset=utf-8", 200)
                return True

        # 261217-DB03: SQLite 다이아 DB 단건 조회 — 0.03ms (JSON 통째 파싱 5.9ms 대비)
        if path == "/shift-app/api/dia":
            try:
                import sqlite3 as _sq, json as _dj
                q = query or {}
                def _q1(k, d=""):
                    v = q.get(k)
                    return (v[0] if isinstance(v, list) else v) or d
                office = _q1("office", "gwangan")
                kind = _q1("kind", "weekday")
                n = _q1("n")
                dbp = base / "shift_dia.db"
                if not dbp.is_file():
                    self._send_compressed(b'{"ok":false,"why":"no db"}', "application/json; charset=utf-8", 200)
                    return True
                con = _sq.connect(str(dbp))
                if n:
                    row = con.execute("SELECT json FROM dia WHERE office=? AND kind=? AND n=?",
                                      (office, kind, int(n))).fetchone()
                    con.close()
                    if not row:
                        self._send_compressed(b'{"ok":false,"why":"not found"}', "application/json; charset=utf-8", 404)
                        return True
                    body = ('{"ok":true,"rec":' + row[0] + '}').encode("utf-8")
                else:
                    rows = con.execute("SELECT n,json FROM dia WHERE office=? AND kind=? ORDER BY n",
                                       (office, kind)).fetchall()
                    con.close()
                    parts = ",".join('"%d":%s' % (r[0], r[1]) for r in rows)
                    body = ('{"ok":true,"office":"%s","kind":"%s","recs":{%s}}' % (office, kind, parts)).encode("utf-8")
                self._send_compressed(body, "application/json; charset=utf-8", cache_control="public, max-age=600")
                return True
            except Exception:
                self._send_compressed(b'{"ok":false,"why":"read error"}', "application/json; charset=utf-8", 200)
                return True

        # 261217-DB03: 동료 근무 변경 — SQLite(기록) + Redis Stream(실시간 알림)
        if path == "/shift-app/api/mate-ov":
            try:
                import sqlite3 as _sq, json as _dj, time as _tm
                q = query or {}
                def _qv(k, d=""):
                    v = q.get(k)
                    return (v[0] if isinstance(v, list) else v) or d
                since = _qv("since", "0")
                office = _qv("office", "")
                dbp = base / "shift_dia.db"
                con = _sq.connect(str(dbp))
                con.execute("CREATE TABLE IF NOT EXISTS mate_ov(ts REAL, office TEXT, mate TEXT, date TEXT, t TEXT, n INTEGER, PRIMARY KEY(office,mate,date))")
                if office:
                    rows = con.execute("SELECT ts,office,mate,date,t,n FROM mate_ov WHERE office=? AND ts>? ORDER BY ts",
                                       (office, float(since or 0))).fetchall()
                else:
                    rows = con.execute("SELECT ts,office,mate,date,t,n FROM mate_ov WHERE ts>? ORDER BY ts",
                                       (float(since or 0),)).fetchall()
                con.close()
                ev = [{"ts": r[0], "office": r[1], "mate": r[2], "date": r[3], "t": r[4], "n": r[5]} for r in rows]
                body = _dj.dumps({"ok": True, "now": _tm.time(), "items": ev}, ensure_ascii=False).encode("utf-8")
                self._send_compressed(body, "application/json; charset=utf-8", cache_control="no-store")
                return True
            except Exception as e:
                self._send_compressed(('{"ok":false,"why":"%s"}' % str(e).replace('"', "'")).encode("utf-8"),
                                      "application/json; charset=utf-8", 200)
                return True

        if path == "/shift-app/dia.json":
            p = base / "shift_dia.json"
            if not p.is_file():
                self.send_error(404, "no dia data")
                return True
            raw = p.read_bytes()
            self._send_compressed(raw, "application/json; charset=utf-8",
                                  cache_control="public, max-age=300")
            return True

        if path == "/shift-app/api/line2/timetable":
            # 261217-9927: 2호선 열번 위치용 시각표. 공공데이터 캐시가 없으면 다이아로 넘어간다.
            try:
                import json as _lj
                p = base / "shift_line2.json"
                if not p.is_file():
                    self._send_compressed(b'{"ok":false,"why":"no cache"}',
                                          "application/json; charset=utf-8",
                                          cache_control="no-store")
                    return True
                doc = _lj.loads(p.read_text(encoding="utf-8"))
                body = _lj.dumps({"ok": True, "synced_on": doc.get("synced_on"),
                                  "source": doc.get("source"),
                                  "trains": doc.get("trains") or []},
                                 ensure_ascii=False).encode()
                self._send_compressed(body, "application/json; charset=utf-8",
                                      cache_control="no-cache")
                return True
            except Exception:
                self._send_compressed(b'{"ok":false,"why":"read error"}',
                                      "application/json; charset=utf-8", 200)
                return True

        if path == "/shift-app/dia-review":
            p = base / "shift_dia_review.html"
            if not p.is_file():
                self.send_error(404, "no review page")
                return True
            raw = p.read_bytes()
            self._send_compressed(raw, "text/html; charset=utf-8", cache_control="no-cache")
            return True

        if path.startswith("/shift-app/img/") and (path.endswith(".jpg") or path.endswith(".webp") or path.endswith(".png")):
            name = path[len("/shift-app/img/"):]
            if "/" in name or ".." in name:
                self.send_error(400, "bad name")
                return True
            p = base / "shift_img" / name
            if not p.is_file():
                # 확장자만 다른 같은 이름이 있으면 그걸 준다(구 .jpg 링크 호환)
                alt = p.with_suffix(".webp" if p.suffix == ".jpg" else ".jpg")
                if alt.is_file():
                    p = alt
                else:
                    self.send_error(404, "no image")
                    return True
            raw = p.read_bytes()
            mime = {"webp":"image/webp","png":"image/png"}.get(p.suffix.lstrip("."), "image/jpeg")
            self._send_compressed(raw, mime,
                                  cache_control="public, max-age=604800, immutable")
            return True

        # 261216-47: 사번 다중사용자 — 사번별 오늘 다이아 매칭
        if path == "/shift-app/api/user":
            try:
                import json as _j, sys as _sys
                _sc = "/home/fred9303/.hermes/scripts"
                if _sc not in _sys.path:
                    _sys.path.insert(0, _sc)
                import shift_users as _su
                q = query or {}
                def _q1(k, d="", q=q):
                    v = q.get(k)
                    if isinstance(v, (list, tuple)):
                        v = v[0] if v else ""
                    return str(v or d).strip()
                base = _sh_dir()
                dbp = base / "shift_dia.db"
                _su.init_db(dbp)
                emp = _q1("emp")[:32]
                ds = _q1("ds")[:10]
                if not emp:
                    # 261218-81: 사번 없는 전체 사용자 목록 노출 차단 (앱은 사번 조회만 쓴다)
                    self._send_compressed(_j.dumps({"ok": False, "error": "사번이 필요해요"}, ensure_ascii=False).encode(),
                                          "application/json; charset=utf-8", 401, cache_control="no-store")
                    return True
                u = _su.get_user(dbp, emp)
                if not u:
                    self._send_compressed(_j.dumps({"ok": False, "why": "not found"}, ensure_ascii=False).encode(),
                                          "application/json; charset=utf-8", 404)
                    return True
                holidays = _su.load_holidays(str(base))
                r = _su.today_for_emp(dbp, emp, ds or None, holidays=holidays)
                self._send_compressed(_j.dumps({"ok": True, "user": u, "today": r}, ensure_ascii=False).encode(),
                                      "application/json; charset=utf-8", cache_control="no-store")
                return True
            except Exception as e:
                self._send_compressed(('{"ok":false,"error":"%s"}' % str(e).replace('"', "'")).encode(),
                                      "application/json; charset=utf-8", 200)
                return True

        if path == "/shift-app/api/meals":
            import json as _j, urllib.request as _ur
            try:
                q = query or {}
                def _q1(k, dflt=""):
                    v = q.get(k)
                    if isinstance(v, (list, tuple)):
                        v = v[0] if v else ""
                    return str(v or dflt).strip()
                ds = (_q1("ds") or _q1("date"))[:10]
                if not ds:
                    import datetime as _dt_now
                    ds = _dt_now.datetime.now(_dt_now.timezone(_dt_now.timedelta(hours=9))).strftime("%Y-%m-%d")
                _st = _q1("station")
                office = _q1("office") or ("hopo" if _st in ("호포", "hopo") else "gwangan")
                if len(ds) != 10:
                    self._send_compressed(b'{"ok":false,"error":"date"}', "application/json; charset=utf-8", 400)
                    return True
                import datetime as _dt
                d = _dt.date.fromisoformat(ds)
                mon = d - _dt.timedelta(days=d.weekday())
                mond = mon.strftime("%Y%m%d")
                rest = "3" if office == "hopo" else "7"
                docid = "%s_%s" % (mond, rest)
                cpath = base / "shift_meals_cache.json"

                def _cache_read(doc):
                    try:
                        c = _j.loads(cpath.read_text(encoding="utf-8"))
                        e = (c.get("docs") or {}).get(doc)
                        if e and e.get("items"):
                            return e
                    except Exception:
                        pass
                    return None

                def _cache_write(doc, items):
                    try:
                        try:
                            c = _j.loads(cpath.read_text(encoding="utf-8"))
                        except Exception:
                            c = {"docs": {}}
                        if not isinstance(c.get("docs"), dict):
                            c["docs"] = {}
                        c["docs"][doc] = {"items": items, "at": _dt.datetime.now().isoformat(timespec="seconds")}
                        cpath.write_text(_j.dumps(c, ensure_ascii=False), encoding="utf-8")
                    except Exception:
                        pass

                def _send(items, cached, why=""):
                    body = {"ok": True, "doc": docid, "items": items, "cached": bool(cached)}
                    if why:
                        body["note"] = why
                    self._send_compressed(_j.dumps(body, ensure_ascii=False).encode(),
                                          "application/json; charset=utf-8",
                                          cache_control=("public, max-age=120" if cached else "public, max-age=600"))
                    return True

                _manual = _meals_manual_items(base, docid)
                if _manual:
                    return _send(_manual, True, "수동으로 등록해 둔 이 주 식단을 보여 드려요")
                _today_cache = _cache_read(docid)
                if _today_cache and str(_today_cache.get("at") or "")[:10] == _dt.date.today().isoformat():
                    return _send(_today_cache.get("items") or [], True)
                try:
                    url = ("https://firestore.googleapis.com/v1/projects/busanshift/databases/(default)/"
                           "documents/weekly_meals/%s?key=" % docid) + _FIREBASE_KEY
                    req = _ur.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                    raw = _ur.urlopen(req, timeout=6).read()
                    doc = _j.loads(raw)
                    items = (((doc.get("fields") or {}).get("items") or {}).get("arrayValue") or {}).get("values") or []
                    out = []
                    for it in items:
                        f = ((it.get("mapValue") or {}).get("fields") or {})
                        def sv(k, f=f):
                            v = f.get(k) or {}
                            return v.get("stringValue") or v.get("integerValue") or ""
                        out.append({"d": sv("meal_date"), "t": sv("meal_type"), "m": sv("menus")})
                    if out:
                        _cache_write(docid, out)
                        return _send(out, False)
                except Exception as _e1:
                    pass

                e = _cache_read(docid)
                if e:
                    return _send(e.get("items") or [], True,
                                 "원본 서버에 지금 식단이 없어 저장해 둔 %s 기준 식단을 보여 드려요" % (e.get("at") or "")[:10])

                # 261219-916: 이 주 캐시가 없으면 같은 호선의 가장 최근 성공 캐시를 대신 보여 준다.
                # 원본 미등록·키 오류로 upstream 이 떠도 화면이 비지 않게 하는 안전망(읽기·표시만).
                try:
                    _c = _j.loads(cpath.read_text(encoding="utf-8"))
                    _docs = _c.get("docs") or {}
                    _suf = "_" + rest
                    _cand = [(k, v) for k, v in _docs.items()
                             if isinstance(v, dict) and v.get("items") and str(k).endswith(_suf)]
                    _cand.sort(key=lambda kv: kv[1].get("at") or "", reverse=True)
                    if _cand:
                        _k, _v = _cand[0]
                        return _send(_v.get("items") or [], True,
                                     "이 주(%s) 식단이 원본에 아직 없어 최근 저장본(%s · %s)을 보여 드려요"
                                     % (docid, _k, (_v.get("at") or "")[:10]))
                except Exception:
                    pass
                self._send_compressed(_j.dumps({"ok": False, "error": "upstream", "retryable": True,
                                                "why": "식단 원본 서버(Firestore)에서 지금 응답이 오지 않아요. 이 주 식단이 아직 등록되지 않았거나 연결 키 문제일 수 있어요. 잠시 뒤 다시 눌러 주세요."},
                                               ensure_ascii=False).encode(),
                                      "application/json; charset=utf-8", 200)
                return True
            except Exception:
                self._send_compressed(b'{"ok":false,"error":"upstream"}', "application/json; charset=utf-8", 200)
                return True

        if path in ("/shift-app/manifest.json",):

            body = ({

                "name": "부산2호선 교번표", "short_name": "교번표",

                "description": "부산 2호선 기관사 근무 교번표 — 오늘 근무·교환·달력",

                "id": "/shift-app/", "start_url": "/shift-app/?src=pwa", "scope": "/shift-app/",

                "display": "standalone", "display_override": ["standalone", "minimal-ui"],

                "orientation": "portrait-primary",

                "background_color": "#faf9f5", "theme_color": "#faf9f5", "lang": "ko",

                "categories": ["productivity", "utilities"],

                "icons": [

                    {"src": "/shift-app/img/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},

                    {"src": "/shift-app/img/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},

                    {"src": "/shift-app/img/icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},

                ],

            })

            import json as _sj

            raw = _sj.dumps(body, ensure_ascii=False).encode()

            self.send_response(200)

            self.send_header("Content-Type", "application/manifest+json; charset=utf-8")

            self.send_header("Cache-Control", "no-cache")

            self.send_header("Content-Length", str(len(raw)))

            self.end_headers()

            self.wfile.write(raw)

            return True


        # 261216-146: 교번앱 전용 서비스워커(껍데기만 캐시)

        if path == "/shift-app/sw.js":

            p_sw = base / "shift-sw.js"

            if not p_sw.is_file():

                self.send_error(404, "shift sw missing")

                return True

            raw = p_sw.read_bytes()

            try:

                self.send_response(200)

                self.send_header("Content-Type", "application/javascript; charset=utf-8")

                self.send_header("Cache-Control", "no-cache")

                self.send_header("Service-Worker-Allowed", "/shift-app/")

                self.send_header("Content-Length", str(len(raw)))

                self.end_headers()

                self.wfile.write(raw)

            except Exception:

                pass

            return True

        return False

    # ── 교번계획 엑셀 업로드 → JSON 변환 ────────────────────
    def route_shift_post_mate_ov(self, post_path, query=None):
        """261217-DB03: 동료 근무 변경 저장 + Redis 실시간 알림 발행."""
        if post_path != "/shift-app/api/mate-ov":
            return False
        import json as _j
        try:
            n = int(self.headers.get("Content-Length", "0") or "0")
            if not 0 < n <= 16000:
                raise ValueError("too small or too large")
            b = _j.loads(self.rfile.read(n).decode("utf-8"))
            office = str(b.get("office") or "gwangan")
            mate = str(b.get("mate") or "").strip()
            date = str(b.get("date") or "").strip()
            t = str(b.get("t") or "")
            nn = b.get("n")
            if not mate or not date:
                raise ValueError("mate and date required")
            import sqlite3 as _sq, time as _tm
            base = _sh_dir()
            con = _sq.connect(str(base / "shift_dia.db"))
            con.execute("CREATE TABLE IF NOT EXISTS mate_ov(ts REAL, office TEXT, mate TEXT, date TEXT, t TEXT, n INTEGER, PRIMARY KEY(office,mate,date))")
            now = _tm.time()
            if t == "clear":
                con.execute("DELETE FROM mate_ov WHERE office=? AND mate=? AND date=?", (office, mate, date))
            else:
                con.execute("INSERT OR REPLACE INTO mate_ov(ts,office,mate,date,t,n) VALUES(?,?,?,?,?,?)",
                            (now, office, mate, date, t, nn if nn is not None else None))
            con.commit(); con.close()
            # Redis Stream + Pub/Sub 로 실시간 알림
            try:
                import redis as _rd
                rc = _rd.Redis(host="127.0.0.1", port=6379, socket_connect_timeout=0.3, socket_timeout=0.4)
                payload = {"ts": now, "office": office, "mate": mate, "date": date, "t": t,
                           "n": "" if nn is None else nn}
                rc.xadd("shift:mate:events", payload, maxlen=1000, approximate=True)
                rc.publish("shift:mate:wake:" + office, _j.dumps(payload, ensure_ascii=False))
            except Exception:
                pass
            self._send_compressed(_j.dumps({"ok": True, "ts": now}, ensure_ascii=False).encode("utf-8"),
                                  "application/json; charset=utf-8", cache_control="no-store")
            return True
        except Exception as e:
            self._send_compressed(_j.dumps({"ok": False, "error": str(e)}, ensure_ascii=False).encode("utf-8"),
                                  "application/json; charset=utf-8", 400)
            return True

    def route_shift_post_user(self, post_path, query=None):
        """261216-47: 사번 사용자 등록·갱신 (name, office, jo, pat_offset, kind, num, pat_set)."""
        if post_path != "/shift-app/api/user":
            return False
        import json as _j
        try:
            n = int(self.headers.get("Content-Length", "0") or "0")
            if not 0 < n <= 8000:
                raise ValueError("요청 크기를 확인해 주세요.")
            b = _j.loads(self.rfile.read(n).decode("utf-8"))
            emp = str(b.get("emp") or "").strip()
            if not emp:
                raise ValueError("사번(emp)이 필요해요.")
            import sys as _sys
            _sc = "/home/fred9303/.hermes/scripts"
            if _sc not in _sys.path:
                _sys.path.insert(0, _sc)
            import shift_users as _su
            base = _sh_dir()
            dbp = base / "shift_dia.db"
            _su.init_db(dbp)
            # 261218-81: 이미 등록된 사번은 이름이 같을 때만 갱신 (무인증 덮어쓰기 방지)
            _exist = _su.get_user(dbp, emp)
            if _exist and str(_exist.get("name") or "").strip() and str(b.get("name") or "").strip() != str(_exist.get("name") or "").strip():
                raise ValueError("이미 등록된 사번이에요. 이름을 확인해 주세요.")
            po = b.get("pat_offset")
            try:
                po = int(po) if po is not None and str(po).strip() != "" else None
            except (TypeError, ValueError):
                po = None
            num = b.get("num")
            try:
                num = int(num) if num is not None and str(num).strip() != "" else None
            except (TypeError, ValueError):
                num = None
            u = _su.upsert_user(dbp, emp, name=b.get("name") or "",
                                office=b.get("office") or "gwangan",
                                jo=b.get("jo") or "A", pat_offset=po,
                                kind=b.get("kind") or "", num=num,
                                pat_set=1 if (b.get("pat_set") or po is not None) else 0)
            self._send_compressed(_j.dumps({"ok": True, "user": u}, ensure_ascii=False).encode(),
                                  "application/json; charset=utf-8", cache_control="no-store")
            return True
        except Exception as e:
            self._send_compressed(_j.dumps({"ok": False, "error": str(e)}, ensure_ascii=False).encode(),
                                  "application/json; charset=utf-8", 400)
            return True

    def route_shift_post_upload(self, post_path, query=None):
        if post_path == "/shift-app/api/mate-ov":
            return self.route_shift_post_mate_ov(post_path, query)
        if post_path == "/shift-app/api/user":
            return self.route_shift_post_user(post_path, query)
        if post_path != "/shift-app/api/upload":
            return False
        # 261217-72: 통일 잠금이 정해져 있으면 교번계획 업로드는 잠금을 푼 사람만
        try:
            import app_unlock as _au
            if _au.is_set() and not _au.cookie_ok(self.headers):
                self._send_compressed('{"ok":false,"error":"잠금을 먼저 풀어 주세요"}'.encode("utf-8"),
                                      "application/json; charset=utf-8", 401)
                return True
        except Exception:
            pass
        import json as _j
        import base64 as _b64
        import calendar as _cal
        import re as _re
        import tempfile as _tf
        import os as _os
        try:
            n = int(self.headers.get("Content-Length", "0") or "0")
            if not 0 < n <= 8_000_000:
                raise ValueError("파일이 너무 크거나 비어 있어요.")
            body = _j.loads(self.rfile.read(n).decode("utf-8"))
            raw = _b64.b64decode(body.get("file") or "")
            emp = str(body.get("emp") or "").strip()
            name = str(body.get("name") or "").replace(" ", "")
            if not emp and not name:
                raise ValueError("먼저 설정 탭의 '내 정보 등록'에서 이름과 사번을 넣어 주세요.")
            if not raw:
                raise ValueError("파일 내용이 비어 있어요.")
        except Exception as e:
            self._send_compressed(_j.dumps({"ok": False, "error": str(e)}, ensure_ascii=False).encode(),
                                  "application/json; charset=utf-8", 400)
            return True

        def _read_xlsx(raw):
            """openpyxl 없이 xlsx(zip+XML)를 직접 읽는다.
            반환: [(시트이름, {(행,열): 값문자열}), ...]"""
            import zipfile as _zip
            import io as _io
            import xml.etree.ElementTree as _ET
            NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
            zf = _zip.ZipFile(_io.BytesIO(raw))
            # 공유 문자열
            shared = []
            if "xl/sharedStrings.xml" in zf.namelist():
                root = _ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in root.findall(NS + "si"):
                    shared.append("".join(t.text or "" for t in si.iter(NS + "t")))
            # 시트 이름 ↔ 파일
            names = []
            try:
                wbroot = _ET.fromstring(zf.read("xl/workbook.xml"))
                rels = {}
                try:
                    rroot = _ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
                    for rel in rroot:
                        rels[rel.get("Id")] = rel.get("Target")
                except Exception:
                    pass
                RNS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
                for sh in wbroot.iter(NS + "sheet"):
                    tgt = rels.get(sh.get(RNS + "id")) or ""
                    tgt = tgt.lstrip("/")
                    if not tgt.startswith("xl/"):
                        tgt = "xl/" + tgt
                    names.append((sh.get("name") or "", tgt))
            except Exception:
                pass
            if not names:
                names = [("Sheet%d" % i, n) for i, n in enumerate(
                    sorted(x for x in zf.namelist() if x.startswith("xl/worksheets/sheet")), 1)]

            out = []
            for nm, path in names:
                if path not in zf.namelist():
                    continue
                cells = {}
                root = _ET.fromstring(zf.read(path))
                for row in root.iter(NS + "row"):
                    for c in row.findall(NS + "c"):
                        ref = c.get("r") or ""
                        m = _re.match(r"([A-Z]+)(\d+)", ref)
                        if not m:
                            continue
                        col = 0
                        for ch in m.group(1):
                            col = col * 26 + (ord(ch) - 64)
                        rnum = int(m.group(2))
                        t = c.get("t")
                        v = ""
                        if t == "s":
                            vn = c.find(NS + "v")
                            if vn is not None and vn.text is not None:
                                try:
                                    v = shared[int(vn.text)]
                                except Exception:
                                    v = ""
                        elif t == "inlineStr":
                            v = "".join(x.text or "" for x in c.iter(NS + "t"))
                        else:
                            vn = c.find(NS + "v")
                            v = (vn.text or "") if vn is not None else ""
                        if v != "":
                            cells[(rnum, col)] = str(v).strip()
                out.append((nm, cells))
            return out

        try:
            sheets = _read_xlsx(raw)
        except Exception as e:
            self._send_compressed(_j.dumps({"ok": False, "error": "엑셀을 읽지 못했어요: %s" % e}, ensure_ascii=False).encode(),
                                  "application/json; charset=utf-8", 400)
            return True

        try:
            def cv(cells, r, c):
                return cells.get((r, c), "")

            def pv(sv):
                sv = sv.strip()
                if sv in ("", "-"):
                    return None
                if sv == "휴":
                    return ["off", None]
                if sv in ("S", "s"):
                    return ["standby", None]
                if sv == "D1":
                    return ["d1", None]
                if sv == "D2":
                    return ["d2", None]
                if sv.startswith("~"):
                    return ["rest", None]
                if _re.fullmatch(r"\d{1,2}", sv):
                    k = int(sv)
                    return ["night", k] if k <= 18 else ["day", k]
                return "ODD"

            # 대상자 행 찾기
            target = None
            row = None
            for nm, cells in sheets:
                maxr = max([r for (r, c) in cells] or [0])
                for r in range(1, min(maxr, 300) + 1):
                    for c in range(1, 7):
                        t = cv(cells, r, c).replace(" ", "")
                        if not t:
                            continue
                        if emp and emp in t:
                            target, row = cells, r
                            break
                        if name and t == name:
                            target, row = cells, r
                            break
                    if row:
                        break
                if row:
                    break
            if row is None:
                raise ValueError("엑셀에서 '%s' 님 줄을 찾지 못했어요." % (name or emp))

            cells = target
            year = None
            for r in range(1, 6):
                for c in range(1, 6):
                    m = _re.search(r"(\d{4})\s*년", cv(cells, r, c))
                    if m:
                        year = int(m.group(1))
                        break
                if year:
                    break

            maxc = max([c for (r, c) in cells] or [1])
            ones = [c for c in range(1, maxc + 1) if cv(cells, 3, c) == "1"]
            out = {}
            note = ""
            if len(ones) >= 12:
                if not year:
                    raise ValueError("연도를 알 수 없어요.")
                bad = 0
                for mi, c0 in enumerate(ones[:12]):
                    mm = mi + 1
                    for d in range(_cal.monthrange(year, mm)[1]):
                        v = pv(cv(cells, row, c0 + d))
                        k = "%04d-%02d-%02d" % (year, mm, d + 1)
                        if v == "ODD":
                            bad += 1
                        elif v:
                            out[k] = v
                note = "연간 계획 %d년" % year
                if bad:
                    note += " · 읽지 못한 칸 %d개" % bad
            else:
                month = None
                for r in range(1, 5):
                    m = _re.search(r"(\d{1,2})\s*월", cv(cells, r, 1) + " " + cv(cells, r, 2))
                    if m:
                        month = int(m.group(1))
                        break
                if not year or not month:
                    raise ValueError("연월을 알 수 없어요.")
                for d in range(_cal.monthrange(year, month)[1]):
                    v = pv(cv(cells, row, 3 + d))
                    k = "%04d-%02d-%02d" % (year, month, d + 1)
                    if v and v != "ODD":
                        out[k] = v
                note = "%d년 %d월 계획" % (year, month)

            if not out:
                raise ValueError("읽어낸 날짜가 없어요.")
            self._send_compressed(_j.dumps({"ok": True, "plan": out, "note": note,
                                            "count": len(out)}, ensure_ascii=False).encode(),
                                  "application/json; charset=utf-8")
            return True
        except Exception as e:
            self._send_compressed(_j.dumps({"ok": False, "error": str(e)}, ensure_ascii=False).encode(),
                                  "application/json; charset=utf-8", 400)
            return True