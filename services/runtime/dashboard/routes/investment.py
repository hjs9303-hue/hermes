"""투자 라우트: /api/investment/radar 등 투자 대시보드 API.

261212-59(server.py 라우터 분리): server.py 의 do_GET/do_POST 디스패치에서 옮겨 온 도메인 라우터.
본문은 원본 줄을 그대로 옮겼고, 아래만 기계적으로 바꿨다.
  bare `return` -> `return True`,  `super().do_GET()` -> `return self._fallback_get()`
  처리했으면 True, 아니면 False 를 돌려준다.
이 모듈이 쓰는 server 전역 이름은 server.py 하단에서 주입한다(_INJECT).
"""
def _invest_signals_summary(payload):
    """레이더 산출을 사람이 읽는 한글 한 줄 요약으로 바꾼다 (261211-11)."""
    items = payload.get("items") or []
    if not items:
        return {"ok": False, "error": "레이더 산출이 아직 없어요", "ts": payload.get("ts"), "items": [],
                "summary_ko": "레이더 자료가 아직 없습니다.", "signal_count": 0}
    trend_ko = {"UP": "주봉 상승", "DOWN": "주봉 하락"}
    lines, out, sig_n = [], [], 0
    for it in items:
        sigs = [s for s in (it.get("signals") or []) if s]
        if sigs:
            sig_n += 1
        price = it.get("price")
        sym = it.get("sym") or ""
        if isinstance(price, (int, float)):
            if sym.endswith(".KS") or sym.endswith(".KQ"):
                price_s = format(int(round(price)), ",") + "원"
            elif "-USD" in sym or it.get("market_state") == "open" and sym.startswith("BTC"):
                price_s = "$" + format(round(float(price), 2), ",")
            else:
                price_s = "$" + format(round(float(price), 2), ",")
        else:
            price_s = "-"
        parts = ["%s %s" % (it.get("name") or it.get("sym") or "?", price_s)]
        if it.get("rsi") is not None:
            parts.append("RSI %s" % it.get("rsi"))
        if it.get("trend"):
            parts.append(trend_ko.get(it.get("trend"), it.get("trend")))
        parts.append("신호: " + (", ".join(sigs) if sigs else "없음"))
        line = " · ".join(parts)
        lines.append(line)
        row = dict(it)
        row["line_ko"] = line
        out.append(row)
    head = "%d종목 중 %d종목에 신호" % (len(items), sig_n)
    return {"ok": True, "ts": payload.get("ts"), "items": out, "signal_count": sig_n,
            "summary_ko": head + " · " + " / ".join(lines), "lines_ko": lines}


