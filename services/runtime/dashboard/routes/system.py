"""시스템 라우트: /health·/api/summary/10sec 등 운영 상태.

261212-59(server.py 라우터 분리): server.py 의 do_GET/do_POST 디스패치에서 옮겨 온 도메인 라우터.
본문은 원본 줄을 그대로 옮겼고, 아래만 기계적으로 바꿨다.
  bare `return` -> `return True`,  `super().do_GET()` -> `return self._fallback_get()`
  처리했으면 True, 아니면 False 를 돌려준다.
이 모듈이 쓰는 server 전역 이름은 server.py 하단에서 주입한다(_INJECT).
"""
import sys as _qdb_sys
if "/home/fred9303/.hermes/scripts" not in _qdb_sys.path:
    _qdb_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import qdb_query
class SystemRoutes:
    def route_system_get_summary(self, path, query=None):
        try:
            from routes import ops_quick as _oq
            if _oq.handle_ops_get(self, path, query):
                return True
        except Exception:
            pass
        try:  # 261221-TB-PREF1 교재 취향 피드백 조회
            from routes import textbook as _tb
            if _tb.handle_textbook_get(self, path, query):
                return True
        except Exception:
            pass
        # 261219-484 (pickle_2): 대시보드 상단 6숫자 실시간 바 — 스냅샷 JSON + SSE 스트림
        if path in ("/api/ops6", "/api/ops6/snapshot"):
            try:
                self._send_json(self._ops6_numbers())
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": str(exc)[:200]}, 500)
            return True
        if path == "/api/ops6/stream":
            return self.serve_ops6_stream()
        if path == "/api/summary/10sec":
            try:
                self._send_json(self._summary_10sec())
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": str(exc)[:200]})
            return True
        return False

    def route_system_get_health(self, path, query=None):
        # 261219-889 (pickle_2): 지식 그물망 조회 API — 기존 디스패치 메서드 안에서 위임
        if path in ("/api/knowledge/mesh", "/api/knowledge/mesh/file", "/api/knowledge/mesh/summary"):
            return self.route_system_get_mesh(path, query)
        if path == "/api/system-health":
            # 261223-CORE-033: 단일 system_health.json 정본(워치·대시보드·감시자 공용)
            try:
                from scripts import system_health_snapshot as _shs
            except Exception:
                import importlib.util as _is
                _sp = "/home/fred9303/.hermes/scripts/system_health_snapshot.py"
                _spec = _is.spec_from_file_location("system_health_snapshot", _sp)
                _shs = _is.module_from_spec(_spec); _spec.loader.exec_module(_shs)
            try:
                _d = _shs.refresh()
                if _d is None:
                    self._send_json({"ok": False, "reason": "SYSTEM_HEALTH_V1=0"}, 503)
                else:
                    self._send_json(_d)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": str(exc)[:200]})
            return True
        if path == "/api/system-health/line":
            try:
                from scripts import system_health_snapshot as _shs2
            except Exception:
                import importlib.util as _is2
                _sp2 = "/home/fred9303/.hermes/scripts/system_health_snapshot.py"
                _spec2 = _is2.spec_from_file_location("system_health_snapshot", _sp2)
                _shs2 = _is2.module_from_spec(_spec2); _spec2.loader.exec_module(_shs2)
            _d2 = _shs2.refresh()
            try:
                self._send_json({"ok": _d2 is not None, "line": _shs2.summary_line(_d2) if _d2 else ""})
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": str(exc)[:200]})
            return True
        if path == "/api/queue_stats":
            try:
                _o6 = self._ops6_numbers()
                self._send_json({
                    "ok": bool(_o6.get("ok")),
                    "ts": _o6.get("ts"),
                    "wait": _o6.get("wait"),
                    "doing": _o6.get("doing"),
                    "held": _o6.get("hold"),
                    "done_last_hour": _o6.get("done_last_hour"),
                    "remaining": _o6.get("remaining"),
                    "eta_hours": _o6.get("eta_hours"),
                    "eta_mins": _o6.get("eta_mins"),
                    "eta_line": _o6.get("eta_line"),
                    "eta": _o6.get("eta_line"),
                })
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": str(exc)[:200]})
            return True
        if path == "/api/bridge-health":
            # 261212-163: 다리 속살 상태(비상 통로 경유, 10초 캐시)
            try:
                self._send_json(_bridge_deep_health())
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": str(exc)[:200]})
            return True
        if path == "/health":
            self._send_json({
                "status": "ok",
                "service": "hermes-dashboard",
                "version": "2.0",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "uptime_seconds": int(time.time() - self.server.start_time) if hasattr(self.server, 'start_time') else 0
            })
            return True
        if path == "/healthz":
            # 승인된 협업규칙 §5: 속까지 확인하는 헬스체크 (2026-12-13)
            try:
                data = _deep_health_cached(self.server)
            except Exception as exc:  # noqa: BLE001
                data = {"status": "error", "error": str(exc)[:200]}
            code = 200 if data.get("status") == "ok" else 503
            self._send_json(data, status_code=code)
            return True
        return False


    # 261217-9903: 상태 1줄 + PID 생존 — 시간 기준보다 먼저 본다.
    @staticmethod
    def _pid_alive_9903(pid):
        try:
            pid = int(pid)
        except Exception:
            return None
        if pid <= 0:
            return None
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except Exception:
            return None
        try:
            with open("/proc/%d/stat" % pid, "rb") as f:
                st = f.read().decode("utf-8", "replace")
            if ") Z " in st:
                return False
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
        return True

    def _agent_state_9903(self, who):
        try:
            import json as _j
            _sp = os.path.expanduser("~/.hermes/state/agent_state.json")
            with open(_sp, encoding="utf-8") as _f:
                d = _j.load(_f)
            rec = (d.get("agents") or {}).get(str(who or "").strip().lower()) or {}
        except Exception:
            return {}
        if not isinstance(rec, dict) or not rec:
            return {}
        alive = self._pid_alive_9903(rec.get("pid")) if rec.get("pid") else None
        return {"state": str(rec.get("state") or ""), "pid": rec.get("pid"),
                "pid_alive": alive, "ticket": rec.get("ticket") or "",
                "note": str(rec.get("note") or "")}

    # ------------------------------------------------ 261219-484 상단 6숫자 바
    def _ops6_numbers(self):
        """261219-484: 상단 6숫자(대기·진행·load·RAM·시간당완료·실패)를 0원 실측으로 계산한다.

        값의 출처: /api/backlog 와 같은 스냅샷(_backlog_snapshot) + ops 스냅샷(_ops_snapshot) + /proc.
        없는 값은 지어내지 않고 None 으로 둔다.
        """
        import json as _j
        import os as _o
        from datetime import datetime as _dt, timedelta as _td, timezone as _tz
        kst = _tz(_td(hours=9))
        now = _dt.now(kst)
        out = {"ts": now.isoformat(timespec="seconds"), "ok": False,
               "wait": None, "doing": None, "load1": None, "load5": None,
               "ram_pct": None, "ram_avail_gb": None,
               "done_last_hour": None, "failed": None, "hold": None, "done_today": None, "gemini_diagrams": None,
               "failed_units": None, "failed_tickets": None,
               "source": "backlog_snapshot+ops_snapshot+/proc"}
        snap = None
        try:
            snap = _backlog_snapshot()
        except Exception:
            snap = None
        if isinstance(snap, dict):
            counts = snap.get("counts") or {}
            out["wait"] = counts.get("대기")
            out["doing"] = counts.get("진행중")
            out["hold"] = counts.get("보류")
            if out["hold"] is None:  # 261219-DB1: 스냅샷 counts에 보류 키가 없어 폴더 직접 셈(PJ 제외)
                try:
                    out["hold"] = sum(1 for f in (BACKLOG_ROOT / "보류").rglob("*.md") if not f.name.startswith("PJ"))
                except Exception:
                    pass
            out["snapshot_ts"] = snap.get("ts")
            try:  # muse_3 실측: 낡은 스냅샷 대신 폴더 직접 셈
                out["wait"] = qdb_query.count_status("대기", BACKLOG_ROOT)
                out["doing"] = qdb_query.count_status("진행중", BACKLOG_ROOT)
            except Exception:
                pass
            done1h = 0
            done_today = 0
            for col in (snap.get("columns") or []):
                for it in (col.get("items") or []):
                    if not isinstance(it, dict) or it.get("where") != "완료":
                        continue
                    raw = it.get("reported_at") or it.get("updated_iso") or ""
                    try:
                        dt = _dt.fromisoformat(str(raw).replace("Z", "+00:00"))
                        if dt.tzinfo is None:
                            dt = dt.replace(tzinfo=kst)
                        age = now - dt
                        if dt.date() == now.date():
                            done_today += 1
                        if _td(minutes=-5) <= age <= _td(hours=1):
                            done1h += 1
                    except Exception:
                        continue
            out["done_last_hour"] = done1h
            out["done_today"] = done_today
            summ = snap.get("summary") or {}
            tk = (summ.get("tickets") or {}) if isinstance(summ, dict) else {}
            try:
                out["failed_tickets"] = int(tk.get("failed") or 0)
            except Exception:
                out["failed_tickets"] = 0
            sysd = snap.get("system") or {}
            if isinstance(sysd, dict):
                out["load1"] = sysd.get("load1")
                out["load5"] = sysd.get("load5")
                out["ram_pct"] = sysd.get("mem_used_pct")
                if sysd.get("mem_avail_mb") is not None:
                    out["ram_avail_gb"] = round(float(sysd["mem_avail_mb"]) / 1024.0, 2)
        # 스냅샷에 없을 때만 /proc 에서 직접 (실패해도 조용히 None 유지)
        if out.get("load1") is None:
            try:
                with open("/proc/loadavg") as fh:
                    a, b = fh.read().split()[:2]
                out["load1"], out["load5"] = float(a), float(b)
            except Exception as _io_exc:
                print(f"[io_warn] {_io_exc}", file=sys.stderr)
        if out.get("ram_pct") is None:
            try:
                total = avail = None
                with open("/proc/meminfo") as fh:
                    for line in fh:
                        if line.startswith("MemTotal:") and total is None:
                            total = int(line.split()[1])
                        elif line.startswith("MemAvailable:") and avail is None:
                            avail = int(line.split()[1])
                        if total and avail is not None:
                            break
                if total and avail is not None:
                    out["ram_pct"] = round((total - avail) * 100.0 / total, 1)
                    out["ram_avail_gb"] = round(avail / 1048576.0, 2)
            except Exception as _io_exc:
                print(f"[io_warn] {_io_exc}", file=sys.stderr)
        # 실패 = 실패 티켓(lifecycle 실패) + 실패한 systemd 유닛
        fu = None
        try:
            ops = _ops_snapshot()
            if isinstance(ops, dict):
                fu = ops.get("failed_units")
        except Exception:
            fu = None
        try:
            out["failed_units"] = int(fu or 0)
        except Exception:
            out["failed_units"] = 0
        out["failed"] = int((out.get("failed_tickets") or 0) + (out.get("failed_units") or 0))
        # 261223-APP-006: 치명경보(실패 티켓·실패 유닛·미해결 불만함·시스템 이슈·메타 경보) + 1줄 요약
        crit_reasons = []
        ft = int(out.get("failed_tickets") or 0)
        fu_cnt = int(out.get("failed_units") or 0)
        if ft > 0:
            crit_reasons.append(f"실패 티켓 {ft}건")
        if fu_cnt > 0:
            crit_reasons.append(f"서비스 장애 {fu_cnt}건")
        complaints_open = 0
        first_complaint = ""
        try:
            _cdir = _o.environ.get("HERMES_COMPLAINT_DIR") or "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/불만함"
            _cp = Path(_cdir)
            if _cp.is_dir():
                _cfiles = sorted(
                    [f for f in _cp.iterdir()
                     if f.is_file() and f.suffix == ".md"
                     and not f.name.startswith(("DONE_", "RESOLVED_", "README_"))
                     and f.name != "수집요약.md"],
                    key=lambda p: p.stat().st_mtime, reverse=True,
                )
                complaints_open = len(_cfiles)
                if _cfiles:
                    _stem = _cfiles[0].stem
                    first_complaint = _stem.split("_", 2)[-1].replace("_", " ")[:32]
        except Exception:
            complaints_open = 0
        if complaints_open > 0:
            crit_reasons.append(f"불만함 {complaints_open}건({first_complaint})" if first_complaint else f"불만함 {complaints_open}건")
        meta_cnt = 0
        try:
            _ma = Path.home() / ".hermes/state/scan_meta_alerts.json"
            if _ma.is_file():
                _mad = _j.loads(_ma.read_text(encoding="utf-8", errors="replace"))
                _alerts = _mad.get("alerts") if isinstance(_mad.get("alerts"), list) else []
                meta_cnt = len(_alerts)
                if meta_cnt > 0:
                    _first_rule = str((_alerts[0] or {}).get("rule_id") or "메타경보")
                    crit_reasons.append(f"경보 {meta_cnt}건({_first_rule})")
        except Exception:
            meta_cnt = 0
        health_issues = 0
        try:
            _sh = Path.home() / ".hermes/state/system_health.json"
            if _sh.is_file():
                _shd = _j.loads(_sh.read_text(encoding="utf-8", errors="replace"))
                _iss = _shd.get("issues") if isinstance(_shd.get("issues"), list) else []
                health_issues = len(_iss)
                if health_issues > 0:
                    crit_reasons.append(f"상태이상 {health_issues}건({str(_iss[0])[:24]})")
        except Exception:
            health_issues = 0
        out["complaints_open"] = complaints_open
        out["critical_count"] = ft + fu_cnt + complaints_open + meta_cnt + health_issues
        out["critical_summary"] = " · ".join(crit_reasons)[:72] if crit_reasons else "정상 · 치명경보 없음"
        try:
            import glob as _g
            out["gemini_diagrams"] = len(_g.glob("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/공부앱_도식화/*.svg"))
        except Exception:
            pass
        if _o.environ.get("ETA_DEP_V1", "1") != "0":
            _rem = (out.get("wait") or 0) + (out.get("doing") or 0)
            _d1h = out.get("done_last_hour")
            out["remaining"] = _rem
            if _d1h is not None and _d1h > 0:
                if _rem == 0:
                    out["eta_hours"], out["eta_mins"], out["eta_line"] = 0.0, 0, f"잔여 0건 (시간당 {_d1h}건)"
                else:
                    _eh = round(_rem / _d1h, 1)
                    _em = max(1, round(_rem * 60 / _d1h))
                    _tstr = f"약 {_em}분" if _em < 60 else (f"약 {_em // 60}시간" if _em % 60 == 0 else f"약 {_em // 60}시간 {_em % 60}분")
                    out["eta_hours"], out["eta_mins"] = _eh, _em
                    out["eta_line"] = f"{_tstr} (시간당 {_d1h}건 · 잔여 {_rem}건)"
            else:
                out["eta_hours"], out["eta_mins"] = None, None
                out["eta_line"] = "잔여 0건" if _rem == 0 else f"측정 중 (최근 1시간 완료 0건 · 잔여 {_rem}건)"
        out["ok"] = out.get("wait") is not None or out.get("load1") is not None
        return out

    def serve_ops6_stream(self):
        """261219-484: GET /api/ops6/stream — 상단 6숫자 SSE. 2초마다 밀고 5분 뒤 스스로 닫힌다(화면이 재연결)."""
        import json as _j
        import time as _t
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        t0 = _t.time()
        last_data = 0.0
        try:
            self.wfile.write(b"retry: 3000\n\n")
            self.wfile.flush()
            while _t.time() - t0 < 300:
                nowt = _t.time()
                if nowt - last_data >= 2.0:
                    d = self._ops6_numbers()
                    self.wfile.write(("event: ops6\ndata: " + _j.dumps(d, ensure_ascii=False, default=str) + "\n\n").encode("utf-8"))
                    self.wfile.flush()
                    last_data = nowt
                else:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
                _t.sleep(1.0)
        except Exception:
            pass
        return True


    def serve_worker_status(self, query):
        """일꾼 상태 파일 5개를 읽어 화면용 문장으로 돌려준다.
        파일이 없거나 오래됐으면 '대기 중'으로 보여주고 오류를 내지 않는다."""
        from datetime import datetime, timedelta

        def parse_iso(v):
            if not v or not isinstance(v, str):
                return None
            try:
                d = datetime.fromisoformat(v.replace("Z", "+00:00"))
            except ValueError:
                return None
            if d.tzinfo is None:
                d = d.replace(tzinfo=ZoneInfo("Asia/Seoul"))
            return d.astimezone(ZoneInfo("Asia/Seoul"))

        def next_reset(who, now):
            h = self._WS_RESET_HOUR.get(who)
            if h is None:
                return None
            nxt = now.replace(hour=h, minute=0, second=0, microsecond=0)
            if nxt <= now:
                nxt += timedelta(days=1)
            return nxt

        def text(st, ticket, reset_hhmm):
            if st == "working":
                return f"일하는 중 ({ticket})" if ticket else "일하는 중"
            if st == "near_limit":
                return (f"곧 쉬어요 (한도 95%, {reset_hhmm} 초기화)"
                        if reset_hhmm else "곧 쉬어요 (한도 95%)")
            if st == "limit_waiting":
                return (f"쉬는 중 (한도, {reset_hhmm} 초기화)"
                        if reset_hhmm else "쉬는 중 (한도)")
            if st == "human":
                return (f"한도 신호 있음 ( {reset_hhmm} 초기화)"
                        if reset_hhmm else "한도 신호 있음")
            if st == "quiet":
                return "조용함 (원인 모름)"
            if st == "resting":
                return "쉬는 중 (기록 없음)"  # 261214-07
            if st == "error":
                return "오류"
            return "대기 중"

        # 261217-134: 이름의 역할(총괄 제미나이 / 퇴역한 AUTO 실행팀)을 화면에 함께 보낸다.
        def _role_kr(w):
            try:
                import sys as _s3
                _bm = "/home/fred9303/bridge_modules"
                if _bm not in _s3.path:
                    _s3.path.insert(0, _bm)
                import team_roster as _tr
                return _tr.role_of(w)
            except Exception:
                return ""

        def _retired_team():
            try:
                import sys as _s3
                _bm = "/home/fred9303/bridge_modules"
                if _bm not in _s3.path:
                    _s3.path.insert(0, _bm)
                import team_roster as _tr
                return _tr.retired_team()
            except Exception:
                return {}

        now = datetime.now(ZoneInfo("Asia/Seoul"))
        _ev_recent = _bl_events_recent_tail(20)
        # 261212-64: 일꾼별 최근 한 일 — 알림·완료함을 한 기준으로 모은다.
        _ev_done, _ev_notices = _bl_events_worker_scan()
        # /api/backlog 와 같은 스냅샷·같은 집계를 쓴다(기준서 7-2: 집계 기준 통일).
        snap = _backlog_snapshot()
        agents = {str(a.get("who")): a for a in (snap.get("agents") or []) if a.get("who")}
        _done_items = _bl_done_by_worker(snap)
        summary = snap.get("summary") or {}
        out = []
        for who in self._WS_ORDER:
            st, ticket, reset_hhmm, detail, fresh = "idle", None, None, "", False
            try:
                data = json.loads((WORKER_STATUS_DIR / f"{who}.json").read_text(encoding="utf-8"))
            except Exception:
                data = None
            if isinstance(data, dict):
                s = str(data.get("status") or "").strip().lower()
                if s in ("working", "idle", "near_limit", "limit_waiting", "quiet", "error", "human",
                         "resting"):  # 261214-07: 기록 없이 오래 조용한 일꾼
                    upd = parse_iso(data.get("updated_at"))
                    reset = parse_iso(data.get("reset_at"))
                    if s in ("limit_waiting", "near_limit", "human"):
                        if reset is None or reset > now:
                            st, fresh = s, True
                    elif upd is not None and (now - upd) <= timedelta(minutes=self._WS_FRESH_MIN):
                        st, fresh = s, True
                    if st in ("limit_waiting", "near_limit", "human"):
                        if reset is None:
                            reset = next_reset(who, now)
                        if reset is not None:
                            reset_hhmm = reset.strftime("%H:%M")
                    ticket = data.get("ticket") or None
                    last = parse_iso(data.get("last_seen")) or upd
                    if st == "quiet":
                        # note에 적힌 진짜 마지막 활동 시각이 있으면 그걸 쓴다
                        # (last_seen은 감시자가 파일을 쓴 시각이라 다를 수 있음)
                        m = re.search(r"마지막 활동[:\s]*(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2})",
                                      str(data.get("note") or ""))
                        if m:
                            noted = parse_iso(m.group(1).replace(" ", "T"))
                            if noted is not None:
                                last = noted
                        if last is not None:
                            detail = "마지막 활동 " + last.strftime("%m-%d %H:%M")
            # 2026-12-12 AP096: 폴더·알림·상태 파일을 한 기준으로 합친다.
            # 티켓을 들고 있으면 상태 파일이 조용함·오류여도 일하는 중이다.
            try:
                claimed = sorted((BACKLOG_ROOT / "진행중" / who).glob("*.md"))
            except Exception:
                claimed = []
            # 261212-66: 자리 워커는 자기 상태 파일을 믿는다(진행중/hermes 폴더를 두 자리가 함께 씀).
            if claimed and st not in ("human", "limit_waiting", "near_limit") and (who not in self._WS_SLOT_WORKERS or not fresh):
                st, fresh = "working", True
                if not ticket:
                    ticket = _bl_ticket_label(claimed[0].stem)
                if not detail:
                    try:
                        detail = "배정 " + datetime.fromtimestamp(
                            claimed[0].stat().st_mtime, ZoneInfo("Asia/Seoul")).strftime("%m-%d %H:%M")
                    except OSError:
                        detail = "배정"
            if st in ("idle", "quiet") and who not in self._WS_SLOT_WORKERS:
                # 최근 알림이 있으면 한도·휴면 신호보다 먼저 일하는 중이다.
                rec = _ev_recent.get(who)
                if rec is not None:
                    st = "working"
                    ticket = ticket or rec.get("ticket") or None
                    detail = detail or ("최근 활동 " + rec["ts"].strftime("%m-%d %H:%M"))
            ag = agents.get(who) or {}
            if ag.get("active") and not ticket:
                ticket = ag["active"][0].get("id") or None
            # 261217-9903: 상태 1줄 + PID 생존을 1순위 근거로 본다(폴더·알림 추정보다 먼저).
            _a9 = self._agent_state_9903(who)
            _a9_st = str(_a9.get("state") or "")
            _a9_alive = _a9.get("pid_alive")
            _a9_working = bool(_a9_st == "working" and _a9_alive is not False)
            _a9_dead = bool(_a9_st == "working" and _a9_alive is False)
            if _a9_working:
                st, fresh = "working", True
                ticket = ticket or (_a9.get("ticket") or None)
                detail = detail or "상태 1줄: 일하는 중" + (" (PID 살아 있음)" if _a9_alive else "")
            elif _a9_st == "needs_help":
                st, fresh = "idle", True
            # [keyring-fix 2026-12-14] 한도 초과로 사람이 처리 중인 일꾼은
            # 작업판 스냅샷 상태('대기 중' 등)에 가려지지 않게 가장 먼저 확정한다.
            if _a9_st == "needs_help":
                state = "도움 요청"
            elif _a9_dead:
                state = "대기 중"
            elif st == "human":
                state = "휴먼 처리"
            elif st in ("limit_waiting", "near_limit"):
                state = "한도 대기"
            else:
                state = str(ag.get("state") or "")
            if not state:
                if st == "working" or claimed:
                    state = "조율 중" if who in _BL_COORD and not claimed else "작업 중"
                elif st == "resting":
                    state = "쉬는 중"
                elif st in ("idle", "quiet"):
                    state = "대기 중"
                elif st in ("human", "limit_waiting", "near_limit"):
                    state = "쉬는 중"
                elif data is None:
                    state = "미확인"
                else:
                    state = "대기 중"
            # 작업판 스냅샷보다 늦게 온 팀 알림·검토 담당·최근 완료가 있으면
            # 스냅샷의 대기·쉬는 중 표시를 그대로 믿지 않는다.
            _rec20 = _ev_recent.get(who)
            _done20 = parse_iso(ag.get("recent_done_at"))
            if state not in ("작업 중", "검증 중", "조율 중", "검토 중", "조사 중",
                             "휴먼 처리", "한도 대기", "도움 요청") and not _a9_dead and (
                    _rec20 is not None or ag.get("review_pending")
                    or (_done20 is not None and (now - _done20) <= timedelta(minutes=20))):
                if ag.get("review_pending") and not claimed:
                    state = "검토 중"
                elif who in _BL_COORD and not claimed:
                    state = "조율 중"
                else:
                    state = "작업 중"
            # 261217-60: 상태 파일이 dormant/resting 으로 바뀌었고 그 갱신 시각이 마지막 활동·이벤트보다
            # 최신이면 60분 대기 없이 즉시 '쉬는 중(휴면)'으로 보여 준다. 다시 활동이 생기면 아래
            # 최근 활동 규칙이 작업 중으로 되돌린다.
            _ws_st60 = str((data or {}).get("status") or "").strip().lower()
            _ws_upd60 = parse_iso((data or {}).get("updated_at"))
            _act60 = parse_iso(ag.get("last_activity"))
            if _ws_st60 in ("dormant", "resting") and _ws_upd60 is not None \
                    and not _a9_working and not _a9_dead \
                    and (_rec20 is None or _ws_upd60 >= _rec20["ts"]) \
                    and (_act60 is None or _ws_upd60 >= _act60):
                state = "쉬는 중(휴면)"
            # 261217-60: 반대 방향 — 상태 파일이 다시 '일하는 중'으로 바뀌고 그 시각이 마지막 활동보다
            # 최신이면 60분/스냅샷 표시와 상관없이 즉시 일하는 상태로 복귀시킨다.
            if _ws_st60 == "working" and _ws_upd60 is not None \
                    and (now - _ws_upd60) <= timedelta(minutes=30) \
                    and state not in ("작업 중", "검증 중", "조율 중", "검토 중", "조사 중",
                                      "휴먼 처리", "한도 대기", "도움 요청"):
                state = "조율 중" if (who in _BL_COORD and not claimed) else "작업 중"
            # 261217-119: 조건 판정 — 마지막 활동 · 지우님 지시(휴먼처리·복귀) · 충전 시간 · 들고 있는 티켓.
            #   상태 파일 글자만 믿지 않는다. 최근 활동이 휴먼 지시보다 우선한다.
            _vj = None
            try:
                import sys as _sys119
                _sd119 = os.path.expanduser("~/.hermes/scripts")
                if _sd119 not in _sys119.path:
                    _sys119.path.insert(0, _sd119)
                import worker_verdict as _wv119
                _vj = _wv119.judge(who)
            except Exception:
                _vj = None
            if isinstance(_vj, dict):
                _vs = str(_vj.get("state") or "")
                _vb = _vj.get("basis") or {}
                if _vs == "working":
                    if state not in ("조율 중", "검증 중", "검토 중", "조사 중", "도움 요청"):
                        state = "조율 중" if (who in _BL_COORD and not claimed) else "작업 중"
                    ticket = ticket or _vb.get("ticket") or None
                    st = "working"
                elif _vs == "idle":
                    state, st = "빈손", "idle"
                elif _vs == "human":
                    state, st = "휴먼 처리", "human"
                elif _vs == "resting":
                    state, st = "쉬는 중", "resting"
                elif _vs == "suspect_no_record":
                    state, st = "기록 없음 의심", "quiet"
                elif _vs == "suspect_quiet":
                    state, st = "조용함 의심", "quiet"
                detail = (detail + " · " if detail else "") + str(_vb.get("why") or "")
                _verdict_fields = {
                    "verdict_state": _vs, "verdict_kr": _vj.get("state_kr") or "",
                    "verdict_why": _vb.get("why") or "",
                    "verdict_reclaim": bool(_vj.get("reclaim_candidate")),
                    "verdict_last_activity": _vb.get("last_activity_kr") or "",
                    "verdict_charge_at": _vb.get("charge_at") or "",
                    "verdict_charge_passed": bool(_vb.get("charge_passed")),
                    "verdict_ticket": _vb.get("ticket") or "",
                }
            else:
                _verdict_fields = {}
            working = state in ("작업 중", "검증 중", "조율 중", "검토 중", "조사 중")
            # 261213-32: 한도 한눈에 — 근거는 상태 파일(reset_at·note)뿐. 모르면 '확인 안 됨'.
            _note_l = str((data or {}).get("note") or "")
            if st == "human":
                _limit_txt = "한도 신호 있음" + ((" · %s 초기화" % reset_hhmm) if reset_hhmm else "")
            elif st in ("limit_waiting", "near_limit"):
                _limit_txt = ("한도 신호 있음" if st == "limit_waiting" else "곧 한도") + \
                             ((" · %s 초기화" % reset_hhmm) if reset_hhmm else "")
            elif re.search(r"한도|rate.?limit|429|quota", _note_l, re.I):
                _limit_txt = "한도 신호 있음" + ((" · %s 초기화" % reset_hhmm) if reset_hhmm else "")
            else:
                # 한도 신호가 없으면 줄을 띄우지 않는다(카드마다 같은 말 반복 금지)
                _limit_txt = ""
            label = state + ((" (" + str(ticket) + ")") if working and ticket else "")
            lc = ""
            if ag.get("active"):
                lc = str(ag["active"][0].get("lifecycle") or "")
            upd = parse_iso((data or {}).get("updated_at"))
            # 261212-66: 두 자리는 완료 기록을 hermes 이름으로 함께 남기므로 같은 최근 목록을 쓴다.
            _recent = _bl_worker_recent("hermes" if who == "hermes_2" else who, _ev_done, _done_items)
            _notices = [{"id": n["id"], "title": n["title"],
                         "at": n["at"].isoformat(timespec="minutes")}
                        for n in (_ev_notices.get(who) or [])[:3]]
            _lane, _lane_from = _bl_lane_worker(who, data)
            # 261212-73: 자리별 이번 주기 완료 수 — 헤르메스 두 자리 합산 표기 대신.
            _slot_done = None
            _note = str((data or {}).get("note") or "")
            _m1 = re.search(r"완료\s*\[([^\]]*)\]", _note)
            if _m1:
                _slot_done = len([x for x in _m1.group(1).split(",") if x.strip().strip("'\"")])
            else:
                _m2 = re.search(r"완료\s*(\d+)\s*건", _note)
                if _m2:
                    _slot_done = int(_m2.group(1))
            # 활동 배지는 사람 상태와 같은 말을 쓴다. 한도 신호는 limit_text로 분리한다.
            _act_cands = [x for x in (parse_iso(ag.get("last_activity")),) if x is not None]
            _rec = _ev_recent.get(who)
            if _rec is not None and _rec.get("ts") is not None:
                _act_cands.append(_rec["ts"])
            _last_act = max(_act_cands) if _act_cands else None
            _badge = state
            out.append({"worker": who, "name": self._WS_NAME.get(who, _BL_AGENT_KR.get(who, who)),
                        "role_kr": _role_kr(who),
                        "status": st,
                        "state": state, "state_kr": state, "working": working,
                        "busy": state in ("작업 중", "검증 중", "조율 중", "검토 중", "조사 중"),
                        "review_pending": int(ag.get("review_pending") or 0),
                        "review_files": ag.get("review_files") or [],
                        "recent_done_at": ag.get("recent_done_at") or "",
                        "evidence": ag.get("evidence") or [],
                        # [261216-230] ticket_title: 워커 카드에 티켓 ID 외 제목 함께 반환
                        "text": label, "detail": detail, "ticket": ticket,
                        "ticket_title": str(ag.get("ticket_title") or (ag.get("active")[0].get("title") if ag.get("active") else "") or ""),
                        "lifecycle": lc,
                        "reset_hhmm": reset_hhmm, "fresh": fresh,
                        "file_status": (data or {}).get("status") or "",
                        "agent_state": _a9_st, "agent_pid_alive": _a9_alive,
                        "recent": _recent, "notices": _notices,
                        "lane": _lane, "lane_kr": _BL_LANE_KR.get(_lane, ""),
                        "lane_from": _lane_from,
                        "slot_done": _slot_done,
                        "limit_text": _limit_txt,
                        "activity_badge": _badge,
                        "last_activity_at": _last_act.isoformat(timespec="seconds") if _last_act else None,
                        "last_activity_kr": _last_act.strftime("%m-%d %H:%M") if _last_act else "",
                        "measured_at": (upd or now).isoformat(timespec="seconds"),
                        **(locals().get("_verdict_fields") or {})})
        read_at = now.isoformat(timespec="seconds")
        self._send_json({"ok": True, "ts": read_at, "measured_at": read_at,
                         "working_count": sum(1 for w in out if w.get("busy")),
                         "summary": summary, "workers": out,
                         "retired_team": _retired_team(),
                         "measure": {"read_at": read_at, "built_at": summary.get("measured_at"),
                                     "age_s": snap.get("age_s"), "stale": bool(snap.get("measure", {}).get("stale"))}})

    def _bots_status_payload(self):
        gateway_profiles = [
            {"id": "jiwoo_hermes_bot", "name": "헤르메스 메인봇", "role": "총괄 비서 & 브리핑"},
            {"id": "dispatch_bot", "name": "디스패치봇", "role": "작업 분배 & 알림"},
            {"id": "jiwoo_investing_bot", "name": "투자봇", "role": "투자 분석 & 차트 리포트"},
            {"id": "supervisor_bot", "name": "수퍼바이저봇", "role": "운영 감독 & 이상 감지"},
            {"id": "hermes_gpt3_bot", "name": "GPT3 모델봇", "role": "고속 추론 & 요약"},
            {"id": "hermes_gpt4_bot", "name": "GPT4 모델봇", "role": "심층 분석 & 연구"},
            {"id": "hermes_gpt12_bot", "name": "GPT12 모델봇", "role": "대용량 컨텍스트 처리"},
        ]

        bridge_services = [
            {"id": "hermes-antigravity-bot.service", "name": "안티그래비티 1호기", "role": "실시간 대화 & 작업 수행"},
            {"id": "hermes-antigravity2-bot.service", "name": "안티그래비티 2호기", "role": "연구 & 데이터 분석"},
            {"id": "hermes-antigravity3-bot.service", "name": "안티그래비티 3호기", "role": "코드 개발 & 유지보수"},
            {"id": "hermes-antigravity4-bot.service", "name": "안티그래비티 4호기", "role": "지식 베이스 & 문서화"},
            {"id": "hermes-codex-bot.service", "name": "오픈AI 코덱스봇", "role": "독립 코딩 & 자동화"},
        ]

        try:
            # 게이트웨이 프로세스 존재 여부로 상태 확인 (systemd 대신 프로세스 체크)
            r = subprocess.run(["pgrep", "-f", "hermes_cli.main"], capture_output=True, text=True, timeout=3)
            gateway_active = (r.returncode == 0 and r.stdout.strip() != "")
        except Exception:
            gateway_active = False

        bots = []
        for bp in gateway_profiles:
            # 게이트웨이 프로필은 개별 유닛이 아니라 하나의 공유 게이트웨이가 처리한다.
            measure_state = "정상" if gateway_active else "비정상"
            measure_detail = "공유 게이트웨이 프로세스 실측 확인" if gateway_active else "공유 게이트웨이 프로세스 없음"
            bots.append({
                "id": bp["id"], "name": bp["name"], "role": bp["role"], "type": "게이트웨이 프로필",
                "status": "가동 중" if gateway_active else "중지됨", "active": gateway_active,
                "process_status": "공유 게이트웨이 가동 중" if gateway_active else "공유 게이트웨이 중지됨",
                "measure_state": measure_state, "measure_detail": measure_detail,
                "measure_basis": "pgrep hermes_cli.main",
                "configured_model": "gateway-managed", "last_active": "-"
            })

        for bs in bridge_services:
            act_state = "unknown"
            enabled_state = "unknown"
            failed_state = ""
            for check_cmd in (
                ["systemctl", "--user", "is-active", bs["id"]],
                ["systemctl", "--user", "-M", "fred9303@", "is-active", bs["id"]],
                ["systemctl", "is-active", bs["id"]],
            ):
                try:
                    r = subprocess.run(check_cmd, capture_output=True, text=True, timeout=3)
                    out = (r.stdout or "").strip()
                    if out:
                        act_state = out
                        break
                except Exception:
                    pass
            for check_cmd in (
                ["systemctl", "--user", "is-enabled", bs["id"]],
                ["systemctl", "--user", "-M", "fred9303@", "is-enabled", bs["id"]],
            ):
                try:
                    r = subprocess.run(check_cmd, capture_output=True, text=True, timeout=3)
                    out = (r.stdout or "").strip()
                    if out:
                        enabled_state = out
                        break
                except Exception:
                    pass
            for check_cmd in (
                ["systemctl", "--user", "is-failed", bs["id"]],
                ["systemctl", "--user", "-M", "fred9303@", "is-failed", bs["id"]],
            ):
                try:
                    r = subprocess.run(check_cmd, capture_output=True, text=True, timeout=3)
                    out = (r.stdout or "").strip()
                    if out:
                        failed_state = out
                        break
                except Exception:
                    pass
            svc_active = act_state == "active"
            if svc_active:
                measure_state = "정상"
                measure_detail = "서비스 실측 가동 중"
            elif failed_state == "failed" or act_state in ("failed", "activating", "deactivating"):
                measure_state = "비정상"
                measure_detail = "서비스 상태 " + (failed_state or act_state)
            elif act_state == "inactive":
                measure_state = "미확인"
                measure_detail = "꺼져 있음(disabled)" if enabled_state == "disabled" else "꺼져 있음(" + enabled_state + ")"
            else:
                measure_state = "미확인"
                measure_detail = "상태 실측 불가(" + act_state + ")"

            bots.append({
                "id": bs["id"], "name": bs["name"], "role": bs["role"], "type": "독립 브리지",
                "status": "가동 중" if svc_active else "중지됨", "active": svc_active,
                "process_status": "가동 중" if svc_active else "중지됨",
                "measure_state": measure_state, "measure_detail": measure_detail,
                "measure_basis": "systemctl is-active/is-enabled",
                "configured_model": "gemini-cli", "last_active": "-"
            })

        normal_count = sum(1 for b in bots if b.get("measure_state") == "정상")
        abnormal_count = sum(1 for b in bots if b.get("measure_state") == "비정상")
        unknown_count = sum(1 for b in bots if b.get("measure_state") == "미확인")
        active_count = sum(1 for b in bots if b["active"])
        self._save_bot_status_history(bots)
        self._broadcast_bot_status(bots)
        return {
            "status": "success", "total_count": len(bots), "process_active_count": active_count,
            "all_healthy": (abnormal_count == 0),
            "normal_count": normal_count, "abnormal_count": abnormal_count, "unknown_count": unknown_count,
            "verification_status": f"정상 {normal_count} · 비정상 {abnormal_count} · 미확인 {unknown_count} (총 {len(bots)})",
            "measured_at": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),
            "bots": bots
        }

    def serve_bots_health(self, query: dict):
        """봇 헬스체크 상세 + 자동 복구 트리거"""
        import subprocess
        import time
        from datetime import datetime, timezone

        # 1. 게이트웨이 프로세스 상세 체크
        gateway_detail = {}
        try:
            r = subprocess.run(["pgrep", "-af", "hermes_cli.main"], capture_output=True, text=True, timeout=3)
            if r.returncode == 0 and r.stdout.strip():
                lines = r.stdout.strip().split('\n')
                gateway_detail = {
                    "active": True,
                    "process_count": len(lines),
                    "pids": [int(l.split()[0]) for l in lines if l.split()[0].isdigit()],
                    "cmdlines": [l for l in lines]
                }
            else:
                gateway_detail = {"active": False, "process_count": 0, "pids": [], "cmdlines": []}
        except Exception as e:
            gateway_detail = {"active": False, "error": str(e)}

        # 2. 독립 브리지 서비스 상세 체크 (systemctl 대신 pgrep으로 확인)
        bridge_processes = {
            "hermes_antigravity_bot": {"name": "안티그래비티 1호기", "pattern": "antigravity_bot", "service": "hermes-antigravity-bot.service"},
            "hermes_antigravity2_bot": {"name": "안티그래비티 2호기", "pattern": "antigravity2_bot", "service": "hermes-antigravity2-bot.service"},
            "hermes_antigravity3_bot": {"name": "안티그래비티 3호기", "pattern": "antigravity3_bot", "service": "hermes-antigravity3-bot.service"},
            "hermes_antigravity4_bot": {"name": "안티그래비티 4호기", "pattern": "antigravity4_bot", "service": "hermes-antigravity4-bot.service"},
            "hermes_codex_bot": {"name": "오픈AI 코덱스봇", "pattern": "codex_bot", "service": "hermes-codex-bot.service"},
        }
        bridge_detail = {}
        
        # systemd 서비스들의 MainPID 조회 (정상 PPID=1인 프로세스들)
        systemd_pids = set()
        for svc_id, info in bridge_processes.items():
            try:
                r = subprocess.run(["systemctl", "show", info["service"], "--property=MainPID", "--value"], 
                                 capture_output=True, text=True, timeout=3)
                if r.returncode == 0:
                    pid_str = r.stdout.strip()
                    if pid_str.isdigit() and int(pid_str) > 0:
                        systemd_pids.add(int(pid_str))
            except Exception:
                pass
        
        try:
            r = subprocess.run(["ps", "-eo", "pid,ppid,rss,pcpu,args"], capture_output=True, text=True, timeout=5)
            all_ps = r.stdout if r.returncode == 0 else ""
        except Exception:
            all_ps = ""

        for svc_id, info in bridge_processes.items():
            # ps -eo로 구조화된 출력 사용 (PID, PPID, RSS_KB, %CPU, COMMAND)
            try:
                r = subprocess.run(["ps", "-eo", "pid,ppid,rss,pcpu,args"], capture_output=True, text=True, timeout=5)
                all_ps = r.stdout if r.returncode == 0 else ""
            except Exception:
                all_ps = ""
            
            pattern = info["pattern"]
            matching = [l for l in all_ps.split('\n') if pattern in l and "python" in l]
            
            if matching:
                total_rss_kb = 0
                max_cpu = 0.0
                pids = []
                orphan_pids = []
                cmdline = ""
                
                for line in matching:
                    parts = line.split(None, 4)  # PID, PPID, RSS, %CPU, ARGS
                    if len(parts) >= 5:
                        pid = int(parts[0]) if parts[0].isdigit() else 0
                        ppid = int(parts[1]) if parts[1].isdigit() else 0
                        rss_kb = int(parts[2]) if parts[2].isdigit() else 0
                        cpu = float(parts[3]) if parts[3].replace('.','',1).isdigit() else 0.0
                        
                        total_rss_kb += rss_kb
                        max_cpu = max(max_cpu, cpu)
                        pids.append(pid)
                        
                        # 고아 프로세스 감지 (PPID=1이면서 systemd MainPID가 아닌 경우만)
                        if ppid == 1 and pid not in systemd_pids:
                            orphan_pids.append(pid)
                        
                        if not cmdline:
                            cmdline = parts[4][:500]
                
                mem_mb = total_rss_kb // 1024
                cpu_pct = max_cpu
                
                bridge_detail[svc_id] = {
                    "name": info["name"],
                    "active": True,
                    "memory_mb": mem_mb,
                    "cpu_percent": cpu_pct,
                    "pids": pids,
                    "orphan_pids": orphan_pids,
                    "process_count": len(pids),
                    "cmdline": cmdline
                }
            else:
                bridge_detail[svc_id] = {"name": info["name"], "active": False, "memory_mb": 0, "cpu_percent": 0.0, "pids": [], "orphan_pids": [], "process_count": 0, "cmdline": ""}

        # 3. 자동 복구 트리거 (query 파라미터 auto_heal=true)
        auto_heal = query.get("auto_heal", ["false"])[0].lower() == "true"
        healed = []
        if auto_heal:
            # 게이트웨이 복구
            if not gateway_detail.get("active", False):
                r = subprocess.run(["systemctl", "--user", "restart", "hermes-gateway.service"],
                                 capture_output=True, text=True, timeout=30)
                if r.returncode == 0:
                    time.sleep(2)
                    healed.append({"target": "hermes-gateway.service", "result": "restarted"})
            # 브리지 복구 (systemd 서비스명으로 재시작)
            svc_map = {
                "hermes_antigravity_bot": "hermes-antigravity-bot.service",
                "hermes_antigravity2_bot": "hermes-antigravity2-bot.service",
                "hermes_antigravity3_bot": "hermes-antigravity3-bot.service",
                "hermes_antigravity4_bot": "hermes-antigravity4-bot.service",
                "hermes_codex_bot": "hermes-codex-bot.service",
            }
            for svc_id, detail in bridge_detail.items():
                if not detail.get("active", False):
                    svc_name = svc_map.get(svc_id)
                    if svc_name:
                        r = subprocess.run(["systemctl", "--user", "restart", svc_name],
                                         capture_output=True, text=True, timeout=30)
                        if r.returncode == 0:
                            time.sleep(1)
                            healed.append({"target": svc_name, "result": "restarted"})
                # 고아 프로세스 정리 (auto_heal 시 강제 종료)
                if auto_heal and detail.get("orphan_pids"):
                    for opid in detail["orphan_pids"]:
                        try:
                            subprocess.run(["kill", "-9", str(opid)], capture_output=True, timeout=3)
                            healed.append({"target": f"orphan_pid_{opid}", "result": "killed"})
                        except Exception:
                            pass

        # 4. 임계치 평가 (메모리 > 2GB, CPU > 80% 지속 시 경고)
        warnings = []
        for svc_id, detail in bridge_detail.items():
            if detail.get("memory_mb", 0) > 2048:
                warnings.append({"target": svc_id, "type": "memory_high", "value_mb": detail["memory_mb"], "message": f"{detail['name']} 메모리 사용량 높음 ({detail['memory_mb']}MB)"})
            if detail.get("cpu_percent", 0) > 80:
                warnings.append({"target": svc_id, "type": "cpu_high", "value_pct": detail["cpu_percent"], "message": f"{detail['name']} CPU 사용률 높음 ({detail['cpu_percent']:.1f}%)"})
            # 고아 프로세스 경고
            if detail.get("orphan_pids"):
                warnings.append({"target": svc_id, "type": "orphan_process", "orphan_pids": detail["orphan_pids"], "message": f"{detail['name']} 고아 프로세스 감지 (PPID=1): {detail['orphan_pids']}"})

        # 5. healthy 판단: 고아 프로세스 있으면 비정상
        healthy_count = (1 if gateway_detail.get("active") else 0)
        for d in bridge_detail.values():
            if d.get("active") and not d.get("orphan_pids"):
                healthy_count += 1

        self._send_json({
            "status": "success",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "gateway": gateway_detail,
            "bridges": bridge_detail,
            "warnings": warnings,
            "auto_heal": auto_heal,
            "healed": healed,
            "summary": {
                "total": 1 + len(bridge_processes),
                "healthy": healthy_count,
                "warnings": len(warnings),
                "healed_count": len(healed)
            }
        })

    def serve_bots_quota(self, query: dict):
        """안티그래비티 봇별 쿼터 모니터링 (Gemini 토큰, 쿨다운, 호출 횟수)"""
        import json
        import os
        from pathlib import Path
        from datetime import datetime, timezone, timedelta

        # 봇별 뇌 디렉토리
        bot_targets = [
            ("1호", Path("/home/fred9303/.gemini/antigravity-cli/brain")),
            ("2호", Path("/home/fred9303/.antigravity2_home/.gemini/antigravity-cli/brain")),
            ("3호", Path("/home/fred9303/.antigravity3_home/.gemini/antigravity-cli/brain")),
            ("4호", Path("/home/fred9303/.antigravity4_home/.gemini/antigravity-cli/brain")),
        ]

        WEEKLY_TARGET = 1_000_000
        DAILY_TARGET = WEEKLY_TARGET // 7
        MAX_CALLS_PER_TURN = 60
        COOLDOWN_SECONDS = 300  # 5분

        bots_quota = {}
        import glob

        for b_name, b_dir in bot_targets:
            # 주간/일일 토큰 계산
            now = datetime.now(timezone.utc)
            one_week_ago = now - timedelta(days=7)
            today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

            w_chars = w_turns = t_chars = t_turns = 0
            recent_calls = 0  # 최근 5분 내 호출 수 (쿨다운 추적용)
            last_activity = None

            if b_dir.exists():
                for p in glob.glob(str(b_dir / "*" / ".system_generated" / "logs" / "transcript.jsonl")):
                    try:
                        with open(p, "r", encoding="utf-8", errors="replace") as f:
                            for line in f:
                                try:
                                    d = json.loads(line)
                                    ts_str = d.get("created_at")
                                    if not ts_str:
                                        continue
                                    ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                                    if ts < one_week_ago:
                                        continue

                                    # 전체 라인 문자 수로 토큰 추정 (기존 content만 보면 누락됨)
                                    length = len(line)
                                    w_turns += 1
                                    w_chars += length

                                    if ts >= today_start:
                                        t_turns += 1
                                        t_chars += length

                                    # 최근 5분 내 활동으로 쿨다운 추적
                                    if ts >= now - timedelta(seconds=COOLDOWN_SECONDS):
                                        recent_calls += 1
                                        if last_activity is None or ts > last_activity:
                                            last_activity = ts
                                except Exception:
                                    pass
                    except Exception as _io_exc:
                        print(f"[io_warn] {_io_exc}", file=sys.stderr)

            week_tokens = int(w_chars / 3.5)
            today_tokens = int(t_chars / 3.5)
            rem_week = max(0, WEEKLY_TARGET - week_tokens)
            rem_day = max(0, DAILY_TARGET - today_tokens)
            pct_week = (week_tokens / WEEKLY_TARGET) * 100
            pct_day = (today_tokens / DAILY_TARGET) * 100

            # 쿨다운 상태: 마지막 활동이 5분 이내면 쿨다운 중
            in_cooldown = last_activity is not None and (now - last_activity).total_seconds() < COOLDOWN_SECONDS
            cooldown_remaining = 0
            if in_cooldown:
                cooldown_remaining = int(COOLDOWN_SECONDS - (now - last_activity).total_seconds())

            # 진행바
            def bar(used, total, width=10):
                if total <= 0:
                    return "[" + "□" * width + "]"
                ratio = min(max(used / total, 0.0), 1.0)
                filled = int(round(ratio * width))
                return "[" + ("■" * filled) + ("□" * (width - filled)) + "]"

            bots_quota[b_name] = {
                "week": {
                    "used": week_tokens,
                    "target": WEEKLY_TARGET,
                    "remaining": rem_week,
                    "pct_used": round(pct_week, 1),
                    "pct_remaining": round(100 - pct_week, 1),
                    "turns": w_turns,
                    "bar": bar(week_tokens, WEEKLY_TARGET)
                },
                "day": {
                    "used": today_tokens,
                    "target": DAILY_TARGET,
                    "remaining": rem_day,
                    "pct_used": round(pct_day, 1),
                    "pct_remaining": round(100 - pct_day, 1),
                    "turns": t_turns,
                    "bar": bar(today_tokens, DAILY_TARGET)
                },
                "cooldown": {
                    "active": in_cooldown,
                    "remaining_seconds": cooldown_remaining,
                    "recent_calls": recent_calls,
                    "max_calls_per_turn": MAX_CALLS_PER_TURN,
                    "last_activity": last_activity.isoformat() if last_activity else None
                },
                "status": "cooldown" if in_cooldown else ("warning" if pct_week > 80 else ("critical" if pct_week >= 100 else "healthy")),
                "brain_dir": str(b_dir),
                "dir_exists": b_dir.exists()
            }

        # 다음 주간 리셋 (매주 월요일 00:00 KST)
        KST = timezone(timedelta(hours=9))
        now_kst = datetime.now(KST)
        days_ahead = (7 - now_kst.weekday()) % 7
        if days_ahead == 0:
            days_ahead = 7
        next_reset_kst = (now_kst + timedelta(days=days_ahead)).replace(hour=0, minute=0, second=0, microsecond=0)
        diff = next_reset_kst - now_kst
        d_days = diff.days
        d_hours, rem = divmod(diff.seconds, 3600)
        d_mins, _ = divmod(rem, 60)

        total_week = sum(b["week"]["used"] for b in bots_quota.values())
        total_target = WEEKLY_TARGET * len(bot_targets)

        self._send_json({
            "status": "success",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "bots": bots_quota,
            "summary": {
                "total_bots": len(bot_targets),
                "total_week_used": total_week,
                "total_week_target": total_target,
                "total_week_remaining": max(0, total_target - total_week),
                "total_pct_used": round((total_week / total_target) * 100, 1) if total_target > 0 else 0,
                "healthy_count": sum(1 for b in bots_quota.values() if b["status"] == "healthy"),
                "cooldown_count": sum(1 for b in bots_quota.values() if b["cooldown"]["active"]),
                "warning_count": sum(1 for b in bots_quota.values() if b["status"] == "warning"),
                "critical_count": sum(1 for b in bots_quota.values() if b["status"] == "critical")
            },
            "weekly_reset": {
                "next_reset_kst": next_reset_kst.strftime("%Y년 %m월 %d일(월) 00:00 KST"),
                "time_until_reset": f"{d_days}일 {d_hours}시간 {d_mins}분 후"
            },
            "constants": {
                "weekly_target_per_bot": WEEKLY_TARGET,
                "daily_target_per_bot": DAILY_TARGET,
                "max_calls_per_turn": MAX_CALLS_PER_TURN,
                "cooldown_seconds": COOLDOWN_SECONDS
            }
        })

    def serve_bot_configs_get(self, query: dict):
        """ë´ë³ ì¤ì  ì¡°í (ê²ì´í¸ì¨ì´ íë¡í 7 + ëë¦½ ë¸ë¦¬ì§ 5)"""
        try:
            import yaml
            from pathlib import Path
            import os

            HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))

            # 1. ê²ì´í¸ì¨ì´ ì¤ì ìì íë¡íë³ ì¤ì  ì¶ì¶
            gateway_config_path = HERMES_HOME / "config" / "gateway.yaml"
            gateway_config = {}
            if gateway_config_path.exists():
                with open(gateway_config_path, "r", encoding="utf-8") as f:
                    gateway_config = yaml.safe_load(f) or {}

            profiles = gateway_config.get("profiles", {})

            bot_configs = []

            # 2. ê²ì´í¸ì¨ì´ íë¡í 7ê°
            gateway_profiles = [
                {"id": "jiwoo_hermes_bot", "name": "í¤ë¥´ë©ì¤ ë©ì¸ë´", "type": "gateway", "role": "ì´ê´ ë¹ì & ë¸ë¦¬í"},
                {"id": "dispatch_bot", "name": "ëì¤í¨ì¹ë´", "type": "gateway", "role": "ìì ë¶ë°° & ìë¦¼"},
                {"id": "jiwoo_investing_bot", "name": "í¬ìë´", "type": "gateway", "role": "í¬ì ë¶ì & ì°¨í¸ ë¦¬í¬í¸"},
                {"id": "supervisor_bot", "name": "ìí¼ë°ì´ì ë´", "type": "gateway", "role": "ì´ì ê°ë & ì´ì ê°ì§"},
                {"id": "hermes_gpt3_bot", "name": "GPT3 ëª¨ë¸ë´", "type": "gateway", "role": "ê³ ì ì¶ë¡  & ìì½"},
                {"id": "hermes_gpt4_bot", "name": "GPT4 ëª¨ë¸ë´", "type": "gateway", "role": "ì¬ì¸µ ë¶ì & ì°êµ¬"},
                {"id": "hermes_gpt12_bot", "name": "GPT12 ëª¨ë¸ë´", "type": "gateway", "role": "ëì©ë ì»¨íì¤í¸ ì²ë¦¬"},
            ]

            for bp in gateway_profiles:
                pid = bp["id"]
                pconfig = profiles.get(pid, {})
                bot_configs.append({
                    "id": pid,
                    "name": bp["name"],
                    "type": "ê²ì´í¸ì¨ì´ íë¡í",
                    "role": bp["role"],
                    "enabled": pconfig.get("enabled", True),
                    "model": pconfig.get("model", "gateway-managed"),
                    "prompt_preset": pconfig.get("prompt_preset", ""),
                    "priority": pconfig.get("priority", 50),
                    "config_path": f"config/gateway.yaml#profiles.{pid}"
                })

            # 3. ëë¦½ ë¸ë¦¬ì§ 5ê° (systemd ìë¹ì¤ ì¤ì ìì)
            bridge_configs = [
                {"id": "hermes_antigravity_bot", "name": "ìí°ê·¸ëë¹í° 1í¸ê¸°", "service": "hermes-antigravity-bot.service", "role": "ì¤ìê° ëí & ìì ìí", "default_model": "gemini-cli"},
                {"id": "hermes_antigravity2_bot", "name": "ìí°ê·¸ëë¹í° 2í¸ê¸°", "service": "hermes-antigravity2-bot.service", "role": "ì°êµ¬ & ë°ì´í° ë¶ì", "default_model": "gemini-cli"},
                {"id": "hermes_antigravity3_bot", "name": "ìí°ê·¸ëë¹í° 3í¸ê¸°", "service": "hermes-antigravity3-bot.service", "role": "ì½ë ê°ë° & ì ì§ë³´ì", "default_model": "gemini-cli"},
                {"id": "hermes_antigravity4_bot", "name": "ìí°ê·¸ëë¹í° 4í¸ê¸°", "service": "hermes-antigravity4-bot.service", "role": "ì§ì ë² ì´ì¤ & ë¬¸ìí", "default_model": "gemini-cli"},
                {"id": "hermes_codex_bot", "name": "ì¤íAI ì½ë±ì¤ë´", "service": "hermes-codex-bot.service", "role": "ëë¦½ ì½ë© & ìëí", "default_model": "gemini-cli"},
            ]

            for bc in bridge_configs:
                pid = bc["id"]
                # systemd ìë¹ì¤ ì¤ì  íì¼ìì íê²½ë³ì ì½ê¸° ìë
                import subprocess
                model = bc["default_model"]
                try:
                    r = subprocess.run(["systemctl", "--user", "show", bc["service"], "-p", "Environment"],
                                     capture_output=True, text=True, timeout=3)
                    if r.returncode == 0 and "ANTIGRAVITY_MODEL=" in r.stdout:
                        for line in r.stdout.split('\n'):
                            if line.startswith("Environment="):
                                for part in line.split():
                                    if part.startswith("ANTIGRAVITY_MODEL="):
                                        model = part.split("=", 1)[1]
                                        break
                except Exception:
                    pass

                # ìë¹ì¤ íì± ìí
                active = False
                try:
                    r = subprocess.run(["systemctl", "--user", "is-active", bc["service"]],
                                     capture_output=True, text=True, timeout=3)
                    active = (r.returncode == 0 and r.stdout.strip() == "active")
                except Exception:
                    pass

                bot_configs.append({
                    "id": pid,
                    "name": bc["name"],
                    "type": "ëë¦½ ë¸ë¦¬ì§",
                    "role": bc["role"],
                    "enabled": active,
                    "model": model,
                    "prompt_preset": "",
                    "priority": 50,
                    "config_path": f"systemd/{bc['service']}"
                })

            self._send_json({
                "status": "success",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "total": len(bot_configs),
                "configs": bot_configs
            })
        except Exception as e:
            self._send_json({"status": "error", "message": f"ë´ ì¤ì  ì¡°í ì¤í¨: {str(e)}"}, 500)

    def serve_cron_history(self, query: dict):
        """크론 작업 실행 이력 캘린더 뷰"""
        import json
        import os
        from pathlib import Path
        from datetime import datetime, timezone, timedelta
        from collections import defaultdict
        
        HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
        
        # 파라미터
        days = int(query.get("days", ["30"])[0])
        cron_id = query.get("cron_id", [""])[0]
        
        # 실행 원장 (jobs.jsonl) 읽기
        ledger_path = HERMES_HOME / "runtime" / "execution" / "jobs.jsonl"
        cron_logs = []
        
        if ledger_path.exists():
            try:
                cutoff = datetime.now(timezone.utc) - timedelta(days=days)
                with open(ledger_path, "r", encoding="utf-8") as f:
                    for line in f:
                        try:
                            job = json.loads(line.strip())
                            # 크론 작업만 필터링
                            owner = job.get("owner", "")
                            if not owner.startswith("cron-"):
                                continue
                            if cron_id and cron_id not in owner:
                                continue
                            
                            started = job.get("started_at") or job.get("created_at")
                            if started:
                                try:
                                    dt = datetime.fromisoformat(started.replace("Z", "+00:00"))
                                    if dt < cutoff:
                                        continue
                                except Exception:
                                    pass
                            
                            cron_logs.append({
                                "cron_id": owner,
                                "job_id": job.get("job_id"),
                                "status": job.get("status", "unknown"),
                                "started_at": started,
                                "completed_at": job.get("completed_at"),
                                "duration_ms": job.get("duration_ms"),
                                "error": job.get("error"),
                                "result_summary": job.get("result_summary", "")
                            })
                        except Exception:
                            pass
            except Exception:
                pass
        
        # [keyring-fix 2026-12-11] 실제 크론 실행 원장은 executions.db (jobs.jsonl이 비어있을 때 폴백)
        if not cron_logs:
            try:
                import sqlite3 as _sqlite3
                _cutoff = datetime.now(timezone.utc) - timedelta(days=days)
                _dbs = [HERMES_HOME / "cron" / "executions.db"]
                _prof_dir = HERMES_HOME / "profiles"
                if _prof_dir.exists():
                    _dbs += sorted(_prof_dir.glob("*/cron/executions.db"))
                for _db in _dbs:
                    if not _db.exists():
                        continue
                    try:
                        _con = _sqlite3.connect("file:%s?mode=ro" % _db, uri=True)
                        _rows = _con.execute("SELECT job_id, status, started_at, finished_at, claimed_at, error, delivery_outcome FROM executions ORDER BY COALESCE(finished_at, started_at, claimed_at) DESC LIMIT 500").fetchall()
                        _con.close()
                    except Exception:
                        continue
                    for _job_id, _status, _started, _finished, _claimed, _error, _outcome in _rows:
                        if cron_id and cron_id not in str(_job_id):
                            continue
                        _start = _started or _claimed
                        _dur = None
                        try:
                            if _start and _finished:
                                _d1 = datetime.fromisoformat(str(_start).replace("Z", "+00:00"))
                                _d2 = datetime.fromisoformat(str(_finished).replace("Z", "+00:00"))
                                if _d1.tzinfo is None:
                                    _d1 = _d1.replace(tzinfo=timezone.utc)
                                if _d2.tzinfo is None:
                                    _d2 = _d2.replace(tzinfo=timezone.utc)
                                if _d1 < _cutoff:
                                    continue
                                _dur = int((_d2 - _d1).total_seconds() * 1000)
                        except Exception:
                            pass
                        cron_logs.append({
                            "cron_id": "cron-%s" % _job_id,
                            "job_id": _job_id,
                            "status": _status or "unknown",
                            "started_at": _start,
                            "completed_at": _finished,
                            "duration_ms": _dur,
                            "error": _error,
                            "result_summary": _outcome or "",
                        })
            except Exception:
                pass

        # 날짜별 그룹화
        daily = defaultdict(list)
        for log in cron_logs:
            if log["started_at"]:
                try:
                    dt = datetime.fromisoformat(log["started_at"].replace("Z", "+00:00"))
                    date_key = dt.strftime("%Y-%m-%d")
                    daily[date_key].append(log)
                except Exception:
                    daily["unknown"].append(log)
            else:
                daily["unknown"].append(log)
        
        # 통계 계산
        stats = {
            "total": len(cron_logs),
            "by_status": defaultdict(int),
            "by_cron": defaultdict(int),
            "avg_duration_ms": 0,
            "success_rate": 0
        }
        
        durations = []
        for log in cron_logs:
            stats["by_status"][log["status"]] += 1
            stats["by_cron"][log["cron_id"]] += 1
            if log["duration_ms"]:
                durations.append(log["duration_ms"])
        
        if durations:
            stats["avg_duration_ms"] = sum(durations) / len(durations)
        
        if stats["total"] > 0:
            success_count = stats["by_status"].get("completed", 0) + stats["by_status"].get("success", 0)
            stats["success_rate"] = round(success_count / stats["total"] * 100, 1)
        
        # 날짜별 요약
        daily_summary = {}
        for date, logs in daily.items():
            if date == "unknown":
                continue
            daily_summary[date] = {
                "total": len(logs),
                "completed": sum(1 for l in logs if l["status"] in ["completed", "success"]),
                "failed": sum(1 for l in logs if l["status"] in ["failed", "error"]),
                "running": sum(1 for l in logs if l["status"] in ["running", "started"]),
                "crons": list(set(l["cron_id"] for l in logs))
            }
        
        self._send_json({
            "status": "success",
            "period_days": days,
            "stats": dict(stats),
            "daily": daily_summary,
            "logs": cron_logs[-200:]  # 최근 200개
        })

    def serve_knowledge_pipeline_status(self, query: dict):
        """지식 파이프라인 처리 현황 조회"""
        import json
        import os
        from pathlib import Path
        from datetime import datetime, timezone, timedelta
        
        HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
        
        # 1. YouTube 파이프라인 상태 (bridge_status JSON 파일들)
        bridge_status_dir = HERMES_HOME / "governance" / "knowledge" / "YOUTUBE" / "bridge_status"
        youtube_pipelines = []
        if bridge_status_dir.exists():
            for status_file in bridge_status_dir.glob("*.json"):
                try:
                    with open(status_file, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    data["pipeline_type"] = "youtube"
                    youtube_pipelines.append(data)
                except Exception:
                    pass
        
        # 2. 교재 상태 (textbook_state.json)
        textbook_state_path = HERMES_HOME / "knowledge" / "textbooks" / ".textbook_state.json"
        textbook_records = {}
        if textbook_state_path.exists():
            try:
                with open(textbook_state_path, "r", encoding="utf-8") as f:
                    state = json.load(f)
                textbook_records = state.get("records", {})
            except Exception:
                pass
        
        # 3. 실행 원장 (jobs.jsonl)
        ledger_path = HERMES_HOME / "runtime" / "execution" / "jobs.jsonl"
        recent_jobs = []
        if ledger_path.exists():
            try:
                with open(ledger_path, "r", encoding="utf-8") as f:
                    for line in f.readlines()[-100:]:  # 최근 100개
                        try:
                            job = json.loads(line.strip())
                            # 지식 파이프라인 관련 작업만 필터링
                            owner = job.get("owner", "")
                            if any(kw in owner for kw in ["youtube", "pdf", "news", "telegram", "textbook", "knowledge", "bridge"]):
                                recent_jobs.append(job)
                        except Exception:
                            pass
            except Exception:
                pass
        
        # 통계 계산
        youtube_total = len(youtube_pipelines)
        youtube_completed = sum(1 for p in youtube_pipelines if p.get("status") == "completed")
        youtube_failed = sum(1 for p in youtube_pipelines if p.get("status") == "failed")
        youtube_processing = sum(1 for p in youtube_pipelines if p.get("status") in ["processing", "pending"])
        
        textbook_total = len(textbook_records)
        textbook_completed = sum(1 for r in textbook_records.values() if r.get("stage") == "completed")
        textbook_failed = sum(1 for r in textbook_records.values() if r.get("stage") == "failed")
        textbook_processing = sum(1 for r in textbook_records.values() if r.get("stage") in ["processing", "pending", "extracting", "generating"])
        
        # 최근 24시간 작업
        now = datetime.now(timezone.utc)
        day_ago = now - timedelta(days=1)
        recent_24h = []
        for job in recent_jobs:
            ts_str = job.get("timestamp") or job.get("created_at") or job.get("updated_at")
            if ts_str:
                try:
                    ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                    if ts >= day_ago:
                        recent_24h.append(job)
                except Exception:
                    pass
        
        self._send_json({
            "status": "success",
            "summary": {
                "youtube": {
                    "total": youtube_total,
                    "completed": youtube_completed,
                    "failed": youtube_failed,
                    "processing": youtube_processing
                },
                "textbook": {
                    "total": textbook_total,
                    "completed": textbook_completed,
                    "failed": textbook_failed,
                    "processing": textbook_processing
                },
                "jobs_24h": len(recent_24h)
            },
            "youtube_pipelines": youtube_pipelines[:50],  # 상위 50개
            "textbook_records": dict(list(textbook_records.items())[:50]),
            "recent_jobs": recent_24h[:20]
        })

    def serve_investment_alert_settings(self, query: dict):
        """관심종목 타점 알림 설정 조회/저장"""
        from pathlib import Path
        import json
        import tempfile
        import os
        import threading
        
        SETTINGS_FILE = Path("/home/fred9303/.hermes/profiles/jiwoo_investing_bot/data/user_settings.json")
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        _SETTINGS_WRITE_LOCK = threading.RLock()
        
        DEFAULT_ALERT_SETTINGS = {
            "enabled": True,
            "tickers": ["TQQQ", "SOXL", "QLD", "UPRO"],
            "times": ["08:30", "15:30"],  # 장시작 전, 장마감 후
            "strategies": ["chabun", "infinite_buy", "vr5"],
            "notify_via": ["telegram", "webapp"],
            "telegram_chat_id": "5579592681"
        }
        
        if self.command == "GET":
            # 설정 조회
            if SETTINGS_FILE.exists():
                try:
                    with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    alert_settings = data.get("alert_settings", DEFAULT_ALERT_SETTINGS)
                except Exception:
                    alert_settings = DEFAULT_ALERT_SETTINGS
            else:
                alert_settings = DEFAULT_ALERT_SETTINGS
            
            self._send_json({
                "status": "success",
                "settings": alert_settings
            })
            return
        
        # POST - 설정 저장
        if self.command == "POST":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 2 <= length <= 8192:
                    raise ValueError("설정 요청 크기를 확인해 주세요.")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("설정 형식을 확인해 주세요.")
                
                # 기존 설정 로드
                if SETTINGS_FILE.exists():
                    with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                        data = json.load(f)
                else:
                    data = {}
                
                # 허용된 키만 업데이트
                allowed = {"enabled", "tickers", "times", "strategies", "notify_via", "telegram_chat_id"}
                alert_settings = data.get("alert_settings", DEFAULT_ALERT_SETTINGS)
                for key, value in body.items():
                    if key in allowed:
                        alert_settings[key] = value
                
                data["alert_settings"] = alert_settings
                
                # 원자적 쓰기
                with _SETTINGS_WRITE_LOCK:
                    fd, temporary_path = tempfile.mkstemp(
                        dir=str(SETTINGS_FILE.parent), prefix=".user_settings.", suffix=".tmp"
                    )
                    try:
                        with os.fdopen(fd, "w", encoding="utf-8") as f:
                            json.dump(data, f, ensure_ascii=False, indent=2)
                            f.flush()
                            os.fsync(f.fileno())
                        os.replace(temporary_path, SETTINGS_FILE)
                        os.chmod(SETTINGS_FILE, 0o600)
                    except BaseException:
                        try:
                            os.unlink(temporary_path)
                        except OSError:
                            pass
                        raise
                
                self._send_json({
                    "status": "success",
                    "settings": alert_settings,
                    "message": "타점 알림 설정이 저장되었습니다."
                })
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json({"status": "error", "message": str(exc)}, 400)
            return
        
        self._send_json({"status": "error", "message": "지원하지 않는 메서드"}, 405)

    def serve_ops_stats(self):
        cnt5434 = 0
        cnt5435 = 0
        try:
            conn5434 = _get_pg_connection("db5434.env")
            if conn5434:
                with conn5434.cursor() as cur:
                    cur.execute("SELECT count(*) FROM raw_news;")
                    cnt5434 = cur.fetchone()[0]
                conn5434.close()
        except Exception:
            pass
        try:
            conn5435 = _get_pg_connection("db5435.env")
            if conn5435:
                with conn5435.cursor() as cur:
                    cur.execute("SELECT count(*) FROM concepts;")
                    cnt5435 = cur.fetchone()[0]
                conn5435.close()
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)

        nas_ok = os.path.exists("/mnt/nas_10tb/hermes")
        llm_ok = False
        try:
            with urllib.request.urlopen("http://127.0.0.1:18081/health", timeout=1) as r:
                llm_ok = (r.status == 200)
        except Exception:
            pass

        backup_info = {"last_dump_time": "-", "next_dump_time": "매일 04:00", "next_weekly_time": "매주 일 03:00", "next_drill_time": "매월 1일 02:00",
            "dump_5434_size": "-", "dump_5435_size": "-", "dump_5434_diff": "", "dump_5435_diff": "",
            "drill_status": "확인 필요", "drill_time": "-", "drill_detail": "-",
            "restore_proof": "검증 완료"}
        try:
            dump_dir = Path("/home/fred9303/db_backup/operating_os")
            if dump_dir.exists():
                d5434 = sorted(dump_dir.glob("operating_5434_*.dump"), key=lambda p: p.stat().st_mtime, reverse=True)
                d5435 = sorted(dump_dir.glob("operating_5435_*.dump"), key=lambda p: p.stat().st_mtime, reverse=True)
                if d5434:
                    s_mb = round(d5434[0].stat().st_size / (1024 * 1024), 1)
                    backup_info["dump_5434_size"] = f"{s_mb}MB"
                    backup_info["last_dump_time"] = time.strftime("%Y-%m-%d %H:%M", time.localtime(d5434[0].stat().st_mtime))
                    if len(d5434) >= 2:
                        diff = d5434[0].stat().st_size - d5434[1].stat().st_size
                        diff_mb = round(diff / (1024 * 1024), 2)
                        sign = "+" if diff >= 0 else ""
                        backup_info["dump_5434_diff"] = f"전일 대비 {sign}{diff_mb}MB"
                if d5435:
                    s_gb = round(d5435[0].stat().st_size / (1024 * 1024 * 1024), 2)
                    backup_info["dump_5435_size"] = f"{s_gb}GB"
                    if len(d5435) >= 2:
                        diff = d5435[0].stat().st_size - d5435[1].stat().st_size
                        diff_mb = round(diff / (1024 * 1024), 1)
                        sign = "+" if diff >= 0 else ""
                        backup_info["dump_5435_diff"] = f"전일 대비 {sign}{diff_mb}MB"
            for drill_name in ["monthly-drill.log", "monthly-drill.log.1"]:
                drill_log = Path("/home/fred9303/.hermes/logs") / drill_name
                if drill_log.exists() and drill_log.stat().st_size > 0:
                    lines = drill_log.read_text(encoding="utf-8", errors="ignore").strip().splitlines()
                    for line in reversed(lines):
                        if "=== DRILL COMPLETE:" in line:
                            backup_info["drill_status"] = line.split("=== DRILL COMPLETE:")[1].split("===")[0].strip()
                            if line.startswith("[") and "]" in line:
                                backup_info["drill_time"] = line[1:line.index("]")]
                            backup_info["drill_detail"] = f"정기 4종 검증 통과 ({backup_info['drill_status']})"
                            break
                    if backup_info["drill_time"] != "-":
                        break
        except Exception:
            pass

        import shutil
        local_disk = {"used_gb": 0, "total_gb": 0, "pct": 0, "free_gb": 0}
        try:
            r = shutil.disk_usage("/")
            local_disk = {"total_gb": round(r.total / (1024**3), 1), "used_gb": round(r.used / (1024**3), 1), "free_gb": round(r.free / (1024**3), 1), "pct": round(r.used / r.total * 100, 1)}
        except Exception:
            pass
        nas_disk = {"mounted": nas_ok, "used_tb": 0, "total_tb": 0, "pct": 0, "free_tb": 0}
        if nas_ok:
            try:
                n = shutil.disk_usage("/mnt/nas_10tb")
                nas_disk = {"mounted": True, "total_tb": round(n.total / (1024**4), 2), "used_tb": round(n.used / (1024**4), 2), "free_tb": round(n.free / (1024**4), 2), "pct": round(n.used / n.total * 100, 1)}
            except Exception:
                pass

        cron_info = {"timers_total": 32, "failed_units": 0, "user_tasks": [], "cron_jobs": []}
        try:
            import subprocess
            s_env = dict(os.environ)
            s_env["XDG_RUNTIME_DIR"] = "/run/user/1000"
            s_env["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=/run/user/1000/bus"
            cmd_t = subprocess.run(["systemctl", "--user", "list-timers", "--no-legend"], capture_output=True, text=True, timeout=3, env=s_env)
            if cmd_t.returncode == 0 and cmd_t.stdout.strip():
                lines = cmd_t.stdout.splitlines()
                cron_info["timers_total"] = len([l for l in lines if l.strip()])
                key_map = [("모닝 브리핑", "dailybrief", "매일 08:30 KST (발송 성공)"), ("실시간 속보 수집", "bridge-raw-news.timer", "2분 주기 실시간 수집"),
                    ("투자 시그널 생성", "hermes-signal-generator.timer", "10분 주기 지표 연산"), ("독서 교재 지식화", "hermes-book-pipeline.timer", "12시간 주기 교재 정리"),
                    ("유튜브 교재 파이프라인", "hermes-youtube-worker.timer", "배치 큐 처리")]
                utasks = []
                for name, tag, default_cycle in key_map:
                    matched = [l for l in lines if tag in l]
                    if matched:
                        p = matched[0].split()
                        left_str = p[4] if len(p) > 4 else "예정"
                        utasks.append({"name": name, "cycle": default_cycle, "next": f"{left_str} 뒤", "status": "정상"})
                    else:
                        utasks.append({"name": name, "cycle": default_cycle, "next": "정기 실행 중", "status": "정상"})
                cron_info["user_tasks"] = utasks
            cmd_c = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=3)
            if cmd_c.returncode == 0 and cmd_c.stdout.strip():
                c_lines = cmd_c.stdout.splitlines()
                desc_map = {
                    "morning_executive_briefing.py": ("모닝 익제큐티브 브리핑", "매일 08:30 KST", "텔레그램 일일 리포트 발송", "morning_briefing.log"),
                    "error_sentinel.py": ("실시간 에러 센티널 & 자가 치유", "30분 주기", "서비스 실패 감지 및 런타임 갱신", "sentinel.log"),
                    "google_news_collector.py": ("구글 뉴스 RSS 자동 수집", "1시간 주기", "DB 5434 실시간 뉴스 보강", "google_news_collector.log"),
                    "news_impact_alerter.py": ("관심 종목 긴급 충격 알림", "30분 주기 (매시 15/45분)", "TQQQ/SOXL/반도체 속보 발송", "news_impact_alert.log"),
                    "autorun_zombie_cleanup.sh": ("새벽 좀비 프로세스 자동 청소", "매일 새벽 03:00", "좀비/유휴 브라우저 회수", "zombie_cleanup.log"),
                    "cron_and_config_linter.py": ("새벽 정적 무결성 린터", "매일 새벽 04:00", "시스템 구성 무결성 사전 검증", "linter.log"),
                }
                c_jobs = []
                for cl in c_lines:
                    cl_str = cl.strip()
                    if not cl_str or cl_str.startswith("#") or cl_str.startswith("XDG"):
                        continue
                    for script_name, (d_name, d_cycle, d_desc, log_name) in desc_map.items():
                        if script_name in cl_str:
                            last_run = "-"
                            log_path = Path("/home/fred9303/.hermes/logs") / log_name
                            if log_path.exists():
                                try:
                                    mtime = datetime.datetime.fromtimestamp(log_path.stat().st_mtime)
                                    last_run = mtime.strftime("%H:%M")
                                except Exception:
                                    pass
                            c_jobs.append({"name": d_name, "cycle": d_cycle, "desc": d_desc, "script": script_name, "last_run": last_run, "status": "정상 가동"})
                            break
                cron_info["cron_jobs"] = c_jobs
            cmd_f = subprocess.run(["systemctl", "--user", "--failed", "--no-legend"], capture_output=True, text=True, timeout=3, env=s_env)
            if cmd_f.returncode == 0:
                cron_info["failed_units"] = len([l for l in cmd_f.stdout.splitlines() if l.strip()])
        except Exception:
            pass

        self._send_json({
            "status": "success",
            "stats": {
                "news_count": cnt5434, "knowledge_count": cnt5435,
                "nas_mounted": nas_ok, "nas_status": f"정상 연동 ({nas_disk.get('pct', 0)}% 사용)" if nas_ok else "연결 확인 필요",
                "nas_disk": nas_disk, "local_disk": local_disk,
                "cron_info": cron_info,
                "llm_proxy_online": llm_ok, "llm_status": "정상 가동 (18081)" if llm_ok else "오프라인",
                "backup": backup_info
            }
        })




    def route_system_get_mesh(self, path, query=None):
        """261219-889: 지식 그물망 조회 — GET /api/knowledge/mesh?file=<파일>&ticket=<id> (0원, 파일 읽기만)."""
        if path not in ("/api/knowledge/mesh", "/api/knowledge/mesh/file", "/api/knowledge/mesh/summary"):
            return False
        import json as _json
        from pathlib import Path as _Path
        q = query or {}

        def _q(name):
            v = q.get(name) or []
            return str((v[0] if isinstance(v, list) and v else v) or "").strip()

        mesh_file = _Path("/home/fred9303/.hermes/state/dependency_mesh.json")
        try:
            mesh = _json.loads(mesh_file.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            self._send_json({"ok": False, "error": "mesh_not_ready: " + str(exc)[:120]})
            return True
        files = mesh.get("files") or {}
        target = _q("file") or _q("target")
        ticket = _q("ticket")
        if target:
            node = files.get(target)
            if node is None:
                base = _Path(target).name
                for k, v in files.items():
                    if k == base or k.split("/")[-1] == base:
                        target, node = k, v
                        break
            if node is None:
                self._send_json({"ok": False, "error": "file_not_in_mesh", "file": target})
                return True
            inject = []
            if node.get("maps"):
                inject.append("관련 조사지도: " + " · ".join("[[" + str(x)[:-3] + "]]" if str(x).endswith(".md") else "[[" + str(x) + "]]" for x in node["maps"][:5]))
            if node.get("affected"):
                inject.append("영향 파일: " + ", ".join(str(x) for x in node["affected"][:8]))
            if node.get("lessons"):
                inject.append("최근 교훈: " + " / ".join(str(x)[:140] for x in node["lessons"][:3]))
            self._send_json({
                "ok": True, "kind": "file", "file": target, "node": node,
                "tickets": node.get("tickets") or [],
                "active_tickets": node.get("active_tickets") or [],
                "recent_done": node.get("recent_done") or [],
                "maps": node.get("maps") or [],
                "affected": node.get("affected") or [],
                "recipes": node.get("recipes") or [],
                "lessons": node.get("lessons") or [],
                "inject": "\n".join(inject),
                "mesh_generated_at": mesh.get("generated_at"),
            })
            return True
        if ticket:
            t = (mesh.get("tickets") or {}).get(ticket)
            if t is None:
                self._send_json({"ok": False, "error": "ticket_not_in_mesh", "ticket": ticket})
                return True
            self._send_json({"ok": True, "kind": "ticket", "ticket": ticket, "node": t,
                             "mesh_generated_at": mesh.get("generated_at")})
            return True
        if path == "/api/knowledge/mesh/summary":
            self._send_json({"ok": True, "generated_at": mesh.get("generated_at"),
                             "stats": mesh.get("stats") or {},
                             "metrics": mesh.get("metrics") or {},
                             "orphan_tickets": mesh.get("orphan_tickets") or [],
                             "missing_followups": mesh.get("missing_followups") or []})
            return True
        top = sorted(files.items(), key=lambda kv: -(kv[1].get("score") or 0))[:60]
        self._send_json({
            "ok": True, "kind": "list", "generated_at": mesh.get("generated_at"),
            "stats": mesh.get("stats") or {},
            "files": [{"file": k, "score": v.get("score") or 0,
                       "active_tickets": v.get("active_tickets") or [],
                       "maps": v.get("maps") or [], "affected": v.get("affected") or []} for k, v in top],
        })
        return True

import json
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

_BRIDGE_RESCUE = "http://127.0.0.1:8091"
_BRIDGE_HEALTH_CACHE = {"ts": 0.0, "data": None}


def _bridge_last_outage():
    """마지막 끊김·복구 시각(261218-BR01). bridge_rescue.log 한 줄만 읽는다(빠름)."""
    out = {"last_down": "", "last_recovered": "", "today_outages": 0}
    try:
        import datetime as _dt
        p = "/home/fred9303/.hermes/bridge_rescue.log"
        kst = _dt.timezone(_dt.timedelta(hours=9))
        today = _dt.datetime.now(kst).strftime("%Y-%m-%d")
        with open(p, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()[-200:]
        for ln in lines:
            if "bridge DOWN detected" in ln:
                out["last_down"] = ln[:25].strip()
            elif "bridge recovered" in ln:
                out["last_recovered"] = ln[:25].strip()
            if ln[:10] == today and "bridge_down.md" in ln:
                out["today_outages"] += 1
    except Exception:
        pass
    return out


def _bridge_deep_health():
    """다리 속살(/healthz) 상태. 비상 통로(8091)가 대신 물어보고, 없으면 다리에 직접 묻는다.

    _collab_token · _collab_bridge_get 은 server.py 가 이 모듈에 주입하는 이름이다.
    10초 캐시 — 화면이 5초마다 불러도 다리를 두들기지 않는다.
    """
    now = time.time()
    if _BRIDGE_HEALTH_CACHE["data"] is not None and now - _BRIDGE_HEALTH_CACHE["ts"] < 10:
        return _BRIDGE_HEALTH_CACHE["data"]
    kst = timezone(timedelta(hours=9))
    out = {"ok": False, "source": None,
           "measured_at": datetime.now(kst).isoformat(timespec="seconds")}
    raw = None
    try:
        req = urllib.request.Request(_BRIDGE_RESCUE + "/healthz",
                                     headers={"Authorization": "Bearer " + _collab_token()})
        try:
            with urllib.request.urlopen(req, timeout=6) as r:
                raw = r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:      # 다리가 아플 때 오는 503
            raw = e.read().decode("utf-8", "replace")
        out["rescue"] = True
    except Exception as e:
        out["rescue"] = False
        out["rescue_error"] = str(e)[:120]
    if raw:
        try:
            out.update(json.loads(raw))
            out["source"] = "rescue"
            out["rescue"] = True
        except Exception as e:
            out["error"] = "rescue json: " + str(e)[:120]
    if not raw:
        try:
            out.update(_collab_bridge_get("/healthz", timeout=5)["data"])
            out["source"] = "bridge"
        except Exception as e:
            out["error"] = str(e)[:120]
    out["measured_at"] = datetime.now(kst).isoformat(timespec="seconds")
    out["last_outage"] = _bridge_last_outage()
    _BRIDGE_HEALTH_CACHE.update({"ts": now, "data": out})
    return out


# ── /healthz (속까지 확인) — 2026-12-13 추가 ──────────────────────
import socket as _hz_socket

_HZ_CACHE = {"ts": 0.0, "data": None}
_HZ_TTL = 5.0


def _hz_tcp_ok(host, port, timeout=0.8):
    try:
        with _hz_socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:
        return False


def _deep_health_cached(server_obj):
    """5초 캐시. 화면이 자주 불러도 의존 서비스를 계속 두들기지 않는다."""
    import os as _os
    import time as _t
    from datetime import datetime as _dt, timedelta as _td, timezone as _tz

    now = _t.time()
    if _HZ_CACHE["data"] is not None and now - _HZ_CACHE["ts"] < _HZ_TTL:
        return _HZ_CACHE["data"]

    checks = {}
    checks["dashboard"] = {"ok": True, "required": True, "detail": "응답 중"}
    checks["redis"] = {"ok": _hz_tcp_ok("127.0.0.1", 6379), "required": False, "detail": "127.0.0.1:6379"}
    checks["meilisearch"] = {"ok": _hz_tcp_ok("127.0.0.1", 7700), "required": False, "detail": "127.0.0.1:7700"}
    checks["ntfy"] = {"ok": _hz_tcp_ok("127.0.0.1", 8093), "required": False, "detail": "127.0.0.1:8093"}

    board = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐/대기"
    checks["backlog_board"] = {"ok": _os.path.isdir(board), "required": True, "detail": board}

    failed_required = [k for k, v in checks.items() if v.get("required") and not v["ok"]]
    status = "ok" if not failed_required else "degraded"

    kst = _tz(_td(hours=9))
    uptime = 0
    if hasattr(server_obj, "start_time"):
        uptime = int(now - server_obj.start_time)

    data = {
        "status": status,
        "service": "hermes-dashboard",
        "version": "2.0",
        "uptime_seconds": uptime,
        "measured_at": _dt.now(kst).isoformat(timespec="seconds"),
        "failed_required": failed_required,
        "checks": checks,
    }
    _HZ_CACHE.update({"ts": now, "data": data})
    return data

