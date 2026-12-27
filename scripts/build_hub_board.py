import subprocess
#!/usr/bin/env python3
"""0-token Hub-and-Spoke central summary board (atomic os.replace).
Strictly excludes study app (study.html) so it can never mix into personal hub.
"""
import datetime, json, os, pathlib, sqlite3, urllib.request

from hub_board_modules.common import H, DASH, OUT, ok_http, safe_read_json
from hub_board_modules.design_hygiene import check_design_hygiene
from hub_board_modules.policy_rtc import _parse_policy_gate_rtc, _run_compounding_3guards
from hub_board_modules.zero32 import _run_zero_32_absorbed
from hub_board_modules.blind_loop import _run_blind_loop_absorbed

def main():
    now_str = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).strftime("%Y-%m-%d %H:%M")

    # 1. Queue core (independent)
    q_counts, wip_total, wip_leased, q_read_ok = {}, 0, 0, False
    try:
        c = sqlite3.connect(str(H / "state/queue.db"))
        q_counts = dict(c.execute("SELECT status, COUNT(*) FROM tickets GROUP BY status").fetchall())
        wip_rows = c.execute("SELECT lease_until FROM tickets WHERE status='진행중'").fetchall()
        wip_total = len(wip_rows)
        wip_leased = sum(1 for r in wip_rows if r[0])
        c.close()
        q_read_ok = True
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
    # 261227 STATUS_PARSE_FAIL_GUARD_V1(=0 롤백): DB 조회 실패를 "대기 0건"으로 표시하지 않고 ?로
    q_unknown = (not q_read_ok) and os.getenv("STATUS_PARSE_FAIL_GUARD_V1", "1").strip() != "0"
    wait_txt = "?" if q_unknown else f"{wait_n}"
    done_txt = "?" if q_unknown else f"{done_n:,}"
    hold_txt = "?" if q_unknown else f"{hold_n}"
    wip_txt = "?" if q_unknown else f"{wip_total}"
    wip_leased_txt = "?" if q_unknown else f"{wip_leased}/{wip_total}"

    # 4. Build concise jargon-free hub lines
    items = [
        {
            "badge": "진행중",
            "title": f"지금 돌아가는 작업 {wip_txt}건",
            "desc": f"만료 시각 기록 {wip_leased_txt}건 · 대기 {wait_txt}건 · 완료 {done_txt}건"
        },
        {
            "badge": "내 앱",
            "title": f"개인 앱 {len(apps_ok_names)}/5 정상 연결",
            "desc": ("모두 정상 열림: " + " · ".join(apps_ok_names)) if not apps_down_names else ("점검 필요: " + " · ".join(apps_down_names))
        },
        {
            "badge": "상태",
            "title": f"핵심 기반 {svc_ok}/3 정상",
            "desc": f"보류 {hold_txt}건 · 공부앱은 이 게시판과 완전 분리돼 있어요"
        },
    ]

    payload = {
        "updated": now_str,
        "architecture": "hub-and-spoke-v1",
        "study_isolated": True,
        "summary": f"기반 {svc_ok}/3 · 앱 {len(apps_ok_names)}/5 · 대기 {wait_txt}건 · 완료 {done_txt}건",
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
    if not q_unknown:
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
    first = hist[0] if hist else {}
    payload["evolution_delta"] = {
        "since": first.get("ts", now_str),
        "wait_diff": None if q_unknown else wait_n - first.get("wait", wait_n),
        "done_diff": None if q_unknown else done_n - first.get("done", done_n),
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
    print(f"HUB_BOARD_OK | APPS={len(apps_ok_names)}/5 | SVC={svc_ok}/3 | WAIT={wait_txt} | WIP={wip_txt}")

if __name__ == "__main__":
    main()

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
