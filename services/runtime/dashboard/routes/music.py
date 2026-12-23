"""음악 앱(MuseWave) 라우트: /music-app·스테이징·mw-*.js·manifest·아이콘·sw·차트·AI.

261212-59(server.py 라우터 분리): server.py 의 do_GET/do_POST 디스패치에서 옮겨 온 도메인 라우터.
본문은 원본 줄을 그대로 옮겼고, 아래만 기계적으로 바꿨다.
  bare `return` -> `return True`,  `super().do_GET()` -> `return self._fallback_get()`
  처리했으면 True, 아니면 False 를 돌려준다.
이 모듈이 쓰는 server 전역 이름은 server.py 하단에서 주입한다(_INJECT).
"""
import threading as _mhist_threading
from datetime import datetime as _mhist_dt, timezone as _mhist_tz, timedelta as _mhist_td
from pathlib import Path as _mhist_Path

_MUSIC_HIST_LOCK = _mhist_threading.Lock()
# 261217-68: 51초 걸리는 적중률 재계산을 요청 응답에서 떼어 낸다.
_ACCURACY_LOCK = _mhist_threading.Lock()
_ACCURACY_JOB = {"running": False}
# 261213-140 후속: 벅스 차트 낮 재받기. 새로 받아오는 중에는 한 번만 받아요.
_BUGS_CHART_LOCK = _mhist_threading.Lock()
_MUSIC_HIST_FILE = _mhist_Path("/mnt/nas_10tb/hermes/99_시스템_운영_백업/musewave/music_play_history.json")
_KST = _mhist_tz(_mhist_td(hours=9))

def _music_hist_file_for_uid(uid=""):
    import re as _re
    u = _re.sub(r"[^a-zA-Z0-9_-]", "", str(uid or ""))[:48]
    if not u or u in ("default", "jiwoo", "admin"):
        return _MUSIC_HIST_FILE
    return _MUSIC_HIST_FILE.parent / "history_by_uid" / (u + ".json")

def _music_hist_load(uid=""):
    f = _music_hist_file_for_uid(uid)
    if not f.is_file():
        return {"items": []}
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("items"), list):
            return d
    except Exception:
        pass
    return {"items": []}

def _music_hist_save(data, uid=""):
    f = _music_hist_file_for_uid(uid)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(f)

def _music_hist_summary(items):
    by_track = {}
    by_hour = {h: {"hour": h, "count": 0, "total_sec": 0} for h in range(24)}
    for it in items:
        tid = str(it.get("id") or "").strip()
        if not tid:
            continue
        sec = int(float(it.get("listened_sec") or 0))
        st = str(it.get("started_at") or "")
        t = by_track.get(tid)
        if not t:
            by_track[tid] = {
                "id": tid,
                "title": str(it.get("title") or tid),
                "artist": str(it.get("artist") or ""),
                "plays": 1,
                "total_sec": sec,
                "last_played": st,
            }
        else:
            t["plays"] += 1
            t["total_sec"] += sec
            if it.get("title"):
                t["title"] = str(it.get("title"))
            if it.get("artist"):
                t["artist"] = str(it.get("artist"))
            if st > t["last_played"]:
                t["last_played"] = st
        try:
            dt = _mhist_dt.fromisoformat(st.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=_KST)
            else:
                dt = dt.astimezone(_KST)
            h = dt.hour
            by_hour[h]["count"] += 1
            by_hour[h]["total_sec"] += sec
        except Exception:
            pass
    top_tracks = sorted(by_track.values(), key=lambda x: (x["plays"], x["total_sec"], x["last_played"]), reverse=True)[:10]
    top_hours = sorted([v for v in by_hour.values() if v["count"] > 0], key=lambda x: (x["count"], x["total_sec"]), reverse=True)[:5]
    recent = sorted(items, key=lambda x: str(x.get("started_at") or ""), reverse=True)[:30]
    return {
        "ok": True,
        "total": len(items),
        "top_tracks": top_tracks,
        "top_hours": top_hours,
        "by_hour": list(by_hour.values()),
        "recent": recent,
    }

