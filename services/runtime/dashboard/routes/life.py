"""생활앱 라우트 (261217-121 · 261217-122 · 261217-124 유주 기록 탭) — /life-app · /life-app/api/*.

- /life-app                           → dashboard/life.html  (공용 비밀번호 잠금: unlock 쿠키)
- /life-app/api/items (GET/POST)      → data/life_items.json
- /life-app/api/yuju/photo (POST/GET) → NAS 가족 폴더(/mnt/nas_10tb/사진백업/유주_기록) 전용, 외부 전송 금지
- 탭: family(가족 일정) · home(집안 관리) · money(돈 흐름) · yuju(유주 기록)
- 원문 문자 저장 금지: 제목·날짜·담당·분류·단백질g·금액·결제일·성장수치·짧은 메모만.
- 카드번호·계좌번호는 받지 않는다(이름·결제일만).
"""
import base64
import json
import os
import re
import time
import uuid
from pathlib import Path


def _dir():
    from server import DASHBOARD_DIR  # noqa
    return DASHBOARD_DIR


DATA = lambda: _dir() / "data" / "life_items.json"
LIVE_HTML = lambda: _dir() / "life.html"
YUJU_PHOTO_DIR = Path("/mnt/nas_10tb/사진백업/유주_기록")
PHOTO_NAME_RE = re.compile(r"^yuju_[0-9]{8}_[0-9a-f]{10}\.(jpg|jpeg|png|webp|gif)$")
PHOTO_MAX_BYTES = 10 * 1024 * 1024  # 10MB

TABS = ("family", "home", "money", "yuju")
WHO = ("지우", "유경", "어머니", "유주")
HOME_CATS = ("fridge", "often", "shop")
MONEY_KINDS = ("income", "fixed", "aptech", "card")
YUJU_KINDS = ("vaccine", "growth", "notice", "photo")


_LIFE_DB = None


def _life_db_path():
    return _dir() / "life_items.db"


def _life_db_read():
    """SQLite(life_items.db)가 있으면 거기서 읽는다 (261217-DB06)."""
    import sqlite3
    fp = _life_db_path()
    if not fp.is_file():
        return None
    try:
        conn = sqlite3.connect(f"file:{fp}?mode=ro", uri=True, timeout=15)
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM life_items ORDER BY created").fetchall()
        conn.close()
        items = []
        for r in rows:
            it = {k: r[k] for k in r.keys() if r[k] is not None}
            it["done"] = bool(it.get("done"))
            items.append(it)
        return {"items": items, "updated": None}
    except Exception:
        return None


def _life_db_write(doc):
    """JSON 과 함께 SQLite 도 맞춰 쓴다."""
    import sqlite3
    cols = ("id", "tab", "title", "date", "who", "note", "done", "done_at", "created", "cat",
            "protein", "kind", "amount", "day", "height_cm", "weight_kg", "photo")
    try:
        conn = sqlite3.connect(_life_db_path(), timeout=15)
        conn.execute("CREATE TABLE IF NOT EXISTS life_items (id TEXT PRIMARY KEY, tab TEXT, title TEXT, date TEXT, who TEXT, note TEXT, done INTEGER, done_at TEXT, created TEXT, cat TEXT, protein INTEGER, kind TEXT, amount INTEGER, day INTEGER, height_cm REAL, weight_kg REAL, photo TEXT)")
        conn.execute("DELETE FROM life_items")
        for it in doc.get("items") or []:
            if not isinstance(it, dict):
                continue
            vals = [(1 if it.get(c) else 0) if c == "done" else it.get(c) for c in cols]
            conn.execute("INSERT OR REPLACE INTO life_items VALUES (%s)" % ",".join("?" * len(cols)), vals)
        conn.commit()
        conn.close()
    except Exception:
        pass


