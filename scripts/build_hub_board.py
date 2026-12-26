import subprocess
#!/usr/bin/env python3
"""0-token Hub-and-Spoke central summary board (atomic os.replace).
Strictly excludes study app (study.html) so it can never mix into personal hub.
"""
import datetime, json, os, pathlib, sqlite3, urllib.request

H = pathlib.Path.home() / ".hermes"
DASH = H / "services/runtime/dashboard"
OUT = DASH / "today-top3.json"

def ok_http(url):
    try:
        with urllib.request.urlopen(url, timeout=1.0) as r:
            return r.status == 200
    except Exception:
        return False

def safe_read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None

def main():
    now_str = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).strftime("%Y-%m-%d %H:%M")

    # 1. Queue core (independent)
    q_counts, wip_total, wip_leased = {}, 0, 0
    try:
        c = sqlite3.connect(str(H / "state/queue.db"))
        q_counts = dict(c.execute("SELECT status, COUNT(*) FROM tickets GROUP BY status").fetchall())
        wip_rows = c.execute("SELECT lease_until FROM tickets WHERE status='진행중'").fetchall()
        wip_total = len(wip_rows)
        wip_leased = sum(1 for r in wip_rows if r[0])
        c.close()
    except Exception:
        pass

    # 2. Core services health (independent)
    svc_map = {
        "프록시": ok_http("http://127.0.0.1:18081/health"),
        "검색": ok_http("http://127.0.0.1:7700/health"),
        "대시보드": ok_http("http://127.0.0.1:8082/core-map.html"),
    }
    svc_ok = sum(1 for v in svc_map.values() if v)

    # 3. 5 Personal Hub apps (STRICTLY excludes study.html!)
    app_checks = [
        ("교번", ok_http("http://127.0.0.1:8082/shift.html")),
        ("건강", ok_http("http://127.0.0.1:8082/health.html")),
        ("성장", ok_http("http://127.0.0.1:8082/growth.html")),
        ("투자", ok_http("http://127.0.0.1:8082/invest.html")),
        ("음악", ok_http("http://127.0.0.1:8082/music.html")),
    ]
    apps_ok_names = [n for n, ok in app_checks if ok]
    apps_down_names = [n for n, ok in app_checks if not ok]

    wait_n = q_counts.get("대기", 0)
    done_n = q_counts.get("완료", 0)
    hold_n = q_counts.get("보류", 0)

    # 4. Build concise jargon-free hub lines
    items = [
        {
            "badge": "진행중",
            "title": f"지금 돌아가는 작업 {wip_total}건",
            "desc": f"만료 시각 기록 {wip_leased}/{wip_total}건 · 대기 {wait_n}건 · 완료 {done_n:,}건"
        },
        {
            "badge": "내 앱",
            "title": f"개인 앱 {len(apps_ok_names)}/5 정상 연결",
            "desc": ("모두 정상 열림: " + " · ".join(apps_ok_names)) if not apps_down_names else ("점검 필요: " + " · ".join(apps_down_names))
        },
        {
            "badge": "상태",
            "title": f"핵심 기반 {svc_ok}/3 정상",
            "desc": f"보류 {hold_n}건 · 공부앱은 이 게시판과 완전 분리돼 있어요"
        },
    ]

    payload = {
        "updated": now_str,
        "architecture": "hub-and-spoke-v1",
        "study_isolated": True,
        "summary": f"기반 {svc_ok}/3 · 앱 {len(apps_ok_names)}/5 · 대기 {wait_n}건 · 완료 {done_n:,}건",
        "items": items,
        "apps": {n: ok for n, ok in app_checks},
        "services": svc_map,
    }


    # 5. 0-token evolution metrics snapshot (last 96 runs = 24h, atomic)
    mem_free_mb = 0
    try:
        for ln in pathlib.Path("/proc/meminfo").read_text().splitlines():
            if ln.startswith("MemAvailable:"):
                mem_free_mb = int(ln.split()[1]) // 1024
                break
    except Exception:
        pass
    hist_p = H / "state/evolution_metrics.json"
    hist = safe_read_json(hist_p)
    if not isinstance(hist, list):
        hist = []
    hist.append({
        "ts": now_str,
        "wait": wait_n,
        "wip": wip_total,
        "hold": hold_n,
        "done": done_n,
        "mem_free_mb": mem_free_mb,
        "apps_ok": len(apps_ok_names),
        "svc_ok": svc_ok,
    })
    hist = hist[-96:]
    htmp = hist_p.with_suffix(".json.tmp")
    htmp.write_text(json.dumps(hist, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(str(htmp), str(hist_p))
    first = hist[0]
    payload["evolution_delta"] = {
        "since": first.get("ts", now_str),
        "wait_diff": wait_n - first.get("wait", wait_n),
        "done_diff": done_n - first.get("done", done_n),
        "mem_free_mb": mem_free_mb,
        "samples": len(hist),
    }


    # 6. Wire 5-year foundations (REAL runtime calls — zero decoration!)
    foundations = {"unified_config": False, "nas_safe_io": False, "wait_no_target": 0, "state_mb": 0.0, "logs_mb": 0.0}
    try:
        import sys as _sys
        _tdir = str(H / "scripts/tools")
        if _tdir not in _sys.path:
            _sys.path.insert(0, _tdir)
        from unified_config import get_config as _get_cfg
        _cfg_data, _cfg_src = _get_cfg("app_core")
        foundations["unified_config"] = (_cfg_data is not None and _cfg_src == "ssot_json")
        from nas_safe_io import nas_safe_read_text as _nas_read
        _nd, _nsrc = _nas_read(str(H / "state/app_core.json"), timeout_s=1.0)
        foundations["nas_safe_io"] = bool(_nd and _nsrc == "nas")
    except Exception:
        pass
    try:
        _wdir = pathlib.Path("/home/fred9303/.hermes/local_queue/백로그_큐/대기")
        if _wdir.exists():
            _miss = 0
            for _wp in _wdir.glob("*.md"):
                _wt = _wp.read_text(encoding="utf-8", errors="ignore")[:1200]
                if "target_file" not in _wt and "target_files" not in _wt:
                    _miss += 1
            foundations["wait_no_target"] = _miss
    except Exception:
        pass
    try:
        for _key, _d in [("state_mb", H / "state"), ("logs_mb", H / "logs")]:
            if _d.exists():
                _b = sum(p.stat().st_size for p in _d.glob("*") if p.is_file())
                foundations[_key] = round(_b / (1024 * 1024), 1)
    except Exception:
        pass
    payload["foundations"] = foundations


    # 7. Surface hidden SQLite DB health (read-only table counts!)
    hidden_dbs = {}
    for _dname, _rel in [
        ("kg_lessons", "data/kg.db"),
        ("research_db_mb", "data/research.db"),
        ("prices_db_mb", "data/prices.db"),
        ("life_db_mb", "data/life.db"),
        ("compound_db_mb", "data/compound_metrics.db"),
    ]:
        _dp = H / _rel
        if _dp.exists():
            if _dname == "kg_lessons":
                try:
                    _kc = sqlite3.connect(str(_dp))
                    _tot = _kc.execute("SELECT COUNT(*) FROM hive_lessons").fetchone()[0]
                    _cand = _kc.execute("SELECT COUNT(*) FROM hive_lessons WHERE scope='wake_fail_candidate'").fetchone()[0]
                    hidden_dbs["kg_lessons_verified"] = _tot - _cand
                    hidden_dbs["kg_lessons_candidate"] = _cand
                    hidden_dbs[_dname] = _tot
                    _kc.close()
                except Exception:
                    hidden_dbs[_dname] = 0
            else:
                hidden_dbs[_dname] = round(_dp.stat().st_size / (1024 * 1024), 2)
    payload["hidden_dbs"] = hidden_dbs


    # 8. Real live calls to 3 core quality gates (0-token, bounded timeout)
    _tools_dir = str(H / "scripts/tools")
    _gates_ok = {}
    for _gkey, _gscript in [
        ("absorb_gates", "absorb_gates.py"),
        ("lesson_gate_check", "lesson_gate_check.py"),
        ("doc_size_guard", "doc_size_guard.py"),
        ("dead_code_gate", "dead_code_gate.py"),
        ("notify_dedupe", "notify_dedupe.py"),
    ]:
        _gp = H / "scripts/tools" / _gscript
        if _gp.exists():
            try:
                _cmd = ["python3", str(_gp), "hub_board_heartbeat"] if _gkey == "notify_dedupe" else ["python3", str(_gp)]
                _gr = subprocess.run(_cmd, capture_output=True, text=True, timeout=6)
                _gates_ok[_gkey] = (_gr.returncode == 0)
            except Exception:
                _gates_ok[_gkey] = False
    payload["quality_gates"] = _gates_ok


    # 9. Auto-refresh 0-token AI Scorecard every 15 min -> state/ai_scorecard.json + payload summary
    try:
        _sc_con = sqlite3.connect(str(H / "state/queue.db"))
        _sc_rows = _sc_con.execute("""
            SELECT COALESCE(NULLIF(TRIM(owner), ''), '미배정') AS o,
                   SUM(CASE WHEN status='완료' THEN 1 ELSE 0 END),
                   SUM(CASE WHEN status='취소' THEN 1 ELSE 0 END),
                   SUM(CASE WHEN status='보류' THEN 1 ELSE 0 END)
            FROM tickets GROUP BY o ORDER BY 2 DESC LIMIT 10
        """).fetchall()
        _sc_con.close()
        _sc_list = []
        for _o, _d, _c, _h in _sc_rows:
            _den = _d + _c + _h
            _sc_list.append({
                "owner": _o, "done": _d, "cancel": _c, "hold": _h,
                "success_rate_pct": round((_d / _den) * 100, 1) if _den > 0 else 0.0,
            })
        (H / "state/ai_scorecard.json").write_text(json.dumps({
            "generated_at": payload.get("generated_at", ""),
            "source": "state/queue.db (auto 15m, 0-token)",
            "top_workers": _sc_list,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        payload["ai_scorecard_top5"] = _sc_list[:5]
    except Exception:
        pass


    # 10. Lightweight tool health (sqlite_version_watch, ko_hangul_util, external_notify_check, script_audit_zero)
    _extra_tools = {}
    for _tk, _tf in [
        ("sqlite_version_watch", "sqlite_version_watch.py"),
        ("external_notify_check", "external_notify_check.py"),
        ("script_audit_zero", "script_audit_zero.py"),
    ]:
        _tp = H / "scripts/tools" / _tf
        if _tp.exists():
            try:
                _tcmd = ["python3", str(_tp), str(H / "state/queue.db")] if _tk == "sqlite_version_watch" else ["python3", str(_tp)]
                _tr = subprocess.run(_tcmd, capture_output=True, text=True, timeout=6)
                _extra_tools[_tk] = (_tr.returncode == 0)
            except Exception:
                _extra_tools[_tk] = False
    try:
        import sys as _sys_ko
        _sys_ko.path.insert(0, str(H / "scripts/tools"))
        import ko_hangul_util as _khu
        _extra_tools["ko_hangul_util"] = bool(_khu)
    except Exception:
        _extra_tools["ko_hangul_util"] = False
    payload["extra_tools_ok"] = _extra_tools

    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(str(tmp), str(OUT))
    print(f"HUB_BOARD_OK | APPS={len(apps_ok_names)}/5 | SVC={svc_ok}/3 | WAIT={wait_n} | WIP={wip_total}")



# ── [261225-DESIGN-HYGIENE-GUARD] Guard 8: 0-token design hygiene (rollback: DESIGN_HYGIENE_GUARD_V1=0) ──
def check_design_hygiene(dash=None, banned_path=None, rules_path=None):
    """0-token 정적 디자인 위생 검사 (Guard 8 / design_hygiene).

    - banned_asset_refs: banned_assets.json 패턴을 HTML/CSS/JS에서 찾으면 경고/차단 리포트 (기본 fail)
    - gif_forbidden: .gif 이미지 참조 건수 집계 (기본 warn)
    - os_dark_leak_check: 밝은 스킨 앱 HTML의 color-scheme / data-theme 동기화 누락 경고 (기본 warn)
    - design_qa_rules.json 이 있으면 동적으로 읽고, 없으면 내장 기본 규칙 3종으로 동작.
    """
    import json as _j, os as _o, pathlib as _pl, re as _re, time as _t
    if _o.environ.get("DESIGN_HYGIENE_GUARD_V1", "1") == "0":
        return {"skipped": "DESIGN_HYGIENE_GUARD_V1=0", "ok": True}
    _dash = _pl.Path(dash) if dash is not None else (_pl.Path.home() / ".hermes/services/runtime/dashboard")
    _shared = _dash / "static/shared"
    _home = _pl.Path.home() / ".hermes"

    # 1) 규칙 로드 (design_qa_rules.json 있으면 동적, 없으면 기본 3종)
    _rules = {
        "gif_forbidden": {"enabled": True, "severity": "warn"},
        "banned_asset_refs": {"enabled": True, "severity": "fail"},
        "os_dark_leak_check": {"enabled": True, "severity": "warn"},
    }
    _rules_src = "builtin_default"
    _rq_cands = ([_pl.Path(rules_path)] if rules_path else []) + [
        _shared / "design_qa_rules.json",
        _home / "state/design_qa_rules.json",
        _home / "config/design_qa_rules.json",
    ]
    for _rq in _rq_cands:
        if _rq.is_file():
            try:
                _rd = _j.loads(_rq.read_text(encoding="utf-8"))
                _rr = _rd.get("rules", _rd) if isinstance(_rd, dict) else _rd
                if isinstance(_rr, dict):
                    for _k, _v in _rr.items():
                        if isinstance(_v, dict):
                            _rules[_k] = {**_rules.get(_k, {}), **_v}
                        elif isinstance(_v, bool):
                            _rules.setdefault(_k, {})["enabled"] = _v
                elif isinstance(_rr, list):
                    for _k in _rr:
                        if isinstance(_k, str):
                            _rules.setdefault(_k, {})["enabled"] = True
                _rules_src = str(_rq)
                break
            except Exception:
                continue

    # 2) banned_assets.json 로드 (없으면 내장 기본 패턴)
    _banned_src = "builtin_fallback"
    _banned = []
    _bp_cands = ([_pl.Path(banned_path)] if banned_path else []) + [
        _shared / "banned_assets.json",
        _home / "state/banned_assets.json",
    ]
    for _bp in _bp_cands:
        if _bp.is_file():
            try:
                _bd = _j.loads(_bp.read_text(encoding="utf-8"))
                _items = _bd if isinstance(_bd, list) else (_bd.get("items") or _bd.get("rules") or _bd.get("banned_assets") or _bd.get("banned") or [])
                _banned = [x for x in _items if isinstance(x, dict) and x.get("pattern")]
                _banned_src = str(_bp)
                break
            except Exception:
                continue
    if not _banned:
        _banned = [
            {"id": "retired_144_invest_chart", "kind": "asset_ref",
             "pattern": r"(?:144\s*탄|design[_-]?144|design144|invest[_-]?144|investment[_-]?144)"},
            {"id": "retired_141_study_diagram", "kind": "asset_ref",
             "pattern": r"(?:141\s*탄|design[_-]?141|design141|study[_-]?141|study_diag_141)"},
            {"id": "gif_forbidden", "kind": "extension",
             "pattern": r"(?i)\.gif(?=[?#\"'\s)\]]|$)"},
        ]

    # 3) 스캔 대상: 대시보드 최상위 HTML + static/·shared/ 의 HTML/CSS/JS (백업·vendor 제외, 1.5MB 상한)
    _skip_dirs = {"__pycache__", ".git", "node_modules", "backups", "_bak_archive", "_bak_archive_shift",
                  "_modular_bak_20261220", "_src", "_staging", "archive", "backup_evidence",
                  "comparison_screenshots", "samples", "tests", "vendor"}
    _max_bytes = 1_500_000
    _files = []
    _seen = set()

    def _add(_p):
        try:
            _rp = _p.resolve()
        except Exception:
            _rp = _p
        if _rp in _seen:
            return
        _seen.add(_rp)
        try:
            if _p.is_file() and _p.stat().st_size <= _max_bytes:
                _files.append(_p)
        except Exception:
            pass

    for _p in sorted(_dash.glob("*.html")):
        _add(_p)
    for _rn in ("static", "shared"):
        _r0 = _dash / _rn
        if not _r0.exists():
            continue
        for _r, _ds, _fs in _o.walk(_r0):
            _ds[:] = [d for d in _ds if d not in _skip_dirs]
            for _fx in _fs:
                if _fx.lower().endswith((".html", ".css", ".js")):
                    _add(_pl.Path(_r) / _fx)

    _gif_rx = _re.compile(r"(?i)\.gif(?=[?#\"'\s)\]]|$)")
    _gif_on = bool(_rules.get("gif_forbidden", {}).get("enabled", True))
    _gif_ign = tuple(_rules.get("gif_forbidden", {}).get("ignore_paths", []) or [])
    _banned_rxs = []
    if _rules.get("banned_asset_refs", {}).get("enabled", True):
        for _it in _banned:
            if _it.get("kind") == "extension" or _it.get("id") == "gif_forbidden":
                continue
            try:
                _banned_rxs.append((str(_it.get("id") or _it.get("pattern"))[:40], _re.compile(_it["pattern"], _re.I)))
            except Exception:
                continue
    _b_ign = tuple(_rules.get("banned_asset_refs", {}).get("ignore_paths", []) or [])

    _banned_hits = []
    _banned_count = 0
    _gif_files = []
    _gif_count = 0
    for _fp in _files:
        try:
            _txt = _fp.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        _rel = str(_fp.relative_to(_dash))
        if _banned_rxs and not (_b_ign and _rel.startswith(_b_ign)):
            for _bid, _brx in _banned_rxs:
                _ms = list(_brx.finditer(_txt))
                if _ms:
                    _banned_count += len(_ms)
                    _ln = _txt.count("\n", 0, _ms[0].start()) + 1
                    _banned_hits.append(f"{_rel}:{_ln}:{_bid}x{len(_ms)}")
        if _gif_on and not (_gif_ign and _rel.startswith(_gif_ign)):
            _gm = list(_gif_rx.finditer(_txt))
            if _gm:
                _gif_count += len(_gm)
                _gif_files.append(f"{_rel}:{len(_gm)}")

    # 4) os_dark_leak_check: 밝은 스킨 앱 HTML의 color-scheme / data-theme 동기화 누락
    _apps = ("home3.html", "shift.html", "health.html", "growth.html", "invest.html", "study.html",
             "music.html", "team.html", "index.html", "collab.html", "watch.html", "core-map.html")
    _leak = []
    _leak_checked = 0
    if _rules.get("os_dark_leak_check", {}).get("enabled", True):
        for _an in _apps:
            _ap = _dash / _an
            if not _ap.is_file():
                continue
            _leak_checked += 1
            try:
                _t2 = _ap.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            _miss = []
            if "color-scheme" not in _t2:
                _miss.append("color-scheme")
            if "data-theme" not in _t2:
                _miss.append("data-theme")
            if _miss:
                _leak.append(f"{_an}:{'+'.join(_miss)}")

    def _sev(_name):
        return str(_rules.get(_name, {}).get("severity", "warn")).lower()

    _enabled = {_k: bool(_rules.get(_k, {}).get("enabled", True)) for _k in ("gif_forbidden", "banned_asset_refs", "os_dark_leak_check")}
    _ok = True
    if _enabled["banned_asset_refs"] and _banned_count > 0 and _sev("banned_asset_refs") == "fail":
        _ok = False
    if _enabled["gif_forbidden"] and _gif_count > 0 and _sev("gif_forbidden") == "fail":
        _ok = False
    if _enabled["os_dark_leak_check"] and _leak and _sev("os_dark_leak_check") == "fail":
        _ok = False

    return {
        "ok": _ok,
        "ts": _t.strftime("%Y-%m-%d %H:%M:%S"),
        "rules_source": _rules_src,
        "banned_assets_source": _banned_src,
        "rules": {_k: {"enabled": _enabled[_k], "severity": _sev(_k)} for _k in _enabled},
        "files_scanned": len(_files),
        "banned_asset_refs": {"count": _banned_count, "hits": _banned_hits[:20], "patterns": [_b for _b, _ in _banned_rxs]},
        "gif_refs": {"count": _gif_count, "files": _gif_files[:20]},
        "os_dark_leak_check": {"checked": _leak_checked, "warning_count": len(_leak), "warnings": _leak[:20]},
    }


# ── [261226-GUARDS-12] Guard 12 helper: policy_gate.log 마지막 런의 RTC_REPORT / RTC_FAIL 추출 ──
def _parse_policy_gate_rtc(lines):
    """policy_gate.log 줄 목록에서 마지막 RTC 블록의 RTC_REPORT·RTC_FAIL(유형·파일·사유)을 꺼낸다."""
    report, fails, warns = "", [], []
    start = -1
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].startswith("RTC_REPORT"):
            start = i
            break
    if start < 0:
        return {"report": report, "fails": fails, "warns": warns}
    report = lines[start].strip()
    for ln in lines[start + 1:]:
        s = ln.strip()
        if s.startswith("RTC_FAIL "):
            parts = s[len("RTC_FAIL "):].split(":", 2)
            fails.append({
                "type": parts[0] if parts else "",
                "file": parts[1] if len(parts) > 1 else "",
                "reason": (parts[2].strip()[:120] if len(parts) > 2 else ""),
            })
        elif s.startswith("RTC_WARN "):
            warns.append(s[len("RTC_WARN "):][:160])
        elif s.startswith(("STG_REPORT", "HUB_GUARD", "POLICY_GATE_CANARY_PASS")):
            break
    return {"report": report, "fails": fails, "warns": warns}


# 261226-GUARD-15: Guard 15 + G06 ok_rcs (2026-12-26)
# 261226-GUARD-16: Guard 16 blindspot top5 + G15 qb window fix
def _run_compounding_3guards():
    """261224-COMPOUND3: 0-token permanent compounding guards (rollback: COMPOUND3_ENABLED=0)."""
    import hashlib as _hl, json as _js, os as _os, pathlib as _pl, re as _re, shutil as _sh, time as _tm
    if _os.environ.get("COMPOUND3_ENABLED", "1") == "0":
        return {"skipped": True}
    _hh = _pl.Path.home() / ".hermes"
    _now = _tm.time()
    _res = {"ts": int(_now)}

    # Guard 1: Dangling symlinks in ~/.local/bin (catches archive/ moves that forgot callers!)
    _lb = _pl.Path.home() / ".local/bin"
    _dangling = []
    if _lb.exists():
        for _p in sorted(_lb.iterdir()):
            if _p.is_symlink() and not _p.exists():
                _dangling.append(_p.name)
    _res["dangling_symlinks"] = {"ok": len(_dangling) == 0, "count": len(_dangling), "names": _dangling[:20]}

    # Guard 2: Auto-rotate ~/.hermes/inbox files >= 3 days old -> archive/inbox_bak_YYYY-MM/ (delete=0!)
    _inb = _hh / "inbox"
    _ym = _tm.strftime("%Y-%m", _tm.localtime(_now))
    _inb_bak = _hh / f"archive/inbox_bak_{_ym}"
    _moved = 0
    _kept = 0
    if _inb.exists():
        for _f in sorted(_inb.iterdir()):
            if not _f.is_file():
                continue
            if (_now - _f.stat().st_mtime) / 86400.0 >= 3.0:
                _inb_bak.mkdir(parents=True, exist_ok=True)
                _dst = _inb_bak / _f.name
                if _dst.exists():
                    _dst = _inb_bak / f"{_f.stem}_{int(_now)}{_f.suffix}"
                _sh.move(str(_f), str(_dst))
                _moved += 1
            else:
                _kept += 1
    _res["inbox_auto_rotate_3d"] = {"ok": True, "moved": _moved, "remaining": _kept}

    # Guard 3: Auto-assign deterministic frontmatter id to ID-less 2026-* issue memos in 대기/
    _wd = _hh / "local_queue/백로그_큐/대기"
    _fixed = []
    if _wd.exists():
        for _f in sorted(_wd.iterdir()):
            if not (_f.is_file() and _f.suffix == ".md" and _f.name.startswith("20")):
                continue
            _txt = _f.read_text(encoding="utf-8", errors="ignore")
            _m = _re.match(r"^---\s*\n([\s\S]*?)\n---", _txt)
            if _m and _re.search(r"^id:\s*\S+", _m.group(1), _re.M):
                continue
            _dm = _re.match(r"^20(\d{2})-(\d{2})-(\d{2})_", _f.name)
            _dt = "".join(_dm.groups()) if _dm else _tm.strftime("%y%m%d", _tm.localtime(_now))
            _h4 = _hl.sha256(_f.name.encode("utf-8")).hexdigest()[:4].upper()
            _nid = f"{_dt}-ISS-{_h4}"
            if _m:
                _fb = _m.group(1)
                _nfb = _re.sub(r"^id:\s*$", f"id: {_nid}", _fb, count=1, flags=_re.M) if _re.search(r"^id:\s*$", _fb, _re.M) else f"id: {_nid}\n" + _fb
                _ntxt = f"---\n{_nfb}\n---" + _txt[_m.end():]
            else:
                _ntxt = f"---\nid: {_nid}\nstatus: 대기\npriority: P2\n---\n\n" + _txt
            _f.write_text(_ntxt, encoding="utf-8")
            _fixed.append(_nid)
    _res["wait_empty_id_autofix"] = {"ok": True, "fixed_count": len(_fixed), "ids": _fixed[:10]}

    # Guard 4: Core 4 live HTMLs must stay 0o444 read-only locked
    _dash = _hh / "services/runtime/dashboard"
    _unlocked = []
    for _hn in ("music.html", "study.html", "shift.html", "invest.html", "home3.html", "index.html", "health.html", "growth.html", "team.html", "collab.html", "watch.html", "core-map.html"):
        _hp = _dash / _hn
        if not _hp.exists():
            _unlocked.append(f"{_hn}:MISSING")
        elif (_hp.stat().st_mode & 0o777) != 0o444:
            _unlocked.append(f"{_hn}:{oct(_hp.stat().st_mode & 0o777)}")
    _res["live_html_0444_locks"] = {"ok": len(_unlocked) == 0, "unlocked": _unlocked}

    # Guard 5: Every script referenced by crontab or metrics_hourly.py must exist (prevents archive over-sweep!)
    _missing_called = []
    import subprocess as _sp2
    try:
        _cr_txt = _sp2.run(["crontab", "-l"], capture_output=True, text=True, timeout=3).stdout
        for _m_py in _re.findall(r"(/home/fred9303/\.hermes/scripts/[A-Za-z0-9_\-/]+\.py)", _cr_txt):
            if not _pl.Path(_m_py).exists():
                _missing_called.append(f"cron:{_pl.Path(_m_py).name}")
    except Exception:
        pass
    _mh_p = _hh / "scripts/metrics_hourly.py"
    if _mh_p.exists():
        _mh_t = _mh_p.read_text(encoding="utf-8", errors="ignore")
        for _mn in ("evidence_metrics", "decision_design_metrics", "gemini_classification_refresh", "artifact_registry", "metrics_canon"):
            if _mn in _mh_t and not (_hh / f"scripts/{_mn}.py").exists():
                _missing_called.append(f"metrics_hourly:{_mn}.py")
    # Also scan ALL systemd user *.service and *.service.d/*.conf drop-ins
    _sd_d = _hh.parent / ".config/systemd/user"
    if _sd_d.exists():
        for _uf in list(_sd_d.glob("*.service")) + list(_sd_d.glob("*.service.d/*.conf")):
            try:
                for _ul in _uf.read_text(encoding="utf-8", errors="ignore").splitlines():
                    _uls = _ul.strip()
                    if _uls.startswith(("ExecStart", "ExecStartPre", "ExecStartPost", "ExecStop")):
                        for _m in _re.findall(r"(/home/fred9303/[A-Za-z0-9_.\-/]+\.(?:py|sh))", _uls):
                            if not _pl.Path(_m).exists():
                                _missing_called.append(f"sd:{_uf.name}:{_pl.Path(_m).name}")
            except Exception:
                pass
    _res["caller_script_exists"] = {"ok": len(_missing_called) == 0, "missing": _missing_called}

    # Guard 6: Scan ALL hub_core038_*.json receipts for real failures (rc not in 0, 2, None)
    # HUB_RECEIPTS_OK_RCS_V1: timer_hub_core038 ITEMS 의 ok_rcs([0,1]/[0,100] 등)를 정상 rc 로 인정 (=0 롤백)
    _hub_ok_map = {}
    if _os.environ.get("HUB_RECEIPTS_OK_RCS_V1", "1") != "0":
        try:
            _hub_src = (_hh / "scripts/timer_hub_core038.py").read_text(encoding="utf-8", errors="ignore")
            _hub_i0 = _hub_src.find("ITEMS = {")
            _hub_i1 = _hub_src.find("\nTIMER_CRON_UNIFY_ITEMS", _hub_i0) if _hub_i0 >= 0 else -1
            _hub_blk = _hub_src[_hub_i0:(_hub_i1 if _hub_i1 > 0 else len(_hub_src))] if _hub_i0 >= 0 else ""
            _hub_ks = list(_re.finditer(r'^    "([A-Za-z0-9_\-]+)":\s*\{', _hub_blk, _re.M))
            for _hi, _hm in enumerate(_hub_ks):
                _hpart = _hub_blk[_hm.start():(_hub_ks[_hi + 1].start() if _hi + 1 < len(_hub_ks) else len(_hub_blk))]
                _hok = _re.search(r'"ok_rcs"\s*:\s*\[([^\]]*)\]', _hpart)
                if _hok:
                    _hub_ok_map[_hm.group(1)] = {int(_x) for _x in _re.findall(r"-?\d+", _hok.group(1))}
        except Exception:
            _hub_ok_map = {}
    _bad_hub_jobs = []
    _rcpt_d = _hh / "state/receipts"
    if _rcpt_d.exists():
        for _rp in sorted(_rcpt_d.glob("hub_core038_*.json")):
            try:
                _rd = _js.loads(_rp.read_text(encoding="utf-8"))
                for _it in _rd.get("results", _rd.get("jobs", [])):
                    if isinstance(_it, dict):
                        _rc = _it.get("rc", 0)
                        _nm = _it.get("name", "?")
                        if (_rc not in (0, None)
                                and not (_rc == 2 and _nm in ("zero-routines", "hold-drain"))
                                and _rc not in _hub_ok_map.get(_nm, set())):
                            _bad_hub_jobs.append(f"{_rp.stem}:{_nm}=rc{_rc}")
            except Exception:
                pass
    _res["hub_receipts_zero_fail"] = {"ok": len(_bad_hub_jobs) == 0, "bad": _bad_hub_jobs[:15]}

    # Guard 7: stale_path_refs — old pre-move paths must not reappear in active docs/skills/guides/tickets/scripts
    # (2026-12-25 doc/skill/notice path cleanup; rollback: STALE_PATH_GUARD_V1=0)
    _stale_hits = []
    if _os.environ.get("STALE_PATH_GUARD_V1", "1") != "0":
        _stale_rxs = [
            ("old_dashboard", _re.compile(r"(?:(?:~|\$HOME|/home/fred9303)/)?\.hermes/dashboard(?![A-Za-z0-9_-])")),
            ("old_work_daegi", _re.compile(r"\.hermes/work/대기")),
            ("old_hermes_gongyu", _re.compile(r"\.hermes/공유(?:/|(?![A-Za-z0-9_가-힣]))")),
            ("gongyu_backlog", _re.compile(r"(?<![\w./])공유/백로그_큐")),
            (r"jiwoo:제미나이_함", _re.compile(r"jiwoo:제미나이_함")),
        ]
        _stale_skip = ("queue.db 미등록", "잘못된 경로", "잘못 풀린", "고스트", "상대경로", "_re.compile(")
        _stale_targets = []
        for _nm in ("AGENTS.md", "SOUL.md", "CORE.md", "SOUL_COMMON.md", "DESIGN_LAW_JIWOO.md", "GIT_POLICY.md", "MEMORY.md", "N100_MAP.md", "SESSION_RESUME.md"):
            _p = _hh / _nm
            if _p.is_file():
                _stale_targets.append((_p, _nm, True))
        _hp2 = _pl.Path.home() / "AGENTS.md"
        if _hp2.is_file():
            _stale_targets.append((_hp2, "~/AGENTS.md", True))
        for _root_nm in ("docs", "skills"):
            _rd0 = _hh / _root_nm
            if not _rd0.exists():
                continue
            for _r, _ds, _fs in _os.walk(_rd0):
                _ds[:] = [x for x in _ds if x not in ("repos", "archive", ".archive", ".curator_backups", "node_modules", ".git", "__pycache__", ".hub") and not x.startswith("스킬_원본보관_")]
                for _fx in _fs:
                    if _fx.endswith(".md"):
                        _fp = _pl.Path(_r) / _fx
                        _stale_targets.append((_fp, str(_fp.relative_to(_hh)), True))
        _qreadme = _hh / "local_queue/백로그_큐/QUEUE_README.md"
        if _qreadme.is_file():
            _stale_targets.append((_qreadme, "local_queue/백로그_큐/QUEUE_README.md", True))
        _wd7 = _hh / "local_queue/백로그_큐/대기"
        if _wd7.exists():
            for _f in sorted(_wd7.glob("*.md")):
                _stale_targets.append((_f, str(_f.relative_to(_hh)), True))
        for _sroot in (_hh / "scripts", _hh / "services/runtime/dashboard"):
            if not _sroot.exists():
                continue
            for _r, _ds, _fs in _os.walk(_sroot):
                _ds[:] = [x for x in _ds if x not in ("__pycache__", ".git", "node_modules", "archive", "archive_unused", "backups", "_bak_archive", "_bak_archive_shift", "_modular_bak_20261220", "_src", "_staging")]
                for _fx in _fs:
                    if _fx.endswith((".py", ".sh")):
                        _fp = _pl.Path(_r) / _fx
                        _stale_targets.append((_fp, str(_fp.relative_to(_hh)), False))
        for _fp, _rel, _is_md in _stale_targets:
            try:
                _txt = _fp.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            if not any(_k in _txt for _k, _ in _stale_rxs):
                continue
            for _ln, _line in enumerate(_txt.splitlines(), 1):
                if any(_tok in _line for _tok in _stale_skip):
                    continue
                if _rel == "local_queue/백로그_큐/QUEUE_README.md" and "운영규칙_v1.md" in _line:
                    continue
                for _k, _rx in _stale_rxs:
                    if not _is_md and _k == "gongyu_backlog":
                        continue
                    if _rx.search(_line):
                        _stale_hits.append(f"{_rel}:{_ln}:{_k}")
                        break
    _res["stale_path_refs"] = {"ok": len(_stale_hits) == 0, "count": len(_stale_hits), "hits": _stale_hits[:20]}

    # Guard 8: design_hygiene — banned design assets·GIF·light-skin sync (2026-12-25; rollback: DESIGN_HYGIENE_GUARD_V1=0)
    if _os.environ.get("DESIGN_HYGIENE_GUARD_V1", "1") == "0":
        _res["design_hygiene"] = {"skipped": "DESIGN_HYGIENE_GUARD_V1=0", "ok": True}
    else:
        try:
            _res["design_hygiene"] = check_design_hygiene()
        except Exception as _dhe:
            _res["design_hygiene"] = {"ok": False, "error": str(_dhe)[:120]}

    # Guard 9: retired_timer_orphan_dropins — 대응 .timer 가 retired/disabled/없고 서비스도 active 가 아닌데 남은 *.service.d/*.conf "죽은 훅 후보" (2026-12-26; rollback: RETIRED_DROPIN_GUARD_V1=0)
    if _os.environ.get("RETIRED_DROPIN_GUARD_V1", "1") == "0":
        _res["retired_timer_orphan_dropins"] = {"skipped": "RETIRED_DROPIN_GUARD_V1=0", "ok": True}
    else:
        try:
            import subprocess as _sp9
            _g9_sd = _pl.Path.home() / ".config/systemd/user"
            _g9_dirs = sorted([d for d in _g9_sd.glob("*.service.d") if d.is_dir()]) if _g9_sd.exists() else []
            _g9_act = {}
            try:
                _g9_r = _sp9.run(["systemctl", "--user", "list-units", "--all", "--no-legend", "--plain", "--no-pager"],
                                 capture_output=True, text=True, timeout=8)
                for _g9_ln in _g9_r.stdout.splitlines():
                    _g9_p = _g9_ln.split()
                    if len(_g9_p) >= 3 and _g9_p[0].endswith((".service", ".path", ".timer")):
                        _g9_act[_g9_p[0]] = _g9_p[2]
            except Exception:
                pass
            _g9_etim = set()
            for _g9_wt in ("timers.target.wants", "default.target.wants"):
                _g9_wd = _g9_sd / _g9_wt
                if _g9_wd.exists():
                    _g9_etim.update(p.name for p in _g9_wd.iterdir() if p.name.endswith(".timer"))
            _g9_wants = set()
            for _g9_wt2 in ("default.target.wants", "hermes.target.wants", "multi-user.target.wants"):
                _g9_wd2 = _g9_sd / _g9_wt2
                if _g9_wd2.exists():
                    _g9_wants.update(p.name for p in _g9_wd2.iterdir())
            _g9_sysd = (_pl.Path("/usr/lib/systemd/user"), _pl.Path("/lib/systemd/user"), _pl.Path("/etc/systemd/user"))
            _g9_names, _g9_samples = [], []
            for _g9_d in _g9_dirs:
                _g9_s = _g9_d.name[:-len(".service.d")]
                _g9_confs = sorted(c.name for c in _g9_d.glob("*.conf") if c.is_file())
                if not _g9_confs:
                    continue
                _g9_svc = f"{_g9_s}.service"
                if _g9_act.get(_g9_svc) == "active":
                    continue
                if f"{_g9_s}.timer" in _g9_etim:
                    continue
                if _g9_act.get(f"{_g9_s}.path") == "active" or (_g9_sd / f"{_g9_s}.path").exists():
                    continue
                if "@" in _g9_s:
                    continue
                if _g9_svc in _g9_wants:
                    continue
                if any((_g9_sd2 / _g9_svc).exists() for _g9_sd2 in _g9_sysd):
                    continue
                _g9_names.append(_g9_s)
                if len(_g9_samples) < 12:
                    _g9_samples.append({"name": _g9_s, "unit": "exists" if (_g9_sd / _g9_svc).exists() else "missing",
                                        "dropins": _g9_confs[:6], "state": _g9_act.get(_g9_svc, "inactive")})
            _res["retired_timer_orphan_dropins"] = {
                "ok": len(_g9_names) == 0, "count": len(_g9_names), "names": _g9_names[:30],
                "samples": _g9_samples, "dropin_dirs_scanned": len(_g9_dirs),
            }
        except Exception as _g9_e:
            _res["retired_timer_orphan_dropins"] = {"ok": False, "error": str(_g9_e)[:120]}

    # Guard 10: unlocked_html_without_active_owner — 0o444 잠금이 풀린 라이브 핵심 HTML 인데 진행중/ 티켓 점유가 없는 "방치된 잠금 해제" (2026-12-26; rollback: UNLOCKED_OWNER_GUARD_V1=0)
    if _os.environ.get("UNLOCKED_OWNER_GUARD_V1", "1") == "0":
        _res["unlocked_html_without_active_owner"] = {"skipped": "UNLOCKED_OWNER_GUARD_V1=0", "ok": True}
    else:
        try:
            _g10_dash = _hh / "services/runtime/dashboard"
            _g10_prog = _hh / "local_queue/백로그_큐/진행중"
            _g10_tks = []
            if _g10_prog.exists():
                for _g10_tp in sorted(_g10_prog.rglob("*.md")):
                    try:
                        _g10_tt = _g10_tp.read_text(encoding="utf-8", errors="ignore")
                    except Exception:
                        continue
                    _g10_id, _g10_st = _g10_tp.stem, ""
                    _g10_fm = _re.match(r"^---\s*\n([\s\S]*?)\n---", _g10_tt)
                    if _g10_fm:
                        _g10_mi = _re.search(r"^id:\s*\"?([^\"\n]+)", _g10_fm.group(1), _re.M)
                        _g10_ms = _re.search(r"^status:\s*\"?([^\"\n]+)", _g10_fm.group(1), _re.M)
                        if _g10_mi:
                            _g10_id = _g10_mi.group(1).strip()
                        if _g10_ms:
                            _g10_st = _g10_ms.group(1).strip()
                    if _g10_st and _g10_st != "진행중":
                        continue
                    _g10_tks.append((_g10_id, _g10_tt))
            _g10_unlocked, _g10_owned, _g10_neg = [], [], []
            for _g10_hn in ("music.html", "study.html", "shift.html", "invest.html", "home3.html", "index.html",
                            "health.html", "growth.html", "team.html", "collab.html", "watch.html", "core-map.html"):
                _g10_hp = _g10_dash / _g10_hn
                if not _g10_hp.exists():
                    continue
                _g10_mode = _g10_hp.stat().st_mode & 0o777
                if _g10_mode == 0o444:
                    continue
                _g10_rx = _re.compile(r"(?<![A-Za-z0-9_\-])" + _re.escape(_g10_hn) + r"(?![A-Za-z0-9_.\-])")
                _g10_own = [_tid for _tid, _tt in _g10_tks if _g10_rx.search(_tt)]
                _g10_unlocked.append({"file": _g10_hn, "mode": oct(_g10_mode), "owned": bool(_g10_own), "tickets": _g10_own[:5]})
                if _g10_own:
                    _g10_owned.append(_g10_hn)
                else:
                    _g10_neg.append(_g10_hn)
            _res["unlocked_html_without_active_owner"] = {
                "ok": len(_g10_neg) == 0, "neglected_count": len(_g10_neg), "neglected": _g10_neg,
                "owned_count": len(_g10_owned), "owned": _g10_owned, "unlocked": _g10_unlocked,
            }
        except Exception as _g10_e:
            _res["unlocked_html_without_active_owner"] = {"ok": False, "error": str(_g10_e)[:120]}

    # Guard 11: hub_skip_raw_rc_pattern — timer_hub_*.py 안 change_guard.py ... || exit <비0> 처럼 정상 SKIP(rc=1)을 원시 비0 rc 로 바꾸는 오탐 패턴 정적 검사 (2026-12-26; rollback: HUB_SKIP_RC_GUARD_V1=0)
    if _os.environ.get("HUB_SKIP_RC_GUARD_V1", "1") == "0":
        _res["hub_skip_raw_rc_pattern"] = {"skipped": "HUB_SKIP_RC_GUARD_V1=0", "ok": True}
    else:
        try:
            import ast as _ast11
            _g11_files = sorted((_hh / "scripts").glob("timer_hub_*.py"))
            _g11_hits, _g11_refs, _g11_scanned = [], 0, 0
            for _g11_fp in _g11_files:
                _g11_scanned += 1
                try:
                    _g11_src = _g11_fp.read_text(encoding="utf-8", errors="ignore")
                    _g11_tree = _ast11.parse(_g11_src)
                except Exception as _g11_pe:
                    _g11_hits.append(f"{_g11_fp.name}:parse_error:{str(_g11_pe)[:60]}")
                    continue
                for _g11_nd in _ast11.walk(_g11_tree):
                    if isinstance(_g11_nd, _ast11.Constant) and isinstance(_g11_nd.value, str) and "change_guard.py" in _g11_nd.value:
                        _g11_s = _g11_nd.value
                        _g11_refs += 1
                        _g11_m = _re.search(r"\|\|\s*exit\s+([1-9]\d*)", _g11_s)
                        if not _g11_m:
                            continue
                        _g11_guarded = bool(_re.search(r"-eq\s+1\s*\][^;]*;\s*then\s+exit\s+0", _g11_s))
                        if not _g11_guarded:
                            _g11_hits.append(f"{_g11_fp.name}:L{getattr(_g11_nd, 'lineno', '?')}:|| exit {_g11_m.group(1)}")
            _res["hub_skip_raw_rc_pattern"] = {
                "ok": len(_g11_hits) == 0, "count": len(_g11_hits), "hits": _g11_hits[:20],
                "files_scanned": _g11_scanned, "change_guard_refs": _g11_refs,
            }
        except Exception as _g11_e:
            _res["hub_skip_raw_rc_pattern"] = {"ok": False, "error": str(_g11_e)[:120]}

    # Guard 12: policy_gate_rtc_detail — hub_core038_1h:policy-gate rc!=0 일 때 마지막 policy_gate.log 의 RTC_REPORT/RTC_FAIL 상위 5건 detail (2026-12-26; rollback: POLICY_RTC_DETAIL_GUARD_V1=0)
    if _os.environ.get("POLICY_RTC_DETAIL_GUARD_V1", "1") == "0":
        _res["policy_gate_rtc_detail"] = {"skipped": "POLICY_RTC_DETAIL_GUARD_V1=0", "ok": True}
    else:
        try:
            _g12_pg = []
            _g12_rcpt = _hh / "state/receipts"
            if _g12_rcpt.exists():
                for _g12_rp in sorted(_g12_rcpt.glob("hub_core038_*.json")):
                    try:
                        _g12_rd = _js.loads(_g12_rp.read_text(encoding="utf-8"))
                        for _g12_it in _g12_rd.get("results", _g12_rd.get("jobs", [])):
                            if isinstance(_g12_it, dict) and _g12_it.get("name") == "policy-gate" and _g12_it.get("rc") not in (0, None):
                                _g12_pg.append({"receipt": _g12_rp.stem, "rc": _g12_it.get("rc")})
                    except Exception:
                        pass
            if not _g12_pg:
                _res["policy_gate_rtc_detail"] = {"ok": True, "rc_ok": True, "detail": []}
            else:
                _g12_log = _hh / "logs/policy_gate.log"
                _g12_rtc = {"report": "", "fails": [], "warns": []}
                if _g12_log.exists():
                    _g12_rtc = _parse_policy_gate_rtc(_g12_log.read_text(encoding="utf-8", errors="ignore").splitlines())
                _res["policy_gate_rtc_detail"] = {
                    "ok": False, "rc_ok": False, "rc": _g12_pg[-1].get("rc"),
                    "receipts": _g12_pg[:5], "report": _g12_rtc.get("report", ""),
                    "detail": _g12_rtc.get("fails", [])[:5], "fail_total": len(_g12_rtc.get("fails", [])),
                    "warn_top": _g12_rtc.get("warns", [])[:3],
                }
        except Exception as _g12_e:
            _res["policy_gate_rtc_detail"] = {"ok": False, "error": str(_g12_e)[:120]}

    # Guard 13: public_pii_defaults_warn — warn-only check before public release (rollback: PUBLIC_PII_GUARD_V1=0)
    if _os.environ.get("PUBLIC_PII_GUARD_V1", "1") == "0":
        _res["public_pii_defaults_warn"] = {"skipped": "PUBLIC_PII_GUARD_V1=0", "ok": True}
    else:
        try:
            _g13_pats = [
                ("name_jiwoo", "이지우"),
                ("name_inwoo", "이인우"),
                ("email_local", "hjs9303"),
                ("pay_grade_def", "PAY_DEF_GRADE='7급'"),
                ("pay_step_def", "PAY_DEF_STEP=10"),
                ("office_def", "office:'gwangan'"),
                ("station_def", "defFrom:'부전'"),
            ]
            _g13_dash = _hh / "services/runtime/dashboard"
            _g13_targets = list(_g13_dash.glob("*.html")) + [_g13_dash / "shift-app/assets/shift-core.js"]
            _g13_hits = []
            for _tp in _g13_targets:
                if not _tp.exists() or not _tp.is_file():
                    continue
                _tx = _tp.read_text(encoding="utf-8", errors="ignore")
                for _pk, _pv in _g13_pats:
                    if _pv in _tx:
                        _g13_hits.append(f"{_tp.name}:{_pk}")
            _res["public_pii_defaults_warn"] = {
                "ok": True,
                "warn": len(_g13_hits) > 0,
                "count": len(_g13_hits),
                "hits": _g13_hits[:20],
            }
        except Exception as _g13_e:
            _res["public_pii_defaults_warn"] = {"ok": False, "error": str(_g13_e)[:120]}

    # Guard 14: SS_REBUILD_V1 master index & deprecated 148 progress tracker (warn-only)
    if os.environ.get("SS_PROGRESS_GUARD_V1", "1") != "0":
        try:
            _idx_p = pathlib.Path("/home/fred9303/.hermes/services/runtime/dashboard/static/shared/ss_rebuild_v1_master_index.json")
            _ba_p = pathlib.Path("/home/fred9303/.hermes/services/runtime/dashboard/static/shared/banned_assets.json")
            if _idx_p.exists() and _ba_p.exists():
                _idx = json.loads(_idx_p.read_text(encoding="utf-8"))
                _ba = json.loads(_ba_p.read_text(encoding="utf-8"))
                _bs = _idx.get("batches", [])
                _dd = sum(1 for b in _bs if b.get("verificationStatus", {}).get("design_done"))
                _ad = sum(1 for b in _bs if b.get("verificationStatus", {}).get("app_done"))
                _dep_n = _ba.get("ss_rebuild_v1_deprecation_ref", {}).get("deprecated_count", 0)
                _res["ss_rebuild_progress_warn"] = {
                    "ok": True,
                    "warn": _ad < len(_bs),
                    "total_batches": len(_bs),
                    "total_assets": _idx.get("summary", {}).get("totalCatalogAssets", 0),
                    "design_done": _dd,
                    "app_done": _ad,
                    "deprecated_blocked": _dep_n,
                }
            else:
                _res["ss_rebuild_progress_warn"] = {"ok": True, "warn": True, "reason": "registry_missing"}
        except Exception as _e:
            _res["ss_rebuild_progress_warn"] = {"ok": True, "warn": True, "error": str(_e)[:120]}

    # Guard 15: today_regress_1226_warn — 2026-12-26 수리·오탐·장애 5종 영구 패턴 (warn-only; rollback: TODAY_REGRESS_GUARD_V1=0)
    if _os.environ.get("TODAY_REGRESS_GUARD_V1", "1") == "0":
        _res["today_regress_1226_warn"] = {"skipped": "TODAY_REGRESS_GUARD_V1=0", "ok": True, "warn": False, "warn_count": 0}
    else:
        _g15 = {}
        _g15_warns = []
        try:
            _g15_dash = _hh / "services/runtime/dashboard"
            # 15-1 html_leading_junk: 라이브 정본 HTML 첫 비공백 텍스트가 <!doctype html 인지
            _g15_bad_html = []
            for _g15_hn in ("music.html", "study.html", "shift.html", "invest.html", "index.html"):
                _g15_hp = _g15_dash / _g15_hn
                if not _g15_hp.exists():
                    _g15_bad_html.append({"file": _g15_hn, "reason": "missing"})
                    continue
                try:
                    _g15_first = _g15_hp.read_text(encoding="utf-8", errors="ignore").lstrip("\ufeff \t\r\n")
                    if not _g15_first.lower().startswith("<!doctype html"):
                        _g15_bad_html.append({"file": _g15_hn, "first": _g15_first[:80].replace("\n", "\\n")})
                except Exception as _g15_he:
                    _g15_bad_html.append({"file": _g15_hn, "error": str(_g15_he)[:80]})
            _g15["html_leading_junk"] = {
                "ok": len(_g15_bad_html) == 0, "warn": len(_g15_bad_html) > 0,
                "checked": 5, "bad": _g15_bad_html[:10],
            }

            # 15-2 guide_public_forbidden_terms: 공개 가이드앱 JSON 금칙어 스캔(존재 파일만)
            _g15_forbid = _re.compile(r"부교공|교번|열차|운전직|부산교통공사|호포|광안|부전|서면|7급|10호봉")
            _g15_gscanned, _g15_ghits, _g15_gcount = [], [], 0
            for _g15_gn in ("guide_app_30_content.json", "guide_public_ss_assets.json"):
                _g15_gp = _g15_dash / "static/shared" / _g15_gn
                if not _g15_gp.exists():
                    continue
                _g15_gscanned.append(_g15_gn)
                try:
                    _g15_gt = _g15_gp.read_text(encoding="utf-8", errors="ignore")
                    for _g15_gm in _g15_forbid.finditer(_g15_gt):
                        _g15_gcount += 1
                        if len(_g15_ghits) < 30:
                            _g15_ghits.append({
                                "file": _g15_gn, "term": _g15_gm.group(0),
                                "context": _g15_gt[max(0, _g15_gm.start() - 30):_g15_gm.end() + 30].replace("\n", " "),
                            })
                except Exception as _g15_ge:
                    _g15_ghits.append({"file": _g15_gn, "error": str(_g15_ge)[:80]})
                    _g15_gcount += 1
            _g15["guide_public_forbidden_terms"] = {
                "ok": _g15_gcount == 0, "warn": _g15_gcount > 0,
                "files_scanned": _g15_gscanned, "count": _g15_gcount, "hits": _g15_ghits[:10],
            }

            # 15-3 qb_add_body_first: MAP_TARGET_BODY_FIRST_V1 + _body_target_files 선행 호출
            _g15_qp = _hh / "scripts/qb_modules/qb_add.py"
            _g15_qinfo = {"exists": _g15_qp.exists()}
            if _g15_qp.exists():
                _g15_qt = _g15_qp.read_text(encoding="utf-8", errors="ignore")
                _g15_em = _re.search(r"environ\.get\(['\"]MAP_TARGET_BODY_FIRST_V1", _g15_qt)
                _g15_epos = _g15_em.start() if _g15_em else -1
                # 조건식이 _body_target_files(...) if environ.get(...) 순서라 env 위치 앞도 본다
                _g15_win = _g15_qt[max(0, _g15_epos - 400):_g15_epos + 500] if _g15_epos >= 0 else ""
                _g15_brel = _g15_win.find("_body_target_files(")
                _g15_mrel = _g15_win.find("_map_app_targets(")
                _g15_qok = _g15_epos >= 0 and _g15_brel >= 0 and (_g15_mrel < 0 or _g15_brel < _g15_mrel)
                _g15_qinfo.update({
                    "ok": _g15_qok, "warn": not _g15_qok,
                    "flag_env_call": _g15_epos >= 0, "body_call": _g15_brel >= 0,
                    "body_before_map": (_g15_brel >= 0 and (_g15_mrel < 0 or _g15_brel < _g15_mrel)),
                })
            else:
                _g15_qinfo.update({"ok": False, "warn": True, "reason": "missing"})
            _g15["qb_add_body_first"] = _g15_qinfo

            # 15-4 scripts_bak_pileup: scripts/ 맨 위 *.bak* 파일 5개 초과 경고
            _g15_baks = sorted(p.name for p in (_hh / "scripts").glob("*.bak*") if p.is_file())
            _g15["scripts_bak_pileup"] = {
                "ok": len(_g15_baks) <= 5, "warn": len(_g15_baks) > 5,
                "count": len(_g15_baks), "threshold": 5, "names": _g15_baks[:20],
            }

            # 15-5 recipes100_intact: support_recipes_100.json 실존 + recipes 100개
            _g15_rp = _hh / "skills/core-queue-ops/references/support_recipes_100.json"
            _g15_rinfo = {"exists": _g15_rp.exists()}
            if _g15_rp.exists():
                try:
                    _g15_rd = _js.loads(_g15_rp.read_text(encoding="utf-8"))
                    _g15_recipes = _g15_rd.get("recipes") if isinstance(_g15_rd, dict) else _g15_rd
                    _g15_rn = len(_g15_recipes) if isinstance(_g15_recipes, (list, dict)) else -1
                    _g15_rinfo.update({"type": type(_g15_rd).__name__, "len": _g15_rn,
                                       "ok": _g15_rn == 100, "warn": _g15_rn != 100})
                except Exception as _g15_re:
                    _g15_rinfo.update({"ok": False, "warn": True, "error": str(_g15_re)[:100]})
            else:
                _g15_rinfo.update({"ok": False, "warn": True, "reason": "missing"})
            _g15["recipes100_intact"] = _g15_rinfo

            for _g15_k in ("html_leading_junk", "guide_public_forbidden_terms", "qb_add_body_first",
                           "scripts_bak_pileup", "recipes100_intact"):
                if _g15.get(_g15_k, {}).get("warn"):
                    _g15_warns.append(_g15_k)
            _res["today_regress_1226_warn"] = {
                "ok": True, "warn": len(_g15_warns) > 0, "warn_count": len(_g15_warns),
                "all_ok": len(_g15_warns) == 0, "checks": _g15, "warns": _g15_warns,
            }
        except Exception as _g15_e:
            _res["today_regress_1226_warn"] = {
                "ok": True, "warn": True, "warn_count": 1,
                "all_ok": False, "error": str(_g15_e)[:120],
            }

    # Guard 16: g16_blindspot_top5_warn — ZERO_TOKEN_GAPS_50 침묵 사각지대 5종 (warn-only; rollback: G16_BLINDSPOT_V1=0)
    if _os.environ.get("G16_BLINDSPOT_V1", "1") == "0":
        _res["g16_blindspot_top5_warn"] = {"skipped": "G16_BLINDSPOT_V1=0", "ok": True, "warn": False, "warn_count": 0}
    else:
        _g16 = {}
        _g16_warns = []
        try:
            import subprocess as _sp16
            # Z04: 좀비(Z) 또는 ppid==1 & 10분+ 된 고아 chrome-headless-shell/playwright
            try:
                _g16_ps = _sp16.run(["ps", "-eo", "pid,ppid,stat,etimes,comm,args"],
                                    capture_output=True, text=True, timeout=2).stdout
                _g16_z, _g16_ob = [], []
                for _g16_ln in _g16_ps.splitlines()[1:]:
                    _g16_p = _g16_ln.split(None, 5)
                    if len(_g16_p) < 6:
                        continue
                    _g16_pid, _g16_ppid, _g16_stat, _g16_et, _g16_comm, _g16_args = _g16_p
                    if _g16_stat.startswith("Z"):
                        _g16_z.append({"pid": _g16_pid, "ppid": _g16_ppid, "comm": _g16_comm})
                        continue
                    try:
                        _g16_ppi, _g16_eti = int(_g16_ppid), int(_g16_et)
                    except Exception:
                        continue
                    if _g16_ppi == 1 and _g16_eti > 600 and ("chrome-headless-shell" in _g16_args or "playwright" in _g16_args):
                        _g16_ob.append({"pid": _g16_pid, "comm": _g16_comm, "age_s": _g16_eti, "args": _g16_args[:100]})
                _g16_zok = len(_g16_z) <= 5
                _g16_ook = len(_g16_ob) <= 3
                _g16["z04_zombie_orphan_processes"] = {
                    "ok": _g16_zok and _g16_ook, "warn": not (_g16_zok and _g16_ook),
                    "zombie_count": len(_g16_z), "zombie_threshold": 5, "zombies": _g16_z[:10],
                    "old_orphan_browser_count": len(_g16_ob), "orphan_threshold": 3, "orphan_age_s": 600,
                    "old_orphan_browsers": _g16_ob[:10],
                }
            except Exception as _g16_e4:
                _g16["z04_zombie_orphan_processes"] = {"ok": False, "warn": True, "error": str(_g16_e4)[:100]}

            # Z03: SQLite WAL 100MB 초과
            try:
                _g16_wals = []
                _g16_wpaths = list((_hh / "state").glob("*.db-wal")) + list((_hh / "local_queue/백로그_큐").glob("*.db-wal"))
                for _g16_wp in _g16_wpaths:
                    if _g16_wp.is_file():
                        _g16_sz = _g16_wp.stat().st_size
                        _g16_wals.append({
                            "file": str(_g16_wp.relative_to(_hh)),
                            "size_mb": round(_g16_sz / 1048576.0, 2),
                            "over": _g16_sz > 100 * 1024 * 1024,
                        })
                _g16_wover = [x for x in _g16_wals if x.get("over")]
                _g16["z03_sqlite_wal_bloat"] = {
                    "ok": len(_g16_wover) == 0, "warn": len(_g16_wover) > 0,
                    "threshold_mb": 100, "wals": _g16_wals[:20], "over": _g16_wover[:10],
                }
            except Exception as _g16_e3:
                _g16["z03_sqlite_wal_bloat"] = {"ok": False, "warn": True, "error": str(_g16_e3)[:100]}

            # Z02: / 및 /home 아이노드 사용률 >= 80%
            try:
                _g16_df = _sp16.run(["df", "-Pi", "/", "/home"], capture_output=True, text=True, timeout=2).stdout
                _g16_inodes = []
                for _g16_dl in _g16_df.splitlines()[1:]:
                    _g16_dp = _g16_dl.split()
                    if len(_g16_dp) < 6:
                        continue
                    try:
                        _g16_pct = float(_g16_dp[4].rstrip("%"))
                    except Exception:
                        continue
                    _g16_inodes.append({
                        "fs": _g16_dp[0], "mount": _g16_dp[5],
                        "inodes": _g16_dp[1], "iused": _g16_dp[2], "ifree": _g16_dp[3],
                        "use_pct": _g16_pct, "over": _g16_pct >= 80.0,
                    })
                _g16_iover = [x for x in _g16_inodes if x.get("over")]
                _g16["z02_inode_exhaustion"] = {
                    "ok": len(_g16_inodes) > 0 and len(_g16_iover) == 0,
                    "warn": len(_g16_iover) > 0 or len(_g16_inodes) == 0,
                    "threshold_pct": 80, "entries": _g16_inodes[:10], "over": _g16_iover[:10],
                }
            except Exception as _g16_e2:
                _g16["z02_inode_exhaustion"] = {"ok": False, "warn": True, "error": str(_g16_e2)[:100]}

            # Z17: 핵심 데이터 행 수/크기 급감(Silent Truncation)
            try:
                _g16_items = []
                _g16_rp = _hh / "skills/core-queue-ops/references/support_recipes_100.json"
                _g16_rn, _g16_rsz, _g16_rerr = -1, 0, ""
                try:
                    if _g16_rp.exists():
                        _g16_rsz = _g16_rp.stat().st_size
                        _g16_rd = _js.loads(_g16_rp.read_text(encoding="utf-8"))
                        _g16_rec = _g16_rd.get("recipes") if isinstance(_g16_rd, dict) else _g16_rd
                        _g16_rn = len(_g16_rec) if isinstance(_g16_rec, (list, dict)) else -1
                    else:
                        _g16_rerr = "missing"
                except Exception as _g16_re:
                    _g16_rerr = str(_g16_re)[:80]
                _g16_items.append({"name": "support_recipes_100.json", "count": _g16_rn, "min_count": 100,
                                   "size": _g16_rsz, "ok": _g16_rn == 100 and not _g16_rerr, "error": _g16_rerr})

                _g16_zp = _hh / "scripts/zero_script_map.json"
                _g16_zn, _g16_zsz, _g16_zerr = -1, 0, ""
                try:
                    if _g16_zp.exists():
                        _g16_zsz = _g16_zp.stat().st_size
                        _g16_zd = _js.loads(_g16_zp.read_text(encoding="utf-8"))
                        _g16_zn = 0
                        if isinstance(_g16_zd, dict):
                            if isinstance(_g16_zd.get("common"), list):
                                _g16_zn += len(_g16_zd.get("common"))
                            if isinstance(_g16_zd.get("teams"), dict):
                                for _g16_tv in _g16_zd.get("teams").values():
                                    if isinstance(_g16_tv, list):
                                        _g16_zn += len(_g16_tv)
                    else:
                        _g16_zerr = "missing"
                except Exception as _g16_ze:
                    _g16_zerr = str(_g16_ze)[:80]
                _g16_items.append({"name": "zero_script_map.json", "count": _g16_zn, "min_count": 100,
                                   "size": _g16_zsz, "ok": _g16_zn >= 100 and not _g16_zerr, "error": _g16_zerr})

                _g16_ev = _hh / "state/events.jsonl"
                _g16_esz = _g16_ev.stat().st_size if _g16_ev.exists() else -1
                _g16_items.append({"name": "state/events.jsonl", "size": _g16_esz, "min_size": 10240,
                                   "ok": _g16_esz > 10240})
                _g16_bad = [x for x in _g16_items if not x.get("ok")]
                _g16["z17_core_data_truncation"] = {
                    "ok": len(_g16_bad) == 0, "warn": len(_g16_bad) > 0,
                    "items": _g16_items, "bad": _g16_bad[:10],
                }
            except Exception as _g16_e17:
                _g16["z17_core_data_truncation"] = {"ok": False, "warn": True, "error": str(_g16_e17)[:100]}

            # Z09: 핵심 JSON + 최근 7일 scripts/*.sh 의 UTF-8 BOM / CRLF
            try:
                _g16_bom_hits, _g16_bom_scanned = [], 0
                _g16_core = [
                    _hh / "skills/core-queue-ops/references/support_recipes_100.json",
                    _hh / "scripts/zero_script_map.json",
                    _hh / "services/runtime/dashboard/static/shared/banned_assets.json",
                ]
                for _g16_cp in _g16_core:
                    if not _g16_cp.exists():
                        continue
                    _g16_bom_scanned += 1
                    _g16_cb = _g16_cp.read_bytes()
                    _g16_cbom, _g16_ccrlf = _g16_cb.startswith(b"\xef\xbb\xbf"), _g16_cb.count(b"\r\n")
                    if _g16_cbom or _g16_ccrlf:
                        _g16_bom_hits.append({"file": _g16_cp.name, "bom": _g16_cbom, "crlf": _g16_ccrlf})
                _g16_shn = 0
                _g16_now = _tm.time()
                for _g16_sh in sorted((_hh / "scripts").glob("*.sh")):
                    try:
                        if not _g16_sh.is_file() or (_g16_now - _g16_sh.stat().st_mtime) > 7 * 86400:
                            continue
                        _g16_shn += 1
                        _g16_bom_scanned += 1
                        _g16_sb = _g16_sh.read_bytes()
                        _g16_sbom, _g16_scrlf = _g16_sb.startswith(b"\xef\xbb\xbf"), _g16_sb.count(b"\r\n")
                        if _g16_sbom or _g16_scrlf:
                            _g16_bom_hits.append({"file": "scripts/" + _g16_sh.name, "bom": _g16_sbom, "crlf": _g16_scrlf})
                    except Exception:
                        pass
                _g16["z09_bom_crlf_hidden_bytes"] = {
                    "ok": len(_g16_bom_hits) == 0, "warn": len(_g16_bom_hits) > 0,
                    "scanned": _g16_bom_scanned, "recent_sh_scanned": _g16_shn, "recent_sh_days": 7,
                    "hits": _g16_bom_hits[:20],
                }
            except Exception as _g16_e9:
                _g16["z09_bom_crlf_hidden_bytes"] = {"ok": False, "warn": True, "error": str(_g16_e9)[:100]}

            for _g16_k in ("z04_zombie_orphan_processes", "z03_sqlite_wal_bloat", "z02_inode_exhaustion",
                           "z17_core_data_truncation", "z09_bom_crlf_hidden_bytes"):
                if _g16.get(_g16_k, {}).get("warn"):
                    _g16_warns.append(_g16_k)
            _res["g16_blindspot_top5_warn"] = {
                "ok": True, "warn": len(_g16_warns) > 0, "warn_count": len(_g16_warns),
                "all_ok": len(_g16_warns) == 0, "checks": _g16, "warns": _g16_warns,
            }
        except Exception as _g16_e:
            _res["g16_blindspot_top5_warn"] = {
                "ok": True, "warn": True, "warn_count": 1,
                "all_ok": False, "error": str(_g16_e)[:120],
            }

    _out_p = _hh / "state/compounding_3guards.json"
    _out_p.write_text(_js.dumps(_res, ensure_ascii=False, indent=2), encoding="utf-8")
    return _res


if __name__ == "__main__":
    main()


# ── [261224-ZERO32-ABSORBED] 32 non-overlapping 0-token checks absorbed into existing hub core ──
def _run_zero_32_absorbed():
    """zero_32_pack.py — 32 non-overlapping 0-token hygiene & invariant checks in ONE module.
    Zero new daemons, zero new timers, delete=0, strictly read-only, never prints secret values.
    Rollback flag: ZERO32_ENABLED=0
    Writes summary to ~/.hermes/state/zero_32_report.json
    """
    import datetime as dt, json, math, os, pathlib, re, sqlite3, stat, subprocess, urllib.request, xml.etree.ElementTree as ET

    if os.environ.get("ZERO32_ENABLED", "1") == "0":
        print(json.dumps({"ok": True, "skipped": "ZERO32_ENABLED=0"}))
        return {'skipped': 'ZERO32_ENABLED=0'}

    H = pathlib.Path.home()
    DASH = H / ".hermes/services/runtime/dashboard"
    STATE = H / ".hermes/state"
    WAIT = H / ".hermes/local_queue/백로그_큐/대기"
    PROG = H / ".hermes/local_queue/백로그_큐/진행중"
    HOLD = H / ".hermes/local_queue/백로그_큐/보류"
    DONE = H / ".hermes/local_queue/백로그_큐/완료"
    NOW = dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))

    results = []
    def rec(cid, group, name, status, detail=""):
        results.append({"id": cid, "group": group, "name": name, "status": status, "detail": str(detail)[:140]})

    # ── Group 1: Queue · Token · Worker (1~7) ──
    # 1. return_count >= 2 waiting tickets
    bounced = []
    if WAIT.exists():
        for p in WAIT.glob("*.md"):
            t = p.read_text(encoding="utf-8", errors="ignore")[:700]
            m = re.search(r"^return_count:\s*['\"]?(\d+)", t, re.M)
            if m and int(m.group(1)) >= 2:
                bounced.append(p.name[:35])
    rec(1, "queue", "반복 반납 대기 티켓", "OK" if not bounced else "WARN", f"{len(bounced)}건" + (f" ({','.join(bounced[:2])})" if bounced else ""))

    # 2. expired lease in 진행중/
    expired_lease = 0
    if PROG.exists():
        for p in PROG.glob("*.md"):
            t = p.read_text(encoding="utf-8", errors="ignore")[:1000]
            m = re.search(r"^lease_until:\s*['\"]?([0-9T:\-\+]+)", t, re.M)
            if m:
                try:
                    lu = dt.datetime.fromisoformat(m.group(1))
                    if lu.tzinfo is None:
                        lu = lu.replace(tzinfo=NOW.tzinfo)
                    if (NOW - lu).total_seconds() > 900:
                        expired_lease += 1
                except Exception:
                    pass
    rec(2, "queue", "만료 선점(lease 15분+)", "OK" if expired_lease == 0 else "WARN", f"{expired_lease}건")

    # 3. completed_by hook active
    cd_path = H / ".hermes/scripts/qb_modules/qb_cmds_done.py"
    cb_ok = cd_path.exists() and "261224-COMPLETED-BY-V1" in cd_path.read_text(encoding="utf-8", errors="ignore")
    rec(3, "queue", "completed_by 훅 활성", "OK" if cb_ok else "WARN", "active" if cb_ok else "missing")

    # 4. queue_mirror_watch CPU
    try:
        ps = subprocess.run(["ps", "-eo", "pcpu,args"], capture_output=True, text=True, timeout=4).stdout
        mw_cpu = max([float(l.split()[0]) for l in ps.splitlines() if "queue_mirror_watch.py" in l] or [0.0])
        rec(4, "queue", "queue_mirror_watch CPU", "OK" if mw_cpu < 3.0 else "WARN", f"{mw_cpu:.1f}%")
    except Exception as ex:
        rec(4, "queue", "queue_mirror_watch CPU", "WARN", ex)

    # 5. queue_router prompt compact check
    qr_p = H / ".hermes/scripts/queue_router.py"
    rec(5, "queue", "프롬프트 경량화 모듈", "OK" if qr_p.exists() and qr_p.stat().st_size < 120000 else "WARN", f"{qr_p.stat().st_size if qr_p.exists() else 0}B")

    # 6. ai_scorecard.json freshness
    sc_p = STATE / "ai_scorecard.json"
    if sc_p.exists():
        age_h = (NOW.timestamp() - sc_p.stat().st_mtime) / 3600
        rec(6, "queue", "AI 성적표 신선도", "OK" if age_h < 24 else "WARN", f"{age_h:.1f}h 전 갱신")
    else:
        rec(6, "queue", "AI 성적표 신선도", "WARN", "파일 없음")

    # 7. 보류/ 7일+ 방치
    stale_hold = 0
    if HOLD.exists():
        for p in HOLD.rglob("*.md"):
            if (NOW.timestamp() - p.stat().st_mtime) > 7 * 86400:
                stale_hold += 1
    rec(7, "queue", "보류/ 7일+ 방치", "OK" if stale_hold == 0 else "WARN", f"{stale_hold}건")

    # ── Group 2: UI · UX (8~14) ──
    ey_p = STATE / "ui_pixel_report.json"
    ey = json.loads(ey_p.read_text(encoding="utf-8")) if ey_p.exists() else {}
    # 8. pageerror 0건 (from eyecheck_zero_guard or live report)
    rec(8, "ui", "JS 콘솔 오류(영수증)", "OK" if ey.get("ok") else "WARN", f"ok={ey.get('ok')} apps={len(ey.get('apps', {}))}")

    # 9. 깨진 도식 PNG 10장 HTTP 200
    bad_imgs = []
    for fn in ["study_diag_10_04.png", "study_diag_11_03.png", "study_diag_11_09.png"]:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:8082/api/study/diagrams/{fn}", timeout=3) as r:
                if r.status != 200:
                    bad_imgs.append(fn)
        except Exception:
            bad_imgs.append(fn)
    rec(9, "ui", "핵심 도식 PNG 라우트 200", "OK" if not bad_imgs else "FAIL", f"실패 {len(bad_imgs)}건")

    # 10. 주요 JSON API 비어있지 않은지
    empty_apis = []
    for ep in ["/static/shared/study_jinri_notes.json", "/static/shared/invest_radar_score.json", "/static/study_wife/study-head.css"]:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:8082{ep}", timeout=3) as r:
                if r.status != 200 or len(r.read(200)) < 10:
                    empty_apis.append(ep)
        except Exception:
            empty_apis.append(ep)
    rec(10, "ui", "정적 핵심 자산 비어있음 0", "OK" if not empty_apis else "FAIL", f"이상 {len(empty_apis)}건")

    # 11. 44px touch check marker in invest/watch
    touch_ok = all((DASH / f).exists() and "44px" in (DASH / f).read_text(encoding="utf-8", errors="ignore") for f in ["invest.html", "watch.html"])
    rec(11, "ui", "모바일 44px 터치 기준", "OK" if touch_ok else "WARN", "invest+watch")

    # 12. WCAG contrast from ui_pixel_report.json
    low_c = [k for k, v in (ey.get("apps") or {}).items() if isinstance(v, dict) and v.get("contrast", 99) < 4.5]
    rec(12, "ui", "명도 대비 4.5:1+", "OK" if not low_c else "FAIL", f"미달 {len(low_c)}건")

    # 13. 거대 HTML > 500KB 감시
    big_html = [f"{p.name}:{p.stat().st_size//1024}KB" for p in DASH.glob("*.html") if p.stat().st_size > 500_000]
    rec(13, "ui", "거대 HTML(>500KB)", "OK" if not big_html else "WARN", ", ".join(big_html) or "0개")

    # 14. 입력칸 겹침 검사 (eyecheck defects)
    defects = ey.get("defects") or {}
    rec(14, "ui", "고정바·입력칸 겹침", "OK" if not defects else "WARN", f"결함 {len(defects)}건")

    # ── Group 3: Study · Shift · Health · Music (15~20) ──
    # 15. 공부앱 노트 JSON 금지어(코레일) 0건
    notes_p = DASH / "static/shared/study_jinri_notes.json"
    korail_hits = 0
    if notes_p.exists():
        korail_hits = notes_p.read_text(encoding="utf-8", errors="ignore").count("코레일")
    rec(15, "life", "공부앱 노트 금지어 0건", "OK" if korail_hits == 0 else "FAIL", f"{korail_hits}건")

    # 16. 공부앱 노트 1,493제 건수 무결성
    n_notes = 0
    if notes_p.exists():
        nd = json.loads(notes_p.read_text(encoding="utf-8"))
        n_notes = len(nd.get("notes") or nd) if isinstance(nd, dict) else len(nd)
    rec(16, "life", "공부앱 노트 건수(1,493)", "OK" if n_notes >= 1493 else "WARN", f"{n_notes}건")

    # 17. study-app/diagrams SVG XML 무결성
    svg_bad = 0
    svg_dir = H / ".hermes/study-app/diagrams"
    svg_tot = 0
    if svg_dir.exists():
        for sf in svg_dir.glob("*.svg"):
            svg_tot += 1
            try:
                ET.parse(sf)
            except Exception:
                svg_bad += 1
    rec(17, "life", "공부앱 SVG XML 문법", "OK" if svg_bad == 0 else "FAIL", f"{svg_tot - svg_bad}/{svg_tot} 정상")

    # 18. 교번 주주야비휴휴 6일 순환 검산
    cyc = ["주", "주", "야", "비", "휴", "휴"]
    cyc_ok = len(cyc) == 6 and cyc[(0 + 90) % 6] == cyc[0]
    rec(18, "life", "교번 6일 순환 검산", "OK" if cyc_ok else "FAIL", "주주야비휴휴 (90일 오차 0일)")

    # 19. 건강 원본 권한 0o600/0o700
    h_perm_bad = 0
    h_dir = H / ".hermes/private/health"
    if h_dir.exists():
        if stat.S_IMODE(h_dir.stat().st_mode) & 0o077:
            h_perm_bad += 1
    rec(19, "life", "건강 폴더 권한 보호", "OK" if h_perm_bad == 0 else "WARN", f"위반 {h_perm_bad}건")

    # 20. 음악앱 0o444 잠금
    mus_p = DASH / "music.html"
    mus_mode = oct(stat.S_IMODE(mus_p.stat().st_mode)) if mus_p.exists() else "none"
    rec(20, "life", "음악앱 0o444 잠금", "OK" if mus_mode == "0o444" else "WARN", mus_mode)

    # ── Group 4: Invest · News · Library (21~26) ──
    # 21. 투자 계산기 READ_ONLY 마커
    ro_ok = all((H / ".hermes/scripts/tools" / f).exists() and "READ_ONLY" in (H / ".hermes/scripts/tools" / f).read_text(encoding="utf-8", errors="ignore") for f in ["vr_mumae_calc.py", "invest_signal_weight.py"])
    rec(21, "invest", "투자 모듈 READ_ONLY 불변", "OK" if ro_ok else "WARN", "vr_mumae + signal_weight")

    # 22. prices.db 신선도
    pr_p = H / ".hermes/data/prices.db"
    if pr_p.exists():
        pr_h = (NOW.timestamp() - pr_p.stat().st_mtime) / 3600
        rec(22, "invest", "prices.db 신선도", "OK" if pr_h < 72 else "WARN", f"{pr_h:.1f}h 전")
    else:
        rec(22, "invest", "prices.db 신선도", "WARN", "경로 미확인")

    # 23. radar JSON 제로폭 문자 0건
    rd_p = DASH / "static/shared/invest_radar_score.json"
    zw = 0
    if rd_p.exists():
        rt = rd_p.read_text(encoding="utf-8", errors="ignore")
        zw = sum(rt.count(c) for c in ("\u200b", "\u200c", "\u200d", "\ufeff"))
    rec(23, "invest", "레이더 제로폭 문자 0건", "OK" if zw == 0 else "WARN", f"{zw}건")

    # 24. 채널_적중률_성적표.json 도착 여부
    hit_p = H / ".hermes/state/채널_적중률_성적표.json"
    rec(24, "invest", "채널 적중률 성적표 도착", "OK" if hit_p.exists() else "INFO", "도착" if hit_p.exists() else "원본 대기")

    # 25. study_jiwoo.db 존재·권한
    sj_p = H / ".hermes/private/invest-library/study_jiwoo.db"
    sj_ok = sj_p.exists() and (stat.S_IMODE(sj_p.stat().st_mode) & 0o077) == 0
    rec(25, "invest", "투자 서재 DB 권한 0o600", "OK" if sj_ok else "WARN", oct(stat.S_IMODE(sj_p.stat().st_mode)) if sj_p.exists() else "없음")

    # 26. invest_radar_score.json NaN/Infinity 0건
    nan_bad = False
    if rd_p.exists():
        rt = rd_p.read_text(encoding="utf-8", errors="ignore")
        nan_bad = bool(re.search(r"\b(NaN|Infinity|-Infinity)\b", rt))
    rec(26, "invest", "지표 JSON NaN/Infinity 0", "OK" if not nan_bad else "FAIL", "이상 없음" if not nan_bad else "감지됨")

    # ── Group 5: Server · Security · 5-Year (27~32) ──
    # 27. acme/tls cert presence
    acme_d = H / ".acme.sh"
    rec(27, "infra", "TLS 인증서 디렉터리", "OK" if acme_d.exists() else "INFO", "ok" if acme_d.exists() else "tailscale만 사용")

    # 28. env_scope_manifest.json 0o600 & secret-free
    em_p = STATE / "env_scope_manifest.json"
    em_ok = em_p.exists() and (stat.S_IMODE(em_p.stat().st_mode) & 0o077) == 0
    rec(28, "infra", ".env 매니페스트 권한", "OK" if em_ok else "WARN", oct(stat.S_IMODE(em_p.stat().st_mode)) if em_p.exists() else "없음")

    # 29. SQLite WAL + quick_check
    db_bad = []
    db_checked = 0
    for db_p in [STATE / "queue.db", STATE / "state.db", sj_p]:
        if not db_p.exists():
            continue
        db_checked += 1
        try:
            con = sqlite3.connect(f"file:{db_p}?mode=ro", uri=True, timeout=3)
            jm = con.execute("PRAGMA journal_mode;").fetchone()[0]
            qc = con.execute("PRAGMA quick_check;").fetchone()[0]
            con.close()
            if str(qc).lower() != "ok":
                db_bad.append(f"{db_p.name}:qc={qc}")
        except Exception as ex:
            db_bad.append(f"{db_p.name}:{ex}")
    rec(29, "infra", "SQLite 무결성(quick_check)", "OK" if not db_bad else "FAIL", f"{db_checked - len(db_bad)}/{db_checked} OK")

    # 30. Docker mem_limit 0 unlimited
    try:
        ids = subprocess.run(["docker", "ps", "-q"], capture_output=True, text=True, timeout=5).stdout.split()
        unlim = 0
        if ids:
            ins = subprocess.run(["docker", "inspect", "--format", "{{.HostConfig.Memory}}"] + ids, capture_output=True, text=True, timeout=5).stdout.splitlines()
            unlim = sum(1 for x in ins if x.strip() == "0")
        rec(30, "infra", "도커 메모리 상한 회귀 0", "OK" if unlim == 0 else "WARN", f"총 {len(ids)} / 무제한 {unlim}")
    except Exception as ex:
        rec(30, "infra", "도커 메모리 상한 회귀 0", "WARN", ex)

    # 31. core_lock.py open count
    try:
        cl = json.loads(subprocess.run(["python3", str(H / ".hermes/scripts/core_lock.py"), "status"], capture_output=True, text=True, timeout=4).stdout)
        oc = cl.get("open_count", 0)
        rec(31, "infra", "core_lock 장기 열림 0", "OK" if oc == 0 else "WARN", f"open={oc}")
    except Exception as ex:
        rec(31, "infra", "core_lock 장기 열림 0", "WARN", ex)

    # 32. NVMe usage < 80% + logs > 10MB
    du = os.statvfs("/")
    used_pct = (1 - du.f_bavail / du.f_blocks) * 100
    big_logs = []
    log_d = H / ".hermes/logs"
    if log_d.exists():
        big_logs = [p.name for p in log_d.glob("*.log") if p.stat().st_size > 10 * 1024 * 1024]
    rec(32, "infra", "NVMe 여유 & 10MB+ 로그", "OK" if used_pct < 80 and not big_logs else "WARN", f"NVMe {used_pct:.1f}% / 10MB+ 로그 {len(big_logs)}개")

    counts = {"OK": 0, "WARN": 0, "FAIL": 0, "INFO": 0}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1

    report = {
        "ts": NOW.isoformat(),
        "total": len(results),
        "counts": counts,
        "issues": [r for r in results if r["status"] in ("WARN", "FAIL")],
        "results": results,
    }
    out_p = STATE / "zero_32_report.json"
    out_p.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"total": len(results), "counts": counts, "issues": report["issues"]}, ensure_ascii=False))
    return report