class MusicRoutes:
    def route_music_post_post(self, post_path, query=None):
        if self.route_aptech_post(post_path, query):
            return True
        # --- 261212-197: 지우님 대화 끼어들기. 이 라우터는 server.py 화이트리스트 검사보다
        # 먼저 불리므로, 새 POST 경로를 server.py 수정 없이 여기서 collab 라우터로 넘긴다.
        if post_path in {"/api/agent-chat", "/api/collab/chat", "/api/direct-instruct"} or post_path == "/api/jiwoo-command":
            if post_path == "/api/jiwoo-command":
                from routes import jiwoo_command as _jc
                return _jc.serve_post(self)
            return self.route_collab_post_post(post_path, query)
        # 근무표 앱: 교번계획 엑셀 업로드
        if post_path in ("/shift-app/api/upload", "/shift-app/api/mate-ov", "/shift-app/api/user"):
            return self.route_shift_post_upload(post_path, query)
        if post_path == "/api/music/history":
            try:
                _len = int(self.headers.get("Content-Length", "0") or "0")
                if not 0 < _len <= 64_000:
                    raise ValueError("요청 크기를 확인해 주세요.")
                _body = json.loads(self.rfile.read(_len).decode("utf-8"))
                if not isinstance(_body, dict):
                    raise ValueError("요청 형식을 확인해 주세요.")
                tid = str(_body.get("id") or "").strip()
                if not tid:
                    raise ValueError("곡 id가 필요합니다.")
                sec = max(0, int(float(_body.get("listened_sec") or 0)))
                started_at = str(_body.get("started_at") or _mhist_dt.now(_KST).isoformat(timespec="seconds")).strip()
                uid = str(_body.get("uid") or (query or {}).get("uid", [""])[0] if isinstance(query, dict) else _body.get("uid") or "").strip()
                title = str(_body.get("title") or "").strip()[:160]
                artist = str(_body.get("artist") or "").strip()[:120]
                with _MUSIC_HIST_LOCK:
                    data = _music_hist_load(uid)
                    items = data["items"]
                    updated = False
                    for it in reversed(items[-50:]):
                        if it.get("id") == tid and it.get("started_at") == started_at:
                            it["listened_sec"] = max(int(it.get("listened_sec") or 0), sec)
                            if title:
                                it["title"] = title
                            if artist:
                                it["artist"] = artist
                            it["updated_at"] = _mhist_dt.now(_KST).isoformat(timespec="seconds")
                            updated = True
                            break
                    if not updated:
                        items.append({
                            "id": tid,
                            "title": title or tid,
                            "artist": artist,
                            "started_at": started_at,
                            "listened_sec": sec,
                            "updated_at": _mhist_dt.now(_KST).isoformat(timespec="seconds"),
                        })
                        if len(items) > 5000:
                            data["items"] = items[-5000:]
                    data["updated_at"] = _mhist_dt.now(_KST).isoformat(timespec="seconds")
                    _music_hist_save(data, uid)
                    total_cnt = len(data["items"])
                self._send_json({"ok": True, "total": total_cnt, "updated": updated})
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, 400)
            except Exception as exc:
                self._send_json({"ok": False, "error": "기록 저장 실패: %s" % str(exc)[:120]}, 500)
            return True
        if post_path == "/music-app/api/audio/delete":
            import study_audio_api as _study_audio_api
            _study_audio_api.ensure_dirs()
            _q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            return _study_audio_api.handle_post(self, "/api/study/audio/delete", _q)
        if post_path == "/music-app/api/report":
            try:
                _len = int(self.headers.get("Content-Length", "0") or "0")
                _bj = json.loads(self.rfile.read(_len).decode("utf-8")) if 0 < _len <= 32_000 else {}
                import re as _re
                tid = str(_bj.get("track_id") or _bj.get("id") or "unknown").strip()[:80]
                title = str(_bj.get("title") or tid).strip()[:120]
                artist = str(_bj.get("artist") or "").strip()[:80]
                reason = str(_bj.get("reason") or "기타 이상").strip()[:40]
                note = str(_bj.get("note") or "").strip()[:300]
                uid = str(_bj.get("uid") or "anon").strip()[:48]
                yt_id = str(_bj.get("youtube_id") or _bj.get("videoId") or _bj.get("video_id") or "").strip()[:40]
                if not yt_id and tid.startswith("yt:"):
                    yt_id = tid[3:43]
                safe_tid = _re.sub(r"[^a-zA-Z0-9_-]", "", tid)[:32] or "trk"
                safe_rsn = _re.sub(r"[^a-zA-Z0-9가-힣_-]", "", reason)[:16] or "etc"
                prop_dir = _mhist_Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐/제안함")
                prop_dir.mkdir(parents=True, exist_ok=True)
                fp = prop_dir / f"music_report_{safe_tid}_{safe_rsn}.md"
                dup = fp.exists()
                now_s = _mhist_dt.now(_KST).isoformat(timespec="seconds")
                count = 1
                if not dup:
                    fp.write_text(
                        f"---\ntitle: \"[MuseWave 신고] {title} - {reason}\"\nsource: musewave_user_report\n"
                        f"track_id: \"{tid}\"\nyoutube_id: \"{yt_id}\"\n"
                        f"report_count: 1\nreporters: \"{uid}\"\ncreated_at: {now_s}\n---\n\n"
                        f"- **곡명**: {title} ({artist})\n- **track_id**: `{tid}`\n"
                        f"- **유튜브ID**: `{yt_id or '(없음)'}`\n- **신고 유형**: {reason}\n"
                        f"- **메모**: {note or '(없음)'}\n- **신고 기기**: `{uid}`\n",
                        encoding="utf-8"
                    )
                else:
                    try:
                        _old = fp.read_text(encoding="utf-8")
                        _cm = _re.search(r"^report_count:\s*(\d+)", _old, _re.M)
                        count = int(_cm.group(1)) if _cm else 1
                        _rm = _re.search(r'^reporters:\s*"([^"]*)"', _old, _re.M)
                        _reps = [x for x in (_rm.group(1).split(",") if _rm else []) if x]
                        if uid and uid not in _reps:
                            _reps.append(uid)
                            count += 1
                            _new = _re.sub(r"^report_count:\s*\d+", f"report_count: {count}", _old, flags=_re.M)
                            _new = _re.sub(r'^reporters:\s*"[^"]*"', f'reporters: "{",".join(_reps)}"', _new, flags=_re.M)
                            fp.write_text(_new, encoding="utf-8")
                    except Exception:
                        pass
                promoted = False
                is_broken = ("음원 이상" in reason or "다른 곡" in reason or "깨짐" in reason)
                if is_broken or count >= 2:
                    wait_dir = _mhist_Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐/대기")
                    wait_dir.mkdir(parents=True, exist_ok=True)
                    ticket_fp = wait_dir / f"auto_mw_report_{safe_tid}_{safe_rsn}.md"
                    if not ticket_fp.exists():
                        ticket_fp.write_text(
                            f"---\nid: \"mw-rpt-{safe_tid[:12]}-{safe_rsn[:6]}\"\n"
                            f"title: \"[MuseWave 이상신고] {title} - {reason}\"\n"
                            f"status: \"대기\"\nproject: \"음악앱\"\nsource: \"musewave_user_report\"\n"
                            f"priority: 2\nready: true\ntier: \"light\"\nstage: \"실행\"\n"
                            f"target_file: \"music.html\"\ncreated: \"{now_s}\"\n---\n\n"
                            f"- **곡명**: {title} ({artist})\n- **track_id**: `{tid}`\n"
                            f"- **유튜브ID**: `{yt_id or '(없음)'}`\n- **신고 유형**: {reason}\n"
                            f"- **누적 횟수**: {count}회\n- **메모**: {note or '(없음)'}\n- **신고 기기**: `{uid}`\n",
                            encoding="utf-8"
                        )
                        promoted = True
                self._send_json({"ok": True, "dup": dup, "promoted": promoted})
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)[:120]}, 500)
            return True
        if post_path == "/music-app/api/audio/lyrics-report":
            import study_audio_api as _study_audio_api
            _study_audio_api.ensure_dirs()
            _q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            return _study_audio_api.handle_post(self, "/api/study/audio/lyrics-report", _q)
        if post_path == "/music-app/api/audio/yt-save":
            import study_audio_api as _study_audio_api
            _study_audio_api.ensure_dirs()
            _q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            _len = int(self.headers.get("Content-Length", "0") or "0")
            _body = self.rfile.read(_len) if _len > 0 else b""
            try:
                _bj = json.loads(_body.decode("utf-8")) if _body else {}
            except Exception:
                _bj = {}
            _vid = _bj.get("videoId") or _bj.get("id") or (_q.get("id") or [""])[0]
            return _study_audio_api.handle_get(self, "/api/study/audio/yt-save?id=" + urllib.parse.quote(_vid), _q)
        if post_path == "/music-app/api/audio/my-artists":
            import study_audio_api as _study_audio_api
            _study_audio_api.ensure_dirs()
            _q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            return _study_audio_api.handle_post(self, "/api/study/audio/my-artists", _q)
        if post_path == "/music-app/api/ai":
            try:
                _len = int(self.headers.get("Content-Length", "0") or "0")
                if not 0 < _len <= 200_000:
                    raise ValueError("요청 크기를 확인해 주세요.")
                _body = json.loads(self.rfile.read(_len).decode("utf-8"))
                if not isinstance(_body, dict):
                    raise ValueError("요청 형식을 확인해 주세요.")
                self._send_json(_music_ai_ask(_body.get("prompt"), _body.get("mode") or "auto",
                                              _body.get("max_tokens") or 800))
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, 400)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "AI 응답을 받지 못했어요: %s" % str(exc)[:100]}, 503)
            return True
        # --- 261212-89: 내 음악 데이터(재생목록·좋아요) NAS 백업/복원 ---
        if post_path == "/music-app/api/backup/save":
            try:
                _len = int(self.headers.get("Content-Length", "0") or "0")
                if not 0 < _len <= 8 * 1024 * 1024:
                    raise ValueError("요청 크기를 확인해 주세요.")
                _body = json.loads(self.rfile.read(_len).decode("utf-8"))
                import music_playlist_backup as _mpb
                _who = (_body.get("who") or "default") if isinstance(_body, dict) else "default"
                _res = _mpb.save(_body, _who)
                self._send_json(_res)
            except Exception as exc:  # noqa: BLE001
                # 261213-108: 담을 게 없어 걸러진 경우는 '오류'가 아니라 '건너뜀'.
                # 자동 백업이 빈 상태에서 돌면 브라우저 콘솔에 400 이 찍혀 화면검수가
                # 실패로 잡혔다. 실제 실패(용량 초과·쓰기 불가)만 400 으로 남긴다.
                if "백업할 내 데이터가 없" in str(exc):
                    self._send_json({"ok": True, "skipped_empty": True,
                                     "counts": {"keys": 0}})
                elif isinstance(exc, ValueError):
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                else:
                    self._send_json({"ok": False,
                                     "error": "백업하지 못했어요: %s" % str(exc)[:140]}, 400)
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, 400)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "백업하지 못했어요: %s" % str(exc)[:140]}, 400)
            return True
        # --- 261212-116: 가용 현금 저장 후 래더 재생성 (allowed_paths 검사 전에 처리) ---
        # --- 261212-113: 역발상 지표 재계산 ---
        if post_path == "/api/investment/contrarian-index/refresh":
            try:
                _len = int(self.headers.get("Content-Length", "0") or "0")
                _body = json.loads(self.rfile.read(_len).decode("utf-8")) if _len > 0 else {}
                _raw_days = (_body or {}).get("days")
                if _raw_days is None:
                    _raw_days = 7
                _days = int(_raw_days)
                if _days < 1 or _days > 90:
                    raise ValueError("기간은 1~90일 사이로 넣어 주세요")
                import sys as _sys
                from pathlib import Path as _P
                _sys.path.insert(0, str(_P.home() / ".hermes" / "scripts" / "investment"))
                import tg_contrarian_index as _ci
                _payload = _ci.build(_days)
                _path = _ci.save(_payload)
                self._send_json({"ok": True, "saved": str(_path), "score": _payload.get("score"),
                                 "zone": _payload.get("zone"),
                                 "used": _payload.get("used_components"),
                                 "missing": _payload.get("missing_components")})
            except (ValueError, TypeError) as exc:
                self._send_json({"ok": False, "error": str(exc)[:140]}, 400)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "재계산 실패: %s" % str(exc)[:160]}, 400)
            return True
        # --- 261212-111: 채널 적중률 재계산 (261217-68: 뒤에서 돌리고 바로 응답) ---
        if post_path == "/api/investment/channel-accuracy/refresh":
            try:
                global _ACCURACY_JOB
                _len = int(self.headers.get("Content-Length", "0") or "0")
                _body = json.loads(self.rfile.read(_len).decode("utf-8")) if _len > 0 else {}
                _days = int((_body or {}).get("days") or 120)
                if _days < 7 or _days > 730:
                    raise ValueError("기간은 7~730일 사이로 넣어 주세요")
                with _ACCURACY_LOCK:
                    if _ACCURACY_JOB.get("running"):
                        self._send_json({"ok": True, "started": False, "running": True,
                                         "started_at": _ACCURACY_JOB.get("started_at"),
                                         "message": "이미 다시 계산 중이에요."})
                        return True
                    _ACCURACY_JOB = {"running": True, "days": _days,
                                     "started_at": _mhist_dt.now(_KST).isoformat(timespec="seconds")}

                def _run_accuracy(_d):
                    global _ACCURACY_JOB
                    try:
                        import sys as _sys2
                        from pathlib import Path as _P2
                        _sys2.path.insert(0, str(_P2.home() / ".hermes" / "scripts" / "investment"))
                        import tg_accuracy_db as _acc2
                        _payload = _acc2.build(_d)
                        _acc2.save(_payload)
                        with _ACCURACY_LOCK:
                            _ACCURACY_JOB = {"running": False, "days": _d,
                                             "started_at": _ACCURACY_JOB.get("started_at"),
                                             "finished_at": _mhist_dt.now(_KST).isoformat(timespec="seconds"),
                                             "records": len(_payload.get("records", [])),
                                             "generated_at": _payload.get("generated_at"), "error": None}
                    except Exception as exc:  # noqa: BLE001
                        with _ACCURACY_LOCK:
                            _ACCURACY_JOB = {"running": False, "days": _d,
                                             "finished_at": _mhist_dt.now(_KST).isoformat(timespec="seconds"),
                                             "error": str(exc)[:160]}

                _mhist_threading.Thread(target=_run_accuracy, args=(_days,), daemon=True).start()
                self._send_json({"ok": True, "started": True, "running": True, "days": _days,
                                 "message": "뒤에서 다시 계산을 시작했어요. 끝나면 화면을 새로 고칩니다."})
            except (ValueError, TypeError) as exc:
                self._send_json({"ok": False, "error": str(exc)[:140]}, 400)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "재계산 실패: %s" % str(exc)[:160]}, 400)
            return True
        # --- 261212-120: 매매 판단 근거 스냅샷 캡처 ---
        if post_path == "/api/investment/decision-snapshot/capture":
            try:
                import json as _json
                _len = int(self.headers.get("Content-Length", "0") or "0")
                _body = _json.loads(self.rfile.read(_len).decode("utf-8")) if _len > 0 else {}
                if not isinstance(_body, dict):
                    raise ValueError("요청 형식을 확인해 주세요.")
                _syms = _body.get("symbols") or []
                if isinstance(_syms, str):
                    _syms = [s.strip() for s in _syms.split(",") if s.strip()]
                _syms = [str(s).strip().upper() for s in _syms if str(s).strip()][:12]
                _note = str(_body.get("note") or "")[:400]
                import sys as _sys
                from pathlib import Path as _P
                _sys.path.insert(0, str(_P.home() / ".hermes" / "scripts" / "investment"))
                import tg_decision_snapshot as _ds
                _snap = _ds.build(_syms, _note, "dashboard")
                _pj, _pm = _ds.save(_snap)
                self._send_json({"ok": True, "id": _snap["id"], "summary": _snap["summary"],
                                 "captured_at": _snap["captured_at"], "missing": _snap["missing"],
                                 "saved": str(_pj), "md": str(_pm)})
            except (ValueError, TypeError) as exc:
                self._send_json({"ok": False, "error": str(exc)[:140]}, 400)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "스냅샷을 남기지 못했어요: %s" % str(exc)[:160]}, 400)
            return True
        if post_path == "/api/investment/cash-ladder/set":
            try:
                _len = int(self.headers.get("Content-Length", "0") or "0")
                _body = json.loads(self.rfile.read(_len).decode("utf-8")) if _len > 0 else {}
                import inv_cash_ladder as _icl
                import datetime as _dtm
                _cash = float((_body or {}).get("cash"))
                if _cash < 0:
                    raise ValueError("현금은 0 이상이어야 해요")
                _st = _icl._read_json(_icl.STATE, {}) or {}
                _st["cash"] = _cash
                _st["updated_at"] = _dtm.datetime.now(_icl.KST).isoformat()
                _icl._write_json(_icl.STATE, _st)
                self._send_json(_icl.build(_cash, "cash_ladder_state.json"))
            except (ValueError, TypeError) as exc:
                self._send_json({"ok": False, "error": str(exc)[:140]}, 400)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "저장하지 못했어요: %s" % str(exc)[:140]}, 400)
            return True
        if post_path == "/music-app/api/backup/restore":
            try:
                _len = int(self.headers.get("Content-Length", "0") or "0")
                _body = json.loads(self.rfile.read(_len).decode("utf-8")) if _len > 0 else {}
                if not isinstance(_body, dict):
                    raise ValueError("요청 형식을 확인해 주세요.")
                import music_playlist_backup as _mpb
                _res = _mpb.restore(_body.get("who") or "default", _body.get("backupId") or "")
                self._send_json(_res)
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, 400)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "복원하지 못했어요: %s" % str(exc)[:140]}, 400)
            return True
        # --- 261213: 뮤직앱 관리자 비밀번호 서버 확인 ---
        if post_path == "/music-app/api/admin/login":
            import study_audio_api as _study_audio_api
            _study_audio_api._mw_admin_handle_login(self)
            return True
        if post_path == "/music-app/api/admin/logout":
            import study_audio_api as _study_audio_api
            _study_audio_api._mw_admin_handle_logout(self)
            return True
        return False


    # ---------------------------------------------------------------- 261212-216
    # 앱테크 기록 서버 저장(NAS). 브라우저 localStorage 만 쓰던 출석·수익을 NAS 에 남긴다.
    def route_aptech_get(self, path, query=None):
        if path in ("/aptech/api/state", "/aptech-app/api/state"):
            who = ((query or {}).get("who") or ["jiwoo"])[0]
            try:
                import aptech_store as _as
                self._send_json(_as.load(who))
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": str(exc)[:140]}, 500)
            return True
        if path in ("/aptech/api/checkin-status", "/aptech-app/api/checkin-status"):
            # 261217-118: 앱테크 '모두 출첵' 요청이 실행팀에서 어디까지 갔는지(접수됨/실행중/완료).
            who = ((query or {}).get("who") or ["jiwoo"])[0]
            ticket = ((query or {}).get("ticket") or [""])[0]
            try:
                import aptech_checkin as _ac
                self._send_json(_ac.status(who, ticket=ticket))
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": str(exc)[:140]}, 500)
            return True
        if path in ("/aptech/api/summary", "/aptech-app/api/summary"):
            who = ((query or {}).get("who") or ["jiwoo"])[0]
            try:
                import aptech_store as _as
                self._send_json(_as.summary(who))
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": str(exc)[:140]}, 500)
            return True
        return False

    def route_aptech_post(self, post_path, query=None):
        if post_path in ("/aptech/api/checkin-request", "/aptech-app/api/checkin-request"):
            # 261217-118: '실행팀에 맡기기' — 사이트를 여는 대신 작업판에 출첵 실행 티켓을 만든다.
            #  무토큰 원칙: 접수만 스크립트가, 실제 출첵은 실행팀(키링·피클)이 한다.
            #  로그인 정보는 받지도 남기지도 않는다(기존 세션 사용).
            _o = urllib.parse.urlparse(self.headers.get("Origin", "") or "")
            if _o.netloc and _o.netloc != self.headers.get("Host"):
                self._send_json({"ok": False, "error": "same-origin only"}, 403)
                return True
            try:
                _authed = bool(self._app_unlock_ok() or self._dash_auth_session_ok())
            except Exception:
                _authed = False
            if not _authed:
                self._send_json({"ok": False, "error": "auth_required"}, 401)
                return True
            try:
                _len = int(self.headers.get("Content-Length", "0") or "0")
                if not 0 < _len <= 200_000:
                    raise ValueError("요청 크기를 확인해 주세요.")
                _body = json.loads(self.rfile.read(_len).decode("utf-8"))
                if not isinstance(_body, dict):
                    raise ValueError("요청 형식을 확인해 주세요.")
                import aptech_checkin as _ac
                res = _ac.submit(_body.get("who"), _body.get("items"))
                self._send_json(res)
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, 400)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "접수하지 못했어요: %s" % str(exc)[:140]}, 500)
            return True
        if post_path in ("/aptech/api/save", "/aptech-app/api/save"):
            # aptech same-origin 확인 (다른 사이트가 남의 기록을 덮어쓰지 못하게)
            _o = urllib.parse.urlparse(self.headers.get("Origin", "") or "")
            if _o.netloc and _o.netloc != self.headers.get("Host"):
                self._send_json({"ok": False, "error": "same-origin only"}, 403)
                return True
            try:
                _len = int(self.headers.get("Content-Length", "0") or "0")
                if not 0 < _len <= 2_000_000:
                    raise ValueError("요청 크기를 확인해 주세요.")
                _body = json.loads(self.rfile.read(_len).decode("utf-8"))
                if not isinstance(_body, dict):
                    raise ValueError("요청 형식을 확인해 주세요.")
                import aptech_store as _as
                res = _as.save(_body.get("who"), _body.get("state"),
                               client_updated_at=_body.get("updated_at"))
                self._send_json(res)
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, 400)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "저장하지 못했어요: %s" % str(exc)[:140]}, 500)
            return True
        return False

    # 261213-06: /music-app/api/chart?src=bugs 지원.
    # server.py 의 _serve_music_chart 는 멜론 기록/벅스 자동 선택만 하고 src 값은 안 봐요.
    # server.py 가 444(읽기 전용)라 고칠 수 없어서, 이 라우터에서 src 가 붙은 요청만 먼저 받아 처리한다.
    _CHART_SRC_HANDLED = ("bugs",)

    # 261213-140: 차트 날짜 신선도 자동 확인. data/chart_freshness.json을 읽어요.
    # 파일이 없거나 1시간 넘게 지났으면 검사를 다시 돌려요.
    def _serve_chart_freshness(self):
        try:
            import sys as _sys
            import json as _json
            import time as _time
            _scripts = "/home/fred9303/.hermes/scripts"
            if _scripts not in _sys.path:
                _sys.path.insert(0, _scripts)
            import chart_freshness_check as _cfc
            fresh_path = _cfc.OUT
            need = True
            try:
                if fresh_path.exists() and (_time.time() - fresh_path.stat().st_mtime) < 3600:
                    need = False
            except Exception:
                need = True
            if need:
                try:
                    _cfc.main()
                except Exception:
                    pass
            data = _json.loads(fresh_path.read_text(encoding="utf-8"))
            self._send_json(data)
        except Exception as exc:  # noqa: BLE001
            self._send_json({"ok": False, "error": "신선도 확인이 안 돼요: %s" % str(exc)[:120]}, 500)

    # ---- 261217-DB02: Redis 캐시·SQLite FTS5 검색 ----
    _MUSIC_RD = None

    @classmethod
    def _music_redis(cls):
        if cls._MUSIC_RD is False:
            return None
        try:
            import redis
            if cls._MUSIC_RD is None:
                cls._MUSIC_RD = redis.Redis(host="127.0.0.1", port=6379,
                                            socket_connect_timeout=0.3, socket_timeout=0.4,
                                            decode_responses=False)
            return cls._MUSIC_RD
        except Exception:
            cls._MUSIC_RD = False
            return None

    def _serve_music_chart_cached(self, query):
        """날짜별 차트 저장본을 Redis 에서 먼저 내려준다. 저장본이 없으면 False(원래 경로)."""
        try:
            raw = (query.get("date", [""])[0] or "").strip()
        except Exception:
            raw = ""
        today = datetime.now(ZoneInfo("Asia/Seoul")).date()
        if not raw:
            raw = today.strftime("%Y%m%d")
        raw = re.sub(r"[^0-9]", "", raw)
        if not re.fullmatch(r"\d{8}", raw):
            return False
        try:
            d = datetime.strptime(raw, "%Y%m%d").date()
        except Exception:
            return False
        if d > today or d < datetime(2006, 10, 1).date():
            return False
        f = DASHBOARD_DIR / "data" / ("music_chart_%s.json" % raw)
        if not f.is_file() or f.stat().st_size == 0:
            return False
        rc = self._music_redis()
        key = "music:chart:%s:v1" % raw
        if rc is not None:
            try:
                got = rc.get(key)
                if got:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("X-Cache", "REDIS-HIT")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("Content-Length", str(len(got)))
                    self.end_headers()
                    self.wfile.write(got)
                    return True
            except Exception:
                pass
        data = f.read_bytes()
        if rc is not None:
            try:
                rc.setex(key, 300, data)
            except Exception:
                pass
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("X-Cache", "REDIS-MISS")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
        return True

    def _serve_music_search(self, query):
        """SQLite FTS5 곡·가사 검색 (/music-app/api/search?q=&limit=)."""
        import sqlite3 as _sq
        import time as _time
        t0 = _time.time()
        q = (query.get("q", [""])[0] or "").strip()
        if not q:
            # 261218-9938: 검색어 없으면 빈 결과 200 (상태 확인 겸용)
            self._send_json({"ok": True, "q": "", "count": 0, "ms": 0, "items": []})
            return
        try:
            lim = int((query.get("limit", ["20"])[0] or "20"))
        except Exception:
            lim = 20
        lim = max(1, min(lim, 50))
        db = DASHBOARD_DIR / "music_search.db"
        if not db.is_file():
            self._send_json({"ok": False, "error": "검색 색인이 아직 없어요"}, 503)
            return
        toks = [t.replace('"', '') for t in q.split() if t.replace('"', '')]
        if not toks:
            self._send_json({"ok": False, "error": "검색어가 비었어요"}, 400)
            return
        match = " ".join('"%s"' % t for t in toks)
        try:
            conn = _sq.connect("file:%s?mode=ro" % db, uri=True)
            cur = conn.execute(
                "SELECT id, title, artist, album, (length(lyrics)>0) AS has_lyrics, "
                "snippet(songs, 4, '', '', '…', 12) AS snip "
                "FROM songs WHERE songs MATCH ? ORDER BY rank LIMIT ?", (match, lim))
            rows = cur.fetchall()
            conn.close()
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)[:120]}, 500)
            return
        items = [{"id": r[0], "title": r[1], "artist": r[2], "album": r[3],
                  "has_lyrics": bool(r[4]), "snippet": r[5]} for r in rows]
        self._send_json({"ok": True, "q": q, "count": len(items),
                         "ms": round((_time.time() - t0) * 1000, 2), "items": items})

    def _serve_music_chart_src(self, query):
        """src=bugs 요청이면 벅스 일간 차트를 내려주고 True. 그 밖(멜론·빌보드·값 없음)이면 False."""
        try:
            src = (query.get("src", [""])[0] or "").strip().lower()
        except Exception:
            src = ""
        if src not in self._CHART_SRC_HANDLED:
            return False
        raw = ""
        try:
            raw = (query.get("date", [""])[0] or "").strip()
        except Exception:
            raw = ""
        today = datetime.now(ZoneInfo("Asia/Seoul")).date()
        if not raw:
            raw = today.strftime("%Y%m%d")
        raw = re.sub(r"[^0-9]", "", raw)
        if not re.fullmatch(r"\d{8}", raw):
            self._send_json({"ok": False, "error": "날짜 형식이 달라요 (YYYYMMDD)", "source": src}, 400)
            return True
        try:
            d = datetime.strptime(raw, "%Y%m%d").date()
        except Exception:
            self._send_json({"ok": False, "error": "없는 날짜예요", "source": src}, 400)
            return True
        if d > today or d < datetime(1976, 1, 1).date():
            self._send_json({"ok": False, "error": "날짜가 범위를 벗어났어요", "source": src}, 400)
            return True
        if d < datetime(2006, 10, 1).date():
            self._send_json({"ok": False, "error": "자료 없음", "code": "no_data",
                             "date": raw, "source": src}, 200)
            return True
        cache = DASHBOARD_DIR / "data" / ("music_chart_bugs_%s.json" % raw)
        # 261213-140 후속: 오늘 저장본이 있어도 낮에 벅스 차트가 바뀌면 다시 받아요.
        # 저장본이 3시간 안쪽이면 그대로 보여주고, 3시간 넘었거나 refresh=1이면
        # 벅스에서 직접 다시 받아와요. 새로 받아오기가 실패하면 저장본을 보여줘요.
        # 과거 날짜는 차트가 안 바뀌어서 저장본을 그대로 써요.
        cached = None
        cached_mtime = 0.0
        try:
            if cache.exists():
                _cd = json.loads(cache.read_text(encoding="utf-8"))
                if _cd.get("items"):
                    cached = _cd
                    cached_mtime = cache.stat().st_mtime
        except Exception:
            cached = None
        try:
            _force = (query.get("refresh", [""])[0] or "").strip() == "1"
        except Exception:
            _force = False
        if cached is not None and not _force:
            if d != today or (time.time() - cached_mtime) < 10800:  # 3시간
                cached["cached"] = True
                self._send_json(cached)
                return True
        # 새로 받아오는 중에는 한 번만 받아요. 다른 요청이 이미 받고 있으면 저장본을 바로 보여줘요.
        _have_lock = _BUGS_CHART_LOCK.acquire(blocking=False)
        try:
            if not _have_lock and cached is not None:
                cached["cached"] = True
                self._send_json(cached)
                return True
            items = []
            for _attempt in range(3):
                try:
                    items, _got = self._fetch_bugs_chart(raw)
                except Exception as _exc:
                    print("[chart] bugs src fetch error %s: %s" % (raw, _exc), flush=True)
                    items = []
                if len(items) >= 20:
                    break
                if _attempt < 2:
                    time.sleep(1)
            if len(items) < 20:
                if cached is not None:
                    cached["cached"] = True
                    cached["stale"] = True
                    self._send_json(cached)
                    return True
                self._send_json({"ok": False, "error": "차트 내용이 비었어요", "date": raw, "source": src}, 502)
                return True
            payload = {"ok": True, "date": raw, "source": src, "count": len(items), "items": items}
            try:
                cache.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass
            payload["refreshed"] = True
            self._send_json(payload)
            return True
        finally:
            if _have_lock:
                _BUGS_CHART_LOCK.release()


    def _serve_chart_trending(self, query):
        """261219-TREND1: 멜론+벅스 오늘/어제 비교 급상승. 개인 청취와 무관한 외부 차트 기준."""
        today = datetime.now(ZoneInfo("Asia/Seoul")).date()
        cache_f = DASHBOARD_DIR / "data" / "music_chart_trending.json"
        def _load(name):
            try:
                d = json.loads((DASHBOARD_DIR / "data" / name).read_text(encoding="utf-8"))
                return d.get("items") or []
            except Exception:
                return []
        def _key(it):
            a = re.sub(r"\(.*?\)", "", str(it.get("artist") or "")).strip().lower()
            return (str(it.get("title") or "").strip().lower(), a)
        merged = {}
        for src, label, fmt in (("melon", "멜론", "music_chart_%s.json"), ("bugs", "벅스", "music_chart_bugs_%s.json")):
            cur = _load(fmt % today.strftime("%Y%m%d"))
            prev = _load(fmt % (today - _mhist_td(days=1)).strftime("%Y%m%d"))
            if not cur:
                continue
            prev_rank = {_key(it): int(it.get("rank") or 999) for it in prev}
            for it in cur:
                rank = int(it.get("rank") or 999)
                old = prev_rank.get(_key(it))
                delta = (old - rank) if old else 0
                is_new = old is None and bool(prev)
                if delta <= 0 and not is_new:
                    continue
                score = delta + (15 if is_new else 0)
                k = _key(it)
                e = merged.get(k)
                if e is None:
                    e = {"id": "trend-" + src + "-" + str(rank), "title": it.get("title") or "",
                         "artist": it.get("artist") or "", "img": it.get("img") or "",
                         "thumb": it.get("img") or "", "rank": rank, "delta": delta,
                         "isNew": is_new, "score": 0, "sources": []}
                    merged[k] = e
                e["score"] += score
                e["delta"] = max(e["delta"], delta)
                e["isNew"] = e["isNew"] or is_new
                e["rank"] = min(e["rank"], rank)
                if label not in e["sources"]:
                    e["sources"].append(label)
        items = sorted(merged.values(), key=lambda x: (-x["score"], x["rank"]))[:10]
        for e in items:
            e["source"] = "·".join(e.pop("sources"))
        if items:
            payload = {"ok": True, "date": today.strftime("%Y%m%d"), "count": len(items), "items": items}
            try:
                cache_f.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass
            # 261219-SPEED2: 급상승 갱신 길에서 미리 만들기 시작 (새 타이머 없음)
            try:
                import threading as _th, urllib.request as _ur
                _url = "http://127.0.0.1:8082/music-app/api/audio/warmup-chart?date=" + today.strftime("%Y%m%d")
                _th.Thread(target=lambda: _ur.urlopen(_url, timeout=10).read(), daemon=True).start()
            except Exception:
                pass
            self._send_json(payload)
            return True
        try:
            old_payload = json.loads(cache_f.read_text(encoding="utf-8"))
            if old_payload.get("items"):
                old_payload["stale"] = True
                self._send_json(old_payload)
                return True
        except Exception:
            pass
        self._send_json({"ok": True, "date": today.strftime("%Y%m%d"), "count": 0, "items": []})
        return True

    def route_music_get_get(self, path, query=None):
        if self.route_aptech_get(path, query):
            return True
        if path == "/api/music/history":
            _uid = ""
            try:
                if isinstance(query, dict) and query.get("uid"):
                    _uid = str(query["uid"][0] if isinstance(query["uid"], list) else query["uid"])
            except Exception:
                pass
            if not _uid:
                try:
                    import music_backend_core as _mbc
                    _hdr = {}
                    try:
                        for k in ("X-MW-UID", "x-mw-uid"):
                            v = self.headers.get(k)
                            if v:
                                _hdr[k] = v
                    except Exception:
                        pass
                    _uid = _mbc.uid_from_headers(_hdr, "")
                except Exception:
                    pass
            with _MUSIC_HIST_LOCK:
                data = _music_hist_load(_uid)
            self._send_json(_music_hist_summary(data.get("items") or []))
            return True
        if path == "/music-app/api/intro-map":
            ip = DASHBOARD_DIR / "data" / "music_intro_map.json"
            if ip.is_file():
                self._send_json({"ok": True, "intros": json.loads(ip.read_text(encoding="utf-8"))})
            else:
                self._send_json({"ok": True, "intros": {}})
            return True
        # 261216-307: 시험 페이지 — staging 합본을 서빙한다. 라이브는 promote 로만 바뀐다.
        if path == "/music-app/test" or path == "/music-app/test/":
            p_t = _mhist_Path("/home/fred9303/work_staging/release/music.html")
            if not p_t.is_file():
                self.send_error(404, "music test bundle missing — run: release.py stage music")
                return True
            raw = p_t.read_bytes()
            self._send_compressed(raw, "text/html; charset=utf-8", cache_control="no-store")
            return True

        if path == "/music-app" or path == "/music-app/":
            p_m = DASHBOARD_DIR / "music.html"
            raw = p_m.read_bytes()
            # 261215-61: 734KB 첫 화면을 서버의 기존 압축 도우미(_send_compressed)로 보낸다.
            #   gzip/brotli + ETag(304) + Vary: Accept-Encoding 까지 그 도우미가 처리한다.
            self._send_compressed(raw, "text/html; charset=utf-8", cache_control="no-cache")
            return True
        # --- MuseWave staging: /music-staging (AP092: live 패치 전 테스트용) ---
            return True
        if path == "/music-staging" or path == "/music-staging/":
            p_s = DASHBOARD_DIR / "music_staging.html"
            if not p_s.is_file():
                self.send_error(404, "music-staging archived")
                return True
            raw = p_s.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return True
        # --- MuseWave v2: /music-app/mw-*.js|css 일반 길 (파일마다 일일이 적지 않는다) ---
        if path.startswith("/music-app/mw-") and (path.endswith(".js") or path.endswith(".css")):
            _name = path.rsplit("/", 1)[-1]
            if "/" in _name or "\\" in _name or ".." in _name:
                self.send_error(400)
                return True
            _f = DASHBOARD_DIR / _name
            if not _f.is_file():
                _f = DASHBOARD_DIR / "music_src" / "dist" / _name
            if not _f.is_file():
                self.send_error(404)
                return True
            raw = _f.read_bytes()
            _ctype = "text/css; charset=utf-8" if _name.endswith(".css") else "application/javascript; charset=utf-8"
            _hashed = bool(re.match(r"^mw-(?:app|style-base|style-ext)-[0-9a-f]{8}\.(?:js|css)$", _name))
            _cc = "public, max-age=31536000, immutable" if _hashed else "no-cache"
            self._send_compressed(raw, _ctype, cache_control=_cc)
            return True
        # --- MuseWave v2 staging: /music-app/v2/ (합치기·테스트용) ---
            return True
        if path == "/music-app/v2" or path == "/music-app/v2/":
            raw = (STAGING_MW_DIR / "music.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return True
        if path.startswith("/music-app/v2/mw-") and path.endswith(".js"):
            _name = path.rsplit("/", 1)[-1]
            _f = STAGING_MW_DIR / "modules" / _name
            if not _f.is_file():
                self.send_error(404)
                return True
            raw = _f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return True
        if path == "/music-app/manifest.json":
            raw = (DASHBOARD_DIR / "manifest-music.json").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/manifest+json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return True
        if path.startswith("/music-app/api/audio/"):
            import study_audio_api as _study_audio_api
            _study_audio_api.ensure_dirs()
            sub_p = "/api/study/audio/" + path[len("/music-app/api/audio/"):]
            return _study_audio_api.handle_get(self, sub_p, query)
        if path == "/music-app/api/ai":
            try:
                probe = _collab_bridge_get("/ping", 2.5)
                self._send_json({"ok": True, "ai": True, "bridge_ms": probe.get("ms")})
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": True, "ai": False, "error": str(exc)[:120]})
            return True
        if path == "/music-app/api/chart/trending":
            self._serve_chart_trending(query)
            return True
        if path == "/music-app/api/chart/freshness":
            self._serve_chart_freshness()
            return True
        if path == "/music-app/api/chart":
            # 261213-06: src=bugs 이면 벅스 일간 차트를 따로 내려줘요(server.py 는 444 읽기 전용).
            if self._serve_music_chart_src(query):
                return True
            # 261217-DB02: 저장본이 있으면 Redis 에서 먼저 내려줘요.
            if self._serve_music_chart_cached(query):
                return True
            self._serve_music_chart(query)
            return True
        if path in ("/music-app/api/search", "/api/music/search"):  # 261218-9938 통합 검색 주소 별칭
            self._serve_music_search(query)
            return True
        if path == "/music-app/api/chart/billboard":
            self._serve_billboard_chart(query)
            return True
        if path == "/music-app/api/cover":
            self._serve_music_cover_v2(query)
            return True
        if path == "/music-app/sw.js":
            raw = (DASHBOARD_DIR / "sw-music.js").read_bytes()
            # 261213-72: music.html 이 바뀌면 서비스워커 내용도 바뀌어 브라우저가 새 버전을 받는다.
            try:
                _stamp = str(int((DASHBOARD_DIR / "music.html").stat().st_mtime))
            except OSError:
                _stamp = "0"
            raw = raw.replace(b"__BUILD_STAMP__", _stamp.encode())
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return True
        if path == "/music-app/icon.svg":
            raw = (DASHBOARD_DIR / "music-icon.svg").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/svg+xml")
            self.send_header("Cache-Control", "max-age=86400")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return True
        if path in ("/music-app/icon-192.png", "/music-app/icon-512.png", "/music-app/apple-touch-icon.png",
                    "/music-app/icon-maskable-512.png", "/music-app/music-pwa-home.png"):
            # 261221-PUBFIX: 공개 프록시는 /music-app/* 만 통과 — 아이콘·스크린샷도 이 아래로
            _name = {"icon-192.png": "music-icon-192.png", "icon-512.png": "music-icon-512.png",
                     "apple-touch-icon.png": "music-apple-touch.png",
                     "icon-maskable-512.png": "music-maskable-512.png",
                     "music-pwa-home.png": "static/shots/music-pwa-home.png"}[path.rsplit("/", 1)[-1]]
            raw = (DASHBOARD_DIR / _name).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Cache-Control", "max-age=86400")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return True
        # --- 261212-89: 백업 목록·무결성 확인 ---
        if path == "/music-app/api/backup/list":
            try:
                import music_playlist_backup as _mpb
                _who = ((query or {}).get("who") or ["default"])[0]
                _lim = int(((query or {}).get("limit") or ["20"])[0] or 20)
                self._send_json(_mpb.list_backups(_who, min(max(_lim, 1), 100)))
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": str(exc)[:140]}, 400)
            return True
        if path == "/music-app/api/backup/verify":
            try:
                import music_playlist_backup as _mpb
                _who = ((query or {}).get("who") or ["default"])[0]
                _bid = ((query or {}).get("id") or [""])[0]
                _res = _mpb.verify_file(_mpb.resolve(_who, _bid)) if _bid else _mpb.verify_all(_who)
                self._send_json(_res)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": str(exc)[:140]}, 400)
            return True
        if path == "/music-app/api/admin/status":
            import study_audio_api as _study_audio_api
            _study_audio_api._mw_admin_handle_status(self)
            return True
        if path in ("/api/v1/media", "/api/v1/media/"):
            self._send_json({"ok": True, "usage": "/api/v1/media/{track_uid}/stream"})
            return True
        # 261220-APP3: track_uid 불투명 ID 스트림 — 내부 경로·IP 응답 노출 금지
        if path.startswith("/api/v1/media/") and (path.endswith("/stream") or path.endswith("/cover")):
            _uid = path[len("/api/v1/media/"):].rsplit("/", 1)[0]
            try:
                import sys as _sys
                _sp = str(_mhist_Path.home() / ".hermes" / "scripts")
                if _sp not in _sys.path:
                    _sys.path.insert(0, _sp)
                import music_recommend as _mr
                _meta = json.loads(_mhist_Path("/mnt/nas_10tb/music/music_metadata.json").read_text(encoding="utf-8"))
                _song = _mr.resolve_track_uid(_meta.get("songs") or [], _uid)
            except Exception:
                _song = None
            _fp = _mhist_Path(str((_song or {}).get("file_path") or ""))
            if path.endswith("/cover") or _song is None or not _fp.is_file():
                self._send_json({"ok": False, "error": "재생 준비 중이에요"}, 404)
                return True
            _raw = _fp.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "audio/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "private, max-age=604800, immutable")
            self.send_header("Content-Length", str(len(_raw)))
            self.end_headers()
            self.wfile.write(_raw)
            return True
        return False


    def _serve_music_cover_v2(self, query):
        import hashlib, os, urllib.parse, urllib.request
        from pathlib import Path
        raw = ""
        try:
            raw = (query.get("u", [""])[0] or "").strip()
        except Exception:
            raw = ""
        if not raw:
            self._send_json({"ok": False, "error": "u 값이 없어요"}, 400)
            return

        def _host_ok(u):
            try:
                pu = urllib.parse.urlparse(u)
            except Exception:
                return False
            if pu.scheme not in ("http", "https"):
                return False
            h = (pu.hostname or "").lower()
            return any(h == c or h.endswith("." + c) for c in self.COVER_HOSTS)

        if not _host_ok(raw):
            self._send_json({"ok": False, "error": "허용되지 않은 주소예요"}, 403)
            return
        try:
            import music_backend_core as _mbc2
            raw = _mbc2.strip_yt_query(raw)
        except Exception:
            pass

        pu = urllib.parse.urlparse(raw)
        candidates = [raw]
        if (pu.hostname or "").lower().endswith("ytimg.com") and "/vi/" in pu.path:
            clean_base = urllib.parse.urlunparse((pu.scheme, pu.netloc, pu.path, "", "", ""))
            candidates = []
            if not pu.path.endswith("/maxresdefault.jpg"):
                candidates.append(clean_base)
            for variant in ("hqdefault.jpg", "mqdefault.jpg"):
                cand = urllib.parse.urlunparse((pu.scheme, pu.netloc, pu.path.rsplit("/", 1)[0] + "/" + variant, "", "", ""))
                if cand not in candidates:
                    candidates.append(cand)

        rc = None
        try:
            import redis
            rc = redis.Redis(host="127.0.0.1", port=6379, db=0, socket_timeout=0.5)
        except Exception:
            rc = None

        cdir = Path(__file__).resolve().parent.parent / "data" / "cover_cache"
        data = None
        ctype = "image/jpeg"
        for cand in candidates:
            sha = hashlib.sha1(cand.encode("utf-8")).hexdigest()
            if rc is not None:
                try:
                    if rc.get(f"mw:cover:404:{sha}"):
                        continue
                except Exception:
                    pass
            ext = (os.path.splitext(urllib.parse.urlparse(cand).path)[1] or ".jpg").lower()
            if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
                ext = ".jpg"
            cf = cdir / f"{sha}{ext}"
            ctype = {".png": "image/png", ".webp": "image/webp", ".gif": "image/gif"}.get(ext, "image/jpeg")
            try:
                if cf.is_file() and cf.stat().st_size > 500:
                    data = cf.read_bytes()
                    break
            except Exception:
                pass
            try:
                req = urllib.request.Request(cand, headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                    "Referer": "https://www.melon.com/",
                })
                with urllib.request.urlopen(req, timeout=6) as resp:
                    if not _host_ok(resp.geturl()):
                        raise ValueError("redirect to other host")
                    body = resp.read(4 * 1024 * 1024)
                    if body and len(body) > 500:
                        data = body
                        ctype = resp.headers.get("Content-Type") or ctype
                        cdir.mkdir(parents=True, exist_ok=True)
                        tmp = cf.with_name(cf.name + ".t")
                        tmp.write_bytes(data)
                        os.replace(tmp, cf)
                        if rc is not None:
                            try:
                                rc.setex(f"mw:cover:ok:{sha}", 604800, "1")
                            except Exception:
                                pass
                        break
            except Exception:
                if rc is not None:
                    try:
                        rc.setex(f"mw:cover:404:{sha}", 86400, "1")
                    except Exception:
                        pass
                continue

        if not data:
            svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120"><rect width="120" height="120" rx="16" fill="#16161e"/><circle cx="60" cy="60" r="24" fill="none" stroke="#8a8fa8" stroke-width="2"/><circle cx="60" cy="60" r="6" fill="#8a8fa8"/></svg>'
            self.send_response(200)
            self.send_header("Content-Type", "image/svg+xml")
            self.send_header("Cache-Control", "public, max-age=3600")
            self.send_header("Content-Length", str(len(svg)))
            self.end_headers()
            self.wfile.write(svg)
            return

        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cross-Origin-Resource-Policy", "cross-origin")
        self.send_header("Cache-Control", "public, max-age=604800")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except Exception:
            pass

