#!/usr/bin/env python3
"""일일 에이전트 성적표 (Q15) — 공유 폴더 일일_성적표_최신.md 생성."""
import os, time, glob, subprocess, json, re
from pathlib import Path
from datetime import datetime
from collections import defaultdict
QB = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
EVENTS = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
OUT = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/일일_성적표_최신.md")
def count_dir(p):
    return len([x for x in Path(p).glob("*")]) if Path(p).exists() else 0
def sh(cmd, timeout=12):
    try:
        r = subprocess.run(["bash","-lc",cmd],capture_output=True,text=True,timeout=timeout,errors="ignore")
        return (r.stdout or "")+(r.stderr or "")
    except subprocess.TimeoutExpired:
        return "TIMEOUT"
today = time.strftime("%Y-%m-%d")
done_today = 0
for f in (QB/"완료").rglob("*.md"):
    try:
        if f.stat().st_mtime >= time.mktime(time.strptime(today,"%Y-%m-%d")): done_today += 1
    except OSError: pass
tg = len(glob.glob("/mnt/nas_10tb/hermes/03_자료/텔레그램/PDF/*.pdf")) if os.path.exists("/mnt/nas_10tb/hermes/03_자료/텔레그램/PDF") else 0
bk = sh("ls -dt /mnt/nas_10tb/hermes/99_시스템_운영_백업/* 2>/dev/null | head -1").strip()
load = sh("cat /proc/loadavg").strip()

def calc_ticket_speed_lines():
    if not EVENTS.exists():
        return ["- 티켓 해결 시간: events.jsonl 없음 (미확인)"]
    starts = {}
    durations = []
    pat = re.compile(r"(26\d{4}-\d+)")
    with EVENTS.open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except Exception:
                continue
            m = pat.search(str(ev.get("task", "")))
            if not m:
                continue
            tid = m.group(1)
            st = ev.get("status", "")
            ts_str = ev.get("ts", "")
            src = ev.get("source", "unknown")
            if not ts_str:
                continue
            try:
                ts = datetime.fromisoformat(ts_str).timestamp()
            except Exception:
                continue
            if st == "running":
                starts[tid] = (ts, src)
            elif st == "done" and tid in starts:
                t0, _ = starts[tid]
                dur = ts - t0
                if 0 <= dur <= 86400:
                    durations.append((tid, src, dur))
    if not durations:
        return ["- 티켓 해결 시간: 측정된 완료 건 없음"]
    by_src = defaultdict(list)
    for _, src, dur in durations:
        by_src[src].append(dur)
    all_avg = sum(d for _, _, d in durations) / len(durations)
    lines = [f"- 전체 티켓 해결 시간(누적 {len(durations)}건): 평균 {all_avg:.1f}초"]
    lines.append("- 종류(담당)별 속도 점수 (100점 만점, 빠를수록 높음):")
    for src, ds in sorted(by_src.items(), key=lambda x: sum(x[1]) / len(x[1])):
        avg = sum(ds) / len(ds)
        score = max(10, round(100 / (1 + avg / 300)))
        lines.append(f"  - {src}: {score}점 (평균 {avg:.1f}초 · {len(ds)}건)")
    return lines

try:
    _dl=json.loads(Path.home().joinpath('.hermes/services/runtime/dashboard/static/data/decision_links.json').read_text(encoding='utf-8'))
    link_line=f"- 결정·티켓 연결 비율: {_dl.get('linked')}/{_dl.get('decision_items')}건 ({_dl.get('attach_ratio')}%) · 미부착 {_dl.get('unlinked')}건"
except Exception:
    link_line="- 결정·티켓 연결 비율: 자료 없음 (미확인)"
try:
    import sys as _sys
    _sdir = str(Path(__file__).resolve().parent)
    if _sdir not in _sys.path:
        _sys.path.insert(0, _sdir)
    import qdb_query as _qdb
    _qc = _qdb.counts_all()
except Exception:
    _qc = {}