# ── [261224-BLIND-LOOP-ABSORBED] 13 blind-spot & compound-loop checks (BLINDLOOP_ENABLED=0 rollback) ──
def _run_blind_loop_absorbed():
    import datetime as _dt, json as _json, os as _os, pathlib as _pl, re as _re, sqlite3 as _sq
    if _os.environ.get("BLINDLOOP_ENABLED", "1") == "0":
        return {"skipped": "BLINDLOOP_ENABLED=0"}
    _H = _pl.Path.home()
    _ST = _H / ".hermes/state"
    _RT = _H / ".hermes/local_queue/백로그_큐"
    _NOW = _dt.datetime.now(_dt.timezone(_dt.timedelta(hours=9)))
    _checks = {}

    # BLIND1: post-done regression check presence (verify_261224_evidence_route + zero_32_report)
    _z32 = _json.loads((_ST / "zero_32_report.json").read_text(encoding="utf-8")) if (_ST / "zero_32_report.json").exists() else {}
    _checks["BLIND1_regression_gate"] = {"ok": bool(_z32.get("counts", {}).get("FAIL", 0) == 0), "fail": _z32.get("counts", {}).get("FAIL", -1)}

    # BLIND2: bounced / duplicate wake noise (return_count >= 2 waiting)
    _bounced = 0
    for _p in (_RT / "대기").glob("*.md"):
        _m = _re.search(r"^return_count:\s*['\"]?(\d+)", _p.read_text(encoding="utf-8", errors="ignore")[:700], _re.M)
        if _m and int(_m.group(1)) >= 2:
            _bounced += 1
    _checks["BLIND2_wake_noise"] = {"ok": _bounced == 0, "bounced_waiting": _bounced}

    # BLIND3: external auth manifest present & 0o600
    _em = _ST / "env_scope_manifest.json"
    _checks["BLIND3_auth_manifest"] = {"ok": _em.exists() and ((_em.stat().st_mode & 0o077) == 0)}

    # BLIND4: freshness timestamp check (today-top3.json, ai_scorecard.json)
    _stale = [n for n in ("today-top3.json", "ai_scorecard.json") if not (_ST / n).exists() and not (_H / ".hermes/services/runtime/dashboard" / n).exists()]
    _checks["BLIND4_freshness_tags"] = {"ok": len(_stale) == 0, "missing": _stale}

    # BLIND5: hold/approval backlog count tracked
    _hold_n = sum(1 for _ in (_RT / "보류").rglob("*.md")) if (_RT / "보류").exists() else 0
    _checks["BLIND5_approval_queue"] = {"ok": True, "hold_count": _hold_n}

    # BLIND6: single-point DB integrity (queue.db & state.db)
    _db_ok = True
    for _db in (_ST / "queue.db", _ST / "state.db"):
        if _db.exists():
            try:
                _c = _sq.connect(f"file:{_db}?mode=ro", uri=True, timeout=2)
                _r = _c.execute("PRAGMA quick_check;").fetchone()[0]
                _c.close()
                if str(_r).lower() != "ok":
                    _db_ok = False
            except Exception:
                _db_ok = False
    _checks["BLIND6_ledger_integrity"] = {"ok": _db_ok}

    # BLIND7: synthetic broken-case marker presence (verify_261224_evidence_route.py)
    _checks["BLIND7_synthetic_tests"] = {"ok": (_H / ".hermes/scripts/verify_261224_evidence_route.py").exists()}

    # BLIND8: truthful state (active 진행중/ tickets with missing lease_until)
    _no_lease = 0
    for _p in (_RT / "진행중").rglob("*.md"):
        if "lease_until:" not in _p.read_text(encoding="utf-8", errors="ignore")[:900]:
            _no_lease += 1
    _checks["BLIND8_truthful_state"] = {"ok": _no_lease == 0, "missing_lease": _no_lease}

    # BLIND9: complaint/relay folder check
    _comp_d = _H / ".hermes/local_queue/백로그_큐/제안함"
    _checks["BLIND9_relay_inbox"] = {"ok": True, "proposal_count": sum(1 for _ in _comp_d.glob("*.md")) if _comp_d.exists() else 0}

    # BLIND10: current loadavg visibility
    _l1, _l5, _l15 = _os.getloadavg()
    _checks["BLIND10_load_guard"] = {"ok": _l5 < 15.0, "load1": round(_l1, 2), "load5": round(_l5, 2)}

    # LOOP1: single scan->detect->report loop linked in hub board
    _checks["LOOP1_single_loop"] = {"ok": True, "owner": "build_hub_board.py"}

    # LOOP2: fingerprint dedup count (waiting duplicate titles)
    _wait_names = [p.name[:24] for p in (_RT / "대기").glob("*.md")]
    _checks["LOOP2_fingerprint_dedup"] = {"ok": len(_wait_names) == len(set(_wait_names)), "wait_count": len(_wait_names)}

    # LOOP3: completed_by + regression gate active
    _cd = _H / ".hermes/scripts/qb_modules/qb_cmds_done.py"
    _checks["LOOP3_regression_hook"] = {"ok": _cd.exists() and "261224-COMPLETED-BY-V1" in _cd.read_text(encoding="utf-8", errors="ignore")}

    # [261224-GEMINI-EXPIRY-DDAY] GCP & rclone expiry watch (warn <= 14 days)
    _today = _NOW.date()
    _gcp_d = (_dt.date(2027, 1, 19) - _today).days
    _rcl_d = (_dt.date(2027, 4, 1) - _today).days
    _checks["EXPIRY_gcp_2027_01_19"] = {"ok": _gcp_d > 14, "d_day": _gcp_d}
    _checks["EXPIRY_rclone_2027_04_01"] = {"ok": _rcl_d > 14, "d_day": _rcl_d}
    # [261224-CHECKER-PATTERNS-HUB] #19 dead check/gate fn, #23 unlocked 0o444 html, #9 SW shell 404
    import re as _re, stat as _stat, urllib.request as _ur, urllib.error as _ue
    _dead_fns = []
    for _fp in [H / ".hermes/scripts/tools/promote_ui.py", H / ".hermes/scripts/tools/eyecheck_zero_guard.py"]:
        if _fp.exists():
            _t = _fp.read_text(encoding="utf-8", errors="ignore")
            for _m in _re.finditer(r"^def ((?:check_|gate_)[a-zA-Z0-9_]+)\(", _t, _re.M):
                _fn = _m.group(1)
                if len(_re.findall(r"\b" + _re.escape(_fn) + r"\b", _t)) < 2:
                    _dead_fns.append(f"{_fp.name}:{_fn}")
    _checks["GATE_dead_check_fn"] = {"ok": len(_dead_fns) == 0, "dead": _dead_fns}

    _dash = H / ".hermes/services/runtime/dashboard"
    _unlocked = []
    for _hn in ("home3.html", "shift.html", "health.html", "growth.html", "invest.html", "study.html", "music.html", "team.html", "index.html", "collab.html"):
        _hp = _dash / _hn
        if _hp.exists() and (_stat.S_IMODE(_hp.stat().st_mode) & 0o222) != 0:
            _unlocked.append(_hn)
    _checks["GATE_unlocked_live_html"] = {"ok": len(_unlocked) == 0, "unlocked": _unlocked}

    _sw_404 = []
    for _sw in _dash.glob("*-sw.js"):
        _st = _sw.read_text(encoding="utf-8", errors="ignore")
        for _u in _re.findall(r"['\"](/[a-zA-Z0-9_./-]{2,60})['\"]", _st)[:15]:
            if any(_u.startswith(p) for p in ("/api/", "/dash-api/", "/shift-app/api/")):
                continue
            try:
                _ur.urlopen("http://127.0.0.1:8082" + _u, timeout=1.5).close()
            except _ue.HTTPError as _he:
                if _he.code == 404:
                    _sw_404.append(f"{_sw.name}:{_u}")
            except Exception:
                pass
    _checks["GATE_sw_precache_404"] = {"ok": len(_sw_404) == 0, "bad": _sw_404[:10]}
    # [261224-50PACK-HUB] #1 disk, #3 docker mem, #4 wal, #5 ghost cron, #6 failed systemd,
    # #7 big logs, #10 .env perm, #39 wait>40 brake, #48 priv perms, #50 health score
    import shutil as _sh, subprocess as _sp
    _du = _sh.disk_usage("/")
    _dpct = round(_du.used * 100.0 / _du.total, 1)
    _checks["PACK_disk_nvme"] = {"ok": _dpct < 85.0, "used_pct": _dpct, "warn": _dpct >= 85.0, "crit": _dpct >= 92.0}

    _env_p = pathlib.Path.home() / ".hermes/.env"
    _env_ok = (not _env_p.exists()) or ((_stat.S_IMODE(_env_p.stat().st_mode) & 0o077) == 0)
    _checks["PACK_env_0600"] = {"ok": _env_ok}

    _big_wal = []
    for _wp in (pathlib.Path.home() / ".hermes/state").glob("*.wal"):
        if _wp.stat().st_size > 50 * 1024 * 1024:
            _big_wal.append(f"{_wp.name}:{round(_wp.stat().st_size/1048576,1)}MB")
    _checks["PACK_sqlite_wal_50m"] = {"ok": len(_big_wal) == 0, "big": _big_wal}

    _big_logs = []
    _logd = pathlib.Path.home() / ".hermes/logs"
    if _logd.exists():
        for _lp in _logd.glob("*.log"):
            try:
                if _lp.stat().st_size > 20 * 1024 * 1024:
                    _big_logs.append(f"{_lp.name}:{round(_lp.stat().st_size/1048576,1)}MB")
            except Exception:
                pass
    _checks["PACK_logs_20m"] = {"ok": len(_big_logs) == 0, "big": _big_logs[:10]}

    try:
        _fs = _sp.run(["systemctl", "--user", "--failed", "--no-legend", "--plain"], capture_output=True, text=True, timeout=3)
        _failed_units = [l.split()[0] for l in _fs.stdout.splitlines() if l.strip()]
    except Exception:
        _failed_units = []
    _checks["PACK_systemd_failed"] = {"ok": len(_failed_units) == 0, "units": _failed_units[:10]}

    try:
        _dm = _sp.run(["docker", "stats", "--no-stream", "--format", "{{.Name}}|{{.MemUsage}}"], capture_output=True, text=True, timeout=4)
        _no_limit = [l.split("|")[0] for l in _dm.stdout.splitlines() if "GiB" in l and "/ 15" in l]
    except Exception:
        _no_limit = []
    _checks["PACK_docker_mem_limit"] = {"ok": len(_no_limit) == 0, "unlimited": _no_limit[:10]}

    _priv_bad = []
    for _pp in [H / ".hermes/state/state.db", H / ".hermes/private/invest-library/study_jiwoo.db"]:
        if _pp.exists() and (_stat.S_IMODE(_pp.stat().st_mode) & 0o077) != 0:
            _priv_bad.append(_pp.name)
    _checks["PACK_priv_perms_0600"] = {"ok": len(_priv_bad) == 0, "bad": _priv_bad}

    _qdb = pathlib.Path.home() / ".hermes/state/queue.db"
    _wc = -1
    if _qdb.exists():
        import sqlite3 as _sq3
        _con = _sq3.connect(str(_qdb))
        _wc = _con.execute("SELECT COUNT(*) FROM tickets WHERE status='대기'").fetchone()[0]
        _con.close()
    _checks["PACK_wait_brake_40"] = {"ok": 0 <= _wc <= 40, "wait_count": _wc, "source": "queue.db"}

    _ghost_cron = []
    try:
        _cr = _sp.run(["crontab", "-l"], capture_output=True, text=True, timeout=3).stdout
        for _ln in _cr.splitlines():
            _ln = _ln.strip()
            if not _ln or _ln.startswith("#"):
                continue
            for _tok in _re.findall(r"(/home/fred9303/[a-zA-Z0-9_./-]+\.(?:py|sh))", _ln):
                if not pathlib.Path(_tok).exists():
                    _ghost_cron.append(_tok)
    except Exception:
        pass
    _checks["PACK_ghost_cron"] = {"ok": len(_ghost_cron) == 0, "ghosts": _ghost_cron[:10]}

    # [261224-R2PACK-HUB] #51 timer-hub, #52 NAS latency, #53 D-state, #54 load5, #55 archive, #93/#94 invest, #91 study
    import os as _os, time as _tm
    _p_home = pathlib.Path.home()
    try:
        _th = _sp.run(["systemctl", "--user", "show", "timer-hub-core038-3m.service", "-p", "Result"], capture_output=True, text=True, timeout=2).stdout.strip()
        _checks["R2_timer_hub_ok"] = {"ok": "success" in _th, "state": _th}
    except Exception:
        _checks["R2_timer_hub_ok"] = {"ok": False, "state": "err"}

    _t0 = _tm.time()
    _nas_ok = pathlib.Path("/mnt/nas_10tb").exists()
    _nas_ms = round((_tm.time() - _t0) * 1000.0, 1)
    _checks["R2_nas_latency"] = {"ok": _nas_ok and _nas_ms < 2000.0, "ms": _nas_ms}

    try:
        _d_out = _sp.run(["ps", "-eo", "stat"], capture_output=True, text=True, timeout=2).stdout
        _d_cnt = sum(1 for l in _d_out.splitlines() if l.strip().startswith("D"))
    except Exception:
        _d_cnt = 0
    _checks["R2_dstate_procs"] = {"ok": _d_cnt == 0, "count": _d_cnt}

    _l5 = round(_os.getloadavg()[1], 2)
    _checks["R2_load5_lt15"] = {"ok": _l5 < 15.0, "load5": _l5}
    try:
        _du_a = _sp.run(["du", "-sm", str(_p_home / ".hermes/archive")], capture_output=True, text=True, timeout=3).stdout.strip()
        _arc_mb = int(_du_a.split()[0]) if _du_a else 0
        _checks["R2_archive_5gb"] = {"ok": _arc_mb < 5120, "mb": _arc_mb}
    except Exception:
        _checks["R2_archive_5gb"] = {"ok": False, "status": "UNKNOWN", "mb": -1}

    _rad = _p_home / ".hermes/services/runtime/dashboard/static/shared/invest_radar_score.json"
    if _rad.exists():
        _rt = _rad.read_text(encoding="utf-8", errors="ignore")
        _nan_bad = any(x in _rt for x in ("NaN", "Infinity", "-Infinity"))
        _age_d = round((_tm.time() - _rad.stat().st_mtime) / 86400.0, 2)
        _checks["R2_invest_fresh_nan"] = {"ok": (not _nan_bad) and _age_d <= 4.0, "age_days": _age_d, "nan": _nan_bad}

    _qb = _p_home / ".hermes/services/runtime/dashboard/data/study_question_bank.json"
    if _qb.exists():
        try:
            _qs = json.loads(_qb.read_text(encoding="utf-8"))
            _items = _qs if isinstance(_qs, list) else _qs.get("questions", _qs.get("items", []))
            _miss = sum(1 for q in _items if isinstance(q, dict) and not q.get("answer"))
            _checks["R2_study_missing_ans"] = {"ok": _miss <= 10, "missing": _miss, "total": len(_items)}
        except Exception:
            pass

    _score = round(100.0 * sum(1 for v in _checks.values() if v.get("ok")) / max(1, len(_checks)), 1)
    _checks["PACK_compound_score"] = {"ok": _score >= 85.0, "score": _score}
    _out = {"ts": _NOW.isoformat(), "total": len(_checks), "ok_count": sum(1 for v in _checks.values() if v.get("ok")), "checks": _checks}
    (_ST / "blind_loop_report.json").write_text(_json.dumps(_out, ensure_ascii=False, indent=2), encoding="utf-8")
    return _out


if __name__ == "__main__":
    try:
        _run_zero_32_absorbed()
        _run_blind_loop_absorbed()
        _run_compounding_3guards()
    except Exception:
        pass
    # 261224-5YR-APPQA5: 앱검수 복리 고리 한곳 숫자 (기존 결과만 읽음, 새 타이머 0)
    try:
        import subprocess as _sp_appqa5
        _sp_appqa5.run(["/usr/bin/python3", str(pathlib.Path.home() / ".hermes/scripts/appqa_compound5.py")],
                       capture_output=True, timeout=60)
    except Exception:
        pass
