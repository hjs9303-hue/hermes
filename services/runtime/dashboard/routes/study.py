"""공부 앱 라우트: /study-app·/api/study/*·집중 사운드·학습 플래너.

261212-59(server.py 라우터 분리): server.py 의 do_GET/do_POST 디스패치에서 옮겨 온 도메인 라우터.
본문은 원본 줄을 그대로 옮겼고, 아래만 기계적으로 바꿨다.
  bare `return` -> `return True`,  `super().do_GET()` -> `return self._fallback_get()`
  처리했으면 True, 아니면 False 를 돌려준다.
이 모듈이 쓰는 server 전역 이름은 server.py 하단에서 주입한다(_INJECT).
"""
class StudyRoutes:
    _JINRI_REPORT_LAST_TS = 0.0

    def _jinri_overlay(self):
        import json as _j
        from pathlib import Path as _P
        _op = _P(__file__).resolve().parent.parent / "data" / "study_jinri_overlay.json"
        if not _op.is_file():
            return {}
        _mt = _op.stat().st_mtime
        _ck = "jinri_ovl:%s" % _mt
        _ov = self.STUDY_JSON_CACHE.get(_ck)
        if _ov is None:
            _ov = _j.loads(_op.read_text(encoding="utf-8"))
            self.STUDY_JSON_CACHE[_ck] = _ov
        return _ov if isinstance(_ov, dict) else {}

    def _jinri_filter(self, items, source_kind="", include_ext=False, tier=""):
        import os as _os
        _truth_only = _os.environ.get("STUDY_TRUTH_ONLY", "1") != "0"
        _qual_on = _os.environ.get("STUDY_QUALITY_V1", "1") != "0"
        _tier_on = _os.environ.get("STUDY_TIER_V1", "1") != "0"
        _ov = self._jinri_overlay() if (_qual_on or _tier_on) else {}
        _sk = (source_kind or "").strip()
        _tier = (tier or "").strip()
        out = []
        for it in (items or []):
            if not isinstance(it, dict):
                continue
            qid = str(it.get("id") or "")
            o = _ov.get(qid) if _ov else None
            if _qual_on and isinstance(o, dict) and not o.get("active", True):
                continue
            sk_item = it.get("source_kind") or ""
            if _truth_only and not include_ext:
                if _sk:
                    if _sk != "기계의진리" or sk_item != "기계의진리":
                        continue
                else:
                    if sk_item != "기계의진리":
                        continue
            else:
                if _sk and sk_item != _sk:
                    continue
            row = dict(it)
            if isinstance(o, dict):
                if o.get("tier") is not None:
                    row["tier"] = o.get("tier")
                if o.get("q_display"):
                    row["q_display"] = o.get("q_display")
                    if not row.get("q"):
                        row["q"] = o.get("q_display")
                row["jinri_active"] = bool(o.get("active", True))
            if _tier_on and _tier in ("1", "2", "3"):
                if str(row.get("tier") or "") != _tier:
                    continue
            out.append(row)
        return out

    def _study_attempt_post_ext(self):
        """261216-86: 시도 기록에 문항 id(qid)를 함께 남긴다. 기존 필드(date·subject·unit·section·ok·ts) 그대로."""
        import json as _j
        from datetime import datetime as _dt

        def _tz():
            try:
                from zoneinfo import ZoneInfo as _Z
                return _Z("Asia/Seoul")
            except Exception:
                return None
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = _j.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            if not isinstance(body, dict):
                raise ValueError("invalid body")
        except (ValueError, OSError):
            self._send_json({"ok": False, "error": "invalid body"}, 400)
            return True
        if str(self.headers.get("X-Study-Test") or "").strip() in ("1", "true", "yes"):
            self._send_json({"ok": True, "action": "ignored", "reason": "test_request"})
            return True
        # 기존 경로와 같은 same-origin 검사(이 가로채기가 오리진 검사보다 먼저 불리기 때문)
        import urllib.parse as _up
        _o = _up.urlparse(self.headers.get("Origin", ""))
        if _o.netloc != self.headers.get("Host") or _o.scheme not in {"http", "https"}:
            self._send_json({"error": "Same-origin request required"}, 403)
            return True
        now = _dt.now(_tz())
        rec = {"date": now.strftime("%Y-%m-%d"),
               "subject": str(body.get("subject") or "machine")[:20],
               "unit": str(body.get("unitId") or "")[:20],
               "section": str(body.get("section") or "")[:60],
               "ok": bool(body.get("ok")),
               "ts": now.isoformat(timespec="seconds")}
        qid = str(body.get("qid") or "").strip()[:64]
        if qid:
            rec["qid"] = qid
        with self.ATTEMPT_LOCK:
            d = self._attempts_load()
            d.setdefault("items", []).append(rec)
            d["items"] = d["items"][-5000:]
            self._attempts_save(d)
        self._send_json({"ok": True, "total": len(d["items"]), "qid": qid})
        return True

    # 261221-STUDY-SYNC1: 폰 localStorage 풀이·오답·FSRS·이어풀기 기록 -> study_review.db 백업·병합
    # STUDY_SYNC_V1=0 이면 즉시 OFF(기존 동작 그대로). 타임스탬프 최신 우선 병합, 기존 기록 삭제 없음.
    _STUDY_SYNC_KINDS = ("attempt", "wrong", "fsrs", "resume")

    def _study_sync_off(self):
        import os as _os
        return _os.environ.get("STUDY_SYNC_V1", "1") == "0"

    def _study_sync_conn(self):
        import os as _os, sqlite3 as _s
        from pathlib import Path as _P
        dash = _P(getattr(self, "DASHBOARD_DIR", "/home/fred9303/.hermes/services/runtime/dashboard"))
        p = _P(_os.environ.get("STUDY_SYNC_DB_PATH", str(dash / "data" / "study_review.db")))
        p.parent.mkdir(parents=True, exist_ok=True)
        con = _s.connect(str(p), timeout=10)
        con.execute("""CREATE TABLE IF NOT EXISTS sync_progress(
            kind TEXT NOT NULL, key TEXT NOT NULL, ts TEXT, payload TEXT, updated_at TEXT,
            PRIMARY KEY(kind, key))""")
        return con

    def _study_sync_merge(self, con, items):
        import json as _j
        from datetime import datetime as _dt
        now = _dt.now().isoformat(timespec="seconds")
        applied = skipped = 0
        for it in (items or []):
            if not isinstance(it, dict):
                continue
            kind = str(it.get("kind") or "").strip()[:20]
            if kind not in self._STUDY_SYNC_KINDS:
                continue
            key = str(it.get("key") or "").strip()[:200]
            if not key:
                continue
            ts = str(it.get("ts") or "").strip()[:40]
            try:
                pj = _j.dumps(it.get("data"), ensure_ascii=False)
            except (TypeError, ValueError):
                continue
            if len(pj) > 20000:
                continue
            row = con.execute("SELECT ts FROM sync_progress WHERE kind=? AND key=?", (kind, key)).fetchone()
            if row and str(row[0] or "") > ts:
                skipped += 1
                continue
            con.execute(
                "INSERT INTO sync_progress(kind,key,ts,payload,updated_at) VALUES(?,?,?,?,?) "
                "ON CONFLICT(kind,key) DO UPDATE SET ts=excluded.ts, payload=excluded.payload, updated_at=excluded.updated_at",
                (kind, key, ts, pj, now))
            applied += 1
        con.commit()
        return applied, skipped

    def _study_sync_progress_post(self):
        import json as _j
        if self._study_sync_off():
            self._send_json({"ok": False, "error": "sync_disabled", "switch": "STUDY_SYNC_V1=0"}, 403)
            return True
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = _j.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            if not isinstance(body, dict):
                raise ValueError("invalid body")
        except (ValueError, OSError):
            self._send_json({"ok": False, "error": "invalid body"}, 400)
            return True
        items = body.get("items")
        if items is None and isinstance(body.get("payload"), dict):
            items = body["payload"].get("items")
        if items is None:
            items = []
        if not isinstance(items, list):
            self._send_json({"ok": False, "error": "items must be a list"}, 400)
            return True
        dry = bool(body.get("dry_run"))
        try:
            con = self._study_sync_conn()
            try:
                total = con.execute("SELECT count(*) FROM sync_progress").fetchone()[0]
                if dry:
                    self._send_json({"ok": True, "dry_run": True, "received": len(items),
                                     "stored": int(total), "applied": 0, "skipped": 0})
                    return True
                applied, skipped = self._study_sync_merge(con, items)
                total = con.execute("SELECT count(*) FROM sync_progress").fetchone()[0]
            finally:
                con.close()
        except Exception as _exc:  # noqa: BLE001
            self._send_json({"ok": False, "error": "sync_err: %s" % str(_exc)[:160]}, 500)
            return True
        self._send_json({"ok": True, "received": len(items), "applied": applied,
                         "skipped": skipped, "stored": int(total)})
        return True

    def _study_sync_progress_get(self, query=None):
        import json as _j
        if self._study_sync_off():
            self._send_json({"ok": False, "error": "sync_disabled", "switch": "STUDY_SYNC_V1=0"}, 403)
            return True
        try:
            kind = str((query or {}).get("kind", [""])[0] or "").strip()[:20]
            con = self._study_sync_conn()
            try:
                if kind:
                    rows = con.execute("SELECT kind,key,ts,payload FROM sync_progress WHERE kind=? ORDER BY ts", (kind,)).fetchall()
                else:
                    rows = con.execute("SELECT kind,key,ts,payload FROM sync_progress ORDER BY kind, ts").fetchall()
            finally:
                con.close()
        except Exception as _exc:  # noqa: BLE001
            self._send_json({"ok": False, "error": "sync_err: %s" % str(_exc)[:160]}, 500)
            return True
        out = {}
        for k, key, ts, pj in rows:
            try:
                data = _j.loads(pj) if pj else None
            except ValueError:
                data = None
            out.setdefault(k, []).append({"key": key, "ts": ts, "data": data})
        self._send_json({"ok": True, "count": len(rows), "items": out})
        return True

    def serve_study_progress(self, query=None):
        """과목(기본서 1~7권)별 진행률·정답률·오답 재출제 대기 + 오늘 푼 수 (261216-86).

        진행률 = 그 권 문항 중 한 번이라도 푼 문항 수 / 그 권 전체 문항 수 (id major-vN-... 로 센다).
        정답률 = 마지막 시도가 맞은 문항 / 푼 문항.  오답 재출제 대기 = 오답노트에 남은 그 권 문항 수.
        """
        import json as _j
        import re as _re
        from pathlib import Path as _P
        from datetime import datetime as _dt
        dash = _P(getattr(self, "DASHBOARD_DIR", "/home/fred9303/.hermes/services/runtime/dashboard"))
        dd = dash / "data"
        vols = {}
        try:
            bank = _j.loads((dd / "study_question_bank.json").read_text(encoding="utf-8"))
            for it in (bank.get("items") or []):
                m = _re.match(r"major-v(\d+)-", str(it.get("id") or ""))
                if not m:
                    continue
                v = int(m.group(1))
                if v < 1 or v > 7:
                    continue
                b = vols.setdefault(v, {"volume": v, "title": "", "total": 0})
                b["total"] += 1
                if not b["title"]:
                    bk = str(it.get("book") or "")
                    if "\u00b7" in bk:
                        b["title"] = bk.split("\u00b7")[-1].strip()
        except Exception:
            pass
        solved, right, last_ok = {v: 0 for v in vols}, {v: 0 for v in vols}, {}
        today_solved = today_right = 0
        try:
            today_key = _dt.now().strftime("%Y-%m-%d")
        except Exception:
            today_key = ""
        try:
            att = _j.loads((dd / "study_attempts.json").read_text(encoding="utf-8"))
            for it in (att.get("items") or []):
                qid = str(it.get("qid") or "")
                if qid.startswith("qa-"): continue
                m = _re.match(r"major-v(\d+)-", qid)
                ok = bool(it.get("ok"))
                if m and int(m.group(1)) in vols:
                    last_ok[qid] = ok
                if today_key and str(it.get("date") or "")[:10] == today_key:
                    today_solved += 1
                    if ok:
                        today_right += 1
        except Exception:
            pass
        for qid, ok in last_ok.items():
            try:
                v = int(_re.match(r"major-v(\d+)-", qid).group(1))
            except Exception:
                continue
            solved[v] = solved.get(v, 0) + 1
            if ok:
                right[v] = right.get(v, 0) + 1
        ww = {v: 0 for v in vols}
        try:
            wr = _j.loads((dd / "study_wrong_notes.json").read_text(encoding="utf-8"))
            for qid in (wr.get("items") or {}).keys():
                m = _re.match(r"major-v(\d+)-", str(qid))
                if m and int(m.group(1)) in ww:
                    ww[int(m.group(1))] += 1
        except Exception:
            pass
        out = []
        for v in sorted(vols):
            b = vols[v]
            s, r = solved.get(v, 0), right.get(v, 0)
            out.append({"volume": v, "title": b["title"], "total": b["total"], "solved": s,
                        "right": r,
                        "rate": round(r / s * 100) if s else 0,
                        "progress": round(s / b["total"] * 100) if b["total"] else 0,
                        "wrong_waiting": ww.get(v, 0)})
        self._send_json({"ok": True, "today": {"solved": today_solved, "right": today_right},
                         "volumes": out,
                         "total": {"total": sum(v["total"] for v in out),
                                   "solved": sum(v["solved"] for v in out),
                                   "right": sum(v["right"] for v in out)}})
        return True

    def serve_study_live(self, query=None):
        """261217-9929: 공부방 실시간 정보(부교공 채용공고·법령 개정).

        data/study_live.json 을 그대로 돌려준다. 파일이 LIVE_TTL_SEC 보다 낡았으면
        백그라운드 스레드로 study_live_sync 를 한 번 돌려 다음 요청부터 새 값이 나가게 한다.
        (타이머를 늘리지 않고 '열면 최신' 을 만드는 방법 — 261217-9929)
        """
        import json as _j
        import threading as _th
        import time as _t
        from pathlib import Path as _P
        dash = _P(getattr(self, "DASHBOARD_DIR", "/home/fred9303/.hermes/services/runtime/dashboard"))
        fp = dash / "data" / "study_live.json"
        ttl = 600
        try:
            age = _t.time() - fp.stat().st_mtime
        except OSError:
            age = None
        if age is None or age > ttl:
            lock = getattr(type(self), "_LIVE_REFRESH_LOCK", None)
            if lock is None:
                lock = _th.Lock()
                type(self)._LIVE_REFRESH_LOCK = lock
            busy = getattr(type(self), "_LIVE_REFRESHING", False)
            if not busy and lock.acquire(blocking=False):
                type(self)._LIVE_REFRESHING = True

                def _refresh():
                    try:
                        import sys as _sys
                        _sd = str(_P.home() / ".hermes" / "scripts")
                        if _sd not in _sys.path:
                            _sys.path.insert(0, _sd)
                        import study_live_sync as _sls
                        _sls.main()
                    except Exception:
                        pass
                    finally:
                        type(self)._LIVE_REFRESHING = False
                        lock.release()
                try:
                    _th.Thread(target=_refresh, daemon=True).start()
                except Exception:
                    type(self)._LIVE_REFRESHING = False
                    lock.release()
        try:
            d = _j.loads(fp.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self._send_json({"ok": False, "error": "study_live.json 없음"}, 503)
            return True
        d["stale_sec"] = int(age) if age is not None else None
        self._send_json(d)
        return True

    def route_study_post_audio(self, post_path, query=None):
        if post_path == "/api/study/attempt":
            return self._study_attempt_post_ext()
        if post_path == "/api/study/sync-progress":
            return self._study_sync_progress_post()
        if post_path == "/api/study/report-issue":
            import os as _os, time as _time, json as _json
            from pathlib import Path as _P
            if _os.environ.get("STUDY_REPORT_V1", "1") == "0":
                self._send_json({"ok": False, "error": "report_disabled"}, 403)
                return True
            try:
                _now = _time.time()
                if _now - float(getattr(type(self), "_JINRI_REPORT_LAST_TS", 0.0)) < 1.0:
                    self._send_json({"ok": False, "error": "rate_limited_1s"}, 429)
                    return True
                type(self)._JINRI_REPORT_LAST_TS = _now
                _n = int(self.headers.get("Content-Length", "0") or 0)
                _body = _json.loads(self.rfile.read(_n).decode("utf-8")) if _n > 0 else {}
                _qid = str(_body.get("qid") or "").strip()[:120]
                if not _qid:
                    self._send_json({"ok": False, "error": "qid_required"}, 400)
                    return True
                _rec = {
                    "ts": _time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
                    "qid": _qid,
                    "reason": str(_body.get("reason") or "이상해요").strip()[:80],
                    "note": str(_body.get("note") or "").strip()[:300],
                    "source": str(_body.get("source") or "qbank").strip()[:40],
                }
                _rp = _P(__file__).resolve().parent.parent / "data" / "study_issue_reports.jsonl"
                _rp.parent.mkdir(parents=True, exist_ok=True)
                with _rp.open("a", encoding="utf-8") as _rf:
                    _rf.write(_json.dumps(_rec, ensure_ascii=False) + "\n")
                self._send_json({"ok": True, "qid": _qid, "saved": True})
            except Exception as _exc:
                self._send_json({"ok": False, "error": "report_err: %s" % str(_exc)[:120]}, 500)
            return True
        if post_path == "/api/study/events":
            try:
                _n = int(self.headers.get("Content-Length", "0") or 0)
                import json as _json
                _body = _json.loads(self.rfile.read(_n).decode("utf-8")) if _n > 0 else {}
                from study_src import study_loop as _sloop
                _res = _sloop.record_event(_body)
                self._send_json(_res, 200 if _res.get("ok") else 400)
            except Exception as _exc:
                self._send_json({"ok": False, "error": "study_events_err: %s" % str(_exc)[:120]}, 500)
            return True
        if post_path.startswith("/api/study/audio/"):
            try:
                import study_audio_api as _study_audio_api
                _study_audio_api.ensure_dirs()
                _q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                return _study_audio_api.handle_post(self, post_path, _q)
            except Exception as _exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "audio_unavailable: %s" % str(_exc)[:120]}, 503)
                return True
        return False

    def route_study_post_app(self, post_path, query=None):
        if post_path.startswith("/study-app/"):
            self.serve_study_app_post(post_path)
            return True
        return False

    # 261221-STUDY-SYNC1: POST 전용 라우트는 GET 에 404(없는 경로)가 아니라 405 + Allow: POST 로 답한다.
    _POST_ONLY_STUDY = ("/api/study/events", "/api/study/attempt", "/api/study/report-issue")

    def route_study_get_api(self, path, query=None):
        if path in self._POST_ONLY_STUDY:
            self.send_response(405)
            self.send_header("Allow", "POST")
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return True
        if path == "/api/study/sync-progress":
            return self._study_sync_progress_get(query)
        if path == "/api/study/materials":
            self.serve_study_materials(query)
            return True
        if path == "/api/study/weak-concepts":
            try:
                _lim = int((query or {}).get("limit", ["10"])[0])
                from study_src import study_loop as _sloop
                self._send_json(_sloop.get_weak_concepts(limit=_lim))
            except Exception as _exc:
                self._send_json({"ok": False, "error": "weak_concepts_err: %s" % str(_exc)[:120]}, 500)
            return True
        if path == "/api/study/twin-questions":
            # 261221-STUDY-LOOP-A TWIN1: 오답 직후 같은 단원 쌍둥이 문항
            try:
                import sys as _sys2
                _sd2 = str(__import__("pathlib").Path(__file__).resolve().parent.parent.parent.parent / "scripts")
                if _sd2 not in _sys2.path:
                    _sys2.path.insert(0, _sd2)
                import study_weak_plan as _swp2
                _qid = str((query or {}).get("qid", [""])[0] or "").strip()
                if not _qid:
                    self._send_json({"ok": False, "error": "qid_required"}, 400)
                    return True
                _lim2 = int((query.get("limit") or ["2"])[0])
                self._send_json(_swp2.twin_questions(_qid, limit=max(1, min(5, _lim2))))
            except Exception as _exc2:  # noqa: BLE001
                self._send_json({"ok": False, "error": "twin_unavailable: %s" % str(_exc2)[:160]}, 503)
            return True
        if path == "/api/study/file":
            self.serve_study_file(query)
            return True
        if path == "/api/study/search":
            self.serve_study_search(query)
            return True
        if path == "/api/study/wrong":
            self.serve_study_wrong(query)
            return True
        if path == "/api/study/library":
            self._send_json(self._study_library(
                force=(query.get("refresh") or [""])[0] in ("1", "true", "yes"),
                prefer="live" if (query.get("source") or [""])[0] == "live" else "index"))
            return True
        if path == "/api/study/quiz":
            self._send_json(self._study_quiz())
            return True
        if path == "/api/study/review":
            # 261217-DB04: 오답노트 SQLite 복습 주기 + pgvector(5434) 유사 문제 추천
            try:
                import sys as _sys
                _sd = str(__import__("pathlib").Path(__file__).resolve().parent.parent.parent.parent / "scripts")
                if _sd not in _sys.path:
                    _sys.path.insert(0, _sd)
                import study_review_db as _srdb
                _lim = int((query.get("limit") or ["8"])[0])
                _k = int((query.get("k") or ["3"])[0])
                self._send_json(_srdb.review(limit=max(1, min(30, _lim)), k=max(1, min(5, _k))))
            except Exception as _exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "review_unavailable: %s" % str(_exc)[:160]}, 503)
            return True
        if path == "/api/study/weak-plan":
            # 261217-OS04: 취약 개념 복습 구성 (오답노트 + 풀이기록 + 문제은행 + DB04 review)
            try:
                import sys as _sys
                _sd = str(__import__("pathlib").Path(__file__).resolve().parent.parent.parent.parent / "scripts")
                if _sd not in _sys.path:
                    _sys.path.insert(0, _sd)
                import study_weak_plan as _swp
                _lim = int((query.get("limit") or ["5"])[0])
                _per = int((query.get("per") or ["3"])[0])
                self._send_json(_swp.plan(limit=max(1, min(20, _lim)), per=max(1, min(10, _per))))
            except Exception as _exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "weak_plan_unavailable: %s" % str(_exc)[:160]}, 503)
            return True
        if path == "/api/study/wrong-notes":
            self.serve_wrong_notes_get()
            return True
        if path == "/api/study/weakness":
            with self.WRONG_LOCK:
                data = self._wrong_notes_load()
            items = [it for it in (data.get("items") or {}).values() if not str(it.get("id") or it.get("section") or "").startswith("qa-")]
            by_subject = {}
            sec_map = {}
            total_wrong_count = 0
            for it in items:
                subj = str(it.get("subject") or "etc")
                sec = str(it.get("section") or it.get("source") or "일반").strip() or "일반"
                wc = int(it.get("wrong_count") or 1)
                ts_v = str(it.get("ts") or "")
                by_subject[subj] = by_subject.get(subj, 0) + 1
                total_wrong_count += wc
                key = (subj, sec)
                cur = sec_map.get(key)
                if not cur:
                    sec_map[key] = {"subject": subj, "section": sec, "count": 1, "wrong_count": wc, "last_ts": ts_v}
                else:
                    cur["count"] += 1
                    cur["wrong_count"] += wc
                    if ts_v > cur["last_ts"]:
                        cur["last_ts"] = ts_v
            sections = sorted(sec_map.values(), key=lambda x: (x["wrong_count"], x["count"], x["last_ts"]), reverse=True)
            recent = sorted(
                [{"id": it.get("id"), "subject": it.get("subject") or "etc", "section": it.get("section") or "일반",
                  "wrong_count": int(it.get("wrong_count") or 1), "ts": str(it.get("ts") or ""),
                  "q": str(it.get("q") or "")[:120]} for it in items],
                key=lambda x: x["ts"], reverse=True
            )
            self._send_json({
                "ok": True,
                "total": len(items),
                "total_wrong_count": total_wrong_count,
                "by_subject": by_subject,
                "sections": sections,
                "top3": sections[:3],
                "recent": recent[:50],
                "updated_at": data.get("updated_at"),
            })
            return True


        # --- 2026-12-11 공부 앱 대개편: 실전 JSON·개념 인덱스 ---
            return True
        if path == "/api/study/major-questions":
            self.serve_study_major(query)
            return True
        if path == "/api/study/ncs-modules":
            self.serve_study_ncs(query)
            return True
        if path == "/api/study/ncs-textbook":
            self._serve_nas_json("study_ncs_textbook.json")
            return True
        if path == "/api/study/interview-textbook":
            self._serve_nas_json("study_interview_textbook.json")
            return True
        if path == "/api/study/corp-info":
            self._serve_nas_json("study_corp_info.json")
            return True
        if path == "/api/study/law-acts":
            self.serve_study_law(query)
            return True
        if path == "/api/study/ox":
            self.serve_study_ox(query)
            return True
        if path == "/api/study/interview":
            self.serve_study_interview(query)
            return True
        if path == "/api/study/plan":
            self.serve_study_plan(query)
            return True
        if path == "/api/study/concept":
            self.serve_study_concept(query)
            return True
        if path == "/api/study/units":
            self.serve_study_units(query)
            return True
        if path == "/api/study/today-review":
            self.serve_study_today_review(query)
            return True
        if path == "/api/study/related":
            self.serve_study_related(query)
            return True
        if path == "/api/study/unisearch":
            # 261218-38: 단일 study_index 통합(기본서·개념·법령 + 610제/1502제 문제은행 + study_index.db)
            _orig_send = self._send_json
            _cap = {}
            def _cap_send(obj, code=200):
                _cap["obj"] = obj
                _cap["code"] = code
            self._send_json = _cap_send
            try:
                self.serve_study_unisearch(query)
            finally:
                self._send_json = _orig_send
            _res = _cap.get("obj") or {"ok": True, "q": "", "count": 0, "groups": []}
            _q = (query.get("q") or [""])[0].strip()
            if _q and isinstance(_res, dict) and isinstance(_res.get("groups"), list):
                import json as _uq_json, sqlite3 as _uq_sql
                from pathlib import Path as _uq_Path
                _ql = _q.lower()
                # 1) 610제·1502제·기본서 확인 문제은행 검색 (무결성 게이트 통과 문항만)
                try:
                    import study_integrity_gate as _sg
                    _fp = _uq_Path(__file__).resolve().parent.parent / "data" / "study_question_bank.json"
                    if _fp.is_file():
                        _mt = _fp.stat().st_mtime
                        _ck = "qbank:%s" % _mt
                        _bank = self.STUDY_JSON_CACHE.get(_ck)
                        if not _bank:
                            _bank = _uq_json.loads(_fp.read_text(encoding="utf-8"))
                            self.STUDY_JSON_CACHE[_ck] = _bank
                        _qhits = []
                        for _it in self._jinri_filter(_sg.filter_valid_questions(_bank.get("items") or []), include_ext=False):
                            _hay = ((_it.get("q") or "") + " " + (_it.get("unit") or "") + " " + (_it.get("book") or "") + " " + (_it.get("source") or "")).lower()
                            if _ql in _hay:
                                _qhits.append({
                                    "type": "qbank",
                                    "id": _it.get("id") or "",
                                    "title": (_it.get("q") or "")[:64],
                                    "sub": (_it.get("source_kind") or "") + " · " + (_it.get("subject") or ""),
                                    "snippet": (_it.get("source") or _it.get("unit") or "")[:90],
                                })
                                if len(_qhits) >= 6:
                                    break
                        if _qhits:
                            _res["groups"].append({"key": "qbank", "label": "문제은행(610제·1502제)", "items": _qhits})
                except Exception:
                    pass
                # 2) study_index.db (53권·OCR·PDF/MD 파일 색인)
                try:
                    _dbp = _uq_Path(getattr(self, "STUDY_INDEX_DB", "/home/fred9303/hot_cache/study_index.db"))
                    if _dbp.is_file():
                        _con = _uq_sql.connect("file:%s?mode=ro" % _dbp, uri=True, timeout=2)
                        try:
                            _rows = _con.execute(
                                "SELECT path, name FROM files WHERE name LIKE ? OR path LIKE ? LIMIT 6",
                                ("%" + _q + "%", "%" + _q + "%")
                            ).fetchall()
                        finally:
                            _con.close()
                        if _rows:
                            _res["groups"].append({
                                "key": "study_index",
                                "label": "자료·OCR 색인",
                                "items": [{"type": "file", "path": r[0], "title": r[1], "sub": "study_index", "snippet": r[0][-80:]} for r in _rows],
                            })
                except Exception:
                    pass
                _res["count"] = sum(len(g.get("items") or []) for g in _res["groups"])
            _orig_send(_res, _cap.get("code", 200))
            return True
        if path == "/api/study/stats":
            self.serve_study_stats(query)
            return True
        if path == "/api/study/progress":
            self.serve_study_progress(query)
            return True
        if path == "/api/study/memos":
            self.serve_study_memos_get(query)
            return True
        if path == "/api/study/recent":
            self.serve_study_recent_get(query)
            return True
        if path == "/api/study/jinri":
            self.serve_study_jinri(query)
            return True
        if path == "/api/study/question-bank":
            import json as _qb_json, random as _qb_rand
            from pathlib import Path as _qb_Path
            _fp = _qb_Path(__file__).resolve().parent.parent / "data" / "study_question_bank.json"
            if not _fp.is_file():
                self._send_json({"ok": False, "error": "study_question_bank.json 없음"}, 404)
                return True
            _mt = _fp.stat().st_mtime
            _ck = "qbank:%s" % _mt
            _bank = self.STUDY_JSON_CACHE.get(_ck)
            if not _bank:
                _bank = _qb_json.loads(_fp.read_text(encoding="utf-8"))
                self.STUDY_JSON_CACHE[_ck] = _bank
            _sk = (query.get("source_kind") or [""])[0].strip()
            _subj = (query.get("subject") or [""])[0].strip()
            _q = (query.get("q") or [""])[0].strip().lower()
            _mode = (query.get("mode") or [""])[0].strip()
            _ans = (query.get("answered_only") or [""])[0].strip() == "1"
            _inc_ext = (query.get("include_ext") or [""])[0].strip() == "1"
            _tier = (query.get("tier") or [""])[0].strip()
            _lim_raw = (query.get("limit") or [""])[0].strip()
            _off_raw = (query.get("offset") or ["0"])[0].strip()
            if not (_sk or _subj or _q or _mode or _lim_raw or _ans or _tier or _inc_ext):
                _jinri_items = self._jinri_filter(_bank.get("items") or [], source_kind="기계의진리", include_ext=False)
                _by_tier = {"1": 0, "2": 0, "3": 0}
                for _ji in _jinri_items:
                    _t = str(_ji.get("tier") or "")
                    if _t in _by_tier:
                        _by_tier[_t] += 1
                _tots = dict(_bank.get("totals") or {})
                _tots["jinri_active"] = len(_jinri_items)
                _tots["jinri_by_tier"] = _by_tier
                self._send_json({"ok": True, "scope": _bank.get("scope"), "totals": _tots})
                return True
            _items = self._jinri_filter(_bank.get("items") or [], source_kind=_sk, include_ext=_inc_ext, tier=_tier)
            if _subj:
                _items = [x for x in _items if x.get("subject") == _subj]
            if _ans or _mode == "quiz":
                # 261218-38: 문항 무결성 자동 검수 게이트(4지선다·정답·중복 차단)
                import study_integrity_gate as _sg
                _items = _sg.filter_valid_questions(_items)
            if _q:
                _items = [x for x in _items if _q in (x.get("q_display","") + " " + x.get("q","") + " " + x.get("unit","") + " " + x.get("book","") + " " + x.get("source","")).lower()]
            if _mode == "quiz":
                _qb_rand.shuffle(_items)
            _total_matched = len(_items)
            try:
                _lim = max(1, min(100, int(_lim_raw))) if _lim_raw else 25
            except ValueError:
                _lim = 25
            try:
                _off = max(0, int(_off_raw))
            except ValueError:
                _off = 0
            _page = _items[_off : _off + _lim]
            self._send_json({"ok": True, "total_matched": _total_matched, "count": len(_page), "offset": _off, "items": _page})
            return True
        if path == "/api/study/law-study":
            self.serve_study_law_study(query)
            return True
        if path == "/api/study/interview-keywords":
            self.serve_study_interview_keywords(query)
            return True
        if path == "/api/study/integrity":
            import json as _ig_json
            from pathlib import Path as _ig_Path
            import study_integrity_gate as _sg
            _fp = _ig_Path(__file__).resolve().parent.parent / "data" / "study_question_bank.json"
            if not _fp.is_file():
                self._send_json({"ok": False, "error": "study_question_bank.json 없음"}, 404)
                return True
            _bank = _ig_json.loads(_fp.read_text(encoding="utf-8"))
            _res = _sg.audit_question_bank(_bank.get("items") or [])
            self._send_json({
                "ok": True,
                "total": _res["total"],
                "valid_count": _res["valid_count"],
                "blocked_count": _res["blocked_count"],
                "reasons": _res["reasons"],
                "blocked_sample": _res["blocked"][:20],
            })
            return True
        if path == "/api/study/story-cards":
            import json as _sc_json
            from pathlib import Path as _sc_Path
            _fp = _sc_Path(__file__).resolve().parent.parent / "data" / "study_story_cards.json"
            if not _fp.is_file():
                self._send_json({"ok": False, "error": "study_story_cards.json 없음"}, 404)
                return True
            _d = _sc_json.loads(_fp.read_text(encoding="utf-8"))
            _cards = _d.get("cards") or []
            _subj = (query.get("subject") or [""])[0].strip()
            if _subj:
                _cards = [c for c in _cards if c.get("subject") == _subj]
            self._send_json({"ok": True, "count": len(_cards), "cards": _cards})
            return True
        if path == "/api/study/live":
            self.serve_study_live(query)
            return True
        # 261219-ST1: study-app/diagrams 정적 서빙 + 목록/매칭 API
        if path.startswith("/api/study/diagrams/"):
            import urllib.parse as _sd_up
            from pathlib import Path as _sd_Path
            _rel = _sd_up.unquote(path[len("/api/study/diagrams/"):]).strip("/")
            if not _rel or "/" in _rel or "\\" in _rel or ".." in _rel:
                self._send_json({"ok": False, "error": "invalid_diagram_path"}, 400)
                return True
            _ext = _sd_Path(_rel).suffix.lower()
            _mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                     ".svg": "image/svg+xml", ".webp": "image/webp"}.get(_ext)
            if not _mime:
                self._send_json({"ok": False, "error": "unsupported_diagram_ext"}, 400)
                return True
            _fp = _sd_Path(__file__).resolve().parent.parent / "study-app" / "diagrams" / _rel
            if not _fp.is_file():
                self._send_json({"ok": False, "error": "diagram_not_found"}, 404)
                return True
            try:
                _raw = _fp.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", _mime)
                self.send_header("Content-Length", str(len(_raw)))
                self.send_header("Cache-Control", "public, max-age=3600")
                self.end_headers()
                self.wfile.write(_raw)
            except Exception as _exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "diagram_read_failed: %s" % str(_exc)[:80]}, 500)
            return True
        if path == "/api/study/svg-diagrams":
            # 261223-STUDY-009: 인라인 SVG 도식화 64종 (37탄 기계 40 + 38탄 NCS/법령 24)
            import os as _os
            from pathlib import Path as _P
            if _os.environ.get("STUDY_SVG_V1", "1") == "0" or _os.environ.get("STUDY_SVG_DIAG_V1", "1") == "0":
                self._send_json({"ok": True, "enabled": False, "count": 0, "items": []})
                return True
            _fp = _P(__file__).resolve().parent.parent / "data" / "study_svg_diagrams.json"
            if not _fp.is_file():
                self._send_json({"ok": False, "error": "svg_diagrams_missing"}, 404)
                return True
            _mt = _fp.stat().st_mtime
            _ck = "svg_diag:%s" % _mt
            _d = self.STUDY_JSON_CACHE.get(_ck)
            if _d is None:
                import json as _j
                _d = _j.loads(_fp.read_text(encoding="utf-8"))
                self.STUDY_JSON_CACHE[_ck] = _d
            self._send_json(_d)
            return True
        if path == "/api/study/diagrams":
            import urllib.parse as _sd_up
            from pathlib import Path as _sd_Path
            _dir = _sd_Path(__file__).resolve().parent.parent / "study-app" / "diagrams"
            _exts = {".png", ".jpg", ".jpeg", ".svg", ".webp"}
            _items = []
            if _dir.is_dir():
                _files = sorted([p for p in _dir.iterdir() if p.is_file() and p.suffix.lower() in _exts], key=lambda p: p.name)
                for _p in _files:
                    _bn = _p.name
                    _stem = _p.stem
                    _low = _stem.lower()
                    _subj = "machine"
                    _vols = []
                    _kws = [k for k in _stem.replace("-", "_").split("_") if len(k) >= 2 and not k.isdigit()]
                    if "ncs" in _low:
                        _subj = "ncs"
                        _kws.extend(["NCS", "수리", "문제해결", "자료해석"])
                    elif "법령" in _stem or "면접" in _stem or "law" in _low:
                        _subj = "law"
                        _kws.extend(["법령", "철도안전법", "도시철도법", "면접"])
                    else:
                        if "열역학" in _stem or "사이클" in _stem or _stem.startswith(("04", "12")):
                            _vols.append(4)
                            _kws.extend(["열역학", "사이클", "카르노", "오토", "디젤", "랭킨", "엔트로피"])
                        if "유체" in _stem or "베르누이" in _stem or "레이놀즈" in _stem or _stem.startswith(("05", "13")):
                            _vols.append(5)
                            _kws.extend(["유체", "베르누이", "레이놀즈", "관마찰", "양정"])
                        if "재료" in _stem or "응력" in _stem or "열처리" in _stem or _stem.startswith(("06", "14")):
                            if "응력" in _stem:
                                _vols.append(3)
                                _kws.extend(["재료역학", "응력", "변형률", "보", "모멘트"])
                            if "열처리" in _stem or "재료" in _stem:
                                _vols.append(1)
                                _kws.extend(["기계재료", "열처리", "탄소강", "담금질", "상태도"])
                        if "기계요소" in _stem or "나사" in _stem or "기어" in _stem or "베어링" in _stem or _stem.startswith(("07", "15")):
                            _vols.append(6)
                            _kws.extend(["기계요소", "기계설계", "나사", "기어", "베어링", "축", "키"])
                        if "공작" in _stem or "끼워맞춤" in _stem or "측정" in _stem or _stem.startswith(("08", "16")):
                            _vols.append(2)
                            _kws.extend(["기계공작", "끼워맞춤", "측정기", "마이크로미터", "선반", "밀링"])
                        if "유압" in _stem or "공압" in _stem or "내연" in _stem or _stem.startswith("09"):
                            _vols.append(7)
                            _kws.extend(["유압", "공압", "내연기관", "밸브", "펌프"])
                        if "진동" in _stem or "제어" in _stem or _stem.startswith("10"):
                            _vols.append(6)
                            _kws.extend(["진동", "자동제어", "공진"])
                        if "냉동" in _stem or "열전달" in _stem or _stem.startswith("11"):
                            _vols.append(4)
                            _kws.extend(["냉동", "열전달", "성적계수"])
                        if _stem.startswith("01"):
                            _vols = [1, 2, 3, 4, 5, 6, 7]
                            _kws.extend(["기계", "공식", "핵심"])
                    _title = re.sub(r'^\d+[a-zA-Z]?_', '', _stem).replace('_', ' ')
                    # 261219-GM10 study_diag: SVG 안 제목·분류를 목록에 반영
                    if _stem.startswith("study_diag_"):
                        try:
                            _svg = _p.read_text(encoding="utf-8", errors="ignore")
                            _texts = [re.sub(r"<[^>]+>", "", t).strip() for t in re.findall(r"<text[^>]*>(.*?)</text>", _svg, re.S)]
                            if len(_texts) >= 3:
                                _title = _texts[2].replace("&amp;", "&")
                                _kws.extend([_texts[0], _title])
                            if _stem.startswith("study_diag_12_") and _stem[-2:] in ("09", "10"):
                                _subj = "law"; _kws.extend(["법령", "철도안전법", "비상"])
                            elif _stem.startswith("study_diag_12_"):
                                _subj = "ncs"; _kws.extend(["NCS", "수리", "문제해결"])
                            else:
                                _subj = "machine"
                        except Exception:
                            pass
                    _wave = {}
                    try:
                        import json as _sd_json
                        _wf = _sd_Path(__file__).resolve().parent.parent / "data" / "study_diagram_wave_index.json"
                        _wave = {x["file"]: x for x in _sd_json.loads(_wf.read_text(encoding="utf-8")).get("items", [])}
                    except Exception:
                        _wave = {}
                    _w = _wave.get(_bn)
                    if _w:
                        _subj = _w["subject"]; _title = _w["title"]; _kws = list(dict.fromkeys(_kws + _w.get("keywords", [])))
                    _items.append({
                        "file": _bn,
                        "url": "/api/study/diagrams/" + _sd_up.quote(_bn),
                        "title": _title,
                        "ext": _p.suffix.lower().lstrip("."),
                        "subject": _subj,
                        "vols": sorted(set(_vols)),
                        "keywords": list(dict.fromkeys(_kws)), "domain": (_w or {}).get("domain", ""), "unit_target": (_w or {}).get("unit_target", ""), "unverified": (_w or {}).get("unverified", ""),
                    })
            self._send_json({"ok": True, "count": len(_items), "items": _items})
            return True
        if path == "/api/study/field-quiz":
            # 261219-919: 2호선 비상 6종 → 1일 1실무 퀴즈 (0원, data/study_field_quiz.json)
            import json as _fq_json
            import hashlib as _fq_hash
            from pathlib import Path as _fq_Path
            _dash = _fq_Path(__file__).resolve().parent.parent
            _p = _dash / "data" / "study_field_quiz.json"
            if not _p.is_file():
                self._send_json({"ok": False, "error": "study_field_quiz.json 없음"}, 404)
                return True
            try:
                _d = _fq_json.loads(_p.read_text(encoding="utf-8"))
            except Exception as _exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "field_quiz_read_failed: %s" % str(_exc)[:120]}, 500)
                return True
            _items = _d.get("items") or []
            _date = (query.get("date") or [""])[0].strip()
            if not _date:
                try:
                    from zoneinfo import ZoneInfo as _Z
                    import datetime as _dt
                    _date = _dt.datetime.now(_Z("Asia/Seoul")).date().isoformat()
                except Exception:
                    import datetime as _dt
                    _date = (_dt.datetime.utcnow() + _dt.timedelta(hours=9)).date().isoformat()
            _it = None
            if _items:
                _h = int(_fq_hash.md5(("study-field:" + _date).encode("utf-8")).hexdigest()[:8], 16)
                _it = _items[_h % len(_items)]
            self._send_json({"ok": True, "date": _date, "count": len(_items),
                             "subject": "field", "item": _it})
            return True
        if path == "/api/study/today10":
            # AA038 오늘의 10문제 (study_weak_plan.py today10 → dashboard/data/study_today10.json)
            import json as _t10_json
            from pathlib import Path as _t10_Path
            _p = _t10_Path(__file__).resolve().parent.parent / "data" / "study_today10.json"
            if not _p.is_file():
                self._send_json({"ok": False, "error": "study_today10.json 없음"}, 404)
                return True
            try:
                import os as _os
                _d = _t10_json.loads(_p.read_text(encoding="utf-8"))
                # 261221-STUDY-PACE-WEIGHT: STUDY_LOOP_V1=0 즉시 OFF 표시(가중치 소비만 끔, 수집 보존)
                if isinstance(_d, dict):
                    _d["pace_switch"] = "STUDY_LOOP_V1=" + ("0" if _os.environ.get("STUDY_LOOP_V1", "1") == "0" else "1")
                self._send_json(_d)
            except Exception as _exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "today10_read_failed: %s" % str(_exc)[:120]}, 500)
            return True

        # --- 공부방 집중 사운드(빗소리·클래식·내 음악·YouTube) ---
            return True
        if path.startswith("/api/study/audio/"):
            try:
                import study_audio_api as _study_audio_api
                _study_audio_api.ensure_dirs()
                return _study_audio_api.handle_get(self, path, query)
            except Exception as _exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "audio_unavailable: %s" % str(_exc)[:120]}, 503)
                return True
        if path == "/api/study-planner":
            self.serve_planner_get()
            return True
        return False