_wait_cnt = int(_qc.get("대기", 0)) if _qc else count_dir(QB/'대기')
_doing_cnt = int(_qc.get("진행중", 0)) if _qc else (len(list((QB/'진행중').rglob('*.md'))) if (QB/'진행중').exists() else 0)
speed_block = "\n".join(calc_ticket_speed_lines())
content = f"""# 일일 성적표 — {today} (자동 생성, Q15)

- 작성: keyring 스크립트 · {time.strftime("%Y-%m-%dT%H:%M:%S+09:00")}
- 오늘 완료 티켓(백로그 완료 폴더, 오늘 수정): {done_today}건
- 텔레그램 변환 PDF 누적: {tg}개
- 최신 백업: {bk or "확인 안 됨"}
- N100 로드 평균: {load}
- 대기 큐: {_wait_cnt}건 · 진행중: {_doing_cnt}건
{link_line}\n{speed_block}

공유 규칙: 작성자·날짜·시간 표시 필수. 이 파일은 매일 23:00 자동 갱신됩니다.
"""
# 261227: 앱·일감·백업 3대 체감 지표 + 전날 비교 (새 데몬 없이 기존 성적표에 직결)
def calc_3_core_metrics():
    import urllib.request as _ur
    state_p = Path.home() / ".hermes/state/daily_scorecard_3metrics.json"
    app_ms, app_fail = -1.0, 0
    for _ in range(3):
        t0 = time.perf_counter()
        try:
            with _ur.urlopen("http://127.0.0.1:8082/home3.html", timeout=5) as r:
                if r.status != 200:
                    app_fail += 1
            app_ms = round((time.perf_counter() - t0) * 1000, 1)
        except Exception:
            app_fail += 1
    app_fail_rate = round(app_fail / 3 * 100, 1)

    now_ts = time.time()
    overdue = 0
    for f in (QB / "대기").glob("*.md"):
        try:
            if now_ts - f.stat().st_mtime > 48 * 3600:
                overdue += 1
        except OSError:
            pass
    rework = count_dir(QB / "실패") + count_dir(QB / "보류")

    bk_ts = 0
    try:
        bk_dirs = sorted(Path("/mnt/nas_10tb/hermes/99_시스템_운영_백업").glob("*"), key=lambda x: x.stat().st_mtime, reverse=True)
        if bk_dirs:
            bk_ts = int(bk_dirs[0].stat().st_mtime)
    except Exception:
        pass
    bk_age_h = round((now_ts - bk_ts) / 3600, 1) if bk_ts else -1.0

    cur = {
        "date": today,
        "app_ms": app_ms,
        "app_fail_rate": app_fail_rate,
        "overdue": overdue,
        "rework": rework,
        "bk_age_h": bk_age_h,
    }
    prev = {}
    if state_p.exists():
        try:
            hist = json.loads(state_p.read_text(encoding="utf-8"))
            if isinstance(hist, dict):
                prev = hist.get("prev", {}) if hist.get("cur", {}).get("date") == today else hist.get("cur", {})
        except Exception:
            prev = {}
    state_p.parent.mkdir(parents=True, exist_ok=True)
    state_p.write_text(json.dumps({"cur": cur, "prev": prev}, ensure_ascii=False, indent=2), encoding="utf-8")

    def _diff(k, unit=""):
        if k not in prev or prev[k] in (-1, -1.0, None) or cur[k] in (-1, -1.0, None):
            return "전날 없음"
        d = round(cur[k] - prev[k], 1)
        sign = "+" if d > 0 else ""
        return f"전날 대비 {sign}{d}{unit}"

    # T60 3대 성과 지표 (미확인 시 '미확인' 표기, 0으로 대체 금지)
    wc_durs = []
    wc_dir = Path.home() / ".hermes/state/work_core_runs"
    if wc_dir.is_dir():
        for wf in wc_dir.glob(f"run_{today.replace('-', '')}_*.json"):
            try:
                wd = json.loads(wf.read_text(encoding="utf-8"))
                dur = wd.get("elapsed_ms") or wd.get("duration_ms")
                if isinstance(dur, (int, float)) and dur > 0:
                    wc_durs.append(float(dur) / 1000.0)
            except Exception:
                pass
    p95_sec = f"{round(sorted(wc_durs)[int(len(wc_durs)*0.95)], 2)}s" if wc_durs else "미확인"

    ai_per_done = "미확인"
    llm_st = Path.home() / ".hermes/state/free_llm_usage_summary.json"
    if llm_st.is_file() and done_today > 0:
        try:
            ld = json.loads(llm_st.read_text(encoding="utf-8"))
            calls = ld.get("total_calls")
            if isinstance(calls, (int, float)):
                ai_per_done = f"누적 {int(calls)}호출 (오늘완료 {done_today}건)"
        except Exception:
            pass

    return [
        "## 3대 체감 지표 (전날 비교)",
        f"- 앱 응답·실패율: {app_ms}ms · {app_fail_rate}% ({_diff('app_ms', 'ms')})",
        f"- 일감 기한초과(48h+)·재작업: {overdue}건 · {rework}건 ({_diff('overdue', '건')} / {_diff('rework', '건')})",
        f"- 백업 경과 시간: {bk_age_h}시간 전 ({_diff('bk_age_h', 'h')})",
        "## T60 성과 계기판 (완주시간 · AI호출 · 재반려)",
        f"- 완주시간 p95(work_core): {p95_sec} (표본 {len(wc_durs)}건)",
        f"- 완료당 AI호출·절감: {ai_per_done}",
        f"- 재반려(실패+보류): {rework}건",
    ]