class InvestmentRoutes:
    def route_investment_get_get(self, path, query=None):
        # --- 261221-INV-COCKPIT-SNAP: 10분 체인 0토큰 사전계산 조종석 스냅샷을 읽기만 한다(<20ms).
        #  계산은 scripts/invest_cockpit_build.py 가 하고, 여기서는 JSON 을 그대로 서빙한다.
        #  파일이 아직 없으면 200 + waiting 으로 답해 화면이 콘솔 오류를 내지 않게 한다.
        if path == "/api/investment/cockpit":
            import json as _json, os as _os
            _fpath = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
                                   "data", "invest_cockpit_snapshot.json")
            try:
                with open(_fpath, encoding="utf-8") as _f:
                    self._send_json(_json.load(_f))
            except Exception:
                self._send_json({"ok": True, "status": "waiting", "schema": "invest_cockpit_snapshot/v1",
                                 "veto_count": None, "symbol_count": 0, "steps": [],
                                 "summary_ko": "조종석 사전계산 전입니다."})
            return True
        if path == "/api/investment/pillars":
            import json as _json, os as _os
            _fpath = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
                                   "data", "invest_pillars.json")
            try:
                with open(_fpath, encoding="utf-8") as _f:
                    _data = _json.load(_f)
                if isinstance(_data, dict):
                    _data.setdefault("ok", True)
                self._send_json(_data)
            except Exception:
                self._send_json({"ok": False, "status": "waiting", "mode": "READ_ONLY", "count": 0, "symbols": {}})
            return True
        # --- 261211-11: 레이더 신호를 한글 요약으로 /api/invest-signals 에서도 본다 ---
        if path == "/api/investment/radar":
            self._send_json(self._radar_payload())
            return True
        # --- 2026-12-21 전앱검수: ICT Lab(35-ict-lab.js)이 부르는 주소가 없어
        # 404 콘솔 오류 6건. 사전계산 파일이 생기기 전에는 대기 상태를 200으로
        # 돌려주고, 파일이 생기면 그대로 서빙해 자동 연결된다. ---
        # 261221-ICT-EXT1: 실전확장 사전계산(ict_ext.json)도 같은 방식으로 서빙
        if path in ("/api/investment/ict-overlay", "/api/investment/ict-30day-plan",
                     "/api/investment/ict-ext"):
            import json as _json, os as _os
            _fname = {"ict-overlay": "ict_overlay.json", "ict-ext": "ict_ext.json"}.get(
                path.rsplit("/", 1)[-1], "ict_30day_plan.json")
            # 261221-ICT-UPG1: 30일 플랜 정본은 invest_overlay/ict 한 곳. dashboard/data 사본은 폴백만.
            _canon = _os.path.expanduser("~/.hermes/data/invest_overlay/ict/ict_30day_plan.json")
            _copy = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), "data", _fname)
            _fpath = _canon if (path.endswith("ict-30day-plan") and _os.path.exists(_canon)) else _copy
            try:
                with open(_fpath, encoding="utf-8") as _f:
                    self._send_json(_json.load(_f))
            except Exception:
                if path.endswith("ict-overlay"):
                    self._send_json({"ok": True, "status": "waiting", "coverage_badge": "WAIT_OVL1",
                                     "confluence_score": None, "modules": [],
                                     "summary_ko": "ICT 오버레이 사전계산 전입니다."})
                elif path.endswith("ict-ext"):
                    self._send_json({"ok": True, "status": "waiting", "read_only": True,
                                     "briefing_lines": [], "brakes": [], "compat_table": [],
                                     "summary_ko": "ICT 실전확장 사전계산 전입니다."})
                else:
                    self._send_json({"ok": True, "status": "waiting", "days": [],
                                     "summary_ko": "ICT 30일 플랜 상세 자료 준비 전입니다."})
            return True
        if path == "/api/invest-signals":
            self._send_json(_invest_signals_summary(self._radar_payload()))
            return True
        # --- 261218-9961: 세계은행·거시경제 지표 카드 (invest_src/modules/12-macro.js 가 그린다) ---
        if path == "/api/investment/macro":
            try:
                from routes import invest_macro as _invest_macro
                self._send_json(_invest_macro.get_payload(query))
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "거시지표를 불러오지 못했어요: %s" % str(exc)[:140]})
            return True
        # --- 261217-AX14: 국내 3종(코스피·코스닥·삼성전자) 낙폭 카드 ---
        if path == "/api/investment/kr-drawdown":
            try:
                from routes import invest_macro as _invest_macro
                self._send_json(_invest_macro.get_kr_payload(query))
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "국내 3종 낙폭을 불러오지 못했어요: %s" % str(exc)[:140]})
            return True
        # --- 261217-AX25: VR 2주 사이클 리포트 조회·자동 생성 ---
        if path == "/api/investment/vr-cycle-report":
            try:
                from routes import vr_cycle_report as _vcr
                _auto = str(_qget(query or {}, "auto", "")).lower() in ("1", "true", "yes")
                self._send_json(_vcr.get_status_payload(auto_check=_auto))
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "VR 사이클 리포트를 불러오지 못했어요: %s" % str(exc)[:140]}, 400)
            return True
        # --- 261213-150: 오늘 투자 브리프(아침 08:30 · 장전 22:30) ---
        if path == "/api/investment/today-brief":
            try:
                self._send_json(_invest_today_brief())
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "브리프를 읽지 못했어요: %s" % str(exc)[:140]})
            return True
        # --- 261212-116: 가용 현금 기준 단계별 분할매수 래더 ---
        if path == "/api/investment/cash-ladder":
            try:
                import inv_cash_ladder as _icl
                _cash = ((query or {}).get("cash") or [""])[0]
                if _cash:
                    _res = _icl.build(float(_cash), "query")
                else:
                    _st = _icl._read_json(_icl.STATE, {}) or {}
                    _res = _icl.build(_st.get("cash"), "cash_ladder_state.json" if _st.get("cash") else "")
                self._send_json(_res)
            except ValueError:
                self._send_json({"ok": False, "error": "현금은 숫자로 넣어 주세요"}, 400)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "래더를 만들지 못했어요: %s" % str(exc)[:140]}, 400)
            return True
        # --- 261212-111: 4대 채널 사후 적중률 추적 DB ---
        if path == "/api/investment/channel-accuracy":
            try:
                import json as _json
                _fp = _accuracy_path()
                if not _fp.exists():
                    self._send_json({"ok": False, "error": "적중률 자료가 아직 없어요. 한 번 계산해 주세요.",
                                     "hint": "POST /api/investment/channel-accuracy/refresh"}, 404)
                else:
                    _d = _json.loads(_fp.read_text(encoding="utf-8"))
                    self._send_json(_d)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "적중률을 읽지 못했어요: %s" % str(exc)[:140]}, 400)
            return True
        # --- 261212-113: 공포탐욕 × 채널 심리 역발상 지표 ---
        if path == "/api/investment/contrarian-index":
            try:
                import json as _json
                _fp = _contrarian_path()
                if not _fp.exists():
                    self._send_json({"ok": False, "error": "역발상 지표가 아직 없어요.",
                                     "hint": "POST /api/investment/contrarian-index/refresh"}, 404)
                else:
                    self._send_json(_json.loads(_fp.read_text(encoding="utf-8")))
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "역발상 지표를 읽지 못했어요: %s" % str(exc)[:140]}, 400)
            return True
        # --- 261212-120: 매매 판단 근거 스냅샷 ---
        if path == "/api/investment/decision-snapshot":
            try:
                import json as _json
                _fp = _decision_snapshot_path()
                if not _fp.exists():
                    self._send_json({"ok": True, "count": 0, "snapshots": [],
                                     "hint": "POST /api/investment/decision-snapshot/capture 로 한 번 기록해 주세요."})
                else:
                    _lim = 5
                    try:
                        _lim = int(((query or {}).get("limit") or ["5"])[0])
                    except (TypeError, ValueError):
                        _lim = 5
                    _lim = max(1, min(_lim, 50))
                    _d = _json.loads(_fp.read_text(encoding="utf-8"))
                    _snaps = (_d.get("snapshots") or [])[:_lim]
                    self._send_json({"ok": True, "count": len(_d.get("snapshots") or []),
                                     "generated_at": _d.get("generated_at"),
                                     "snapshots": _snaps})
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "스냅샷을 읽지 못했어요: %s" % str(exc)[:140]}, 400)
            return True
        # --- 261212-260: 투자앱 <-> 헤르메스 무한매수·VR5 정본 계산기 연동 ---
        if path == "/api/investment/latest-price":
            try:
                _ticker = ((query or {}).get("ticker") or ["TQQQ"])[0]
                # 261213-57: 시세 조회 5초 Redis 캐시 (종목별 키)
                _ckey = "hermes:api:price:" + str(_ticker).strip().upper()
                _rc = _get_redis()
                if _rc is not None:
                    try:
                        _cached = _rc.get(_ckey)
                        if _cached:
                            import json as _cj
                            _res = _cj.loads(_cached)
                            self._send_json(_res, 200 if _res.get("ok") else 404)
                            return True
                    except Exception:
                        pass
                _res = _load_latest_price(_ticker)
                if _rc is not None and _res.get("ok"):
                    try:
                        import json as _cj
                        _rc.setex(_ckey, 5, _cj.dumps(_res, ensure_ascii=False).encode("utf-8"))
                    except Exception:
                        pass
                self._send_json(_res, 200 if _res.get("ok") else 404)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "시세를 불러오지 못했어요: %s" % str(exc)[:140]}, 400)
            return True
        # --- 261217-DB07: 투자앱 시세·지표 Postgres 시계열(Redis 캐시) ---
        # --- 261221-INV-PRICES1: 차트 오버레이 사전계산 JSON 읽기 (0토큰·50ms) ---
        if path == "/api/investment/overlay":
            try:
                import json as _oj
                from pathlib import Path as _oP
                _osym = (_qget(query or {}, "symbol", "") or _qget(query or {}, "ticker", "") or "TQQQ").strip().upper()
                _otf = (_qget(query or {}, "tf", "") or "1d").strip().lower()
                if _otf not in ("1d", "1wk"):
                    _otf = "1d"
                _odir = _hermes_root() / "data" / "invest_overlay"
                _ofile = _odir / ("%s_%s.json" % (_osym, _otf))
                if _ofile.exists():
                    _opay = _oj.loads(_ofile.read_text(encoding="utf-8"))
                    _opay["cached"] = True
                    self._send_json(_opay)
                    return True
                _olist = sorted(x.name.replace(".json", "") for x in _odir.glob("*_*.json")) if _odir.exists() else []
                self._send_json({"ok": False, "symbol": _osym, "tf": _otf,
                                 "error": "아직 사전계산 전이에요 (invest_overlay_build.py --all)",
                                 "available": _olist[:40]}, 404)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "차트 오버레이를 읽지 못했어요: %s" % str(exc)[:140]}, 400)
            return True
        if path == "/api/investment/series":
            _sym = (_qget(query or {}, "symbol", "") or _qget(query or {}, "ticker", "TQQQ") or "TQQQ").strip().upper()
            try:
                _days = int(_qget(query or {}, "days", "60") or 60)
            except (TypeError, ValueError):
                _days = 60
            _days = max(5, min(_days, 2000))
            _skey = "invest:series:%s:%s:v1" % (_sym, _days)
            _rc = _get_redis()
            if _rc is not None:
                try:
                    _got = _rc.get(_skey)
                    if _got:
                        _b = _got if isinstance(_got, (bytes, bytearray)) else str(_got).encode("utf-8")
                        self._send_compressed(_b, "application/json; charset=utf-8", 200,
                                              cache_control="no-cache", extra_headers={"X-Cache": "REDIS-HIT"})
                        return True
                except Exception:
                    pass
            _res = _invest_series_payload(_sym, _days)
            if _rc is not None and _res.get("ok"):
                try:
                    import json as _cj
                    _rc.setex(_skey, 120, _cj.dumps(_res, ensure_ascii=False))
                except Exception:
                    pass
            try:
                _b = __import__("json").dumps(_res, ensure_ascii=False, default=str).encode("utf-8")
                self._send_compressed(_b, "application/json; charset=utf-8", 200 if _res.get("ok") else 404,
                                      cache_control="no-cache",
                                      extra_headers={"X-Cache": "REDIS-MISS"})
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "시세 시계열을 읽지 못했어요: %s" % str(exc)[:140]}, 400)
            return True
        if path == "/api/investment/backtest-runs":
            try:
                _sym2 = (_qget(query or {}, "symbol", "") or _qget(query or {}, "ticker", "") or "").strip().upper() or None
                self._send_json(_invest_backtest_runs_payload(_sym2))
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "백테스트 기록을 읽지 못했어요: %s" % str(exc)[:140]}, 400)
            return True
        if path == "/api/investment/series-compare":
            try:
                _sym3 = (_qget(query or {}, "symbol", "") or _qget(query or {}, "ticker", "TQQQ") or "TQQQ").strip().upper()
                _win = int(_qget(query or {}, "days", "365") or 365)
                self._send_json(_invest_series_compare_payload(_sym3, _win))
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "기간 집계를 읽지 못했어요: %s" % str(exc)[:140]}, 400)
            return True
        if path == "/api/investment/vr-calc":
            try:
                _res = _calc_vr5_payload(query or {})
                self._send_json(_res, 200 if _res.get("ok") else 400)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "VR5 계산 실패: %s" % str(exc)[:140]}, 400)
            return True
        if path == "/api/investment/infinite-calc":
            try:
                _res = _calc_infinite_payload(query or {})
                self._send_json(_res, 200 if _res.get("ok") else 400)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "무한매수 계산 실패: %s" % str(exc)[:140]}, 400)
            return True
        # --- 261213-27/101: 매매 일지 서버 저장(기기 바뀌어도 유지) ---
        if path == "/api/investment/scenario-sim":
            try:
                _res = _invest_scenario_sim_payload(query or {})
                self._send_json(_res, 200 if _res.get("ok") else 400)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "시나리오 계산 실패: %s" % str(exc)[:140]}, 400)
            return True
        if path == "/api/investment/risk-drawdown":
            try:
                _res8 = _invest_risk_drawdown_payload(query or {})
                self._send_json(_res8, 200 if _res8.get("ok") else 400)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "낙폭 계산 실패: %s" % str(exc)[:140]}, 400)
            return True
        if path == "/api/investment/journal":
            try:
                self._send_json(_journal_payload())
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "매매 일지를 읽지 못했어요: %s" % str(exc)[:140]}, 400)
            return True
        # --- 261217-IB08: 투자 기록 백업 목록·검증 ---
        if path == "/api/investment/backup/list":
            try:
                import invest_backup as _ib
                _who = ((query or {}).get("who") or ["default"])[0]
                self._send_json(_ib.list_backups(_who, 20))
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "백업 목록을 읽지 못했어요: %s" % str(exc)[:140]}, 400)
            return True
        if path == "/api/investment/backup/verify":
            try:
                import invest_backup as _ib
                _who = ((query or {}).get("who") or ["default"])[0]
                _id = ((query or {}).get("id") or [""])[0]
                if _id:
                    _r = _ib.verify_file(_ib.resolve(_who, _id))
                else:
                    _r = _ib.verify_all(_who)
                self._send_json(_r)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "백업을 확인하지 못했어요: %s" % str(exc)[:140]}, 400)
            return True
        # --- 261217-IB17: 오늘 주문 카드 알림 상태 및 요약·발송 ---
        if path == "/api/investment/order-alert-status":
            try:
                import inv_order_alert as _ioa
                self._send_json(_ioa.get_alert_status())
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "알림 상태를 읽지 못했어요: %s" % str(exc)[:140]}, 400)
            return True
        if path == "/api/investment/order-alert":
            import json as _json
            try:
                import inv_order_alert as _ioa
                _send = str(_qget(query, "send", "")).lower() in ("1", "true", "yes")
                _raw_cyc = str(_qget(query, "cycles", "")).strip()
                _cycles = None
                if _raw_cyc:
                    _parsed = _json.loads(_raw_cyc)
                    if isinstance(_parsed, list):
                        _cycles = _parsed
                _res = _ioa.run_order_alert(cycles=_cycles, send=_send)
                self._send_json(_res, 200 if _res.get("ok", True) else 400)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "주문 카드 알림을 처리하지 못했어요: %s" % str(exc)[:140]}, 400)
            return True
        # --- 261221-TG39CARD: 투자앱 NAS 보물창고 · 0토큰 실전 카드 (INVEST_TG39_CARD=0 이면 꺼짐) ---
        if path == "/api/investment/tg39-treasure":
            try:
                from routes import invest_tg39 as _tg39
                self._send_json(_tg39.build_payload())
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "보물창고 카드를 불러오지 못했어요: %s" % str(exc)[:140]}, 400)
            return True
        if path == "/api/investment/tg39-lookup":
            try:
                from routes import invest_tg39 as _tg39
                _q = _qget(query or {}, "q", "") or _qget(query or {}, "ticker", "")
                self._send_json(_tg39.lookup(_q))
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "빠른 조회를 하지 못했어요: %s" % str(exc)[:140]}, 400)
            return True
        # --- 261222-86 / 261222-INV-W3-LWC: ctx_compress FTS5 근거 서랍 조회 전용 API ---
        if path == "/api/investment/ctx-evidence":
            import os as _os, sys as _sys
            from pathlib import Path as _Path
            _q = _qget(query or {}, "q", "").strip()
            _ticker = _qget(query or {}, "ticker", "").strip()
            _event = _qget(query or {}, "event", "").strip()
            try:
                _limit = max(1, min(15, int(_qget(query or {}, "limit", "5") or 5)))
            except (TypeError, ValueError):
                _limit = 5
            _search_q = " ".join(p for p in (_ticker, _event, _q) if p).strip()
            if _os.environ.get("CTX_COMPRESS_V1", "1") == "0":
                self._send_json({"ok": True, "disabled": True, "query": _search_q, "items": [],
                                 "note": "근거 검색(CTX_COMPRESS_V1)이 꺼져 있어요."})
                return True
            if not _search_q:
                self._send_json({"ok": True, "query": "", "items": [],
                                 "note": "조회할 종목이나 이벤트 키워드를 지정해 주세요."})
                return True
            try:
                _scripts_dir = str(_Path.home() / ".hermes/scripts")
                if _scripts_dir not in _sys.path:
                    _sys.path.insert(0, _scripts_dir)
                import ctx_compress as _cc
                if not _cc.DB_PATH.is_file():
                    self._send_json({"ok": True, "query": _search_q, "db_exists": False, "count": 0, "items": [],
                                     "note": "아직 색인된 근거 기록이 없어요. 종목·이벤트 문서가 색인되면 여기에 요약이 표시돼요."})
                    return True
                _blocks = _cc.search_text(_search_q, limit=_limit, max_chars=2400)
                _items = []
                for _blk in _blocks:
                    _head, _, _body = _blk.partition("\n")
                    _src, _ln = _head.strip("[]"), ""
                    if ":L" in _src:
                        _src, _, _ln = _src.rpartition(":L")
                    _items.append({"source": _src, "line_no": _ln, "snippet": _body[:400], "raw": _blk})
                self._send_json({
                    "ok": True, "query": _search_q, "db_exists": True, "count": len(_items), "items": _items,
                    "note": "" if _items else "해당 종목·이벤트로 색인된 FTS5 근거가 아직 없어요."
                })
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "query": _search_q, "items": [],
                                 "error": "근거 서랍 조회에 실패했어요: %s" % str(exc)[:140]}, 500)
            return True
        return False

    def route_investment_post_post(self, post_path, query=None):
        """매매 일지 저장·투자 백업(POST). do_POST 의 동일 출처 검사 뒤에서 불린다."""
        if post_path == "/api/investment/order-alert":
            import json as _json
            try:
                _n = int(self.headers.get("Content-Length") or 0)
                body = _json.loads(self.rfile.read(_n).decode("utf-8")) if _n > 0 else {}
                if not isinstance(body, dict):
                    raise ValueError("body")
            except (ValueError, OSError):
                self._send_json({"ok": False, "error": "잘못된 요청이에요"}, 400)
                return True
            try:
                import inv_order_alert as _ioa
                _cycles = body.get("cycles") if isinstance(body.get("cycles"), list) else None
                _send = bool(body.get("send"))
                _res = _ioa.run_order_alert(cycles=_cycles, send=_send)
                self._send_json(_res, 200 if _res.get("ok", True) else 400)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "주문 카드 알림을 처리하지 못했어요: %s" % str(exc)[:140]}, 400)
            return True
        if post_path == "/api/investment/vr-cycle-report":
            import json as _json
            try:
                _n = int(self.headers.get("Content-Length") or 0)
                body = _json.loads(self.rfile.read(_n).decode("utf-8")) if _n > 0 else {}
                if not isinstance(body, dict):
                    raise ValueError("body")
            except (ValueError, OSError):
                self._send_json({"ok": False, "error": "잘못된 요청이에요"}, 400)
                return True
            try:
                from routes import vr_cycle_report as _vcr
                _res = _vcr.generate_report(body, save_nas=True)
                self._send_json(_res)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "VR 리포트를 만들지 못했어요: %s" % str(exc)[:140]}, 400)
            return True
        if post_path == "/api/investment/backup/save":
            import json as _json
            try:
                _n = int(self.headers.get("Content-Length") or 0)
                if not 0 < _n <= 8 * 1024 * 1024:
                    raise ValueError("크기")
                body = _json.loads(self.rfile.read(_n).decode("utf-8"))
                if not isinstance(body, dict):
                    raise ValueError("body")
            except (ValueError, OSError):
                self._send_json({"ok": False, "error": "잘못된 요청이에요"}, 400)
                return True
            try:
                import invest_backup as _ib
                _who = body.get("who") or "default"
                _res = _ib.save(body, _who, if_changed=bool(body.get("if_changed")))
                self._send_json(_res)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "백업하지 못했어요: %s" % str(exc)[:140]}, 400)
            return True
        if post_path == "/api/investment/backup/restore":
            import json as _json
            try:
                _n = int(self.headers.get("Content-Length") or 0)
                body = _json.loads(self.rfile.read(_n).decode("utf-8")) if _n else {}
                if not isinstance(body, dict):
                    raise ValueError("body")
            except (ValueError, OSError):
                self._send_json({"ok": False, "error": "잘못된 요청이에요"}, 400)
                return True
            try:
                import invest_backup as _ib
                _who = body.get("who") or "default"
                _res = _ib.restore(_who, str(body.get("id") or ""))
                self._send_json(_res)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": "복원하지 못했어요: %s" % str(exc)[:140]}, 400)
            return True
        if post_path != "/api/investment/journal":
            return False
        import json as _json
        try:
            _n = int(self.headers.get("Content-Length") or 0)
            body = _json.loads(self.rfile.read(_n).decode("utf-8")) if _n else {}
            if not isinstance(body, dict):
                raise ValueError("invalid body")
        except (ValueError, OSError):
            self._send_json({"ok": False, "error": "invalid body"}, 400)
            return True
        action = str(body.get("action") or "add").lower()
        data = _journal_load()
        items = data.get("items") if isinstance(data.get("items"), list) else []
        if action == "clear":
            items = []
        elif action == "remove":
            _tid = str(body.get("id") or "").strip()
            items = [x for x in items if str((x or {}).get("id")) != _tid]
        else:
            it = body.get("item") or {}
            if not isinstance(it, dict):
                self._send_json({"ok": False, "error": "item required"}, 400)
                return True
            _tid = str(it.get("id") or "").strip()
            if not _tid:
                self._send_json({"ok": False, "error": "id required"}, 400)
                return True
            rec = {"id": _tid}
            for k in ("date", "side", "ticker", "price", "qty", "cur"):
                rec[k] = it.get(k)
            items = [x for x in items if str((x or {}).get("id")) != _tid]
            items.append(rec)
        items = items[-2000:]
        _journal_save({"items": items})
        self._send_json({"ok": True, "action": action, "total": len(items)})
        return True