def _life_due_push(doc):
    """마감이 있는 항목을 Redis 지연 큐(life:due, ZSET)에 넣는다. 점수 = 마감날 09:00 KST."""
    try:
        import redis, datetime
        r = redis.Redis(host="127.0.0.1", port=6379, socket_connect_timeout=0.3, socket_timeout=0.4)
        tz = datetime.timezone(datetime.timedelta(hours=9))
        r.delete("life:due")
        n = 0
        for it in doc.get("items") or []:
            d = str(it.get("date") or "").strip()
            if not d or it.get("done"):
                continue
            try:
                dt = datetime.datetime.strptime(d, "%Y-%m-%d").replace(hour=9, tzinfo=tz)
            except ValueError:
                continue
            payload = json.dumps({"id": it.get("id"), "title": it.get("title"), "date": d,
                                  "tab": it.get("tab"), "who": it.get("who") or ""}, ensure_ascii=False)
            r.zadd("life:due", {payload: dt.timestamp()})
            n += 1
        return n
    except Exception:
        return 0


def _load():
    db = _life_db_read()
    if db is not None:
        return db
    p = DATA()
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("items"), list):
            return d
    except (OSError, ValueError):
        pass
    return {"items": [], "updated": None}


def _save(doc):
    p = DATA()
    p.parent.mkdir(parents=True, exist_ok=True)
    doc["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)
    _life_db_write(doc)
    _life_due_push(doc)


def _clean(s, n):
    s = str(s or "").replace("\n", " ").replace("\r", " ").strip()
    return s[:n]


def _int(v, lo, hi):
    try:
        n = int(float(v))
    except (TypeError, ValueError):
        return None
    if n < lo or n > hi:
        return None
    return n


def _float(v, lo, hi):
    try:
        n = round(float(v), 1)
    except (TypeError, ValueError):
        return None
    if n < lo or n > hi:
        return None
    return n


def _detect_img_ext(raw):
    if raw.startswith(b"\xff\xd8\xff"):
        return "jpg", "image/jpeg"
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png", "image/png"
    if raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
        return "webp", "image/webp"
    if raw.startswith((b"GIF87a", b"GIF89a")):
        return "gif", "image/gif"
    return None, None


class LifeRoutes:
    def _is_public_share(self):
        return bool(self.headers.get("CF-Ray") or self.headers.get("CF-Connecting-IP"))

    # ---------- GET ----------
    def route_life_get_get(self, path, query=None):
        # 261217-9932: 대시보드 '생활앱' 탭이 쓰는 모듈 목록.
        #   life_modules/*.py 를 자동으로 찾아 내려주므로 코어는 이 한 줄만 안다.
        if path == "/api/daily-digest-summary":
            import datetime as _dt, json as _j, os, pathlib
            _dash_base = pathlib.Path.home() / '.hermes/services/runtime/dashboard'
            tz = _dt.timezone(_dt.timedelta(hours=9))
            today_str = _dt.datetime.now(tz).strftime("%Y-%m-%d")
            today_compact = today_str.replace("-", "")[2:]
            done_cnt = 0
            try:
                done_dir = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐/완료")
                if done_dir.exists():
                    for ent in os.scandir(done_dir):
                        if ent.name.endswith(".md") and today_compact in ent.name:
                            done_cnt += 1
            except Exception:
                pass
            aptech_info = {}
            for ap_p in [_dash_base / "aptech_data.json", pathlib.Path.home() / ".hermes/state/aptech_today.json"]:
                try:
                    if ap_p.exists():
                        aptech_info = _j.loads(ap_p.read_text(encoding="utf-8"))
                        break
                except Exception:
                    pass
            study_info = {}
            for st_p in [_dash_base / "study_progress.json", pathlib.Path.home() / ".hermes/state/study_progress.json"]:
                try:
                    if st_p.exists():
                        study_info = _j.loads(st_p.read_text(encoding="utf-8"))
                        break
                except Exception:
                    pass
            self._send_json({
                "ok": True,
                "date": today_str,
                "today_done_count": done_cnt,
                "aptech": aptech_info,
                "study_progress": study_info,
            }, 200)
            return True
        if path == "/api/life-modules" or path.startswith("/api/life-modules/"):
            return self._serve_life_modules(path, query)
        if not (path == "/life-app" or path.startswith("/life-app/")):
            return False
        if self._is_public_share():
            self._send_html("<meta charset='utf-8'><h1>가족 전용 화면이라 공유 주소에서는 열 수 없어요.</h1>", 404)
            return True
        if path.startswith("/life-app/api/"):
            if path == "/life-app/api/due":
                if not self._app_unlock_ok():
                    self._send_json({"ok": False, "error": "lock"}, 401)
                    return True
                try:
                    hours = float((query.get("hours", ["24"])[0] or "24"))
                except Exception:
                    hours = 24.0
                import datetime as _dt
                tz = _dt.timezone(_dt.timedelta(hours=9))
                now = _dt.datetime.now(tz)
                end = now + _dt.timedelta(hours=hours)
                doc = _load()
                out = []
                for it in doc.get("items") or []:
                    d = str(it.get("date") or "").strip()
                    if not d or it.get("done"):
                        continue
                    try:
                        dd = _dt.datetime.strptime(d, "%Y-%m-%d").replace(hour=9, tzinfo=tz)
                    except ValueError:
                        continue
                    if dd <= end:
                        out.append({"id": it.get("id"), "title": it.get("title"), "date": d,
                                    "tab": it.get("tab"), "who": it.get("who") or "",
                                    "overdue": dd < now, "hours_left": round((dd - now).total_seconds() / 3600, 1)})
                out.sort(key=lambda x: x["date"])
                self._send_json({"ok": True, "hours": hours, "count": len(out), "items": out})
                return True
            if path == "/life-app/api/items":
                if not self._app_unlock_ok():
                    self._send_json({"ok": False, "error": "lock"}, 401)
                    return True
                self._send_json({"ok": True, **_load()})
                return True
            if path.startswith("/life-app/api/yuju/photo/"):
                if not self._app_unlock_ok():
                    self._send_json({"ok": False, "error": "lock"}, 401)
                    return True
                fname = path[len("/life-app/api/yuju/photo/"):]
                if not PHOTO_NAME_RE.match(fname):
                    self._send_json({"ok": False, "error": "잘못된 사진 이름"}, 400)
                    return True
                fp = YUJU_PHOTO_DIR / fname
                if not fp.is_file():
                    self._send_json({"ok": False, "error": "사진을 찾지 못했어요"}, 404)
                    return True
                try:
                    raw = fp.read_bytes()
                except OSError:
                    self._send_json({"ok": False, "error": "NAS 가족 폴더를 읽지 못했어요"}, 500)
                    return True
                _, mime = _detect_img_ext(raw)
                mime = mime or "application/octet-stream"
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "private, no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(raw)
                return True
            self._send_json({"ok": False, "error": "not found"}, 404)
            return True
        # 화면
        if path in ("/life-app/test", "/life-app/test/"):
            tp = _dir() / "life_src" / "dist" / "life.html"
            if not tp.is_file():
                self._send_html("<h1>시험본이 없어요. build_life.py --write 를 먼저 돌려 주세요.</h1>", 404)
                return True
            if not self._app_unlock_ok():
                self._send_html(self._life_gate(), 401)
                return True
            self._send_compressed(tp.read_bytes(), "text/html; charset=utf-8",
                                  cache_control="no-store")
            return True
        if not self._app_unlock_ok():
            self._send_html(self._life_gate(), 401)
            return True
        p = LIVE_HTML()
        if not p.is_file():
            self._send_html("<h1>생활앱 준비 중</h1>", 404)
            return True
        raw = p.read_bytes()
        self._send_compressed(raw, "text/html; charset=utf-8",
                              cache_control="no-cache")
        return True

    def _serve_life_modules(self, path, query=None):
        """생활앱 모듈 자동 로더 (261217-9932).

        life_modules/ 안의 파일을 스스로 찾아 카드 목록으로 돌려준다.
        코어(server.py·collab.html)를 고치지 않고 모듈 파일 하나만 더하면 화면에 함께 뜬다.
        """
        import importlib.util
        import sys as _sys
        pkg_dir = Path(__file__).resolve().parent.parent / "life_modules"
        init = pkg_dir / "__init__.py"
        if not init.is_file():
            self._send_json({"ok": False, "error": "생활앱 모듈 폴더가 없어요",
                             "path": str(pkg_dir)}, 503)
            return True
        pkg_name = "dash_life_modules"
        mod = _sys.modules.get(pkg_name)
        if mod is None:
            spec = importlib.util.spec_from_file_location(
                pkg_name, str(init), submodule_search_locations=[str(pkg_dir)])
            if spec is None or spec.loader is None:
                self._send_json({"ok": False, "error": "모듈 로더를 열지 못했어요"}, 500)
                return True
            mod = importlib.util.module_from_spec(spec)
            _sys.modules[pkg_name] = mod
            try:
                spec.loader.exec_module(mod)
            except Exception as e:  # noqa: BLE001
                _sys.modules.pop(pkg_name, None)
                self._send_json({"ok": False,
                                 "error": "모듈 로더를 읽지 못했어요: %s" % str(e)[:160]}, 500)
                return True
        fresh = False
        try:
            fresh = str(((query or {}).get("fresh") or [""])[0]) in ("1", "true", "yes")
        except Exception:  # noqa: BLE001
            fresh = False
        mid = path[len("/api/life-modules"):].strip("/")
        try:
            if mid:
                card = mod.collect_one(mid, fresh=fresh)
                if card is None:
                    self._send_json({"ok": False, "error": "그런 생활앱 모듈이 없어요",
                                     "id": mid, "modules": mod.catalog()}, 404)
                else:
                    self._send_json({"ok": True,
                                     "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                                     "module": card})
            else:
                self._send_json(mod.collect_all(fresh=fresh))
        except Exception as e:  # noqa: BLE001
            self._send_json({"ok": False,
                             "error": "생활앱 모듈을 읽지 못했어요: %s" % str(e)[:160]}, 500)
        return True

    def _life_gate(self):
        try:
            return self._app_unlock_gate_html("먼저 공용 비밀번호를 풀어 주세요.")
        except Exception:
            return ("<meta charset='utf-8'><h1>잠금</h1>"
                    "<p><a href='/app-unlock'>비밀번호 풀기</a></p>")

    # ---------- POST ----------
    def route_life_post(self, post_path, query=None):
        if post_path == "/api/ops/run-standard":
            from routes import ops_quick as _oq
            return _oq.handle_ops_post(self, post_path, query)
        if post_path == "/api/textbook/feedback":  # 261221-TB-PREF1
            from routes import textbook as _tb
            return _tb.handle_textbook_post(self, post_path, query)
        if (post_path == "/life-app" or post_path.startswith("/life-app/")) and self._is_public_share():
            self._send_json({"ok": False, "error": "공유 주소에서는 열 수 없어요"}, 404)
            return True
        if post_path in ("/life-app/login", "/life-app/login/"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n).decode("utf-8", "replace") if n else ""
            except (ValueError, OSError):
                raw = ""
            import urllib.parse as _up
            form = _up.parse_qs(raw)
            pin = (form.get("pin") or form.get("pw") or [""])[0].strip()
            _au = self._app_unlock_mod()
            if _au and _au.is_set():
                key = _au.client_key(self)
                if _au.block_left(key) > 0:
                    self.send_response(303)
                    self.send_header("Location", "/app-unlock?e=1")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return True
                if pin and _au.verify(pin):
                    _au.clear_fails(key)
                    self.send_response(303)
                    self.send_header("Location", "/life-app")
                    self.send_header("Set-Cookie", _au.cookie_header())
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return True
            self.send_response(303)
            self.send_header("Location", "/life-app?e=1")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return True

        if post_path == "/life-app/api/yuju/photo":
            if not self._app_unlock_ok():
                self._send_json({"ok": False, "error": "lock"}, 401)
                return True
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if not (0 < n <= 15 * 1024 * 1024):
                    raise ValueError("사진 크기가 너무 큽니다(최대 10MB)")
                body = json.loads(self.rfile.read(n).decode("utf-8"))
                data_url = str(body.get("data") or "")
                if "," in data_url:
                    _, b64 = data_url.split(",", 1)
                else:
                    b64 = data_url
                raw = base64.b64decode(b64, validate=True)
                if not (0 < len(raw) <= PHOTO_MAX_BYTES):
                    raise ValueError("사진 크기가 너무 큽니다(최대 10MB)")
                ext, _ = _detect_img_ext(raw)
                if not ext:
                    raise ValueError("JPG·PNG·WEBP·GIF 사진만 올릴 수 있어요")
            except Exception as e:
                self._send_json({"ok": False, "error": str(e)}, 400)
                return True
            try:
                YUJU_PHOTO_DIR.mkdir(parents=True, exist_ok=True)
                fname = "yuju_%s_%s.%s" % (time.strftime("%Y%m%d"), uuid.uuid4().hex[:10], ext)
                fp = YUJU_PHOTO_DIR / fname
                tmp = fp.with_name(fp.name + ".tmp")
                tmp.write_bytes(raw)
                os.replace(tmp, fp)
            except OSError:
                self._send_json({"ok": False, "error": "NAS 가족 폴더에 저장하지 못했어요"}, 500)
                return True
            self._send_json({
                "ok": True,
                "filename": fname,
                "url": "/life-app/api/yuju/photo/" + fname,
                "storage": "NAS 가족 폴더",
            })
            return True

        if post_path != "/life-app/api/items":
            return False
        if not self._app_unlock_ok():
            self._send_json({"ok": False, "error": "lock"}, 401)
            return True
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if not (0 < n <= 20000):
                raise ValueError("too big")
            body = json.loads(self.rfile.read(n).decode("utf-8"))
            if not isinstance(body, dict):
                raise ValueError("bad body")
        except Exception as e:
            self._send_json({"ok": False, "error": "요청을 읽지 못했어요: %s" % e}, 400)
            return True

        doc = _load()
        items = doc["items"]
        act = body.get("action")
        if act == "add":
            title = _clean(body.get("title"), 80)
            date = _clean(body.get("date"), 10)
            tab = _clean(body.get("tab") or "family", 12)
            who = _clean(body.get("who"), 12)
            note = _clean(body.get("note"), 140)
            if not title:
                self._send_json({"ok": False, "error": "제목을 넣어 주세요"}, 400)
                return True
            if tab not in TABS:
                tab = "family"
            if tab == "family" and not (len(date) == 10 and date[4] == "-" and date[7] == "-"):
                self._send_json({"ok": False, "error": "날짜를 넣어 주세요"}, 400)
                return True
            if tab != "family" and date and not (len(date) == 10 and date[4] == "-" and date[7] == "-"):
                date = ""
            if who not in WHO:
                who = ""
            it = {"id": uuid.uuid4().hex[:10], "tab": tab, "title": title,
                  "date": date, "who": who, "note": note, "done": False,
                  "done_at": None, "created": time.strftime("%Y-%m-%dT%H:%M:%S")}
            if tab == "home":
                cat = _clean(body.get("cat") or "fridge", 12)
                it["cat"] = cat if cat in HOME_CATS else "fridge"
                it["protein"] = _int(body.get("protein"), 0, 999)
            if tab == "money":
                kind = _clean(body.get("kind") or "fixed", 12)
                it["kind"] = kind if kind in MONEY_KINDS else "fixed"
                it["amount"] = _int(body.get("amount"), 0, 1000000000) or 0
                it["day"] = _int(body.get("day"), 1, 31)
            if tab == "yuju":
                kind = _clean(body.get("kind") or "vaccine", 12)
                it["kind"] = kind if kind in YUJU_KINDS else "vaccine"
                it["height_cm"] = _float(body.get("height_cm"), 20, 220)
                it["weight_kg"] = _float(body.get("weight_kg"), 1, 150)
                photo = _clean(body.get("photo"), 64)
                it["photo"] = photo if (photo and PHOTO_NAME_RE.match(photo)) else ""
            items.append(it)
            _save(doc)
            self._send_json({"ok": True, "item": it, **doc})
            return True
        if act == "toggle":
            iid = _clean(body.get("id"), 20)
            for it in items:
                if it.get("id") == iid:
                    it["done"] = bool(body.get("done", not it.get("done")))
                    it["done_at"] = time.strftime("%Y-%m-%dT%H:%M:%S") if it["done"] else None
                    _save(doc)
                    self._send_json({"ok": True, "item": it, **doc})
                    return True
            self._send_json({"ok": False, "error": "항목을 찾지 못했어요"}, 404)
            return True
        if act == "delete":
            iid = _clean(body.get("id"), 20)
            doc["items"] = [it for it in items if it.get("id") != iid]
            _save(doc)
            self._send_json({"ok": True, **doc})
            return True
        self._send_json({"ok": False, "error": "알 수 없는 요청"}, 400)
        return True