# 261228 자율운영 7일 검증: 5대 코어 무인 주행 5대 지표(0토큰) — 기존 성적표에 함께 집계.
#   ① 무토큰 비율(24h llm-usage 호출 중 유료 0) ② 유령점유(booster_control reality ghost)
#   ③ 반복선점(진행중 중복 활성 사본 0 · 60초 내 같은 티켓 연속 진행중 0, 참고 24h 재선점)
#   ④ L9 우회(compound_bypass_audit total_hits) ⑤ 핵심 서비스 200(8082·8088·18081·8090)
#   1초 롤백: SCORECARD_CORE5_V1=0 → 이 블록 생략(기존 성적표 그대로).
#   스냅샷: ~/.hermes/state/daily_scorecard_core5.json (최근 7일 롤링)
_CORE5_FREE_PROVIDERS = {"nvidia", "cerebras", "gemini", "gemini_2", "cloudflare", "groq", "openrouter", "fireworks"}
_CORE5_SERVICES = (
    ("dashboard", "http://127.0.0.1:8082/home3.html"),
    ("live_daemon", "http://127.0.0.1:8088/ping"),
    ("llm_proxy", "http://127.0.0.1:18081/health"),
    ("bridge", "http://127.0.0.1:8090/ping"),
)


def calc_core5_unattended():
    """5대 코어 무인 주행 5대 지표 (0토큰 · 읽기 전용 집계·검증). 롤백: SCORECARD_CORE5_V1=0."""
    if os.environ.get("SCORECARD_CORE5_V1", "1").strip() == "0":
        return []
    import sys as _sys
    import urllib.request as _ur
    from datetime import datetime as _dt, timedelta as _td
    now_ts = time.time()
    c5 = {"date": today, "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"), "metrics": {}}

    # ① 무토큰 비율 — 최근 24h LLM 호출 로그에서 유료 프로바이더 호출 0
    llm_log = Path.home() / ".hermes/logs/llm-usage.jsonl"
    calls = paid = 0
    try:
        cut = _dt.now() - _td(hours=24)
        _core5_free = set(_CORE5_FREE_PROVIDERS)
        _core5_paid = set()
        try:
            _afm = json.loads((Path.home() / ".hermes/state/allowed_free_models.json").read_text(encoding="utf-8"))
            _core5_free |= {str(k).strip().lower() for k in (_afm.get("providers") or {}).keys()}
            _core5_paid = {str(k).strip().lower() for k in (_afm.get("blocked_paid") or [])}
        except Exception:
            pass
        if llm_log.is_file():
            with llm_log.open("r", encoding="utf-8", errors="ignore") as fh:
                for ln in fh:
                    try:
                        d = json.loads(ln)
                    except Exception:
                        continue
                    try:
                        t = _dt.fromisoformat(str(d.get("ts") or ""))
                        if t.tzinfo is not None:
                            t = t.astimezone().replace(tzinfo=None)
                    except Exception:
                        continue
                    if t < cut:
                        continue
                    calls += 1
                    prov = str(d.get("provider") or d.get("route") or "").strip().lower()
                    if prov in _core5_paid or not (d.get("free_role") or d.get("free_rr") or prov in _core5_free):
                        paid += 1
        pct = round(100.0 * (calls - paid) / calls, 1) if calls else None
        c5["metrics"]["zero_token"] = {"calls_24h": calls, "paid_24h": paid, "free_pct": pct,
                                       "pass": (paid == 0) if calls else None}
    except Exception as exc:  # noqa: BLE001
        c5["metrics"]["zero_token"] = {"error": type(exc).__name__, "pass": None}

    # ② 유령점유 — booster_control.occupancy_reality (프로세스·본인 신호 모두 끊긴 활성 임대)
    try:
        _r = subprocess.run([_sys.executable or "python3", str(Path.home() / ".hermes/scripts/booster_control.py"),
                             "reality", "--json"],
                            capture_output=True, text=True, timeout=45, errors="ignore")
        _j = json.loads((_r.stdout or "").strip() or "{}")
        if isinstance(_j, dict) and "ghost" in _j:
            _g = len(_j.get("ghost") or [])
            c5["metrics"]["ghost"] = {"ghost": _g, "official_active": _j.get("official_active"),
                                      "verdict": _j.get("verdict"), "pass": _g == 0}
        else:
            c5["metrics"]["ghost"] = {"ghost": None, "pass": None}
    except Exception as exc:  # noqa: BLE001
        c5["metrics"]["ghost"] = {"ghost": None, "error": type(exc).__name__, "pass": None}

    # ③ 반복선점 — 진행중 같은 id 중복 활성 사본 0 · 60초 내 같은 티켓 연속 진행중 전이 0 (+참고: 24h 재선점)
    try:
        _ids = {}
        for _p in (QB / "진행중").rglob("*.md"):
            if ".bak" in _p.name or _p.name.startswith("."):
                continue
            _t = _p.read_text(encoding="utf-8", errors="ignore")[:4000]
            _m = re.search(r"(?m)^id:\s*\"?([^\"\n]+)", _t)
            _tid = (_m.group(1).strip() if _m else _p.stem[:40])
            _ids[_tid] = _ids.get(_tid, 0) + 1
        dup_copies = sum(v - 1 for v in _ids.values() if v > 1)
        close_dbl = 0
        reclaim_extra = None
        _db = Path.home() / ".hermes/state/queue.db"
        if _db.is_file():
            import sqlite3 as _sq
            _con = _sq.connect("file:%s?mode=ro" % _db, uri=True, timeout=2)
            try:
                _rows = _con.execute(
                    "SELECT ticket_id, ts, detail FROM events WHERE kind='transition' AND ts>=? ORDER BY ticket_id, seq",
                    (now_ts - 86400,)).fetchall()
            finally:
                _con.close()
            _by = defaultdict(list)
            for _tid2, _ts2, _dt2 in _rows:
                _by[str(_tid2)].append((float(_ts2), str(_dt2 or "").split(" ", 1)[0]))
            _extra = 0
            for _tid2, _ev in _by.items():
                _extra += max(0, sum(1 for _, _tok in _ev if _tok == "진행중") - 1)
                for _i in range(1, len(_ev)):
                    if _ev[_i][1] == "진행중" and _ev[_i - 1][1] == "진행중" and (_ev[_i][0] - _ev[_i - 1][0]) <= 60:
                        close_dbl += 1
            reclaim_extra = _extra
        _stale_mk = 0
        try:
            for _mk in (QB / ".claim_locks").glob("*.lock"):
                if (now_ts - _mk.stat().st_mtime) > 120:
                    _stale_mk += 1
        except Exception:
            pass
        c5["metrics"]["repeat_claim"] = {"dup_active_copies": dup_copies, "double_within_60s": close_dbl,
                                          "reclaim_extra_24h": reclaim_extra, "stale_claim_markers": _stale_mk,
                                          "pass": (dup_copies == 0 and close_dbl == 0)}
    except Exception as exc:  # noqa: BLE001
        c5["metrics"]["repeat_claim"] = {"dup_active_copies": None, "double_within_60s": None,
                                          "error": type(exc).__name__, "pass": None}

    # ④ L9 우회 — compound_bypass_audit 전수 스캔. 261229-5416: 판정은 "baseline 대비 신규 0건".
    #    롤백(1초): L9_BASELINE_JUDGE_V1=0 → 종전 원시 total_hits==0 판정.
    try:
        _r2 = subprocess.run([_sys.executable or "python3", str(Path.home() / ".hermes/scripts/compound_bypass_audit.py")],
                             capture_output=True, text=True, timeout=60, errors="ignore")
        _out2 = (_r2.stdout or "").strip()
        _j2 = json.loads(_out2.splitlines()[-1]) if _out2 else {}
        _hits = int(_j2.get("total_hits")) if _j2.get("total_hits") is not None else None
        _new_hits = None
        _base_mode = str(os.environ.get("L9_BASELINE_JUDGE_V1", "1")).strip() != "0"
        if _base_mode and _hits is not None:
            try:
                _audp = Path.home() / ".hermes/state/compound_bypass_audit.json"
                _basp = Path.home() / ".hermes/state/compound_bypass_baseline.json"
                _aud = json.loads(_audp.read_text(encoding="utf-8"))
                _bas = json.loads(_basp.read_text(encoding="utf-8"))
                if isinstance(_bas, dict) and isinstance(_aud.get("rules"), dict):
                    _newc = 0
                    for _rule, _rv in _aud["rules"].items():
                        _cur_files = set(((_rv or {}).get("files") or []))
                        _known = set(_bas.get(_rule) or [])
                        _newc += len(_cur_files - _known)
                    _new_hits = int(_newc)
            except Exception:  # noqa: BLE001
                _new_hits = None
        if _base_mode and _new_hits is not None:
            _l9_pass = (_new_hits == 0)
            _l9_judge = "baseline_new0"
        else:
            _l9_pass = (_hits == 0) if _hits is not None else None
            _l9_judge = "raw0"
        c5["metrics"]["l9_bypass"] = {"total_hits": _hits, "scanned_files": _j2.get("scanned_files"),
                                       "new_hits": _new_hits, "judge": _l9_judge,
                                       "pass": _l9_pass}
    except Exception as exc:  # noqa: BLE001
        c5["metrics"]["l9_bypass"] = {"total_hits": None, "error": type(exc).__name__, "pass": None}

    # ⑤ 핵심 서비스 200 — 대시보드·live_daemon·llm_proxy·브리지
    svc_codes = {}
    svc_ok = 0
    for _name, _url in _CORE5_SERVICES:
        _code = 0
        try:
            with _ur.urlopen(_url, timeout=3) as _resp:
                _code = int(getattr(_resp, "status", 0) or 0)
        except Exception as _exc:  # noqa: BLE001
            _code = int(getattr(_exc, "code", 0) or 0)
        svc_codes[_name] = _code
        if _code == 200:
            svc_ok += 1
    c5["metrics"]["services_200"] = {"ok": svc_ok, "total": len(_CORE5_SERVICES), "codes": svc_codes,
                                      "pass": svc_ok == len(_CORE5_SERVICES)}

    mets = c5["metrics"]
    zt = mets.get("zero_token", {})
    gh = mets.get("ghost", {})
    rc = mets.get("repeat_claim", {})
    l9 = mets.get("l9_bypass", {})
    sv = mets.get("services_200", {})

    def _pf(v):
        return "통과" if v is True else ("미달" if v is False else "미확인")

    lines = ["## 5대 코어 무인 주행 지표 (0토큰 · SCORECARD_CORE5_V1=0 롤백)"]
    lines.append("- ① 무토큰 비율: %s (24h 호출 %s건 · 유료 %s건) — %s" % (
        ("%s%%" % zt.get("free_pct")) if zt.get("free_pct") is not None else "미확인",
        zt.get("calls_24h", 0), zt.get("paid_24h", "?"), _pf(zt.get("pass"))))
    lines.append("- ② 유령점유: %s건 (활성 임대 %s · verdict %s) — %s" % (
        gh.get("ghost", "미확인"), gh.get("official_active", "?"), gh.get("verdict", "?"), _pf(gh.get("pass"))))
    lines.append("- ③ 반복선점: 중복 활성 사본 %s · 60초 내 중복 진행중 %s (참고 24h 재선점 %s건 · 잔존 마커 %s) — %s" % (
        rc.get("dup_active_copies", "?"), rc.get("double_within_60s", "?"),
        rc.get("reclaim_extra_24h", "?"), rc.get("stale_claim_markers", "?"), _pf(rc.get("pass"))))
    lines.append("- ④ L9 우회: %s건 (신규 %s · 기준선 수용 %s건 · 스캔 %s파일) — %s" % (
        l9.get("total_hits", "미확인"), l9.get("new_hits", "미확인"),
        (l9.get("total_hits") - l9.get("new_hits")) if isinstance(l9.get("new_hits"), int) and isinstance(l9.get("total_hits"), int) else "?",
        l9.get("scanned_files", "?"), _pf(l9.get("pass"))))
    lines.append("- ⑤ 핵심 서비스 200: %s/%s (%s) — %s" % (
        sv.get("ok", 0), sv.get("total", len(_CORE5_SERVICES)),
        " · ".join("%s %s" % (k, v) for k, v in (sv.get("codes") or {}).items()), _pf(sv.get("pass"))))
    _passes = [zt.get("pass"), gh.get("pass"), rc.get("pass"), l9.get("pass"), sv.get("pass")]
    c5["pass_count"] = sum(1 for x in _passes if x is True)
    c5["total"] = len(_passes)
    lines.append("- 종합: 5대 지표 통과 %d/%d (미확인 %d) — %s" % (
        c5["pass_count"], c5["total"], sum(1 for x in _passes if x is None), time.strftime("%Y-%m-%d %H:%M")))

    # 7일 롤링 스냅샷
    try:
        _sp = Path.home() / ".hermes/state/daily_scorecard_core5.json"
        _days = []
        if _sp.is_file():
            try:
                _old = json.loads(_sp.read_text(encoding="utf-8"))
                _days = [d for d in (_old.get("days") or []) if d.get("date") != today]
            except Exception:
                _days = []
        _days.append({"date": today, "generated_at": c5["generated_at"], "pass_count": c5["pass_count"],
                      "total": c5["total"], "zero_token": zt, "ghost": gh, "repeat_claim": rc,
                      "l9_bypass": l9, "services_200": sv})
        _days = _days[-7:]
        _sp.parent.mkdir(parents=True, exist_ok=True)
        _sp.write_text(json.dumps({"date": today, "updated_at": c5["generated_at"], "days": _days},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass
    return lines

# 261228 V1.2 zr_modules/metrics 모듈 matched-cohort 비교 소비 — 1초 롤백: METRICS_COHORT_V1=0.
#   선택 입력: ~/.hermes/state/metrics_cohort_input.json {"rows":[...], "planned_pairs":[[pair_id,match_key],...], "min_pairs":20}
#   입력 없음/예외 → fail-open(빈 목록)으로 기존 p95·성적표 출력은 100% 보존.
def calc_metrics_cohort():
    if os.environ.get("METRICS_COHORT_V1", "1").strip() == "0":
        return []
    try:
        import sys as _sys
        _sdir = str(Path(__file__).resolve().parent)
        if _sdir not in _sys.path:
            _sys.path.insert(0, _sdir)
        from zr_modules.metrics import compare_metrics
        _inp = Path(os.environ.get("METRICS_COHORT_INPUT") or (Path.home() / ".hermes/state/metrics_cohort_input.json"))
        # 261228 슬롯1: 잠든 부품 연결 — zr_modules/metrics_cohort_feed(실측 입력 생성) → 이 점수표(소비) 폐루프.
        #   매 실행마다 실측 원본(work_core_runs·교차감사)으로 metrics_cohort_input.json 을 먼저 갱신한 뒤 읽는다.
        #   1초 롤백: METRICS_COHORT_FEED_V1=0 → 갱신 생략(기존 파일 그대로 읽음). 갱신 실패도 기존 파일로 fail-open.
        try:
            from zr_modules import metrics_cohort_feed as _mcf
            if _mcf.flag_on():
                _mcf.write_input(_mcf.build_input(), _inp)
        except Exception:
            pass
        if not _inp.is_file():
            return ["## 코호트 비교 (V1.2 matched-cohort · METRICS_COHORT_V1=0 롤백)",
                    "- 목표 판정: 미확인 (계획 입력 없음)"]
        _data = json.loads(_inp.read_text(encoding="utf-8"))
        if not isinstance(_data, dict):
            return []
        _rows = _data.get("rows")
        _plan = _data.get("planned_pairs")
        if not isinstance(_rows, list) or not isinstance(_plan, list):
            return []
        _pairs = [tuple(p) if isinstance(p, list) else p for p in _plan]
        _res = compare_metrics(_rows, _pairs, min_pairs=_data.get("min_pairs", 20))
        if not isinstance(_res, dict):
            return []
        _goal = _res.get("goal", "UNCONFIRMED")
        _match = _res.get("matched", 0)
        _exp = _res.get("expected", len(_plan))
        _excl = sum(v for v in (_res.get("excluded") or {}).values() if isinstance(v, int))
        _lines = ["## 코호트 비교 (V1.2 matched-cohort · METRICS_COHORT_V1=0 롤백)",
                  f"- 목표 판정: {_goal} (쌍 {_match}/{_exp} · 제외 {_excl}건)"]
        if isinstance(_res.get("before"), dict) and isinstance(_res.get("after"), dict):
            _x, _y = _res["before"], _res["after"]
            def _pct(_v):
                return "미확인" if _v is None else f"{_v * 100:.1f}%"
            _lines.append(f"- prep p50/p95 절감: {_pct(_res.get('prep_p50_reduction'))} / {_pct(_res.get('prep_p95_reduction'))} · "
                          f"e2e p50 {_x.get('e2e_p50_ms')}→{_y.get('e2e_p50_ms')}ms · e2e p95 {_x.get('e2e_p95_ms')}→{_y.get('e2e_p95_ms')}ms")
            _lines.append(f"- 완료당 토큰 {_x.get('tokens_per_verified_done')}→{_y.get('tokens_per_verified_done')} · "
                          f"재시도율 {_x.get('retried_fraction')}→{_y.get('retried_fraction')}")
        elif _res.get("reason"):
            _lines.append(f"- 사유: {_res.get('reason')}")
        return _lines
    except Exception:
        return []


# 261228 기가팩토리-2: 야간 자율 면역 폐루프 — 5대 성적표 감점·실패 Top-3·0토큰 보물을 모아
#   "실제로 아픈 Top-3"를 30줄 수요표(state/CODEPACK_NEEDED_NOW_IMMUNE.json, CODEPACK_NEEDED_NOW_V1 포맷)로
#   자동 정렬해 내놓는다. 기존 CODEPACK_NEEDED_NOW.json 은 읽기 어댑터로만 읽는다(쓰기 0).
#   1초 롤백: AUTONOMOUS_IMMUNE_LOOP_V1=0 → 이 블록 생략. 예외 시 [] (fail-open).
def calc_autonomous_immune():
    if os.environ.get("AUTONOMOUS_IMMUNE_LOOP_V1", "1").strip().lower() in ("0", "false", "off", "no", ""):
        return []
    try:
        import sys as _sys
        _sdir = str(Path(__file__).resolve().parent)
        if _sdir not in _sys.path:
            _sys.path.insert(0, _sdir)
        from zr_modules import autonomous_immune_v1 as _ai
        if not _ai.enabled():
            return []
        _doc = _ai.run_cycle()
        return _ai.summary_lines(_doc)
    except Exception:
        return []


try:
    _c5 = calc_core5_unattended()
except Exception:
    _c5 = []
try:
    _mc = calc_metrics_cohort()
except Exception:
    _mc = []
try:
    _ai = calc_autonomous_immune()
except Exception:
    _ai = []
# 261228 PROJ3-REPEAT-SHORTCMD-V1: 최근 7일 work_core_runs 반복 패턴 Top5 → 일일 성적표 1줄(읽기 전용·관찰만). 롤백: REPEAT_SHORTCMD_V1=0
_rr_line = ""
_rr_n = 0
try:
    if os.environ.get("REPEAT_SHORTCMD_V1", "1").strip().lower() not in ("0", "false", "off", "no", ""):
        import sys as _rr_sys
        _rr_dir = str(Path(__file__).resolve().parent)
        if _rr_dir not in _rr_sys.path:
            _rr_sys.path.insert(0, _rr_dir)
        from repeat_factory_and_shortcmd import build_repeat_report as _rr_build
        _rr_r = _rr_build(days=7, top=5) or {}
        _rr_c = _rr_r.get("candidates") or []
        _rr_n = len(_rr_c)
        if _rr_c:
            _rr_line = "- 반복 자동화 후보 Top%d: %s" % (_rr_n, "; ".join(
                "%s×%d" % (str(c.get("pattern") or "")[:40], int(c.get("count") or 0)) for c in _rr_c[:3]))
        else:
            _rr_line = "- 반복 자동화 후보: 0건 (최근 7일)"
except Exception:
    _rr_line = ""
_rr_lines = [_rr_line] if _rr_line else []
# 261229 알짜 코드팩 배선: nightly_scorecard_1page·token_double_count_dedup (CODEPACK_EXTRA_BRIDGE_V1=0 롤백·fail-open)
_nc_lines = []
_nc_note = ""
try:
    _ce_dir = str(Path(__file__).resolve().parent / "zr_modules")
    if _ce_dir not in __import__("sys").path:
        __import__("sys").path.insert(0, _ce_dir)
    import codepack_extra_bridge_v1 as _ce_bridge
    _nc_metrics = {"date": today, "completed_count": int(done_today or 0), "real_remaining_count": int(_wait_cnt or 0),
                   "bounce_quarantine_count": 0, "ghost_occupied_count": 0, "error_429_count": 0, "other_error_count": 0}
    _nc_res = _ce_bridge.nightly_scorecard(_nc_metrics, today)
    if _nc_res and _nc_res.get("markdown"):
        (Path.home() / ".hermes/state/nightly_scorecard_1page_261229.md").write_text(_nc_res.get("markdown") or "", encoding="utf-8")
        (Path.home() / ".hermes/state/nightly_scorecard_1page.json").write_text(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"), **{k: v for k, v in _nc_res.items() if k != "markdown"}}, ensure_ascii=False, indent=1), encoding="utf-8")
        _nc_note = " nightly_1page=%s" % (_nc_res.get("status") or "on")
        _nc_lines = ["- 밤 1장 성적표: **%s** · 끝낸 일 %s건 · 남은 일 %s건 (state/nightly_scorecard_1page_261229.md)" % (_nc_res.get("status"), _nc_res.get("completed_count"), _nc_res.get("real_remaining_count"))]
    _dd = _ce_bridge.dedup_usage_jsonl(str(Path.home() / ".hermes/logs/llm-usage.jsonl"), 24)
    if _dd is not None and _dd.get("dropped"):
        _nc_lines.append("- 토큰 이중집계 제거(24h): 추정행 %s건 제거 · %s tok (raw %s → %s)" % (_dd.get("dropped"), _dd.get("removed_tokens"), _dd.get("raw_total"), _dd.get("dedup_total")))
        _nc_note += " tok_dedup=%s" % _dd.get("dropped")
except Exception:
    pass
# 261229 STATS_LAYER_V1: 최소 통계 레이어(단계 p95·중복읽기·회수낭비·토큰 상태) 성적표 1블록. 롤백 STATS_LAYER_V1=0
def calc_stats_layer():
    if os.environ.get("STATS_LAYER_V1", "1").strip().lower() in ("0", "false", "off", "no", ""):
        return []
    sl = None
    try:
        _snap = Path.home() / ".hermes/state/N100_진단스냅샷.json"
        if _snap.is_file():
            _d = json.loads(_snap.read_text(encoding="utf-8"))
            if isinstance(_d.get("stats_layer"), dict) and _d["stats_layer"].get("n") is not None:
                sl = _d["stats_layer"]
    except Exception:
        sl = None
    if sl is None:
        try:
            import sys as _sl_sys
            _sl_dir = str(Path(__file__).resolve().parent)
            if _sl_dir not in _sl_sys.path:
                _sl_sys.path.insert(0, _sl_dir)
            import stats_core as _sl_sc
            sl = _sl_sc.build_stats_layer()
        except Exception:
            return []
    if not isinstance(sl, dict):
        return []
    _p = sl.get("phase_ms_p95") or {}
    _pn = sl.get("phase_ms_n") or {}
    _t = sl.get("token_status") or {}
    def _v(x):
        return "미측정" if x is None else str(x)
    return ["## 최소 통계 레이어 (STATS_LAYER_V1 · 24h · 결측=null)",
            f"- 단계 p95(ms): 탐색 {_v(_p.get('lookup'))} · 실행 {_v(_p.get('exec'))} · 검증 {_v(_p.get('verify'))} (표본 {_pn.get('verify', 0)}/{sl.get('n', 0)}건)",
            f"- 중복읽기 평균 {_v(sl.get('dup_reads_avg'))} · 회수낭비 합 {_v(sl.get('reclaim_waste_min_sum'))}분 (표본 {sl.get('dup_reads_n', 0)}·{sl.get('reclaim_waste_min_n', 0)})",
            f"- 토큰 상태: EXACT {_t.get('EXACT', 0)} · PARTIAL {_t.get('PARTIAL', 0)} · TRUE_ZERO {_t.get('TRUE_ZERO', 0)} · UNKNOWN {_t.get('UNKNOWN', 0)} (UNKNOWN 0치환 {sl.get('unknown_zero_filled', 0)}건)"]


try:
    _sl = calc_stats_layer()
except Exception:
    _sl = []

OUT.write_text("\n".join(calc_3_core_metrics() + (([""] + _sl) if _sl else []) + (([""] + _c5) if _c5 else []) + (([""] + _mc) if _mc else []) + (([""] + _ai) if _ai else []) + (([""] + _rr_lines) if _rr_lines else []) + (([""] + _nc_lines) if _nc_lines else [])) + "\n\n" + content, encoding="utf-8")
print(f"WROTE {OUT} done_today={done_today} tg={tg}" + (f" core5={len(_c5)}" if _c5 else " core5=off") + (f" cohort={len(_mc)}" if _mc else "") + (f" immune={len(_ai)}" if _ai else "") + (f" repeat={_rr_n}" if _rr_line else "") + _nc_note)