def _journal_path():
    """매매 일지 파일 경로. DASHBOARD_DIR 은 server.py 가 주입한다."""
    from pathlib import Path as _P
    base = globals().get("DASHBOARD_DIR")
    if base is None:
        base = _P(__file__).resolve().parents[1]
    return _P(base) / "data" / "invest_journal.json"


def _journal_load():
    import json as _json
    try:
        d = _json.loads(_journal_path().read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("items"), list):
            return d
    except (OSError, ValueError):
        pass
    return {"items": [], "updated_at": None}


def _journal_save(data):
    import json as _json
    import os as _os
    from datetime import datetime as _dt
    from zoneinfo import ZoneInfo as _ZI
    data["updated_at"] = _dt.now(_ZI("Asia/Seoul")).isoformat(timespec="seconds")
    fp = _journal_path()
    fp.parent.mkdir(parents=True, exist_ok=True)
    tmp = fp.with_suffix(".tmp")
    tmp.write_text(_json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    _os.replace(tmp, fp)


def _journal_payload():
    d = _journal_load()
    items = [x for x in (d.get("items") or []) if isinstance(x, dict)]
    items.sort(key=lambda x: (str(x.get("date") or ""), str(x.get("id") or "")), reverse=True)
    return {"ok": True, "total": len(items), "updated_at": d.get("updated_at"), "items": items[:2000]}


def _hermes_root():
    """Return canonical ~/.hermes path regardless of service or agent HOME."""
    from pathlib import Path as _P
    import sys as _sys
    root = globals().get("HERMES_HOME")
    if root is None:
        root = _P(__file__).resolve().parents[4]
    root = _P(root)
    if str(root) not in _sys.path:
        _sys.path.insert(0, str(root))
    return root


_REDIS_POOL = None


def _get_redis():
    """8082 고속화용 짧은 TTL 캐시(261213-57). Redis 없으면 조용히 넘어간다."""
    global _REDIS_POOL
    if _REDIS_POOL is False:
        return None
    try:
        import redis
        if _REDIS_POOL is None:
            _REDIS_POOL = redis.Redis(host="127.0.0.1", port=6379,
                                      socket_connect_timeout=0.3,
                                      socket_timeout=0.4,
                                      decode_responses=False)
        return _REDIS_POOL
    except Exception:
        _REDIS_POOL = False
        return None



# ---- 261217-GB08: 낙폭·위험 계산 엔진 (investment/risk_drawdown.py) ----
def _invest_risk_series(conn, symbol, days):
    """invest_series 에서 종가 시계열 [(date, close)] 오래된 순."""
    with conn.cursor() as cur:
        cur.execute("SELECT series_date, close FROM invest_series WHERE symbol = %s "
                    "ORDER BY series_date DESC LIMIT %s", (symbol, int(days)))
        rows = sorted(cur.fetchall(), key=lambda r: r[0])
    return [(str(r[0]), float(r[1])) for r in rows if r[1] is not None]


def _invest_risk_drawdown_payload(query):
    """낙폭·위험 요약 + 비중 시뮬 대조 (261217-GB08). 정보 표시 전용."""
    import sys as _s8
    from pathlib import Path as _P8
    _p8 = str(_P8.home() / '.hermes' / 'scripts' / 'investment')
    if _p8 not in _s8.path:
        _s8.path.insert(0, _p8)
    try:
        import risk_drawdown as _rd
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "낙폭 엔진을 불러오지 못했어요: %s" % str(exc)[:140]}
    sym = (_qget(query or {}, "symbol", "") or _qget(query or {}, "ticker", "TQQQ") or "TQQQ").strip().upper()
    try:
        days = int(_qget(query or {}, "days", "365") or 365)
    except (TypeError, ValueError):
        days = 365
    days = max(20, min(days, 2000))
    conn = _pg5434_conn()
    if conn is None:
        return {"ok": False, "error": "시세 시계열 저장소(Postgres)에 연결하지 못했어요"}
    try:
        rows = _invest_risk_series(conn, sym, days)
        if len(rows) < 2:
            return {"ok": True, "symbol": sym, "days": days, "bars": len(rows),
                    "summary": None, "compare": [],
                    "note": "이 종목의 시세가 부족해요. 정보 표시용이며 투자 권유가 아니에요."}
        dates = [r[0] for r in rows]
        closes = [r[1] for r in rows]
        summary = _rd.risk_summary(closes, dates)
        summary["symbol"] = sym
        summary["days"] = days
        ws_raw = (_qget(query or {}, "weights", "") or "").strip()
        sets = {}
        if ws_raw:
            for part in ws_raw.split(";"):
                if "=" not in part:
                    continue
                nm, spec = part.split("=", 1)
                d = {}
                for tok2 in spec.split(","):
                    if ":" in tok2:
                        k, v = tok2.split(":", 1)
                        try:
                            kk = "_cash" if k.strip().lower() == "cash" else k.strip().upper()
                            d[kk] = float(v)
                        except ValueError:
                            pass
                if d:
                    sets[nm.strip() or ("set%d" % len(sets))] = d
        else:
            sets = {"100% " + sym: {sym: 1.0},
                    "70% " + sym + " + 현금 30%": {sym: 0.7, "_cash": 0.3},
                    "50% " + sym + " + 현금 50%": {sym: 0.5, "_cash": 0.5}}

        def _series_for(keys):
            out = {}
            for k in keys:
                if k == "_cash" or k in out:
                    continue
                if k == sym:
                    out[k] = closes
                else:
                    out[k] = [x[1] for x in _invest_risk_series(conn, k, days)]
            return out

        compare = []
        for nm, ws in sets.items():
            sm = _series_for(list(ws.keys()))
            if any(len(v) < 2 for v in sm.values()):
                compare.append({"name": nm, "ok": False, "error": "시세가 부족한 종목이 있어요"})
                continue
            cd = _rd.compare_weights(sm, {nm: ws}, None)[0]
            if sm.get(sym):
                cd.setdefault("bars", min(len(v) for v in sm.values()))
            compare.append(cd)
        return {"ok": True, "symbol": sym, "days": days, "bars": len(rows),
                "summary": summary, "compare": compare,
                "source": "pg:invest_series",
                "note": "낙폭·변동성은 과거 종가 기준 정보 표시예요. 투자 권유가 아니에요."}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "낙폭 계산 실패: %s" % str(exc)[:140]}
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _qget(query, key, default=""):
    vals = query.get(key)
    if not vals:
        return default
    return vals[0]


def _qfloat(query, key, default=0.0):
    raw = str(_qget(query, key, "")).strip()
    if raw == "":
        return default
    return float(raw)


def _load_latest_price(ticker="TQQQ"):
    """Load real cached close, prev_close, and last 5 closes from Hermes snapshots/prices.db."""
    import json as _json
    import sqlite3 as _sql
    import re as _re
    sym = str(ticker or "TQQQ").strip().upper() or "TQQQ"
    _krx_c = [sym, f"{sym}.KS", f"{sym}.KQ"] if _re.fullmatch(r"\d{6}", sym) else [sym]
    root = _hermes_root()

    def _age_days(_d):
        try:
            from datetime import date as _date
            _s = str(_d or "")[:10]
            _y, _m, _dd = (int(x) for x in _s.split("-"))
            return (_date.today() - _date(_y, _m, _dd)).days
        except (ValueError, TypeError):
            return 9999

    _snap_result = None
    snap_file = root / "data" / "investment" / "watchlist_snapshot.json"
    if snap_file.exists():
        try:
            snap = _json.loads(snap_file.read_text(encoding="utf-8"))
            for item in snap.get("symbols") or []:
                if str(item.get("symbol", "")).upper() == sym:
                    bars = item.get("bars") or []
                    last5 = [round(float(b["close"]), 4) for b in bars[-5:] if b.get("close") is not None]
                    _snap_result = {
                        "ok": True,
                        "ticker": sym,
                        "price": item.get("price"),
                        "prev_close": item.get("prev_close"),
                        "change_pct": item.get("change_pct"),
                        "data_as_of": item.get("data_as_of"),
                        "last5_closes": last5,
                        "source": "watchlist_snapshot.json",
                    }
                    if _age_days(_snap_result.get("data_as_of")) <= 0:
                        return _snap_result
                    break
        except (OSError, ValueError):
            pass

    guide_file = root / "data" / "investment" / "invest_daily_guide.json"
    if _snap_result is None and guide_file.exists():
        try:
            g = _json.loads(guide_file.read_text(encoding="utf-8"))
            if str(g.get("symbol", "")).upper() == sym and g.get("close"):
                _snap_result = {
                    "ok": True,
                    "ticker": sym,
                    "price": g.get("close"),
                    "prev_close": g.get("prev_close"),
                    "change_pct": g.get("change_pct"),
                    "data_as_of": g.get("data_as_of"),
                    "last5_closes": [],
                    "source": "invest_daily_guide.json",
                }
                if _age_days(_snap_result.get("data_as_of")) <= 0:
                    return _snap_result
        except (OSError, ValueError):
            pass

    db_file = root / "data" / "prices.db"
    _db_result = None
    if db_file.exists():
        try:
            with _sql.connect(str(db_file)) as conn:
                rows=[]
                for _c in _krx_c:
                    rows=conn.execute("SELECT date, close FROM ohlc WHERE symbol = ? ORDER BY date DESC LIMIT 5",(_c,)).fetchall()
                    if rows: sym=_c; break
            if rows:
                rows_asc = list(reversed(rows))
                closes = [round(float(r[1]), 4) for r in rows_asc]
                close = closes[-1]
                prev = closes[-2] if len(closes) >= 2 else None
                chg = round((close - prev) / prev * 100, 2) if prev else None
                _db_result = {
                    "ok": True,
                    "ticker": sym,
                    "price": close,
                    "prev_close": prev,
                    "change_pct": chg,
                    "data_as_of": rows_asc[-1][0],
                    "last5_closes": closes,
                    "source": "prices.db",
                }
        except _sql.Error:
            pass

    _best_cached = _snap_result
    if _db_result is not None:
        if _best_cached is None or _age_days(_db_result.get("data_as_of")) < _age_days(_best_cached.get("data_as_of")):
            _best_cached = _db_result

    if _best_cached is None or _age_days(_best_cached.get("data_as_of")) > 0:
        try:
            from services.runtime.dashboard.daily_chart_series import build_chart_series
            # build_chart_series 는 20봉 미만이면 예외를 낸다 — 30봉 받고 뒤 5개만 쓴다.
            _series = build_chart_series(sym, timeframe="1d", days=30)
            _bars = [b for b in (_series.get("bars") or []) if b.get("close") is not None]
            if _bars:
                _closes = [round(float(b["close"]), 4) for b in _bars[-5:]]
                _close = _closes[-1]
                _prev = _closes[-2] if len(_closes) >= 2 else None
                _chg = round((_close - _prev) / _prev * 100, 2) if _prev else None
                _fresh = {
                    "ok": True,
                    "ticker": sym,
                    "price": _close,
                    "prev_close": _prev,
                    "change_pct": _chg,
                    "data_as_of": str(_bars[-1].get("date") or "")[:10],
                    "last5_closes": _closes,
                    "source": "daily-series",
                }
                if _best_cached is None or _age_days(_fresh["data_as_of"]) < _age_days(_best_cached.get("data_as_of")):
                    return _fresh
        except Exception:
            pass

    if _best_cached is not None:
        return _best_cached

    return {"ok": False, "ticker": sym, "error": f"{sym} 수집된 일봉 종가가 아직 없어요"}


def _calc_vr5_payload(query):
    """Calculate VR 5.0 signal using Hermes canonical libs.engines.value_rebalancing_v5.VR5Engine."""
    from decimal import Decimal
    _hermes_root()
    from libs.engines.value_rebalancing_v5 import (
        VR5Config,
        VR5Engine,
        VR5MarketData,
        VR5Mode,
        VR5State,
    )

    v = max(0.0, _qfloat(query, "v", 0.0))
    pool = max(0.0, _qfloat(query, "pool", 0.0))
    g = max(1.0, _qfloat(query, "g", 10.0))
    deposit = _qfloat(query, "deposit", 0.0)
    band_pct_num = max(0.0, _qfloat(query, "band", 15.0))
    shares = max(0.0, _qfloat(query, "shares", 0.0))
    price = max(0.0, _qfloat(query, "price", 0.0))
    cur_value_input = max(0.0, _qfloat(query, "cur_value", 0.0))
    mode_label = str(_qget(query, "mode", "거치식")).strip()
    mode_map = {
        "적립식": VR5Mode.ACCUMULATION,
        "거치식": VR5Mode.LUMP_SUM,
        "인출식": VR5Mode.WITHDRAWAL,
    }
    mode_enum = mode_map.get(mode_label, VR5Mode.LUMP_SUM)
    mode_name = mode_enum.value

    pl_raw = str(_qget(query, "pool_limit", "")).strip()
    if pl_raw != "":
        pl_dec = Decimal(str(max(0.0, min(100.0, float(pl_raw))) / 100.0))
        config = VR5Config(
            G=g,
            band_pct=Decimal(str(band_pct_num / 100.0)),
            pool_limit_accumulation=pl_dec,
            pool_limit_lump_sum=pl_dec,
            pool_limit_withdrawal=pl_dec,
        )
    else:
        config = VR5Config(G=g, band_pct=Decimal(str(band_pct_num / 100.0)))

    engine = VR5Engine(config=config)
    effective_shares = shares
    if effective_shares <= 0 and cur_value_input > 0 and price > 0:
        effective_shares = cur_value_input / price

    if price > 0:
        st = VR5State(
            V=Decimal(str(v)),
            P=Decimal(str(pool)),
            tqqq_shares=Decimal(str(effective_shares)),
            mode=mode_enum,
            deposit_per_cycle=Decimal(str(deposit)),
        )
        sig = engine.compute_signal(st, VR5MarketData(tqqq_price=Decimal(str(price))))
        next_cyc = engine.finalize_cycle(
            VR5State(
                V=sig.V,
                P=sig.new_P,
                tqqq_shares=st.tqqq_shares,
                mode=mode_enum,
                deposit_per_cycle=st.deposit_per_cycle,
            )
        )
        return {
            "ok": True,
            "engine": "libs.engines.value_rebalancing_v5.VR5Engine",
            "mode": mode_name,
            "V": round(float(v), 2),
            "V_next": round(float(sig.V), 2),
            "P": round(float(pool), 2),
            "new_P": round(float(sig.new_P), 2),
            "G": g,
            "deposit": round(float(deposit), 2),
            "band_pct": round(band_pct_num, 2),
            "pool_limit_pct": round(float(sig.pool_limit_pct) * 100.0, 2),
            "upper": round(float(sig.upper), 2),
            "lower": round(float(sig.lower), 2),
            "current_value": round(float(sig.current_value), 2),
            "shares": round(float(effective_shares), 4),
            "price": round(float(price), 4),
            "action": sig.action.value,
            "trade_value": round(float(sig.trade_value), 2),
            "shares_to_trade": int(sig.shares_to_trade),
            "reason": sig.reason,
            "next_cycle_V": round(float(next_cyc.V), 2),
            "order_count": len(sig.orders),
        }

    # Price missing: still evaluate V_next and bands via VR5Engine using direct cur_value
    st = VR5State(
        V=Decimal(str(v)),
        P=Decimal(str(pool)),
        tqqq_shares=Decimal("0"),
        mode=mode_enum,
        deposit_per_cycle=Decimal(str(deposit)),
    )
    v_next = engine._compute_V_next(st)
    upper, lower = engine._compute_bands(v_next)
    pl_dec = config.pool_limit(mode_enum)
    cur_dec = Decimal(str(cur_value_input))
    if cur_dec > upper:
        action = "SELL"
        trade_dec = cur_dec - v_next
        new_p = st.P + trade_dec
        reason = f"평가금 {cur_dec:.2f} > 상단 {upper:.2f} → 매도"
    elif cur_dec < lower:
        action = "BUY"
        trade_dec = min(v_next - cur_dec, st.P * pl_dec)
        new_p = st.P - trade_dec
        reason = f"평가금 {cur_dec:.2f} < 하단 {lower:.2f} → 매수"
    else:
        action = "HOLD"
        trade_dec = Decimal("0")
        new_p = st.P
        reason = f"평가금 {cur_dec:.2f} 밴드 내 → 유지"
    next_cyc = engine.finalize_cycle(
        VR5State(V=v_next, P=new_p, tqqq_shares=Decimal("0"), mode=mode_enum, deposit_per_cycle=st.deposit_per_cycle)
    )
    return {
        "ok": True,
        "engine": "libs.engines.value_rebalancing_v5.VR5Engine",
        "mode": mode_name,
        "V": round(float(v), 2),
        "V_next": round(float(v_next), 2),
        "P": round(float(pool), 2),
        "new_P": round(float(new_p), 2),
        "G": g,
        "deposit": round(float(deposit), 2),
        "band_pct": round(band_pct_num, 2),
        "pool_limit_pct": round(float(pl_dec) * 100.0, 2),
        "upper": round(float(upper), 2),
        "lower": round(float(lower), 2),
        "current_value": round(float(cur_dec), 2),
        "shares": 0,
        "price": 0,
        "action": action,
        "trade_value": round(float(trade_dec), 2),
        "shares_to_trade": 0,
        "reason": reason + " (현재가 입력 시 주문 주수 계산)",
        "next_cycle_V": round(float(next_cyc.V), 2),
        "order_count": 0,
    }


_V30_MOD_CLS = None


def _get_v30_module_cls():
    """Load V30FormulaModule from Hermes canonical knowledge/infinite-buying/calculators/common-order-engine.py."""
    global _V30_MOD_CLS
    if _V30_MOD_CLS is not None:
        return _V30_MOD_CLS
    import importlib.util as _iu
    mod_path = _hermes_root() / "knowledge" / "infinite-buying" / "calculators" / "common-order-engine.py"
    spec = _iu.spec_from_file_location("hermes_common_order_engine", str(mod_path))
    mod = _iu.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _V30_MOD_CLS = mod.V30FormulaModule
    return _V30_MOD_CLS


def _calc_infinite_payload(query):
    """Calculate Infinite Buying orders using Hermes canonical V2.2 / V3.0 / V4.0 engines."""
    from decimal import Decimal
    from math import floor
    root = _hermes_root()

    ver = str(_qget(query, "ver", "V4.0")).strip().upper()
    if ver not in ("V2.2", "V3.0", "V4.0"):
        ver = "V4.0"
    ticker = str(_qget(query, "ticker", "TQQQ")).strip().upper() or "TQQQ"
    capital = max(0.0, _qfloat(query, "capital", 4000.0))
    default_split = 20 if ver == "V3.0" else 40
    split = max(1, int(round(_qfloat(query, "split", default_split))))
    qty = max(0, int(round(_qfloat(query, "qty", 0.0))))
    invested = max(0.0, _qfloat(query, "invested", 0.0))
    price = max(0.0, _qfloat(query, "price", 0.0))
    avg_raw = max(0.0, _qfloat(query, "avg_price", 0.0))
    if invested <= 0 and qty > 0 and avg_raw > 0:
        invested = qty * avg_raw
    avg_price = avg_raw if avg_raw > 0 else (invested / qty if (qty > 0 and invested > 0) else 0.0)

    cash_raw = str(_qget(query, "cash", "")).strip()
    cash = max(0.0, float(cash_raw)) if cash_raw != "" else max(0.0, capital - invested)
    t_raw = str(_qget(query, "t", "")).strip()
    t_override = max(0.0, float(t_raw)) if t_raw != "" else None

    last5_raw = str(_qget(query, "last5", "")).strip()
    last5 = []
    if last5_raw:
        for tok in last5_raw.split(","):
            tok = tok.strip()
            if tok:
                try:
                    val = float(tok)
                    if val > 0:
                        last5.append(val)
                except ValueError:
                    pass
    if not last5:
        lp = _load_latest_price(ticker)
        if lp.get("ok") and lp.get("last5_closes"):
            last5 = lp["last5_closes"]

    ref_price = avg_price if avg_price > 0 else price
    eval_value = qty * price if price > 0 else 0.0
    cost_basis = (qty * avg_price) if (qty > 0 and avg_price > 0) else invested
    pl_pct = ((eval_value - cost_basis) / cost_basis * 100.0) if (cost_basis > 0 and price > 0 and qty > 0) else (
        ((price - avg_price) / avg_price * 100.0) if (avg_price > 0 and price > 0) else 0.0
    )

    if ver == "V2.2":
        from libs.engines.v22_calculator import V22Calculator, V22State
        one_buy = capital / split if split > 0 else 0.0
        t_val = t_override if t_override is not None else (round(invested / one_buy, 3) if one_buy > 0 else 0.0)
        calc_avg = ref_price if ref_price > 0 else 0.0
        st = V22State(
            ticker=ticker,
            principal=Decimal(str(capital)),
            divisions=split,
            cash=Decimal(str(cash)),
            shares=qty,
            avg_price=Decimal(str(calc_avg)),
            cumulative_buy_amount=Decimal(str(invested)),
            one_time_buy_amount=Decimal(str(one_buy)),
            T=Decimal(str(t_val)),
            current_price=Decimal(str(price)),
        )
        res = V22Calculator(st).calculate()
        star_pct = float(res.star_pct)
        star_price = float(res.star_level_avg) if calc_avg > 0 else 0.0
        buy_loc_star = round(star_price - 0.01, 2) if star_price > 0 else 0.0
        sell_limit = round(calc_avg * 1.10, 2) if calc_avg > 0 else 0.0
        phase = res.phase
        if t_val >= split:
            phase = "사이클 소진"
        elif 39 < t_val <= 40 and split == 40:
            phase = "쿼터손절"
        elif t_val < split / 2.0:
            phase = "전반전"
        else:
            phase = "후반전"

        buy_orders = []
        if phase == "전반전" and calc_avg > 0:
            half = one_buy / 2.0
            buy_orders.append({"label": "매수 ① 평단 LOC (0.5회)", "price": round(calc_avg, 2), "amount": round(half, 2), "qty": floor(half / calc_avg) if calc_avg > 0 else 0})
            buy_orders.append({"label": "매수 ② 별% LOC (0.5회)", "price": buy_loc_star, "amount": round(half, 2), "qty": floor(half / buy_loc_star) if buy_loc_star > 0 else 0})
        elif phase == "후반전" and calc_avg > 0:
            buy_orders.append({"label": "매수 ① 별% LOC (1회 전액)", "price": buy_loc_star, "amount": round(one_buy, 2), "qty": floor(one_buy / buy_loc_star) if buy_loc_star > 0 else 0})

        sell_orders = []
        if qty > 0 and calc_avg > 0:
            q_qty = floor(qty / 4)
            r_qty = qty - q_qty
            if phase == "쿼터손절":
                sell_orders.append({"label": "쿼터손절 MOC (보유 1/4)", "price": round(price, 2) if price > 0 else 0, "qty": max(1, q_qty) if qty > 0 else 0, "note": "장 마감 MOC"})
                sell_orders.append({"label": "나머지 +10% 지정가 (3/4)", "price": sell_limit, "qty": qty - (max(1, q_qty) if qty > 0 else 0)})
            else:
                sell_orders.append({"label": "매도 ① 별% LOC (1/4)", "price": round(star_price, 2), "qty": q_qty})
                sell_orders.append({"label": "매도 ② +10% 지정가 (3/4)", "price": sell_limit, "qty": r_qty})

        warnings = []
        if phase == "쿼터손절":
            warnings.append("39 < T ≤ 40 쿼터손절 구간 — 1/4 MOC 매도 후 잔금+수익금 10분할 연장 규칙 확인")
        if avg_price == 0 and price > 0:
            warnings.append("평단 미입력 — 현재가를 기준가로 가정한 참고 계산입니다")

        return {
            "ok": True,
            "engine": "libs.engines.v22_calculator.V22Calculator",
            "ver": "V2.2",
            "ticker": ticker,
            "capital": round(capital, 2),
            "split": split,
            "one_buy": round(one_buy, 2),
            "invested": round(invested, 2),
            "cash": round(cash, 2),
            "T": round(t_val, 3),
            "progress_pct": round(min(100.0, t_val / split * 100.0), 1),
            "phase": phase,
            "star_pct": round(star_pct, 2),
            "star_price": round(star_price, 2),
            "avg_price": round(avg_price, 4),
            "price": round(price, 4),
            "eval_value": round(eval_value, 2),
            "pl_pct": round(pl_pct, 2),
            "buy_orders": buy_orders,
            "sell_orders": sell_orders,
            "reverse": None,
            "warnings": warnings,
            "formula_summary": "T = 누적매수금÷1회금 (셋째자리 반올림) · 별% = 10 − T÷2 · 매수점 = 별지점 − 0.01 · 매도 1/4 별% LOC + 3/4 +10%",
        }

    if ver == "V3.0":
        V30Cls = _get_v30_module_cls()
        stock_type = "SOXL" if ticker == "SOXL" else "TQQQ"
        mod = V30Cls(principal=capital, divisions=split, stock_type=stock_type)
        one_buy = capital / split if split > 0 else 0.0
        t_val = t_override if t_override is not None else (mod.calculate_t({"누적매수금액": invested}) if one_buy > 0 else 0.0)
        star_pct = mod.calculate_star_percent(t_val)
        star_price = mod.calculate_star_price(ref_price, star_pct) if ref_price > 0 else 0.0
        buy_loc_star = round(star_price - 0.01, 2) if star_price > 0 else 0.0
        target_pct = 20 if stock_type == "SOXL" else 15
        sell_limit = round(ref_price * (1.0 + target_pct / 100.0), 2) if ref_price > 0 else 0.0

        if split == 20 and 19 < t_val < 20:
            phase = "쿼터모드"
        elif t_val >= split:
            phase = "사이클 소진"
        elif t_val < split / 2.0:
            phase = "전반전"
        else:
            phase = "후반전"

        buy_orders = []
        if phase == "전반전" and ref_price > 0:
            half = one_buy / 2.0
            buy_orders.append({"label": "매수 ① 평단(0%) LOC (0.5회)", "price": round(ref_price, 2), "amount": round(half, 2), "qty": floor(half / ref_price) if ref_price > 0 else 0})
            buy_orders.append({"label": "매수 ② 별% LOC (0.5회)", "price": buy_loc_star, "amount": round(half, 2), "qty": floor(half / buy_loc_star) if buy_loc_star > 0 else 0})
        elif phase == "후반전" and ref_price > 0:
            buy_orders.append({"label": "매수 ① 별% LOC (1회 전액)", "price": buy_loc_star, "amount": round(one_buy, 2), "qty": floor(one_buy / buy_loc_star) if buy_loc_star > 0 else 0})

        sell_orders = []
        if qty > 0 and ref_price > 0:
            q_qty = floor(qty / 4)
            r_qty = qty - q_qty
            if phase == "쿼터모드":
                sell_orders.append({"label": "쿼터매도 MOC (보유 1/4)", "price": round(price, 2) if price > 0 else 0, "qty": q_qty, "note": "당일 매수 없음"})
                sell_orders.append({"label": f"매도 ② +{target_pct}% 지정가 (3/4)", "price": sell_limit, "qty": r_qty})
            else:
                sell_orders.append({"label": "매도 ① 별% LOC (1/4)", "price": round(star_price, 2), "qty": q_qty})
                sell_orders.append({"label": f"매도 ② +{target_pct}% 지정가 (3/4)", "price": sell_limit, "qty": r_qty})

        warnings = []
        if split != 20:
            warnings.append("V3.0 공식 수식은 20분할 기준입니다 (30/40분할은 정본 미확정)")
        if ticker not in ("TQQQ", "SOXL"):
            warnings.append(f"{ticker}는 V3.0 TQQQ 기준(15 - 1.5T, +15%)으로 참고 계산합니다")
        if phase == "쿼터모드":
            warnings.append("19 < T < 20 쿼터모드 — 1/4 MOC 매도, 당일 매수 없음, 미사용 수익금 절반으로 5회 추가 매수 가능")
        if avg_price == 0 and price > 0:
            warnings.append("평단 미입력 — 현재가를 기준가로 가정한 참고 계산입니다")

        return {
            "ok": True,
            "engine": "knowledge.infinite-buying.common-order-engine.V30FormulaModule",
            "ver": "V3.0",
            "ticker": ticker,
            "capital": round(capital, 2),
            "split": split,
            "one_buy": round(one_buy, 2),
            "invested": round(invested, 2),
            "cash": round(cash, 2),
            "T": round(t_val, 2),
            "progress_pct": round(min(100.0, t_val / split * 100.0), 1),
            "phase": phase,
            "star_pct": round(star_pct, 2),
            "star_price": round(star_price, 2),
            "avg_price": round(avg_price, 4),
            "price": round(price, 4),
            "eval_value": round(eval_value, 2),
            "pl_pct": round(pl_pct, 2),
            "buy_orders": buy_orders,
            "sell_orders": sell_orders,
            "reverse": None,
            "warnings": warnings,
            "formula_summary": f"T = 누적÷1회금 (둘째자리 올림) · 별% = {'20 − 2T' if stock_type == 'SOXL' else '15 − 1.5T'} · 반복리 = 수익÷40 · 매도 1/4 별% + 3/4 +{target_pct}%",
        }

    # V4.0 — libs.engines.infinite_buy_v4.InfiniteBuyEngineV4
    from libs.engines.infinite_buy_v4 import InfiniteBuyEngineV4, PortfolioState, V4Config
    is_soxl = ticker == "SOXL"
    target_pct = 20.0 if is_soxl else 15.0
    star_base = 20.0 if is_soxl else 15.0
    star_decay = star_base / (split / 2.0)
    one_buy_init = capital / split if split > 0 else 0.0
    t_val = t_override if t_override is not None else (round(invested / one_buy_init, 3) if one_buy_init > 0 else 0.0)

    cfg = V4Config(divisions=split, target_pct=target_pct, star_base_pct=star_base, star_decay_per_t=star_decay)
    st = PortfolioState(
        cash=Decimal(str(cash)),
        shares=Decimal(str(qty)),
        avg_price=Decimal(str(avg_price)),
        t_buys=Decimal(str(t_val)),
    )
    calc_px = ref_price if ref_price > 0 else 1.0
    prev_decs = [Decimal(str(x)) for x in last5 if x > 0]
    sig = InfiniteBuyEngineV4(cfg).compute_signal(st, Decimal(str(calc_px)), prev_prices=prev_decs or None)

    one_buy = float(sig.per_div_amount)
    star_pct = float(sig.star_pct)
    star_price = round(ref_price * (1.0 + star_pct / 100.0), 2) if ref_price > 0 else 0.0
    buy_loc_star = round(star_price - 0.01, 2) if star_price > 0 else 0.0
    sell_limit = round(ref_price * (1.0 + target_pct / 100.0), 2) if ref_price > 0 else 0.0

    is_rev = bool(sig.is_reverse_mode) or (t_val > split - 1)
    phase = "리버스모드" if is_rev else sig.phase.value

    buy_orders = []
    sell_orders = []
    reverse_info = None
    if is_rev:
        rev_star = float(sig.reverse_star_level) if prev_decs else (round(sum(last5) / len(last5), 2) if last5 else round(price, 2))
        rev_buy_amt = float(sig.reverse_buy_value) if float(sig.reverse_buy_value) > 0 else round(cash / 4.0, 2)
        rev_buy_px = round(rev_star - 0.01, 2) if rev_star > 0 else 0.0
        rev_sell_qty = int(sig.reverse_sell_qty) if sig.reverse_sell_qty > 0 else (floor(qty / (10 if split == 20 else 20)) if qty > 0 else 0)
        exit_floor = round(avg_price * (1.0 - target_pct / 100.0), 2) if avg_price > 0 else 0.0
        if rev_buy_amt > 0:
            buy_orders.append({"label": "리버스 쿼터매수 LOC (둘째날부터 잔금÷4)", "price": rev_buy_px, "amount": round(rev_buy_amt, 2), "qty": floor(rev_buy_amt / rev_buy_px) if rev_buy_px > 0 else 0})
        if rev_sell_qty > 0:
            sell_orders.append({"label": f"리버스 무한매도 MOC (보유 1/{10 if split == 20 else 20})", "price": round(price, 2) if price > 0 else 0, "qty": rev_sell_qty})
        reverse_info = {
            "active": True,
            "star_level": round(rev_star, 2),
            "last5_used": len(last5),
            "sell_qty": rev_sell_qty,
            "buy_value": round(rev_buy_amt, 2),
            "t_after_sell": round(float(sig.reverse_t_sell), 4),
            "t_after_buy": round(float(sig.reverse_t_buy), 4),
            "exit_threshold": exit_floor,
            "exit_met": bool(price > exit_floor) if (price > 0 and exit_floor > 0) else False,
            "description": sig.reverse_description,
        }
    else:
        if phase == "전반전" and ref_price > 0:
            half = one_buy / 2.0
            buy_orders.append({"label": "매수 ① 평단 LOC (0.5회)", "price": round(ref_price, 2), "amount": round(half, 2), "qty": floor(half / ref_price) if ref_price > 0 else 0})
            buy_orders.append({"label": "매수 ② 별% LOC (0.5회)", "price": buy_loc_star, "amount": round(half, 2), "qty": floor(half / buy_loc_star) if buy_loc_star > 0 else 0})
        elif ref_price > 0 and one_buy > 0:
            buy_orders.append({"label": "매수 ① 별% LOC (1회 전액)", "price": buy_loc_star, "amount": round(one_buy, 2), "qty": floor(one_buy / buy_loc_star) if buy_loc_star > 0 else 0})
        if qty > 0 and ref_price > 0:
            q_qty = floor(qty / 4)
            r_qty = qty - q_qty
            sell_orders.append({"label": "매도 ① 쿼터매도 별% LOC (1/4)", "price": round(star_price, 2), "qty": q_qty})
            sell_orders.append({"label": f"매도 ② +{int(target_pct)}% 지정가 (3/4)", "price": sell_limit, "qty": r_qty})

    warnings = []
    if is_rev:
        warnings.append(f"T ≥ {split - 1} 리버스모드 진입 — 첫날은 매수 없이 1/{10 if split == 20 else 20} MOC 매도, 둘째날부터 5일 종가 평균 아래 LOC 매수")
    if ticker not in ("TQQQ", "SOXL"):
        warnings.append(f"{ticker}는 V4.0 TQQQ 기준(별기초 15%, 목표 +15%)으로 참고 계산합니다")
    if avg_price == 0 and price > 0:
        warnings.append("평단 미입력 — 현재가를 기준가로 가정한 참고 계산입니다")

    return {
        "ok": True,
        "engine": "libs.engines.infinite_buy_v4.InfiniteBuyEngineV4",
        "ver": "V4.0",
        "ticker": ticker,
        "capital": round(capital, 2),
        "split": split,
        "one_buy": round(one_buy, 2),
        "invested": round(invested, 2),
        "cash": round(cash, 2),
        "T": round(t_val, 3),
        "progress_pct": round(min(100.0, t_val / split * 100.0), 1),
        "phase": phase,
        "star_pct": round(star_pct, 2),
        "star_price": round(star_price, 2),
        "avg_price": round(avg_price, 4),
        "price": round(price, 4),
        "eval_value": round(eval_value, 2),
        "pl_pct": round(pl_pct, 2),
        "buy_orders": buy_orders,
        "sell_orders": sell_orders,
        "reverse": reverse_info,
        "warnings": warnings,
        "formula_summary": f"1회매수금 = 잔금÷({split}−T) · 별% = {int(star_base)} − {round(star_decay, 3):g}T · 리버스(T>{split - 1}): 5일 종가 평균 별지점",
    }


def _accuracy_path():
    """261212-111: 적중률 DB 정본 경로."""
    from pathlib import Path as _P
    return _P.home() / ".hermes" / "data" / "investment" / "tg_accuracy_db.json"


def _contrarian_path():
    """261212-113: 역발상 지표 정본 경로."""
    from pathlib import Path as _P
    return _P.home() / ".hermes" / "data" / "investment" / "tg_contrarian_index.json"


def _decision_snapshot_path():
    """261212-120: 판단 근거 스냅샷 정본 경로."""
    from pathlib import Path as _P
    return _P.home() / ".hermes" / "data" / "investment" / "tg_decision_snapshots.json"


# ---- 261213-150: NAS 6종목 1분 브리프(아침·장전) 읽기 ----
_BRIEF_DIR = None
_BRIEF_CACHE = {"ts": 0.0, "data": None}
_BRIEF_TTL = 300


def _brief_dir():
    global _BRIEF_DIR
    if _BRIEF_DIR is None:
        from pathlib import Path as _P
        _BRIEF_DIR = _P("/mnt/nas_10tb/hermes/02_투자_자산/브리프")
    return _BRIEF_DIR


def _brief_parse_md(text):
    """브리프 md → {title, summary(3줄), rows(표 행)}. 읽기만 하고 판단은 넣지 않는다."""
    import re as _re
    lines = text.splitlines()
    title = lines[0].lstrip("#").strip() if lines else ""
    summary, rows = [], []
    in_sum = False
    for ln in lines:
        s = ln.strip()
        if s.startswith("## 3줄 요약"):
            in_sum = True
            continue
        if in_sum:
            if s.startswith("## "):
                in_sum = False
            elif s:
                s2 = s.replace("**", "")
                s2 = _re.sub(r"^\d+\.\s*", "", s2)
                s2 = _re.sub(r"^-\s*", "", s2)
                if s2:
                    summary.append(s2)
            continue
        if s.startswith("|"):
            cells = [c.strip() for c in s.strip("|").split("|")]
            if all(set(c) <= set("-: ") for c in cells):
                continue
            if cells and cells[0] == "종목":
                continue
            if len(cells) >= 3:
                rows.append(cells)
    return {"title": title, "summary": summary[:4], "rows": rows}


def _brief_load_slot(slot, today):
    """오늘 파일이 있으면 오늘 것, 없으면 가장 최근 것(날짜 함께 표시)."""
    d = _brief_dir()
    try:
        cands = sorted(p for p in d.glob("*_" + slot + ".md"))
    except OSError:
        return None
    if not cands:
        return None
    pick = None
    for p in cands:
        if p.name.startswith(today + "_"):
            pick = p
            break
    if pick is None:
        pick = cands[-1]
    try:
        text = pick.read_text(encoding="utf-8", errors="replace")[:20000]
    except OSError:
        return None
    info = _brief_parse_md(text)
    date = pick.name.split("_")[0]
    info.update({"slot": slot, "date": date, "file": pick.name,
                 "is_today": date == today})
    return info


def _invest_today_brief():
    import time as _t
    from datetime import datetime as _dt, timedelta as _td
    try:
        from zoneinfo import ZoneInfo as _Z
        now = _dt.now(_Z("Asia/Seoul"))
    except Exception:  # noqa: BLE001
        now = _dt.now()
    now_ts = _t.time()
    cached = _BRIEF_CACHE.get("data")
    if cached and now_ts - float(_BRIEF_CACHE.get("ts") or 0) < _BRIEF_TTL:
        return cached
    today = now.strftime("%Y-%m-%d")
    morning = _brief_load_slot("아침", today)
    premarket = _brief_load_slot("장전", today)
    out = {
        "ok": True,
        "today": today,
        "generated_at": now.isoformat(timespec="seconds"),
        "morning": morning,
        "premarket": premarket,
        "has_any": bool(morning or premarket),
    }
    _BRIEF_CACHE["ts"] = now_ts
    _BRIEF_CACHE["data"] = out
    return out


# ---------------------------------------------------------------------------
# 261217-DB07: 투자앱 Postgres 시계열 + 백테스트 SQL 비교 (정보 표시 전용)
#   db5434(hermes) 의 invest_series / invest_indicators / invest_backtest_runs.
#   연결 실패는 ok:false 로 돌려 화면이 죽지 않게 한다.
# ---------------------------------------------------------------------------
def _pg5434_conn():
    try:
        import psycopg2
        _envf = _hermes_root() / "runtime" / "config" / "db5434.env"
        d = {}
        try:
            for _l in _envf.read_text(encoding="utf-8").splitlines():
                if "=" in _l and not _l.lstrip().startswith("#"):
                    _k, _v = _l.split("=", 1)
                    d[_k.strip()] = _v.strip().strip('"').strip("'")
        except OSError:
            return None
        if not d.get("DB_NAME"):
            return None
        return psycopg2.connect(host=d.get("DB_HOST", "127.0.0.1"),
                                port=int(d.get("DB_PORT", 5434)),
                                dbname=d.get("DB_NAME"), user=d.get("DB_USER"),
                                password=d.get("DB_PASSWORD"), connect_timeout=2)
    except Exception:
        return None


def _invest_series_payload(symbol, days):
    conn = _pg5434_conn()
    if conn is None:
        return {"ok": False, "error": "시세 시계열 저장소(Postgres)에 연결하지 못했어요", "symbol": symbol}
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT series_date, close FROM invest_series WHERE symbol = %s "
                        "ORDER BY series_date DESC LIMIT %s", (symbol, int(days)))
            rows = sorted(cur.fetchall(), key=lambda r: r[0])
            if not rows:
                return {"ok": True, "symbol": symbol, "count": 0, "bars": [],
                        "note": "이 종목의 시계열은 아직 없어요."}
            d0, d1 = rows[0][0], rows[-1][0]
            cur.execute("SELECT calc_date, name, value FROM invest_indicators "
                        "WHERE symbol = %s AND calc_date BETWEEN %s AND %s", (symbol, d0, d1))
            idx = {(str(c), n): round(float(v), 4) for c, n, v in cur.fetchall()}
            cur.execute("SELECT count(*), min(series_date), max(series_date) FROM invest_series WHERE symbol = %s", (symbol,))
            tot = cur.fetchone()
        bars = []
        for dt, cl in rows:
            ds = str(dt)
            row = {"date": ds, "close": round(float(cl), 4)}
            for nm in ("ma5", "ma20", "ma60", "rsi14"):
                if (ds, nm) in idx:
                    row[nm] = idx[(ds, nm)]
            bars.append(row)
        return {"ok": True, "symbol": symbol, "count": len(bars), "bars": bars,
                "total_rows": int(tot[0] or 0), "first": str(tot[1]) if tot[1] else None,
                "last": str(tot[2]) if tot[2] else None,
                "source": "pg:invest_series+invest_indicators",
                "note": "종가·이동평균·RSI 는 정보 표시용이며 투자 권유가 아니에요."}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "시계열 조회 실패: %s" % str(exc)[:140], "symbol": symbol}
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _invest_scenario_sim_payload(query):
    """261217-OS02: 과거 종가로 기간별 시나리오 분포(최악·기준·최선)를 돌려준다. 정보 표시용만."""
    symbol = (_qget(query or {}, "symbol", "") or _qget(query or {}, "ticker", "TQQQ") or "TQQQ").strip().upper()
    period = (_qget(query or {}, "period", "6m") or "6m").strip().lower()
    steps = {"1m": 21, "3m": 63, "6m": 126, "1y": 252}.get(period, 126)
    cash = _qfloat(query or {}, "cash", 10000000.0)
    if cash <= 0:
        cash = 10000000.0
    split = 20
    ser = _invest_series_payload(symbol, 1500)
    if not ser.get("ok"):
        return {"ok": False, "error": ser.get("error") or "시세 시계열을 읽지 못했어요"}
    bars = ser.get("bars") or []
    closes = [float(b["close"]) for b in bars if b.get("close")]
    n = len(closes)
    if n < steps + 1:
        return {"ok": True, "symbol": symbol, "period": period, "windows": 0,
                "note": "이 기간을 돌려 볼 만큼 과거 시세 기록이 짧아요."}
    gap = max(1, steps // split)
    dca_out, lump_out = [], []
    for i in range(0, n - steps):
        c0, c1 = closes[i], closes[i + steps - 1]
        lump_out.append((c1 / c0 - 1) * 100)
        shares = 0.0
        for k in range(split):
            j = i + min(steps - 1, k * gap)
            shares += (cash / split) / closes[j]
        dca_out.append((shares * closes[i + steps - 1] / cash - 1) * 100)

    def _dist(vals):
        s = sorted(vals)
        m = len(s)
        pick = lambda p: s[min(m - 1, max(0, int(round(p * (m - 1)))))]
        return {"worst": round(s[0], 1), "low": round(pick(0.1), 1), "base": round(pick(0.5), 1),
                "high": round(pick(0.9), 1), "best": round(s[-1], 1), "count": m}

    return {"ok": True, "symbol": symbol, "period": period, "steps": steps, "split": split,
            "from": bars[0]["date"], "to": bars[-1]["date"], "bars": n,
            "dca": _dist(dca_out), "lump": _dist(lump_out),
            "note": "과거 종가로 기간별로 돌려 본 결과의 분포예요. 정보 표시용이며 투자 권유·매수·매도 판단이 아니에요."}


def _invest_backtest_runs_payload(symbol=None):
    conn = _pg5434_conn()
    if conn is None:
        return {"ok": False, "error": "백테스트 저장소(Postgres)에 연결하지 못했어요"}
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT run_key, generated_at, symbol, strategy, params, metrics, note "
                        "FROM invest_backtest_runs WHERE (%s IS NULL OR symbol = %s) "
                        "ORDER BY symbol, strategy", (symbol, symbol))
            rows = cur.fetchall()
        runs = []
        for rk, gen, sym, st, par, met, note in rows:
            metrics = met if isinstance(met, dict) else {}
            runs.append({"run_key": rk, "generated_at": gen.isoformat() if gen else None,
                         "symbol": sym, "strategy": st,
                         "params": par if isinstance(par, dict) else {},
                         "metrics": metrics, "note": note,
                         "total_return_pct": metrics.get("total_return_pct"),
                         "cagr_pct": metrics.get("cagr_pct"), "mdd_pct": metrics.get("mdd_pct"),
                         "sharpe": metrics.get("sharpe")})
        return {"ok": True, "count": len(runs), "runs": runs,
                "source": "pg:invest_backtest_runs",
                "note": "전략 비교는 과거 구간 계산값이며 미래 수익을 보장하지 않아요."}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "백테스트 조회 실패: %s" % str(exc)[:140]}
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _invest_series_compare_payload(symbol, days):
    conn = _pg5434_conn()
    if conn is None:
        return {"ok": False, "error": "시세 시계열 저장소(Postgres)에 연결하지 못했어요"}
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*), min(close), max(close), avg(close), stddev_samp(close) "
                        "FROM invest_series WHERE symbol = %s AND series_date >= CURRENT_DATE - (%s::int || ' days')::interval",
                        (symbol, int(days)))
            r = cur.fetchone()
        if not r or not r[0]:
            return {"ok": True, "symbol": symbol, "days": int(days), "compare": None}
        return {"ok": True, "symbol": symbol, "days": int(days),
                "compare": {"bars": int(r[0]), "min": round(float(r[1]), 4), "max": round(float(r[2]), 4),
                            "avg": round(float(r[3]), 4),
                            "stddev": round(float(r[4]), 4) if r[4] is not None else None}}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "기간 집계 실패: %s" % str(exc)[:140]}
    finally:
        try:
            conn.close()
        except Exception:
            pass

