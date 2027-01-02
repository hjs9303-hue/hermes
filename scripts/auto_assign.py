#!/usr/bin/env python3
# 무토큰 배정기: 빈 실행팀 폴더에 준비된 티켓 1건씩 배정 (LLM 없음)
# AA013 2026-12-18 pickle_2 수정:
#  - "1) 잠금 풀기" 삭제. AUTO 가 ready:false·decision_owner·status:보류·return_count 를 제멋대로 되돌리지 않는다.
#  - owner 지정 강제: owner 가 any/빈값이 아니면 그 담당자에게만 배정(팀 이름이면 teams.json 구성원에게만). agents 밖 owner(예: muse_1)는 아무에게도 배정하지 않는다.
#  - 반납 직후 재배정 금지: returned_at/released_at 이 COOLDOWN_MIN(30)분 안이면 skip.
#  - queue_board._claim_gate_block 과 같은 기준(decision_owner·blocked/hold/gate 이유·no_reclaim·wait_human·보류/취소·resume_after·부모 총괄)으로 거른다.
import sys as _sys
_AA_DRY = "--dry-run" in _sys.argv[1:]
_AA_PP_SELFTEST = "--pingpong-selftest" in _sys.argv[1:]  # 270101-CENTRAL-ASSIGN-GF-V1: 왕복 정체 재배정 격리 테스트(임시 DB만 씀)
_AA_REST = [a for a in _sys.argv[1:] if a not in ("--dry-run", "--pingpong-selftest")]
if _AA_REST:
    print("사용법: auto_assign.py [--dry-run] (인자 없음 — 빈 실행팀 폴더에 준비된 티켓 1건씩 배정)")
    _sys.exit(0 if _AA_REST[0] in ("-h","--help") else 2)
import os,re,glob,shutil,datetime,json
# 270101 AUTO_ASSIGN_RUN_LOCK_V1 (state_wake→auto_assign 트리거 안전): 10분 러너와 상태변화 트리거가
#   같은 순간 겹쳐 돌면 둘째 회차가 claim 경합으로 일찍 'stop' 될 수 있다 → 한 번에 한 회차만(비차단).
#   바쁘면 조용히 rc=0 으로 끝낸다(다음 상태변화 신호·10분 러너가 받친다). 롤백(1초): AUTO_ASSIGN_RUN_LOCK_V1=0
_AA_LOCK_F=None
if not _AA_DRY and str(os.environ.get("AUTO_ASSIGN_RUN_LOCK_V1","1")).strip()!="0":
    try:
        import fcntl as _aa_fcntl
        _aa_lp=os.path.join(os.path.expanduser("~"),".hermes","state","auto_assign.lock")
        os.makedirs(os.path.dirname(_aa_lp),exist_ok=True)
        _AA_LOCK_F=open(_aa_lp,"a+")
        _aa_fcntl.flock(_AA_LOCK_F.fileno(),_aa_fcntl.LOCK_EX|_aa_fcntl.LOCK_NB)
    except OSError:
        _sys.exit(0)   # 다른 회차가 도는 중 — 겹침 없이 조용히 끝
    except Exception:
        _AA_LOCK_F=None
Q=os.environ.get("BACKLOG_Q_ROOT") or "/home/fred9303/.hermes/local_queue/백로그_큐"
wait,prog=Q+"/대기",Q+"/진행중"
agents=["keyring","keyring_2","keyring_3","keyring_4","keyring_5","pickle_3","pickle_2","queuing_3","muse_3"]  # 2026-12-25 자동화 티켓처리모드 재개: muse_3 자동배정 복귀

# 261228-18 AUTO_ASSIGN_IDLE_ROSTER_V1: 유휴 일꾼 해방 — 하드코딩 9명 목록에 없던
# 레지스트리(teams.json)의 총괄·실행·지원팀 일꾼도 빈 폴더면 배정 후보에 넣는다.
#   제외: 휴면(pickle_3_app)·design_only/자문전용(gemini_agent·gemini_web)·선작업전용
#        (restrictions "본티켓 선점 금지")·총괄 본체 pickle(컨트롤 롤).
#   hermes* 는 무료 일꾼이라 tier: heavy 티켓은 받지 않는다(체급 매칭).
#   롤백: AUTO_ASSIGN_IDLE_ROSTER_V1=0 → 예전 9명 하드코딩 목록 그대로.
_TEAMS_FILE = os.environ.get("WORKER_REGISTRY_TEAMS_FILE") or os.path.expanduser("~/.hermes/registry/teams.json")
_ADVISORY_ONLY = frozenset({"gemini_agent", "gemini_web", "pickle"})
_HEAVY_BLOCK_PREFIXES = ("hermes",)

# 261231-793 ASSIGN_BY_BUDGET_V1: 등급을 '누가 잡나'가 아니라 '자원 사용량'으로만 본다.
#   배정기가 lane_cap.two_lane_caps() 의 자원 예산(load·PSI·heavy 슬롯)을 읽어 판단한다.
#   heavy_cap 은 부하에서 계산된 값(고정 0 아님). 롤백: ASSIGN_BY_BUDGET_V1=0
def _assign_budget_v1_on():
    return str(os.environ.get("ASSIGN_BY_BUDGET_V1", "1")).strip().lower() not in ("0", "false", "off", "no")


def _ticket_usage_lane(meta):
    """티켓의 자원 사용 축(light/heavy) — tier 문자열이 아니라 lane_cap.ticket_lane 판정."""
    try:
        import lane_cap as _lc
        ln = _lc.ticket_lane(meta or {}) or {}
        return str(ln.get("lane") or "").lower()
    except Exception:
        t = str((meta or {}).get("tier") or "").strip().lower()
        return "light" if t == "light" else "heavy"


def _assign_budget():
    """이번 회차 자원 예산: heavy_cap(부하·PSI 계산값)·running 비교로 heavy/light 허용을 정한다."""
    out = {"on": _assign_budget_v1_on(), "heavy_ok": True, "light_ok": True,
           "heavy_cap": None, "heavy_running": None, "band": "", "cpu_psi": None, "why": "default"}
    if not out["on"]:
        out["why"] = "flag_off"
        return out
    try:
        import lane_cap as _lc
        caps = _lc.two_lane_caps() or {}
        if not caps.get("enabled"):
            out["why"] = "lane_cap_off"
            return out
        hcap = caps.get("heavy_cap")
        try:
            hr = int(_lc.heavy_running_count(Q) or 0)
        except Exception:
            hr = None
        out["heavy_cap"] = hcap
        out["heavy_running"] = hr
        out["band"] = str(caps.get("band") or "")
        out["cpu_psi"] = caps.get("cpu_psi")
        try:
            hcap_i = int(hcap or 0)
        except Exception:
            hcap_i = 0
        out["heavy_ok"] = bool(hcap_i > 0 and (hr is None or hr < hcap_i))
        try:
            out["light_ok"] = bool(int(caps.get("light_cap") or 0) > 0)
        except Exception:
            out["light_ok"] = True
        out["why"] = "budget"
    except Exception as _e:
        out["why"] = "error:" + type(_e).__name__
    return out


def _idle_roster_extra():
    if str(os.environ.get("AUTO_ASSIGN_IDLE_ROSTER_V1", "1")).strip() == "0":
        return []
    try:
        with open(_TEAMS_FILE, encoding="utf-8") as _f:
            _d = json.load(_f)
        _teams = _d.get("teams") or {}
        _dorm = {str(x).strip().lower() for x in (_teams.get("휴면") or [])}
    except Exception:
        return []
    _out = []
    for _tn in ("총괄팀", "실행팀", "지원팀"):
        for _m in (_teams.get(_tn) or []):
            _w = str(_m).strip().lower()
            if not _w or _w in _dorm or _w in _ADVISORY_ONLY or _w in agents or _w in _out:
                continue
            try:
                with open(os.path.expanduser("~/.hermes/worker_status/%s.json" % _w), encoding="utf-8") as _sf:
                    _st = json.load(_sf)
            except Exception:
                _st = {}
            if str(_st.get("role") or "").strip().lower() == "design_only":
                continue
            _restr = _st.get("restrictions") or []
            if isinstance(_restr, (list, tuple)) and any(("본티켓" in str(r)) and ("금지" in str(r)) for r in _restr):
                continue
            _out.append(_w)
    return _out

agents = agents + _idle_roster_extra()

# 270101 WIRE-QUOTA-ASSIGN: 배정 직전 router_core 한도 원장(state/receipts/quota_ledger_latest.json)을 읽어
#   5h/7d 사용률 ≥95% 계정(워커 이름)은 회피한다. 원장 없음·오류면 빈 집합(fail-open → 기존 동작 그대로).
_AA_QUOTA_EXHAUSTED = None


def _aa_quota_exhausted_agents():
    global _AA_QUOTA_EXHAUSTED
    if _AA_QUOTA_EXHAUSTED is not None:
        return _AA_QUOTA_EXHAUSTED
    _AA_QUOTA_EXHAUSTED = set()
    try:
        import router_core as _rc
        _q = _rc.quota_assign()
        for _r in ((_q or {}).get("providers") or {}).values():
            for _c in (_r.get("candidates") or []):
                if _c.get("exhausted") is True and _c.get("account"):
                    _AA_QUOTA_EXHAUSTED.add(str(_c.get("account")))
    except Exception:
        pass
    return _AA_QUOTA_EXHAUSTED


def _aa_quota_agent_exhausted(agent):
    """270101 WIRE-QUOTA-ASSIGN 별칭: 워커명(gemini_auto→gemini_pro)을 원장 계정명으로 맞춰 한도 회피 판정."""
    _qa = _aa_quota_exhausted_agents()
    if not _qa:
        return False
    if agent in _qa:
        return True
    try:
        import router_core as _rc
        return str(_rc.quota_canonical_account(agent) or "") in _qa
    except Exception:
        return False


# 270101-373 AUTO_ASSIGN_ROUTER_REC_V1: router_core 추천(selected/reason)을 배정 사유에 얇게 남긴다.
#   기존 quota 회피 호출과 별개로 관찰용 1회 호출(티켓당 캐시 1회). 실패는 빈 dict(fail-open).
#   롤백(1초): AUTO_ASSIGN_ROUTER_REC_V1=0 → 호출·기록 없음(예전과 동일).
_AA_ROUTER_REC_CACHE = {}


def _aa_router_rec_on():
    return os.environ.get("AUTO_ASSIGN_ROUTER_REC_V1", "1").strip().lower() not in ("0", "false", "off", "no", "")


def _aa_router_recommendation(meta):
    """router_core.route()의 selected(추천 워커/도구)와 reason(난이도·강도·선택근거) 압축."""
    if not _aa_router_rec_on():
        return None
    try:
        _tid = str((meta or {}).get("id") or (meta or {}).get("title") or "")
        if _tid in _AA_ROUTER_REC_CACHE:
            return _AA_ROUTER_REC_CACHE[_tid]
        import router_core as _rc
        _q = " ".join(str((meta or {}).get(k) or "") for k in ("title", "stage", "tier", "files", "target_file")).strip()[:400]
        _r = _rc.route(_q or _tid, limit=3, ctx={"ticket": _tid, "priority": str((meta or {}).get("priority") or (meta or {}).get("prio") or "")}) or {}
        _dl = _r.get("dyn_loop") or {}
        _as = _dl.get("assignment") or {}
        _rec = (_r.get("recommended") or [])
        _sel = _as.get("worker") or ((_rec[0].get("id") if isinstance(_rec[0], dict) else "") if _rec else "") or ""
        _why = "%s/%s%s" % (_dl.get("difficulty", {}).get("level") or _r.get("collab_level") or "",
                            "effort=" + str(_dl.get("reasoning_effort") or ""),
                            ("/via=" + str(_as.get("via"))) if _as.get("via") else "")
        _out = {"selected": str(_sel)[:80], "reason": _why[:160], "collab_level": _r.get("collab_level") or ""}
        _AA_ROUTER_REC_CACHE[_tid] = _out
        return _out
    except Exception:
        return {}


def _aa_router_order(items_list, agent):
    # 270102 오푸스 P0-①: 우선순위·30분+ 대기 순서는 유지하고, 같은 구간 안에서 추천받은 일꾼 티켓을 먼저 봄 (끄기: AUTO_ASSIGN_ROUTER_USE_V1=0)
    if os.environ.get("AUTO_ASSIGN_ROUTER_USE_V1", "1").strip() == "0" or globals().get("_soft_hold"):
        return items_list
    try:
        _who = str(agent).lower()
        def _key(p):
            i, it = p
            _bk = _age_weight_key(it[0], it[1], it[2], now.timestamp())[1] if _age_weight_v1_on() else 0
            _sel = str((_aa_router_recommendation(it[4]) or {}).get("selected") or "").lower() if i < 8 else ""
            return (it[0], _bk, 0 if _sel == _who else 1, i)
        return [p[1] for p in sorted(enumerate(items_list), key=_key)]
    except Exception:
        return items_list


# 270101 BOOST2-CTX-AFFINITY: 같은 파일/모듈을 건드리는 대기 티켓을 같은 담당자에게 우선 묶음 배정(문맥 친화성).
#   담당자의 최근 완료 티켓(queue.db 완료 행 → 티켓 파일)의 files/target_file 토큰을 읽어
#   이번 담당자 차례 후보 정렬에서 겹치는 파일 티켓을 먼저 본다. 읽기 실패·정보 없음은 전부 기존 순서(fail-open).
_AA_CTX_CACHE = {}
_AA_CTX_IGNORE = frozenset(("", "auto", "any", "none", "null", "-", "~"))


def _aa_ctx_tokens(meta):
    _out = set()
    for _k in ("files", "target_file"):
        for _t in re.split(r"[,\s]+", str((meta or {}).get(_k) or "")):
            _t = _t.strip().strip('"').strip("'")
            if _t.lower() in _AA_CTX_IGNORE:
                continue
            _b = os.path.basename(_t).lower()
            if _b:
                _out.add(_b)
    return _out


def _aa_ctx_worker_files(agent):
    if agent in _AA_CTX_CACHE:
        return _AA_CTX_CACHE[agent]
    _out = set()
    try:
        import sqlite3 as _sq
        _dbp = os.path.join(Q, "queue.db")
        if not os.path.isfile(_dbp):
            if os.path.abspath(Q) != os.path.abspath(os.path.join(os.path.expanduser("~"), ".hermes", "local_queue", "백로그_큐")):
                _dbp = ""
            else:
                _dbp = os.path.expanduser("~/.hermes/state/queue.db")
        if _dbp and os.path.isfile(_dbp):
            _con = _sq.connect("file:%s?mode=ro" % _dbp, uri=True, timeout=1.0)
            try:
                _rows = _con.execute(
                    "SELECT filename FROM tickets WHERE status='완료' AND claimed_by=? ORDER BY updated_at DESC LIMIT 5",
                    (str(agent),)).fetchall()
            finally:
                _con.close()
            for _row in (_rows or ()):
                if not _row or not _row[0]:
                    continue
                try:
                    _fp = os.path.join(Q, str(_row[0]))
                    with open(_fp, encoding="utf-8", errors="ignore") as _fh:
                        _head = _fh.read(4096).split("\n---", 1)[0]
                except OSError:
                    continue
                _meta = {}
                for _ln in _head.splitlines():
                    _m = re.match(r"^(files|target_file):[ \t]*(.*)$", _ln)
                    if _m:
                        _meta[_m.group(1)] = _m.group(2).strip().strip('"')
                _out = _aa_ctx_tokens(_meta)
                if _out:
                    break
    except Exception:
        _out = set()
    _AA_CTX_CACHE[agent] = _out
    return _out


def _aa_ctx_order(items_list, agent):
    try:
        _wf = _aa_ctx_worker_files(agent)
        if not _wf:
            return items_list
        _indexed = list(enumerate(items_list))
        _indexed.sort(key=lambda _p: (0 if (_aa_ctx_tokens(_p[1][4]) & _wf) else 1, _p[0]))
        return [_p[1] for _p in _indexed]
    except Exception:
        return items_list


# 270101-CENTRAL-ASSIGN-GF-V1: shadow gf_workers 실데이터 동기화 · stats_core 성과 가중 · 왕복 정체 재배정
_AA_QUEUE_DB = os.environ.get("AUTO_ASSIGN_QUEUE_DB") or os.path.expanduser("~/.hermes/state/queue.db")
_AA_PERF_FILE = os.environ.get("AUTO_ASSIGN_PERF_FILE") or os.path.expanduser("~/.hermes/state/agent_perf_stats.json")


def _gf_role_for(worker):
    w = str(worker or "").strip().lower()
    if w.startswith("keyring"):
        return "keyring"
    if w.startswith("pickle"):
        return "pickle"
    if w.startswith("muse"):
        return "muse"
    if w.startswith("queing") or w.startswith("queuing"):
        return "queuing"
    if w.startswith("hermes"):
        return "hermes"
    return "support"


_AA_SILENT_SEEN = set()


def _aa_silent_note(where, exc):
    """조용한 실패 방지(270102-15): 같은 자리의 예외는 프로세스당 1회만 stderr에 남긴다(fail-open 유지). 롤백: AUTO_ASSIGN_SILENT_LOG_V1=0"""
    if str(os.environ.get("AUTO_ASSIGN_SILENT_LOG_V1", "1")).strip() == "0":
        return
    key = (where, type(exc).__name__)
    if key in _AA_SILENT_SEEN:
        return
    _AA_SILENT_SEEN.add(key)
    try:
        _sys.stderr.write("[auto_assign] %s: %s: %s\n" % (where, type(exc).__name__, exc))
    except Exception:
        pass


def _sync_gf_workers(db_path=None, dry_run=False):
    """teams.json·quota_ledger·worker_status를 읽어 gf_workers shadow 명부를 동기화한다."""
    rows = []
    try:
        with open(_TEAMS_FILE, encoding="utf-8") as f:
            td = json.load(f)
        teams = td.get("teams") or {}
        dorm = {str(x).strip().lower() for x in (teams.get("휴면") or [])}
    except Exception:
        teams, dorm = {}, set()
    exhausted = {str(x).strip().lower() for x in _aa_quota_exhausted_agents()}
    seen = set()
    candidates = []
    for tn in ("총괄팀", "실행팀", "지원팀"):
        for m in (teams.get(tn) or []):
            w = str(m).strip().lower()
            if w and w not in seen:
                seen.add(w)
                candidates.append(w)
    for w in agents:
        wl = str(w).strip().lower()
        if wl and wl not in seen:
            seen.add(wl)
            candidates.append(wl)
    wdir = os.environ.get("AUTO_ASSIGN_WORKER_STATUS_DIR") or os.path.expanduser("~/.hermes/worker_status")
    for w in candidates:
        role = _gf_role_for(w)
        enabled = 1
        if w in dorm or w in _ADVISORY_ONLY or w in exhausted:
            enabled = 0
        else:
            try:
                with open(os.path.join(wdir, f"{w}.json"), encoding="utf-8") as sf:
                    wst = json.load(sf)
            except Exception:
                wst = {}
            if str(wst.get("role") or "").strip().lower() == "design_only":
                enabled = 0
            elif str(wst.get("status") or "").strip().lower() in ("resting", "offline", "disabled", "near_limit", "human"):  # 270101 gf_fixes: worker_status human은 제외(enabled=0)
                enabled = 0
            else:
                restr = wst.get("restrictions") or []
                if isinstance(restr, (list, tuple)) and any(("본티켓" in str(r)) and ("금지" in str(r)) for r in restr):
                    enabled = 0
        rows.append((w, role, enabled))
    if not dry_run and rows:
        try:
            import sqlite3 as _sq
            p = db_path or _AA_QUEUE_DB
            if os.path.exists(p):
                con = _sq.connect(p, timeout=5.0)
                try:
                    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='gf_workers'").fetchone():
                        con.executemany(
                            "INSERT OR REPLACE INTO gf_workers(worker, role, enabled) VALUES (?, ?, ?)",
                            rows,
                        )
                        con.commit()
                finally:
                    con.close()
        except Exception as _aa_e:
            _aa_silent_note("gf_workers_sync", _aa_e)
    return rows


def _worker_perf_scores(perf_path=None):
    """stats_core agent_perf_stats.json에서 일꾼별 성과 점수를 읽는다(fail-open)."""
    scores = {}
    try:
        with open(perf_path or _AA_PERF_FILE, encoding="utf-8") as f:
            d = json.load(f)
        for row in (d.get("workers") or []):
            who = str(row.get("who") or "").strip().lower()
            if not who:
                continue
            ok = float(row.get("first_ok_pct") or 0.0)
            vp = float(row.get("verify_pass_pct") or 0.0)
            rw = float(row.get("rework_pct") or 0.0)
            scores[who] = round(ok + vp - rw, 2)
    except Exception as _aa_e:
        _aa_silent_note("worker_perf_scores", _aa_e)
    return scores


def _pingpong_blocked_workers(db_path=None, threshold=2):
    """events 테이블에서 (ticket_id, worker)가 진행중→대기 왕복 threshold회 이상이면 차단 맵 반환."""
    blocked = {}
    p = db_path or _AA_QUEUE_DB
    if not os.path.exists(p):
        return blocked
    try:
        import sqlite3 as _sq
        con = _sq.connect(f"file:{p}?mode=ro", uri=True, timeout=3.0)
        try:
            cur = con.execute(
                "SELECT ticket_id, detail FROM events "
                "WHERE kind='transition' AND (detail LIKE '진행중 %' OR detail LIKE '대기 %') "
                "ORDER BY seq ASC"
            )
            active_worker = {}
            counts = {}
            for tid, detail in cur:
                tid_s = str(tid or "").strip()
                det_s = str(detail or "").strip()
                if not tid_s or not det_s:
                    continue
                if det_s.startswith("진행중 "):
                    parts = det_s.split(None, 1)
                    if len(parts) == 2:
                        segs = parts[1].split("/")
                        if len(segs) >= 3 and segs[0] == "진행중":
                            active_worker[tid_s] = segs[1].strip().lower()
                elif det_s.startswith("대기 "):
                    w = active_worker.pop(tid_s, None)
                    if w:
                        key = (tid_s, w)
                        counts[key] = counts.get(key, 0) + 1
            for (tid_s, w), cnt in counts.items():
                if cnt >= threshold:
                    blocked.setdefault(tid_s, set()).add(w)
        finally:
            con.close()
    except Exception as _aa_e:
        _aa_silent_note("pingpong_blocked_workers", _aa_e)
    return blocked


def _pingpong_selftest():
    """격리 테스트(270101-CENTRAL-ASSIGN-GF-V1): 임시 queue.db 에 왕복 이벤트를 심어 차단 맵을 검증한다. 라이브 DB 는 읽지도 쓰지도 않는다."""
    import sqlite3 as _sq
    import tempfile
    d = tempfile.mkdtemp(prefix="aa_pp_selftest_")
    p = os.path.join(d, "queue.db")
    con = _sq.connect(p)
    con.execute("CREATE TABLE events(seq INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, kind TEXT, ticket_id TEXT, detail TEXT, generation TEXT DEFAULT '')")
    rows = [
        ("T1", "진행중 진행중/keyring_3/T1.md"), ("T1", "대기 대기/T1.md"),
        ("T1", "진행중 진행중/keyring_3/T1.md"), ("T1", "대기 대기/T1.md"),
        ("T1", "진행중 진행중/muse_2/T1.md"), ("T1", "대기 대기/T1.md"),
        ("T2", "진행중 진행중/keyring_4/T2.md"), ("T2", "대기 대기/T2.md"),
    ]
    for tid, det in rows:
        con.execute("INSERT INTO events(ts,kind,ticket_id,detail) VALUES (?,?,?,?)", (0.0, "transition", tid, det))
    con.commit()
    con.close()
    got = _pingpong_blocked_workers(db_path=p)
    blocked_ok = (got.get("T1") == {"keyring_3"}) and ("T2" not in got)
    reassign_ok = ("keyring_3" in got.get("T1", set())) and ("muse_2" not in got.get("T1", set()))
    ok = bool(blocked_ok and reassign_ok)
    print("PINGPONG_SELFTEST %s checks=2 blocked=%s" % ("PASS" if ok else "FAIL", {k: sorted(v) for k, v in got.items()}))
    try:
        shutil.rmtree(d)
    except Exception:
        pass
    return 0 if ok else 1


if _AA_PP_SELFTEST:
    _sys.exit(_pingpong_selftest())


_GF_WORKERS_ROWS = _sync_gf_workers(dry_run=_AA_DRY)
if str(os.environ.get("AUTO_ASSIGN_PERF_SORT_V1", "1")).strip() != "0":
    _PERF_SCORES = _worker_perf_scores()
    if _PERF_SCORES:
        agents = [
            w for _, w in sorted(
                enumerate(agents),
                key=lambda iw: (-_PERF_SCORES.get(str(iw[1]).lower(), 0.0), iw[0]),
            )
        ]


def _canonical_candidate_allowed(qb, gate, root, meta, body, worker):
    """Reuse the official claim role predicate before expensive claim checks."""
    if qb._is_hermes_lane(qb._norm_who(worker)) and not qb._hermes_allowed_ticket(meta, body):
        return False
    return not gate(meta, root, body, who=worker)


def _canonical_auto_claim(ticket_id, worker, source, dest, root):
    """Use authoritative claim transition; never mint or reuse a lease here."""
    if os.environ.get("AUTO_ASSIGN_CANON_CLAIM_V1", "1").strip() == "0":
        return "stop", "canonical_claim_safe_stop"
    if not ticket_id or not worker:
        return "defer", "missing_exact_id_or_worker"
    import subprocess
    import pathlib
    board = os.path.join(os.path.expanduser("~/.hermes/scripts"), "queue_board.py")
    cmd = [_sys.executable, board, "--root", root, "claim", "--id", ticket_id, "--who", worker]
    source_path, dest_path, root_path = map(pathlib.Path, (source, dest, root))
    prog_path = root_path / "진행중"
    if (not worker or pathlib.Path(worker).name != worker or worker in (".", "..") or
            dest_path != prog_path / worker / source_path.name):
        return "stop", "canonical_claim_readback_unconfirmed"
    import stat
    paths = (prog_path / source_path.name, dest_path)
    def identity(s):
        return s.st_dev, s.st_ino, s.st_mtime_ns, s.st_size
    def probe(p):
        try:
            st = p.lstat()
        except FileNotFoundError:
            return ("absent",)
        if not stat.S_ISREG(st.st_mode):
            raise OSError("nonregular canonical path")
        fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as f:
            before = os.fstat(f.fileno())
            head = f.read(8192)
            after = os.fstat(f.fileno())
        if not (identity(st) == identity(before) == identity(after) == identity(p.lstat())):
            raise OSError("canonical path changed")
        return ("present", identity(after), head)
    def absent(p):
        try:
            p.lstat()
        except FileNotFoundError:
            return True
        return False
    try:
        before = probe(source_path)
        if before[0] != "present" or tuple(probe(p) for p in paths) != (("absent",), ("absent",)):
            return "stop", "canonical_claim_preflight_unconfirmed"
    except OSError:
        return "stop", "canonical_claim_preflight_unavailable"
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        return "stop", "claim_timeout_unknown"
    except OSError:
        return "stop", "claim_transport_unavailable"
    out = (result.stdout or "").splitlines()
    lines = out + (result.stderr or "").splitlines()
    tokens = [line[len("LEASE_TOKEN:"):] for line in out if line.startswith("LEASE_TOKEN:")]
    token_markers = [line for line in lines if line.startswith("LEASE_TOKEN:")]
    reject_markers = [line for line in lines if line.startswith(("ONE_TICKET_LIMIT:", "POOL_FULL:", "POOL_UNKNOWN:"))]
    good_rc = type(result.returncode) is int and result.returncode == 0
    if not token_markers:
        try:
            untouched = probe(source_path) == before and tuple(probe(p) for p in paths) == (("absent",), ("absent",))
        except OSError:
            untouched = False
        if untouched and len(reject_markers) == 1:
            marker = reject_markers[0]
            if (good_rc and marker in out and
                    marker == f"ONE_TICKET_LIMIT:{worker}: 이미 진행 중인 티켓이 있어 새 티켓을 잡을 수 없습니다."):
                return "defer", "canonical_one_ticket_limit"
            if re.fullmatch(r"POOL_FULL:[0-9]+/[0-9]+: 실시간 자원 여유 대기", marker):
                return "stop", "canonical_pool_full"
            if re.fullmatch(r"POOL_UNKNOWN:" + re.escape(ticket_id) + r": 자원 정본 확인 불가(?:[, ]+.*)?", marker):
                return "stop", "canonical_pool_unknown"
        return "stop", "canonical_claim_outcome_unknown"
    if (not good_rc or len(token_markers) != 1 or len(tokens) != 1 or reject_markers or
            not tokens[0] or tokens[0].strip() != tokens[0] or tokens[0].lower() in ("null", "none", "~")):
        return "stop", "canonical_claim_outcome_unknown"
    expected_token = tokens[0]  # never log the lease credential
    try:
        if not absent(source_path):
            return "stop", "canonical_claim_readback_unconfirmed"
        observed = tuple(probe(p) for p in paths)
        present = [x for x in observed if x[0] == "present"]
        if len(present) != 1:
            return "stop", "canonical_claim_readback_unconfirmed"
        lines = present[0][2].splitlines()
        if not lines or lines[0] != b"---" or b"---" not in lines[1:]:
            return "stop", "canonical_claim_readback_unconfirmed"
        head = b"\n".join(lines[1:lines.index(b"---", 1)]).decode("utf-8", "strict")
        fields = {}
        for name in ("id", "status", "claimed_by", "lease_token", "lease_epoch"):
            matches = re.findall(r"(?m)^" + re.escape(name) + r":[ \t]*([^\r\n]*)", head)
            if len(matches) != 1:
                return "stop", "canonical_claim_readback_unconfirmed"
            value = matches[0].strip()
            if value[:1] in ('"', "'"):
                if len(value) < 2 or value[-1] != value[0]:
                    return "stop", "canonical_claim_readback_unconfirmed"
                value = value[1:-1].strip()
            fields[name] = "" if value.lower() in ("", "null", "none", "~") else value
        if (fields["id"] != ticket_id or fields["status"] != "진행중" or
                fields["claimed_by"] != worker or fields["lease_token"] != expected_token or
                not fields["lease_epoch"] or not absent(source_path) or
                tuple(probe(p) for p in paths) != observed):
            return "stop", "canonical_claim_readback_unconfirmed"
    except (OSError, UnicodeError):
        return "stop", "canonical_claim_readback_unavailable"
    return "ok", "canonical_claim_confirmed"

def _age_ts_of(f, d, now):
    """기아(age-out) 판정용 나이 기준. 261228-18 AUTO_ASSIGN_AGE_CREATED_V1:
    파일 mtime 은 다른 0토큰 루틴이 기록칸을 채우며 수시로 갱신해 '30분 이상 대기' 판정이
    거의 안 걸렸다 → 티켓 created 시각(없으면 mtime)을 쓴다. =0 이면 예전 mtime 그대로."""
    if str(os.environ.get("AUTO_ASSIGN_AGE_CREATED_V1", "1")).strip() == "0":
        return os.path.getmtime(f)
    c = _parse_dt(d.get("created"))
    if c is None or c > now:
        return os.path.getmtime(f)
    return c.timestamp()
_AUTO_ASSIGN_AGE_MIN = 30  # 261228 AUTO_ASSIGN_AGE_V1 (#60): 이 이상 기다린 티켓은 같은 순위 안에서 최고령 가중


def _age_weight_v1_on():
    """261228 AUTO_ASSIGN_AGE_V1 (#60): 같은 우선순위 안 최고령 대기 티켓 가중. =0 이면 옛 정렬 그대로(롤백)."""
    return str(os.environ.get("AUTO_ASSIGN_AGE_V1", "1")).strip().lower() not in ("0", "false", "off", "no", "")


def _age_weight_key(pr, pw, age_ts, now_ts):
    """정렬 키. 켜짐: 같은 우선순위 안에서 AUTO_ASSIGN_AGE_MIN(기본 30)분 이상 기다린 최고령 티켓은
    _pw(선작업 가산)보다 나이를 앞세운다. 꺼짐: 예전 (pr, _pw, age_ts) 그대로(동치)."""
    if not _age_weight_v1_on():
        return (pr, pw, age_ts)
    try:
        _wmin = (float(now_ts) - float(age_ts)) / 60.0
        _thr = float(os.environ.get("AUTO_ASSIGN_AGE_MIN", _AUTO_ASSIGN_AGE_MIN) or _AUTO_ASSIGN_AGE_MIN)
    except Exception:
        _wmin, _thr = 0.0, float(_AUTO_ASSIGN_AGE_MIN)
    if _wmin >= _thr:
        return (pr, 0, age_ts, pw)   # 최고령 가중: 30분+ 기다린 티켓은 나이(오래된 순) 먼저
    return (pr, 1, pw, age_ts)       # 30분 미만은 기존(선작업 가산 → 나이) 그대로


# 261228 PROJ3-DIFFICULTY-ROUTE-MEM-V1: 난이도 자동 판정(choose_tier) 관찰·선택 보조 — 티켓당 1회 캐시, 예외 시 무해 fallback.
#   기본은 관찰(note)만 · 무료 일꾼(hermes*) tier2 배정 차단은 DIFFICULTY_ROUTE_MEM_ENFORCE_V1=1 일 때만 · 롤백: DIFFICULTY_ROUTE_MEM_V1=0
_DRM_CACHE={}
_DRM_NOTED=set()
def _drm_tier_for(meta):
 _tid=str(meta.get("id") or "")
 if str(os.environ.get("DIFFICULTY_ROUTE_MEM_V1","1")).strip().lower() in ("0","false","off","no",""):
  return None
 if _tid in _DRM_CACHE:
  return _DRM_CACHE[_tid]
 _out=None
 try:
  from difficulty_and_route_memory import choose_tier as _drm_choose
  _tags=str(meta.get("tags") or "")
  _r=_drm_choose({"text":str(meta.get("title") or "")+" "+_tags,"work_type":str(meta.get("kind") or ""),
                  "priority":str(meta.get("priority") or ""),"tags":_tags}) or {}
  if _r.get("enabled"):
   _out={"tier":str(_r.get("tier") or "").lower(),"score":_r.get("score"),"reason":str(_r.get("reason") or "")[:80]}
 except Exception:
  _out=None
 _DRM_CACHE[_tid]=_out
 return _out


# 큐잉3 실행팀: 본티켓도 배정받아 완료까지 닫는다 (2026-12-19 지우님 지시)
assist_only=set()
COOLDOWN_MIN=30  # 반납 직후 재선점 차단 시간: 10분 크론 3회 동안 그대로 두어 반납한 사람·감독관이 다시 볼 여유를 준다
# 2026-12-20 자정 복귀: keyring·keyring_3 휴먼 해제(판정기 assignable), 아래 휴먼 판정으로만 제외
def _ledger_sync(path, folder, owner=None):
 # 2026-12-22 A담당: queue_ledger.db 은퇴. queue.db 정본 거울만 맞춘다.
 try:
  import queue_transition
  queue_transition.mirror_path(path)
 except Exception:
  pass

bad=["비밀번호","삭제","구매","결제","키 발급","키발급"]
log=os.path.expanduser("~/.hermes/auto_assign.log")
def note(m):
 with open(log,"a",encoding="utf-8") as f: f.write(datetime.datetime.now().isoformat()+" "+m+"\n")

# 270101-355 HIVE_LESSON_ROUTE_V1: 배정(라우팅)·실패복구 판단 전에 kg.db hive_lessons(active만, merged 제외)를
#   대상 파일명으로 읽기전용 조회해 실행 문맥으로 전달한다. 같은 티켓은 회차 내 캐시로 중복 조회 0.
#   조회 실패는 배정을 막지 않는다(문맥 보조). 롤백: HIVE_LESSON_ROUTE_V1=0
_AA_HIVE_CACHE={}
_AA_HIVE_QUERIES=[0]
def _aa_hive_lessons(meta, limit=3):
 if str(os.environ.get("HIVE_LESSON_ROUTE_V1","1")).strip().lower() in ("0","false","off","no"): return []
 meta=meta or {}
 target=str(meta.get("target_file") or meta.get("files") or "").strip().strip('"')
 base=os.path.basename(target.split(",")[0].strip()) if target else ""
 title=str(meta.get("title") or "").strip()
 key=(base,title[:60])
 if key in _AA_HIVE_CACHE: return _AA_HIVE_CACHE[key]
 if os.environ.get("HIVE_LESSON_COND_V1","1").strip()!="0":
  try:
   import lesson_reuse_0tok as _lr
   _AA_HIVE_QUERIES[0]+=1
   _one=lambda v,n: " ".join(str(v or "").split())[:n]
   _db=os.environ.get("KG_DB_PATH") or os.path.expanduser("~/.hermes/data/kg.db")
   _ms=_lr.match_lessons(_db,query_text=title+" "+_one(meta.get("fail_reason"),200),files=[target] if target else None,limit=limit,min_score=6.0)
   _AA_HIVE_CACHE[key]=[dict(id=m["id"],scope=m["scope"],symptom=_one(m["symptom"],160),fix=_one(m["fix"],200),confidence=m["confidence"],apply=_one(m["apply_condition"],120),skip=_one(m["disproof_condition"],120)) for m in _ms]
   return _AA_HIVE_CACHE[key]
  except Exception: pass
 out=[]
 try:
  import sqlite3 as _sq
  _db=os.environ.get("KG_DB_PATH") or os.path.expanduser("~/.hermes/data/kg.db")
  _con=_sq.connect("file:"+_db+"?mode=ro",uri=True,timeout=3)
  _AA_HIVE_QUERIES[0]+=1
  _rows=[]
  if base:
   _rows=_con.execute("SELECT id,scope,symptom,fix,confidence FROM hive_lessons WHERE COALESCE(state,'active')='active' AND COALESCE(archived,0)=0 AND target_files LIKE ? ORDER BY COALESCE(confidence,0) DESC, id LIMIT ?",("%"+base+"%",limit)).fetchall()
  if not _rows and title:
   _tok=[w for w in re.split(r"[^0-9A-Za-z_\uac00-\ud7a3]+",title) if len(w)>=4][:3]
   for _w in _tok:
    _rows=_con.execute("SELECT id,scope,symptom,fix,confidence FROM hive_lessons WHERE COALESCE(state,'active')='active' AND COALESCE(archived,0)=0 AND (symptom LIKE ? OR fix LIKE ?) ORDER BY COALESCE(confidence,0) DESC, id LIMIT ?",("%"+_w+"%","%"+_w+"%",limit)).fetchall()
    if _rows: break
  _con.close()
  _seen=set()
  for _id,_scope,_sym,_fix,_conf in _rows:
   if _id in _seen: continue
   _seen.add(_id)
   out.append({"id":_id,"scope":_scope,"symptom":str(_sym or "")[:160],"fix":str(_fix or "")[:200],"confidence":_conf})
 except Exception:
  out=[]
 _AA_HIVE_CACHE[key]=out
 return out
def _aa_hive_note(meta, where, ticket_id=""):
 _les=_aa_hive_lessons(meta)
 try: note("hive_lesson_%s ticket=%s hits=%d ids=%s queries=%d" % (where,ticket_id,len(_les),",".join(str(x["id"]) for x in _les),_AA_HIVE_QUERIES[0]))
 except Exception: pass
 return _les

def _compound_score(meta, errors):
    import math
    from statistics import median

    weights = (30, 25, 20, 15, 10)
    fields = ("repeat", "accuracy", "vertical", "independence", "compound")
    if any(type(meta[k]) not in (int, float) for k in (*fields, "confidence", "cost", "risk")):
        raise ValueError("non-numeric compound evidence")
    vals = tuple(float(meta[k]) for k in fields)
    confidence, cost, risk = (float(meta[k]) for k in ("confidence", "cost", "risk"))
    if (not all(math.isfinite(v) and 0 <= v <= 5 for v in vals)
            or not 0.4 <= confidence <= 1.0
            or not 0 <= cost <= 20 or not 0 <= risk <= 20):
        raise ValueError("invalid compound evidence")
    typ = meta["type"]
    if not isinstance(typ, str) or not typ.strip():
        raise ValueError("missing evidence type")
    sample = errors.get(typ, ())
    adjustment = max(-10, min(10, median(sample) * 0.5)) if len(sample) >= 5 else 0
    base = sum(w * v / 5 for w, v in zip(weights, vals))
    expected = max(0, min(100, base * confidence - cost - risk))
    return {"type": typ, "expected": round(expected, 2), "cases": len(sample),
            "adjustment": round(adjustment, 2),
            "score": round(max(0, min(100, base * confidence - cost - risk + adjustment)), 2)}


def _compound_feedback(receipt_dir):
    from pathlib import Path

    by_type, seen = {}, set()
    for path in sorted(Path(receipt_dir).glob("run_*.json"), reverse=True)[:256]:
        try:
            if path.stat().st_size > 512_000:
                continue
            row = json.loads(path.read_text(encoding="utf-8"))
            evidence = row["compound_feedback"]
            ticket = row["ticket"]
            if (not isinstance(ticket, str) or not ticket.strip() or ticket in seen
                    or type(row["rc"]) is not int or row["rc"] != 0
                    or evidence["level"] != "L4" or evidence["sha_ok"] is not True
                    or not re.fullmatch("[0-9a-f]{64}", row["artifact_sha256"])):
                continue
            typ = evidence["type"]
            predicted, actual = evidence["expected"], evidence["observed"]
            if type(predicted) not in (int, float) or type(actual) not in (int, float):
                continue
            if not isinstance(typ, str) or not typ.strip() or not (0 <= predicted <= 100 and 0 <= actual <= 100):
                continue
            seen.add(ticket)
            by_type.setdefault(typ, []).append(actual - predicted)
        except (OSError, ValueError, TypeError, KeyError, OverflowError):
            continue
    return by_type


def _compound_derive_evidence(meta):
    if not isinstance(meta, dict) or not str(meta.get("id") or "").strip():
        return None
    raw = meta.get("compound_priority")
    if raw:
        try:
            parsed = json.loads(raw) if isinstance(raw, str) else raw
            if isinstance(parsed, dict):
                return parsed
        except (ValueError, TypeError):
            return None
    pr_raw = str(meta.get("priority") or meta.get("prio") or "").strip()
    m = re.search(r"\d+", pr_raw)
    if not m:
        return None
    pr = int(m.group(0))
    if pr <= 0:
        vals = (4.5, 4.5, 4.0, 3.5, 4.0)
    elif pr == 1:
        vals = (4.0, 4.0, 3.5, 3.5, 3.5)
    elif pr == 2:
        vals = (3.0, 3.5, 3.0, 3.5, 3.0)
    else:
        vals = (2.0, 3.0, 2.5, 3.0, 2.0)
    typ = str(meta.get("kind") or meta.get("tier") or "general").strip().lower() or "general"
    conf = 0.8 if (meta.get("kind") or meta.get("stage")) else 0.7
    _est_raw = str(meta.get("est") or "")  # 270101 완료시간 단축+비용: est 짧을수록 cost 낮아 점수 상승(30분=1, 상한20, 없으면 옛 5.0). 롤백 COMPOUND_PRIORITY_V1=0
    _em = re.search(r"\d+(?:\.\d+)?", _est_raw)
    if _em:
        _mins = float(_em.group(0)) * (2400 if "주" in _est_raw else 480 if "일" in _est_raw else 60 if "시간" in _est_raw else 1)
        _cost = round(max(1.0, min(20.0, _mins / 30.0)), 2)
    else:
        _cost = 5.0
    return {
        "repeat": vals[0], "accuracy": vals[1], "vertical": vals[2],
        "independence": vals[3], "compound": vals[4],
        "confidence": conf, "cost": _cost, "risk": 5.0, "type": typ,
    }


def _compound_rank_items(items, receipt_dir):
    errors = _compound_feedback(receipt_dir)
    ranked, score_map, unknown = [], {}, 0
    for _, _, _, _, meta in items:
        tid = str((meta or {}).get("id") or "").strip()
        try:
            fields = _compound_derive_evidence(meta)
            if not isinstance(fields, dict) or not tid:
                unknown += 1
                continue
            scored = _compound_score(fields, errors)
            score_map[tid] = float(scored["score"])
            ranked.append({"id": tid, **scored})
        except (ValueError, TypeError, KeyError, OverflowError):
            unknown += 1
            continue
    ranked.sort(key=lambda row: (-row["score"], row["id"]))
    summary = {"eligible": len(items), "scored": len(ranked), "unknown": unknown, "top": ranked[:20]}
    return score_map, summary


def _compound_rank_log(items, receipt_dir):
    _, summary = _compound_rank_items(items, receipt_dir)
    note("compound_priority_v1 " + json.dumps(summary, ensure_ascii=False, allow_nan=False))


_RETURN_REASON_RULES = (
    ("ghost_reclaim", re.compile(r"ghost_claim_guard|회수:고스트점유|ghost_claim|\bghost\b", re.I)),
    ("lease_expired_unanswered", re.compile(r"lease_expired|임대\s*만료|lease.*expir|무응답", re.I)),
    ("checkpoint_missing", re.compile(r"checkpoint_missing|체크포인트\s*누락|missing.*checkpoint", re.I)),
    ("quota", re.compile(r"\bquota\b|한도\s*초과|rate_limit|\b429\b", re.I)),
    ("no_start", re.compile(r"no_start|미착수|시작\s*안", re.I)),
    ("transport", re.compile(r"\btransport\b|timeout|connection\s*(?:error|reset|refused)|네트워크\s*오류", re.I)),
    ("infra", re.compile(r"\binfra\b|mount|disk\s*full|\boom\b|\b50[23]\b", re.I)),
    ("implementation_failure", re.compile(r"implementation_failure|구현\s*실패|test_fail|syntaxerror", re.I)),
)


def _classify_return_reason(text, meta=None):
    meta = meta or {}
    head = (text or "")[:4000]
    has_unmapped = bool(re.search(r"^release_plan:.*\|unmapped\b", head, re.M | re.I))
    has_trace = (
        has_unmapped
        or bool(meta.get("returned_at") or meta.get("released_at") or meta.get("reclaim_evidence_kind"))
        or bool(re.search(r"^(?:returned_at|released_at|reclaim_evidence_kind|release_plan):", head, re.M))
        or ("[반납계획]" in head)
        or ("ghost_claim_guard" in head)
        or ("자동 반납" in head)
        or ("회수:고스트점유" in head)
    )
    if not has_trace:
        return None, False
    hay = " ".join([
        str(meta.get("reclaim_evidence_kind") or ""),
        str(meta.get("blocked_reason") or ""),
        head,
    ])
    for code, pat in _RETURN_REASON_RULES:
        if pat.search(hay):
            return code, has_unmapped
    return "unknown", has_unmapped


def _log_return_reason_counts(wait_dir, prog_dir):
    counts = {}
    total, unmapped, unknown = 0, 0, 0
    paths = list(glob.glob(os.path.join(wait_dir, "*.md"))) + list(glob.glob(os.path.join(prog_dir, "*", "*.md")))
    for fp in sorted(paths):
        try:
            txt = open(fp, encoding="utf-8", errors="ignore").read()
            code, is_unmapped = _classify_return_reason(txt, meta_of(txt))
            if code is None:
                continue
            total += 1
            if is_unmapped:
                unmapped += 1
            if code == "unknown":
                unknown += 1
            counts[code] = counts.get(code, 0) + 1
        except Exception:
            continue
    note("return_reason_counts " + json.dumps(
        {"total": total, "unmapped": unmapped, "unknown": unknown, "counts": counts},
        ensure_ascii=False, allow_nan=False))


def _clean(v):
 v=(v or "").strip().strip('"').strip()
 if v.endswith("---"): v=v[:-3].strip().strip('"').strip()   # 닫는 --- 가 값 뒤에 붙은 티켓
 return v

def meta_of(s):
 d={}
 for k in ("id","owner","fallback_owner","files","target_file","depends_on","waiting_for","claimed_by","ready","priority","prio","status","title","tags","kind","decision_owner",
           "blocked_reason","hold_reason","gate_reason","hq_hold","blocked_by","no_reclaim","wait_human",
           "resume_after","returned_at","released_at","stage","tier","not_ready_reason","claimable","claim_block","leased_by","lease_until","prereq","est"):
  m=re.search(r"^"+k+r":[ \t]*(.*)$", s[:2500], re.M)
  if m: d[k]=_clean(m.group(1))
 if os.getenv("COMPOUND_PRIORITY_V1", "1") == "1":
  m=re.search(r"^compound_priority:[ \t]*(\{[^\r\n]+\})[ \t]*$", s.lstrip("\ufeff").split("\n---", 1)[0][:8000], re.M)
  if m: d["compound_priority"]=m.group(1)
 return d

def _team_members(owner):
 try:
  d=json.load(open(os.path.expanduser("~/.hermes/registry/teams.json"),encoding="utf-8"))
  teams={str(t).strip().lower():{str(m).strip().lower() for m in (mem or [])} for t,mem in (d.get("teams") or {}).items()}
  for alias,canon in (d.get("legacy_aliases") or {}).items():
   c=teams.get(str(canon).strip().lower())
   if c: teams.setdefault(str(alias).strip().lower(),set()).update(c)
  return teams.get((owner or "").strip().lower(),set())
 except Exception:
  return set()

def owner_ok(owner,a):
 o=(owner or "").strip().lower()
 if not o or o in ("any","미정","none","null"): return True
 tm=_team_members(o)
 if tm: return a.lower() in tm or a.split("_")[0].lower() in tm
 # queue_board.usable 과 같게: 정확 일치 또는 계열 접두어 일치(keyring → keyring_2 등)
 return o==a.lower() or o==a.split("_")[0].lower()

def _parse_dt(raw):
 s=(raw or "").strip().strip('"').strip()
 if not s: return None
 s2=re.sub(r"([+-]\d{2})(\d{2})$",r"\1:\2",s)               # +0900 → +09:00
 if re.match(r"^\d{4}-\d{2}-\d{2} \d",s2): s2=s2.replace(" ","T",1)   # "2026-12-19 00:03" → ISO
 try:
  dt=datetime.datetime.fromisoformat(s2)
 except ValueError:
  return None
 if dt.tzinfo is not None:
  dt=dt.astimezone().replace(tzinfo=None)                   # 서버 현지시각(KST) 기준 naive 로
 return dt

_UHQ_BLOCKED_CACHE = {}
def _uhq_quota_blocked():
    """270102-131 L02: unified_health_quota_latest.json blocked_workers(한도잠금·잔여<=5%) -> 배정 제외."""
    if os.environ.get("UHQ_ASSIGN_WIRE_V1", "1") == "0":
        return set()
    try:
        p = os.path.expanduser("~/.hermes/state/unified_health_quota_latest.json")
        mt = os.path.getmtime(p)
        if _UHQ_BLOCKED_CACHE.get("mt") == mt:
            return _UHQ_BLOCKED_CACHE.get("set", set())
        d = json.load(open(p, encoding="utf-8"))
        ar = d.get("assignment_recommendation") or {}
        s = set()
        for b in ar.get("blocked_workers") or []:
            if isinstance(b, dict) and b.get("worker"):
                s.add(str(b["worker"]).lower())
        _UHQ_BLOCKED_CACHE["mt"] = mt
        _UHQ_BLOCKED_CACHE["set"] = s
        return s
    except Exception:
        return set()
def _no_reclaim_block(d,who=None):
 # AA058: queue_board와 같은 정본 해석기를 사용한다. C2_LEGACY_NORECLAIM_V1=0 롤백.
 nr=(d.get("no_reclaim","") or "").strip().strip('"')
 if os.getenv("C2_LEGACY_NORECLAIM_V1", "1") == "0":
  names=[x.strip() for x in re.split(r"[,\s]+",nr.lower()) if x.strip()]
  if any(x in ("1","true","yes","y") for x in names): return "재선점 잠금(no_reclaim)"
  if who and who.strip().lower() in names: return "재선점 잠금(no_reclaim="+who+")"
  return ""
 from zr_modules.noreclaim_hybrid import parse_no_reclaim, block_decision
 mode=parse_no_reclaim(nr)["mode"]
 if mode=="none": return ""
 if mode=="actors" and who is None: return ""
 if mode=="actors" and os.getenv("NO_RECLAIM_NAME_ONLY_V1", "1") != "0" and os.getenv("NO_RECLAIM_SCOPE_V1", "1") != "0":
  blocked,why=block_decision(nr,who)
  return why if blocked else ""
 return "재선점 잠금(no_reclaim)" if mode=="global" else "재선점 잠금(no_reclaim: 해석불가)"
_ASSIGN_BLOCK_COUNT={}
def _aa_ready_split_on():
 return os.getenv("AA_READY_SPLIT_V1","1")!="0"

def _aa_ready_subreason(d):
 if not _aa_ready_split_on(): return "준비 미달(ready)"
 _dep=(d.get("depends_on","") or "").strip().strip('"')
 if _dep not in ("","[]","none","null"): return "준비 미달(선행 대기)"
 if (d.get("decision_owner","") or "").strip(): return "준비 미달(결정 대기)"
 if (d.get("resume_after","") or "").strip(): return "준비 미달(재개일)"
 if (d.get("wait_human","") or "").strip().lower() in ("1","true","yes","y"): return "준비 미달(사람 답)"
 for _k in ("blocked_reason","hold_reason","gate_reason","blocked_by","fail_reason","hq_hold"):
  if (d.get(_k,"") or "").strip().strip('"') not in ("","[]","none","null"): return "준비 미달(차단:"+_k+")"
 if (d.get("no_reclaim","") or "").strip().lower() not in ("","0","false","no","n"): return "준비 미달(회수 금지)"
 if (d.get("not_ready_reason","") or "").strip(): return "준비 미달(사유 있음)"
 return "준비 미달(기타)"

def _assign_blocked(why):
 _ASSIGN_BLOCK_COUNT[why]=_ASSIGN_BLOCK_COUNT.get(why,0)+1
 return why
def _aa_recheck_on():
 return os.getenv("ENV")!="0" and os.getenv("AUTO_ASSIGN_IDLE_RECHECK_V1")=="1"

def _aa_room_snapshot(d):
 return _aa_recheck_on() and d.get("claim_block","").strip().startswith("무거운 일 자리 없음(heavy room=")

def gate_block(s,d,now,who=None,pm=None):
 head=s[:2500]
 # 261228-492: 종류·상태·임대 주인을 배정 직전 한곳에서 읽는다(감독관 _prep_gate_block 과 같은 규칙)
 if os.environ.get("ASSIGN_TRIPLE_READ_V1","1")!="0":
  if d.get("claimable","").strip().lower() in ("false","0","no","n") and not _aa_room_snapshot(d) and not (d.get("claim_block","").strip().startswith("담당 지정") and d.get("owner","").strip().lower() not in ("","any","미정","none")): return _assign_blocked("종류:선점금지(claimable=false)")
  _lb=d.get("leased_by","").strip(); _lu=_parse_dt(d.get("lease_until"))
  if _aa_recheck_on() and ((_lb and _lu is None) or (_lu and _lu>now)):
   return _assign_blocked("임대 확인 필요")
  if _lb and _lu is not None and _lu>now and _lb not in (d.get("owner","").strip(),d.get("claimed_by","").strip()):
   return _assign_blocked("임대:주인갈림 leased_by="+_lb)
 if any(x in (d.get("title","")+d.get("tags","")) for x in bad): return "금지어"  # AA064 본문 금지문구 제외, 제목·태그만 판정
 _rv=d.get("ready","").strip().lower()
 if _rv not in ("true","1","yes","y"):
  # 261225: 사유(not_ready_reason·depends_on·status:split 및 다른 차단 필드)가 전혀 없는 고아 ready:false는 차단 사유로 보지 않는다
  _legit=True
  if _rv in ("false","0","no","n"):
   _deps=d.get("depends_on","").strip().strip('"')
   _legit=(bool(d.get("not_ready_reason","").strip()) or _deps not in ("","[]","none","null")
    or d.get("status","").strip().lower()=="split"
    or any(d.get(k,"").strip().strip('"') not in ("","[]","none","null") for k in ("blocked_reason","hold_reason","gate_reason","hq_hold","blocked_by","decision_owner","resume_after","fail_reason"))
    or d.get("wait_human","").strip().strip('"').lower() in ("1","true","yes","y")
    or d.get("no_reclaim","").strip().strip('"').lower() not in ("","0","false","no","n"))
  if _legit: return _aa_ready_subreason(d)
 tid=d.get("id","").strip().upper()
 if (d.get("kind","").strip().lower() in ("parent","coordinator","총괄","부모")
   or ("-PJ" in tid and ("총괄" in d.get("title","") or "총괄" in d.get("tags","")))
   or (pm if pm is not None else ("총괄 티켓은 선점하지 않" in s))):
  return "부모 총괄 티켓(선점 금지)"
 _nr=_no_reclaim_block(d,who)
 if _nr: return _nr
 for k in ("gate_reason","blocked_reason","hold_reason","hq_hold"):
  v=d.get(k,"").strip()
  if not v: continue
  if k=="gate_reason" and v.startswith("부하 비정상"): continue   # 만들 때 적힌 옛 스냅샷 — queue_board 와 같은 규칙
  return k
 if d.get("decision_owner","").strip(): return "결정 대기(decision_owner)"
 if d.get("blocked_by","").strip(): return "차단됨(blocked_by)"
 if d.get("wait_human","").strip().lower() in ("1","true","yes","y"): return "사람 답 대기(wait_human)"
 if d.get("status","").strip() in ("보류","취소"): return "보류/취소 표시"
 ra=_parse_dt(d.get("resume_after"))
 if ra is not None and ra>now: return "재개일 전(resume_after)"
 for k in ("returned_at","released_at"):
  rt=_parse_dt(d.get(k))
  if rt is not None and (now-rt) < datetime.timedelta(minutes=COOLDOWN_MIN):
   return "반납 직후("+k+")"
 return ""


# ── 261228 구조개선-19 AUTO_ASSIGN_CIRCUIT_V1: 무신호 워커 자동배정 서킷 브레이커 ──
# 지우님 승인(261228 15:28): worker_occupancy_reality / worker_status 기준 15분+ 무신호(quiet/ghost)
#   워커는 신규 티켓 배정에서 즉시 제외한다. 무신호 판정은 agent_state 단독이 아니라
#   worker_verdict.judge(last_activity) + worker_occupancy_reality(ghost 임대) + worker_status 기준.
# 롤백(1초): AUTO_ASSIGN_CIRCUIT_V1=0 → 차단 없음(예전 그대로). 기준 분: AUTO_ASSIGN_CIRCUIT_MIN(기본 15).
def _aa_circuit_on():
 return str(os.environ.get("AUTO_ASSIGN_CIRCUIT_V1","1")).strip().lower() not in ("0","false","off","no","")

def _aa_circuit_min():
 try:
  return float(os.environ.get("AUTO_ASSIGN_CIRCUIT_MIN","15") or 15)
 except Exception:
  return 15.0

def _aa_circuit_age_min(raw, now):
 dt=_parse_dt(raw)
 if dt is None:
  return None
 try:
  return (now-dt).total_seconds()/60.0
 except Exception:
  return None

def aa_circuit_block(a, ref=None, verdict=None):
 """무신호 워커 배정 서킷 브레이커 — 차단이면 사유 문자열, 통과면 ''(읽기 전용·0토큰)."""
 if not _aa_circuit_on():
  return ""
 now=ref or datetime.datetime.now()
 thr=_aa_circuit_min()
 an=str(a or "").strip().lower()
 if not an:
  return ""
 # ① worker_occupancy_reality — 진행중 임대가 ghost(프로세스·본인 신호 모두 끊김)이고 무신호 15분+
 try:
  rp=os.environ.get("AUTO_ASSIGN_REALITY_FILE") or os.path.expanduser("~/.hermes/state/worker_occupancy_reality.json")
  if os.path.isfile(rp):
   with open(rp,encoding="utf-8") as fh:
    rj=json.load(fh)
   rows=list(rj.get("ghost") or [])
   rows+=[x for x in (rj.get("leases") or []) if str((x or {}).get("verdict") or "")=="ghost"]
   for row in rows:
    if str((row or {}).get("who") or "").strip().lower()!=an:
     continue
    if _aa_recheck_on(): return "무신호 워커(ghost 임대)"
    age=(row or {}).get("own_signal_age_min")
    try:
     old=age is None or float(age)>=thr
    except Exception:
     old=True
    if old:
     return "무신호 워커(ghost 임대 %s분)" % ("?" if age is None else int(float(age)))
 except Exception as _io_exc:
  if _aa_recheck_on(): return "임대 상태 확인 실패"
  print(f"[io_warn] aa_circuit_reality: {_io_exc}", file=_sys.stderr)
 # ② worker_verdict — 장부(claimed_by)+마지막 실제 신호(last_activity)가 없거나 15분+ 지남
 try:
  _scp=os.path.expanduser("~/.hermes/scripts")
  if _scp not in _sys.path:
   _sys.path.insert(0,_scp)
  import worker_verdict as _wv_c
  _jm=verdict if _aa_recheck_on() and verdict is not None else _wv_c.judge(an)
  _b=_jm.get("basis") or {}
  _age=_aa_circuit_age_min(_b.get("last_activity"), now)
  if _aa_recheck_on():
   # 빈손 판정에는 활동 시각이 필요 없다. 아래 quiet/ghost 검사는 유지한다.
   if _jm.get("state")!="idle" or _jm.get("assignable") is not True or _b.get("ticket"):
    return "빈손 배정 불가"
  elif str(_jm.get("state") or "")!="working" and (_age is None or _age>=thr):
   return "무신호 워커(worker_verdict %s분·%s)" % ("?" if _age is None else int(_age), _jm.get("state") or "?")
 except Exception:
  if _aa_recheck_on(): return "빈손 판정 실패"
 # ③ worker_status — quiet/ghost 이고 상태 파일 갱신(last_seen/updated_at)이 15분+ 낡음
 try:
  wsp=os.environ.get("AUTO_ASSIGN_WORKER_STATUS_DIR") or os.path.expanduser("~/.hermes/worker_status")
  sp=os.path.join(wsp, an+".json")
  if os.path.isfile(sp):
   with open(sp,encoding="utf-8") as fh:
    ws=json.load(fh)
   _st=str(ws.get("status") or "").strip().lower()
   if _aa_recheck_on() and _st in ("ghost","dead","limit"):
    return "배정 불가(worker_status %s)" % _st
   if _st in ("quiet","ghost"):
    _ages=[x for x in (_aa_circuit_age_min(ws.get(k), now) for k in ("last_seen","updated_at")) if x is not None]
    if (not _ages) or min(_ages)>=thr:
     return "무신호 워커(worker_status %s %s분)" % (_st, int(min(_ages)) if _ages else "?")
 except Exception as _io_exc:
  if _aa_recheck_on(): return "상태 확인 실패"
  print(f"[io_warn] aa_circuit_worker_status: {_io_exc}", file=_sys.stderr)
 return ""

# ── 261228 #2 AIMD_ASSIGN_SNAP_V1: 폴더 탐색 5곳(L329·351·357·408·451) 단일 스냅샷 ──
# 한 실행 안에서 대기/진행중 폴더를 glob.glob 으로 5곳에서 되읽던 것을 os.scandir 1회 스캔 결과로 공유한다.
# 롤백: AIMD_ASSIGN_SNAP_V1=0 → 예전 glob.glob 5곳 그대로.
def _snap_on():
    return str(os.environ.get("AIMD_ASSIGN_SNAP_V1", "1")).strip().lower() not in ("0", "false", "off", "no", "")


class _FolderSnapshot:
    """1회 os.scandir 스캔 스냅샷. glob('*.md') 과 같은 규칙(점으로 시작하는 이름 제외)."""

    def __init__(self, wait_dir, prog_dir):
        self._wait_dir = wait_dir
        self._prog_dir = prog_dir
        self._wait = None
        self._prog_counts = None

    @staticmethod
    def _list_md(d):
        out = []
        try:
            with os.scandir(d) as it:
                for e in it:
                    n = e.name
                    if n.startswith(".") or not n.endswith(".md"):
                        continue
                    out.append(os.path.join(d, n))
        except OSError:
            return []
        return out

    def _prog_scan(self):
        if self._prog_counts is not None:
            return self._prog_counts
        counts = {}
        try:
            with os.scandir(self._prog_dir) as it:
                for e in it:
                    n = e.name
                    if n.startswith("."):
                        continue
                    try:
                        if not e.is_dir(follow_symlinks=True):
                            continue
                    except OSError:
                        continue
                    counts[n] = len(self._list_md(os.path.join(self._prog_dir, n)))
        except OSError:
            pass
        self._prog_counts = counts
        return counts

    def wait_files(self):
        if self._wait is None:
            self._wait = self._list_md(self._wait_dir)
        return list(self._wait)

    def wait_count(self):
        return len(self._wait) if self._wait is not None else len(self._list_md(self._wait_dir))

    def prog_total(self):
        return sum(self._prog_scan().values())

    def agent_busy(self, agent):
        # prog/*/*.md 스캔은 점으로 시작하는 폴더를 제외하므로(glob 과 동일) 점폴더 일꾼만 따로 본다.
        if str(agent).startswith("."):
            return bool(self._list_md(os.path.join(self._prog_dir, agent)))
        return self._prog_scan().get(agent, 0) > 0

    def note_moved(self, src_path, agent):
        """실제 선점 이동 성공: 대기 목록에서 빼고 진행중/<agent> 개수 +1 (끝 waiting 카운트·다음 일꾼 판정용)."""
        if self._wait is not None:
            try:
                self._wait.remove(src_path)
            except ValueError:
                pass
        c = self._prog_scan()
        c[agent] = c.get(agent, 0) + 1


_SNAP = None


def _snap():
    global _SNAP
    if _SNAP is None:
        _SNAP = _FolderSnapshot(wait, prog)
    return _SNAP


# SINGLE_LANE 2026-12-22 사용자 승인으로 해제(enabled=false). 담당당 진행중 1건(빈 폴더만)·전체 상한 병렬.
_lg_res={}
try:
 import load_gate as _lg_aa
 _lg_res=_lg_aa.check(persist=False) or {}
 _load1=float(_lg_res.get("load1") or 0.0)
except Exception:
 _load1=0
try:  # 261225 LEGACY-RELIC: 부하 임계값 정본(load5)
 _LT_RELIC_HIGH = __import__("load_thresholds").WAKE_HIGH
except Exception:
 _LT_RELIC_HIGH = 22.0
if (os.getenv("DYNAMIC_LOAD_GATE_V2", "0") == "1"
    and (_lg_res.get("dynamic_load_v2") or {}).get("deferred") is True):
 note("state_gate_hold new_starts=0 reason=dynamic_load_v2")
 print(0, ["state_gate_hold", "dynamic_load_v2"])
 raise SystemExit(0)
if _load1 > _LT_RELIC_HIGH:
 note(f'load_hold load={_load1:.2f}'); print(0,['load_hold',round(_load1,2)]); raise SystemExit(0)
# 2026-12-27 muse_4 상태기반 게이트 (사용자 승인: keyring_4_1 PSI AIMD 261227-222와 합침).
# 고정 상한 12를 제거하고, 신규 배정 수는 load_gate PSI AIMD new_starts(지속 압력·
# 히스테리시스·한 단계씩)가 정한다. 일꾼 생존·파일충돌·선행은 아래 기존 게이트가
# 그대로 본다. 기존 진행분은 강제종료하지 않고 자연히 빠진다.
# 롤백: STATE_GATE=off -> 옛 고정 상한(AUTO_ASSIGN_MAX_PROG, 기본 12)
# ── 270102-130 L09 동적 자원관제 공용부품 호출자 확장 ─────────────────
# parallel_tier_orchestrator_0tok.local_concurrency_limit() 는 load1 부하에 따라 1/2/4 로
# 바뀌는 로컬 동시성 상한을 돌려준다. 이번 회차 신규 착수 상한(_intake_limit)에 그대로 반영한다.
# 롤백(1초): AUTO_ASSIGN_DYNAMIC_CAP_V1=0 → 호출 안 함(종전 그대로).
def _aa_dynamic_cap_v1():
    if str(os.environ.get("AUTO_ASSIGN_DYNAMIC_CAP_V1", "1")).strip().lower() in ("0", "false", "off", "no", ""):
        return None
    try:
        _sp = os.path.expanduser("~/.hermes/scripts")
        if _sp not in _sys.path:
            _sys.path.insert(0, _sp)
        import parallel_tier_orchestrator_0tok as _pto
        _lim = int(_pto.local_concurrency_limit())
        return _lim if _lim > 0 else None
    except Exception:
        return None


# ── 270102-130 L05 일꾼 생존판정·선점만료 자동반납 ─────────────────────
# 생존판정 정본은 worker_verdict(agent_state/마지막 활동 기준)다. 로스터 판정을 1줄 남기고,
# 선점만료(무진행 30분+) 티켓은 정본 회수기(queue_gate_helpers.reap_stale)로 자동 반납한다.
# 실패는 배정을 막지 않는다(삼킴). 롤백(1초): AUTO_ASSIGN_SURVIVAL_V1=0 → 요약·자동반납 안 함.
def _aa_survival_v1_on():
    return str(os.environ.get("AUTO_ASSIGN_SURVIVAL_V1", "1")).strip().lower() not in ("0", "false", "off", "no", "")


def _aa_survival_summary():
    try:
        _sp = os.path.expanduser("~/.hermes/scripts")
        if _sp not in _sys.path:
            _sys.path.insert(0, _sp)
        import worker_verdict as _wv_s
        _av = _wv_s.all_verdicts() or {}
        _cnt = {}
        for _v in _av.values():
            _stt = str((_v or {}).get("state") or "?")
            _cnt[_stt] = _cnt.get(_stt, 0) + 1
        return "survival_verdict " + " ".join("%s=%d" % (k, v) for k, v in sorted(_cnt.items()))
    except Exception as _e:
        return "survival_verdict unavailable " + type(_e).__name__


def _aa_survival_autoreturn():
    if _AA_DRY:
        return None
    try:
        _sp = os.path.expanduser("~/.hermes/scripts")
        if _sp not in _sys.path:
            _sys.path.insert(0, _sp)
        import queue_gate_helpers as _qgh
        return list(_qgh.reap_stale(Q) or [])
    except Exception as _e:
        try:
            note("survival_autoreturn unavailable " + type(_e).__name__)
        except Exception:
            pass
        return None


def _aa_intake_decision(lg_res, prev_ls=None, env=None):
 """270102 PARALLEL_UNBLOCK_B_V1: AIMD 유효성에 따른 신규 배정 수 결정(순수 함수·시험용).
 - 유효하면 new_starts 그대로.
 - 무효면(aimd_invalid_trickle) 옛 동작은 1건/주기였지만, 기본(PARALLEL_AIMD_FALLBACK_V1!=0)은
   실제 PSI·MemAvailable + 직전 유효 관측(last-valid budget-active)으로 여유를 계산한다(최대 3).
   압박(메모리<1500MB·CPU PSI>=80·SURGE/NIGHT_IO) 일 때만 1건 trickle. 0(전면차단)은 내지 않는다.
 반환: (intake_limit:int|None, sg_reason:str, hold:bool)  — hold=True 는 호출부가 _soft_hold 처리.
 """
 _env = env if env is not None else os.environ
 _res = lg_res if isinstance(lg_res, dict) else {}
 _aimd = _res.get('resource_aimd_v1') if isinstance(_res.get('resource_aimd_v1'), dict) else {}
 if _aimd.get('valid') is True:
  try:
   return max(0, int(_aimd.get('new_starts') or 0)), str(_aimd.get('reason') or ''), False
  except Exception:
   pass
 if str(_env.get('PARALLEL_AIMD_FALLBACK_V1', '1')).strip() == '0':
  return 1, 'aimd_invalid_trickle', False
 try:
  _mx = max(1, int(_env.get('AA_AIMD_FALLBACK_MAX', '3') or 3))
 except Exception:
  _mx = 3
 _band = str(_res.get('band') or '').upper()
 _al = _res.get('adaptive_lane_v1') if isinstance(_res.get('adaptive_lane_v1'), dict) else {}
 _cpu = _al.get('cpu_some_avg10')
 if _cpu is None:
  _cpu = _aimd.get('cpu_psi')
 _mem = _res.get('mem_available_mb')
 if _mem is None:
  _mem = _aimd.get('mem_available_mb')
 try: _cpu = float(_cpu) if _cpu is not None else None
 except Exception: _cpu = None
 try: _mem = float(_mem) if _mem is not None else None
 except Exception: _mem = None
 _prev = prev_ls.get('resource_aimd_v1') if isinstance(prev_ls, dict) and isinstance(prev_ls.get('resource_aimd_v1'), dict) else {}
 _last_budget = _prev.get('budget') if type(_prev.get('budget')) is int else (_prev.get('allowed_wip') if type(_prev.get('allowed_wip')) is int else None)
 _last_active = _prev.get('active_leases') if type(_prev.get('active_leases')) is int else None
 # 눈금: 압박은 1건, 보통은 2건, 여유는 직전 유효 예산의 남은 칸(최대 _mx)
 if _res.get('blocked') is True or _band in ('SURGE', 'NIGHT_IO'):
  return 1, 'aimd_fallback_pressure_band', False
 if (_mem is not None and _mem < 1500.0) or (_cpu is not None and _cpu >= 80.0):
  return 1, 'aimd_fallback_pressure_signal', False
 _limit = 2 if ((_mem is not None and _mem >= 2000.0) and (_cpu is not None and _cpu < 40.0)) else 1
 if _last_budget is not None and _last_active is not None and _last_budget > _last_active:
  _limit = min(_limit, max(1, _last_budget - _last_active)) if _limit > 1 else _limit
  _limit = max(1, min(_mx, _limit))
 else:
  _limit = max(1, min(_mx, _limit))
 _src = 'last_valid' if (_last_budget is not None and _last_active is not None) else 'signals'
 return _limit, 'aimd_fallback_v1:' + _src, False


def _aa_resolve_soft_hold(intake_limit, soft_hold, items, now_ts):
 """270102 PARALLEL_UNBLOCK_B_V1: 소프트 홀드(AIMD new_starts=0)일 때 기아 방지 age_out_lane 보존(순수 함수).
 반환: (intake_limit, aged_first_items, hold_zero, oldest_min). aged>=1800초 티켓이 있으면 1레인·최고령 우선."""
 if intake_limit is not None and int(intake_limit) > 0:
  return int(intake_limit), items, False, 0
 if not soft_hold:
  return intake_limit, items, False, 0
 _aged = [it for it in items if (now_ts - it[2]) >= 1800]
 if _aged:
  return 1, sorted(items, key=lambda x: x[2]), False, int((now_ts - _aged[0][2]) // 60)
 return 0, items, True, 0


def _aa_worker_cap(agent, busy_n, env=None):
 """270102 PARALLEL_UNBLOCK_A_V1: 작업자별 동시 점유 허용 수(검증된 실행기 동시성만, 기본 1).
 PARALLEL_ONE_TICKET_V1!=1 이면 항상 1(옛 직렬). 반환 (allowed:bool, cap:int)."""
 _env = env if env is not None else os.environ
 _cap = 1
 if str(_env.get('PARALLEL_ONE_TICKET_V1', '0')).strip() == '1':
  try:
   import load_gate as _lg_wc
   _cap = int(_lg_wc.worker_concurrency_cap(agent, env=_env)[0] or 1)
  except Exception:
   _cap = 1
  _cap = max(1, min(int(_env.get('PARALLEL_WORKER_CAP_MAX', '2') or 2) or 2, _cap))
 try:
  busy_n = int(busy_n or 0)
 except Exception:
  busy_n = 0
 return (busy_n < _cap), _cap


_intake_limit=None
_soft_hold=False; _sg_reason=''
_gemini_gate=os.getenv('GEMINI_GATE_V1','1')!='0'  # 2026-12-27 제미나이 자문 반영, =0 롤백
if os.getenv('STATE_GATE','on').lower()=='off':
 _max_prog=int(os.getenv('AUTO_ASSIGN_MAX_PROG','12') or 0)
 if _max_prog>0:
  _prog_now=(_snap().prog_total() if _snap_on() else len(glob.glob(prog+'/*/*.md')))
  if _prog_now>=_max_prog:
   note(f'prog_cap_hold prog={_prog_now} cap={_max_prog}'); print(0,['prog_cap_hold',_prog_now,_max_prog]); raise SystemExit(0)
else:
 try:
  _aa_prev_ls=json.load(open(os.path.expanduser("~/.hermes/state/load_state.json"), encoding="utf-8"))
 except Exception:
  _aa_prev_ls={}
 _intake_limit,_sg_reason,__aa_hold=_aa_intake_decision(_lg_res,_aa_prev_ls)
 if _intake_limit<=0:
  # 소프트 게이트(AIMD) 차단: 하드 게이트와 분리. 기아 방지 age-out 판정 뒤에 최종 결정.
  if _AA_DRY:
   note(f'dry_run_bypass_gate reason={_sg_reason} band={_lg_res.get("band")}')
   _intake_limit=None
  elif _gemini_gate:
   _soft_hold=True
  else:
   note(f'state_gate_hold new_starts=0 reason={_sg_reason} band={_lg_res.get("band")}'); print(0,['state_gate_hold',_sg_reason]); raise SystemExit(0)
# 270102-130 L09: 공용 동적 상한을 신규 착수 상한에 반영(상한이 있을 때만 min)
_aa_dyn_cap=_aa_dynamic_cap_v1()
if _aa_dyn_cap is not None and _intake_limit is not None:
 _intake_limit=min(_intake_limit,_aa_dyn_cap)
 note(f"dynamic_cap_v1 local_limit={_aa_dyn_cap} intake_limit={_intake_limit}")
try:
 _sl=json.load(open(os.path.expanduser("~/.hermes/state/single_lane.json")))
except Exception:
 _sl={}
if _sl.get("enabled"):
 _prog_n=(_snap().prog_total() if _snap_on() else len(glob.glob(prog+"/*/*.md")))
 if _prog_n>=int(_sl.get("max_main",1)):
  note(f"single_lane_hold prog={_prog_n}"); print(0,["single_lane_hold",_prog_n]); raise SystemExit(0)
 agents=agents[:1]
# ── 261228 AUTO_ASSIGN_SNAP_V1: 일꾼별 반복 읽기·파싱 제거(단일 스냅샷 공유) ──
#   대기 티켓 원문은 첫 스캔에서 1회만 읽고, queue_board 파서 결과를 _PARSE_CACHE 에 미리 넣어
#   일꾼 루프(_qb.parse)와 core_file_queue.scan 이 같은 파일을 다시 열지 않게 한다.
#   agent_state.json(334KB)도 일꾼마다 다시 열지 않고 1회만 읽는다.
#   롤백: AUTO_ASSIGN_SNAP_V1=0 → 옛 동작(일꾼별 재읽기). AIMD_ASSIGN_SNAP_V1 과 독립.
def _aa_snap_on():
 return str(os.environ.get("AUTO_ASSIGN_SNAP_V1", "1")).strip().lower() not in ("0", "false", "off", "no")
_AA_SNAP_ON=_aa_snap_on()
_aa_snap_texts={}
_aa_snap_primed=False
_aa_agent_state=None
_aa_snap_qb={}
# ── 261228 3SCANNERS-SHARE: 대기 티켓 정본 스냅샷 /dev/shm 공유(TTL + mtime_ns/size) ──
# AUTO_ASSIGN_SNAP_V1(한 실행 안 캐시) 위에 실행과 실행 사이 공유 캐시를 얹는다.
# 키=대기 파일 경로, 서명 [mtime_ns,size] → {d:meta_of, m:qb 머리말, b:qb 본문, pm:총괄표식, pw:선작업표식, t:읽은시각}
# 바뀐 파일만 다시 읽고 파싱한다. 롤백: AUTO_ASSIGN_SNAP_V1=0(스냅샷 읽기·쓰기 안 함).
# 조정: AUTO_ASSIGN_SNAP_PATH · AUTO_ASSIGN_SNAP_TTL(초, 기본 3600)
import time as _aa_time
_AA_SNAP_SHARED_PATH=os.environ.get("AUTO_ASSIGN_SNAP_PATH") or "/dev/shm/hermes_auto_assign_snapshot.json"
try:
 _AA_SNAP_TTL=float(os.environ.get("AUTO_ASSIGN_SNAP_TTL","3600") or 3600)
except ValueError:
 _AA_SNAP_TTL=3600.0
_AA_SHARED={}
_AA_SHARED_LOADED=False
_AA_SHARED_DIRTY=False
def _aa_shared_load(wait_dir):
 global _AA_SHARED, _AA_SHARED_LOADED
 if _AA_SHARED_LOADED: return _AA_SHARED
 _AA_SHARED_LOADED=True
 try:
  with open(_AA_SNAP_SHARED_PATH,encoding="utf-8") as _fh:
   _d=json.load(_fh)
  if isinstance(_d,dict) and _d.get("schema")=="aa_wait_snap_v1" and _d.get("root")==wait_dir and isinstance(_d.get("entries"),dict):
   _AA_SHARED=_d["entries"]
 except Exception:
  _AA_SHARED={}
 return _AA_SHARED
def _aa_shared_put(f, sig, rec):
 global _AA_SHARED_DIRTY
 _AA_SHARED[str(f)]=rec
 _AA_SHARED_DIRTY=True
def _aa_shared_save(keep_paths):
 global _AA_SHARED_DIRTY
 if not _AA_SHARED_DIRTY: return
 _AA_SHARED_DIRTY=False
 try:
  import fcntl
  _p=_AA_SNAP_SHARED_PATH
  with open(_p+".lock","a+") as _lf:
   try: fcntl.flock(_lf.fileno(),fcntl.LOCK_EX)
   except OSError: pass
   _merged={}
   try:
    with open(_p,encoding="utf-8") as _fh:
     _old=json.load(_fh)
    if isinstance(_old,dict) and _old.get("schema")=="aa_wait_snap_v1" and _old.get("root")==wait and isinstance(_old.get("entries"),dict):
     _merged=_old["entries"]
   except Exception:
    _merged={}
   _merged.update(_AA_SHARED)
   _keep={str(_x) for _x in (keep_paths or ())}
   _merged={_k:_v for _k,_v in _merged.items() if _k in _keep}
   _tmp=_p+".%d.tmp"%os.getpid()
   with open(_tmp,"w",encoding="utf-8") as _tf:
    json.dump({"schema":"aa_wait_snap_v1","ts":_aa_time.time(),"root":wait,"entries":_merged},_tf,ensure_ascii=False,separators=(",",":"))
   os.replace(_tmp,_p)
   try: fcntl.flock(_lf.fileno(),fcntl.LOCK_UN)
   except OSError: pass
 except Exception as _io_exc:
  print(f"[io_warn] _aa_shared_save: {_io_exc}", file=_sys.stderr)
def _aa_parse_text(s):
 from zr_modules import qb_split_store as _qss
 meta={}; body=s
 _ft=s.lstrip("\ufeff")
 if not _ft.startswith("---"):
  _ls=_ft.splitlines(keepends=True)
  for _i,_ln in enumerate(_ls[:6]):
   if _ln.startswith("---"):
    _ft="".join(_ls[_i:]); break
 _fmtext,_rest=_qss._fm_blocks(_ft)
 if _fmtext is not None:
  meta=_qss._parse_fm_lines(_fmtext); body=_rest
  if not str(meta.get("id") or "").strip() and _rest:
   _gap_m=re.search(r'(?m)^---[ \t]*\r?\n', _rest[:2000])
   if _gap_m:
    _fmtext2,_rest2=_qss._fm_blocks(_rest[_gap_m.start():])
    if _fmtext2 is not None:
     meta2=_qss._parse_fm_lines(_fmtext2)
     if str(meta2.get("id") or "").strip():
      for _k2,_v2 in meta2.items():
       if not str(meta.get(_k2) or "").strip() and str(_v2 or "").strip():
        meta[_k2]=_v2
      body=_rest[:_gap_m.start()]+_rest2
 return meta,body
def _aa_snap_prime():
 global _aa_snap_primed
 if _aa_snap_primed: return
 _aa_snap_primed=True
 try:
  from zr_modules import qb_split_store as _qss
  _cache=getattr(_qss,"_PARSE_CACHE",None)
  if not isinstance(_cache,dict): return
  for _f,_ent in list(_aa_snap_qb.items()):
   _sig,_m,_b=_ent
   if _sig is None or not isinstance(_m,dict) or "\ufffd" in str(_b): continue
   if str(_f) in _cache: continue
   _cache[str(_f)]=(_sig,_m,_b)
  for _f,_ent in list(_aa_snap_texts.items()):
   _s,_sig=_ent
   if _sig is None or _s is None or "\ufffd" in _s: continue
   if str(_f) in _cache: continue
   try:
    _m,_b=_aa_parse_text(_s)
   except Exception:
    continue
   _cache[str(_f)]=(_sig,_m,_b)
 except Exception:
  pass

# ── 261228 AUTO_ASSIGN_PARSE_CACHE_V1: 실행 1회당 (path, mtime_ns, size) 메모리 캐시 ──
# 한 실행 안에서 같은 티켓 문서를 일꾼마다·게이트 스캔마다 되풀이 _qb.parse 하던 것을
# 티켓당 1회로 줄인다(파일이 바뀌면 mtime_ns/size 로 자동 무효화).
# 롤백: AUTO_ASSIGN_PARSE_CACHE_V1=0 → 예전처럼 캐시 없이 매번 _qb.parse.
def _parse_cache_on():
 return str(os.environ.get("AUTO_ASSIGN_PARSE_CACHE_V1", "1")).strip().lower() not in ("0", "false", "off", "no", "")
_AA_PARSE_CACHE={}
_AA_PARSE_CACHE_READY=False
def _install_qb_parse_cache(_qb):
 global _AA_PARSE_CACHE_READY
 if _AA_PARSE_CACHE_READY or not _parse_cache_on():
  return
 _AA_PARSE_CACHE_READY=True
 _orig=_qb.parse
 def _cached_parse(path,*a,**k):
  key=str(path)
  try:
   _st=os.stat(path)
   _sig=(_st.st_mtime_ns,_st.st_size)
  except OSError:
   return _orig(path,*a,**k)
  _hit=_AA_PARSE_CACHE.get(key)
  if _hit is not None and _hit[0]==_sig:
   return _hit[1],_hit[2]
  _m,_b=_orig(path,*a,**k)
  _AA_PARSE_CACHE[key]=(_sig,_m,_b)
  return _m,_b
 _qb.parse=_cached_parse

now=datetime.datetime.now()
items=[]
_AA_BLOCK_COUNTS={}
_DRY_COMPARE=[]
_wait_files=_snap().wait_files() if _snap_on() else glob.glob(wait+"/*.md")
_aa_shared=_aa_shared_load(wait) if _AA_SNAP_ON else {}
_aa_now_ts=_aa_time.time()
if _AA_SNAP_ON and _aa_shared and any(_k not in {str(_x) for _x in _wait_files} for _k in _aa_shared):
 _AA_SHARED_DIRTY=True  # 사라진 대기 파일 항목은 다음 저장 때 정리한다(keep_paths)
for f in _wait_files:
 try:
  s=""
  _pm=None
  if _AA_SNAP_ON:
   _st0=os.stat(f)
   _msig=(int(_st0.st_mtime_ns),int(_st0.st_size))
   _sig=[_msig[0],_msig[1]]
   _rec=_aa_shared.get(str(f))
   if (isinstance(_rec,dict) and _rec.get("s")==_sig and isinstance(_rec.get("d"),dict)
       and _AA_SNAP_TTL>0 and (_aa_now_ts-float(_rec.get("t") or 0))<_AA_SNAP_TTL):
    d=_rec["d"]
    _pm=bool(_rec.get("pm"))
    _pw_flag=bool(_rec.get("pw"))
    _aa_snap_qb[str(f)]=(_msig,(_rec.get("m") if isinstance(_rec.get("m"),dict) else {}),_rec.get("b") or "")
   else:
    s=open(f,encoding="utf-8",errors="ignore").read()
    _pm=("총괄 티켓은 선점하지 않" in s)
    _pw_flag=("free_prework_" in s or "선작업 결과" in s)
    d=meta_of(s)
    try:
     _qm,_qbody=_aa_parse_text(s)
    except Exception:
     _qm,_qbody={},s
    _aa_snap_qb[str(f)]=(_msig,_qm,_qbody)
    _aa_shared_put(f,_sig,{"s":_sig,"d":d,"m":_qm,"b":_qbody,"pm":_pm,"pw":_pw_flag,"t":_aa_now_ts})
  else:
   s=open(f,encoding="utf-8",errors="ignore").read()
   _pw_flag=("free_prework_" in s or "선작업 결과" in s)
   d=meta_of(s)
  _gb_why=gate_block(s,d,now,pm=_pm)
  if _gb_why:
   _AA_BLOCK_COUNTS[_gb_why]=_AA_BLOCK_COUNTS.get(_gb_why,0)+1
   continue
  pr=d.get("priority") or d.get("prio") or "9"
  m=re.search(r"\d+",pr); pr=int(m.group(0)) if m else 9
  _pw=0 if _pw_flag else 1  # 261219-503 본착수 우선가산: 같은 순위면 선작업 붙은 티켓 먼저
  items.append((pr,_pw,_age_ts_of(f,d,now),f,d))
 except Exception:
  continue
# 261228 PROJ3-BOTTLENECK-RELAY-KIT-V1: 병목 점수(unblock_count·priority_score)를 같은 순위 동점 tie-break 로만 반영(파일 쓰기 0·실패 시 무해). 롤백: BOTTLENECK_RELAY_KIT_V1=0
_brk_map={}
if str(os.environ.get("BOTTLENECK_RELAY_KIT_V1","1")).strip().lower() not in ("0","false","off","no",""):
 try:
  from bottleneck_relay_kit import score_from_n100 as _brk_score
  for _brk_r in ((_brk_score(top_n=200) or {}).get("ranked_tickets") or []):
   _brk_map[str(_brk_r.get("id") or "")]=(int(_brk_r.get("unblock_count") or 0),int(_brk_r.get("priority_score") or 0))
 except Exception:
  _brk_map={}
_cp_scores={}
_cp_summary=None
if os.getenv("ENV", "1") != "0" and os.getenv("COMPOUND_PRIORITY_V1", "1") == "1":
 try:
  _cp_scores, _cp_summary = _compound_rank_items(items, os.path.expanduser("~/.hermes/state/work_core_runs"))
 except OSError:
  _cp_scores, _cp_summary = {}, None
def _aa_sort_key(x):
 _base=_age_weight_key(x[0],x[1],x[2],now.timestamp()) if _age_weight_v1_on() else (x[0],x[1],x[2])
 if not (_brk_map or _cp_scores): return _base
 # 270101 중앙배정 기준 실반영: 우선순위+30분 기아 버킷 유지, 그 안에서 후속해제(unblock)->복리(성공확률 confidence/비용 cost/est 완료시간)->나이. 옛 동점 tie-break는 age_ts가 앞이라 사실상 무효였음. 롤백 BOTTLENECK_RELAY_KIT_V1=0+COMPOUND_PRIORITY_V1=0
 _b=_brk_map.get(str(x[4].get("id") or "")) or (0,0)
 _tid=str(x[4].get("id") or "").strip()
 _cp=(0,-_cp_scores[_tid]) if _tid in _cp_scores else (1,0.0)
 return (x[0],_base[1],-_b[0],-_b[1],_cp[0],_cp[1],x[2],x[1],_tid)
if _age_weight_v1_on():
 items.sort(key=_aa_sort_key if (_brk_map or _cp_scores) else (lambda x:_age_weight_key(x[0],x[1],x[2],now.timestamp())))  # 261228 AUTO_ASSIGN_AGE_V1 (#60): 같은 순위 안 최고령 대기 티켓 가중 · PROJ3 병목/복리 tie-break
 try:
  _oldest_ts=min(it[2] for it in items)
  note(f'oldest_wait_min={int(max(0.0, now.timestamp()-float(_oldest_ts))//60)} waiting_items={len(items)}')
 except Exception:
  pass
else:
 items.sort(key=_aa_sort_key if (_brk_map or _cp_scores) else (lambda x:(x[0],x[1],x[2])))  # 같은 순위 안에서는 오래 기다린 순(aging) · PROJ3 병목/복리 tie-break
if _cp_summary is not None:
 try:
  note("compound_priority_v1 " + json.dumps(_cp_summary, ensure_ascii=False, allow_nan=False))
 except OSError:
  pass
if os.getenv("ENV", "1") != "0" and os.getenv("RETURN_REASON_CLASSIFY_V1", "0") == "1":
 try:
  _log_return_reason_counts(wait, prog)
 except Exception:
  pass
if _AA_SNAP_ON:
 _aa_shared_save(_wait_files)
if _soft_hold:
 # 기아 방지(제미나이 자문): 30분 이상 대기한 준비 티켓은 AIMD와 무관하게 최우선 1레인.
 # 단 하드 게이트(일꾼 생존·파일 겹침·선행)는 아래에서 그대로 적용, 과다 진입분은 강제종료 없이 자연 소모.
 _intake_limit,items,_aa_zero,_aa_oldest_min=_aa_resolve_soft_hold(_intake_limit,_soft_hold,items,now.timestamp())
 if not _aa_zero:
  note(f'age_out_lane oldest_min={_aa_oldest_min} soft_reason={_sg_reason}')
 else:
  note(f'state_gate_hold new_starts=0 reason={_sg_reason} band={_lg_res.get("band")} aged=0'); print(0,['state_gate_hold',_sg_reason]); raise SystemExit(0)
_AA_BUDGET_ON=_assign_budget_v1_on()
_AA_BUDGET=_assign_budget()
_PINGPONG_BLOCKED=_pingpong_blocked_workers()
if _AA_BUDGET_ON: note(f"assign_budget heavy_ok={_AA_BUDGET.get('heavy_ok')} heavy_cap={_AA_BUDGET.get('heavy_cap')} heavy_running={_AA_BUDGET.get('heavy_running')} light_ok={_AA_BUDGET.get('light_ok')} band={_AA_BUDGET.get('band')} psi={_AA_BUDGET.get('cpu_psi')} why={_AA_BUDGET.get('why')}")
# 270102-130 L05: 일꾼 생존판정 요약 + 선점만료 자동반납(정본 회수기)
if _aa_survival_v1_on():
 try: note(_aa_survival_summary())
 except Exception: pass
 _aa_sr=_aa_survival_autoreturn()
 if _aa_sr: note(f"survival_autoreturn reaped={len(_aa_sr)} ids={','.join(str(x) for x in _aa_sr)[:200]}")
moved=[]
_aa_pass_done=set()
_aa_reslot_passes = 2 if os.getenv("AA_RESLOT_SCAN_V1","1")!="0" else 1
for a in list(agents)*_aa_reslot_passes:
 if a in _aa_pass_done: continue
 if _intake_limit is not None and len(moved)>=_intake_limit: break
 try:
  if _aa_quota_agent_exhausted(a):
   note(f'quota_skip agent={a} reason=quota_ledger_ge95'); continue  # 270101 WIRE-QUOTA-ASSIGN: 한도 원장 ≥95% 계정 회피(별칭 포함)
  # 2026-12-20 지우님 정정: 휴먼 지시가 있어도 명단에 박지 말고 실제 상태값 확인과 본인 소통을 먼저 한다.
  # agent_state state가 working/idle이면 배정하고 human일 때만 제외한다. 상태값 없을 때만 판정기 보조.
  try:
   if _AA_SNAP_ON:
    if _aa_agent_state is None:
     _aa_agent_state=json.load(open(os.path.expanduser(chr(126)+"/.hermes/state/agent_state.json")))
    _st=_aa_agent_state
   else:
    _st=json.load(open(os.path.expanduser(chr(126)+"/.hermes/state/agent_state.json")))
   _actual=str((((_st.get("agents") or {}).get(a) or {}).get("state") or "")).lower()
  except Exception:
   _actual=""
  if _actual=="human": continue
  if _gemini_gate:
   # 하드 게이트(제미나이 자문): 일꾼 생존 불투명이면 예외 없이 진입 금지.
   # 생존 정본은 worker_verdict.assignable (agent_state last_seen은 심박이 아님을 실측 확인).
   try:
    import sys as _sys; _sys.path.insert(0,os.path.expanduser(chr(126)+"/.hermes/scripts"))
    import worker_verdict as _wv
    _vd=_wv.judge(a)
    if not _vd.get("assignable"):
     note(f'hard_gate_skip agent={a} verdict={_vd.get("state")}'); continue
   except Exception:
    note(f'hard_gate_skip agent={a} verdict=unavailable'); continue
  elif _actual not in ("working","idle"):
   try:
    import sys as _sys; _sys.path.insert(0,os.path.expanduser(chr(126)+"/.hermes/scripts"))
    import worker_verdict as _wv
    if _wv.judge(a).get("state")=="human": continue
   except Exception: continue
  # 261228 구조개선-19 AUTO_ASSIGN_CIRCUIT_V1: 15분+ 무신호(quiet/ghost) 워커 배정 즉시 제외
  if _aa_circuit_on():
   try:
    _cb=aa_circuit_block(a, verdict=_vd if _gemini_gate else None)
   except Exception:
    _cb="상태 확인 실패" if _aa_recheck_on() else ""
   if _cb:
    note(f"circuit_skip agent={a} reason={_cb}"); continue
  dpath=os.path.join(prog,a); os.makedirs(dpath,exist_ok=True)
  if _snap_on():
   _aa_busy_n=(len(_snap()._list_md(os.path.join(prog,a))) if str(a).startswith(".") else _snap()._prog_scan().get(a,0))
  else:
   _aa_busy_n=len(glob.glob(dpath+"/*.md"))
  _aa_w_ok,_aa_w_cap=_aa_worker_cap(a,_aa_busy_n)
  if not _aa_w_ok: continue
  pick=None
  # 2026-12-21 갈래B: 자동 배정도 queue_board claim 게이트(파일 잠금·선행·
  # 지정 담당·files 메타)를 그대로 통과해야 한다. 게이트를 못 읽으면 배정하지 않는다.
  try:
   import sys as _sys2; _sys2.path.insert(0,os.path.expanduser("~/.hermes/scripts"))
   import queue_board as _qb
   _install_qb_parse_cache(_qb)
   _gate=_qb._claim_gate_block
  except Exception:
   note("assign_gate_unavailable"); continue
  if _AA_SNAP_ON: _aa_snap_prime()
  for it in _aa_ctx_order(_aa_router_order(items, a), a):
   _desig=(it[4].get("owner") or "").strip()
   if not _desig or _desig.lower() in ("any","미정","none","null"):
    _desig=(it[4].get("fallback_owner") or "").strip()
   if not owner_ok(_desig,a): continue
   try:
    import pathlib as _pl
    _m,_b=_qb.parse(_pl.Path(it[3]))
    if _aa_room_snapshot(it[4]) and it[4].get("claimable","").lower() in ("false","0","no","n"):
     # 표시용 과거 자원 부족만 재판정. 오류 시 허용하는 표시용 경로만으로 통과시키지 않는다.
     from zr_modules import adaptive_sched_v1 as _sched
     _room=_sched.admit_for_canary(dict(_m,_body=str(_b or "")[:800]),who=a)
     if not (_room.get("allow") is True and (_room.get("room",0)>0 or _room.get("aging") is True)): continue
    if not _canonical_candidate_allowed(_qb,_gate,_pl.Path(Q),_m,_b,a): continue
   except Exception:
    continue
   if _no_reclaim_block(it[4],a): continue  # AA058 반납한 사람에게 다시 배정 금지
   if a.lower() in _uhq_quota_blocked(): continue  # 270102-131 L02: 잔여한도<=5%·한도잠금 일꾼 제외
   _pp_tid=str(it[4].get("id") or "").strip()
   if a.lower() in _PINGPONG_BLOCKED.get(_pp_tid, ()):
    note(f"pingpong_skip ticket={_pp_tid} agent={a}"); _aa_hive_note(it[4],"recovery",_pp_tid); continue
   try:
    if os.environ.get("VIRTUAL_QUEUE_V1","1").strip()!="0":
     import router_core as _rc_vq
     _vq=_rc_vq.vq_admit(it[4], worker=a)
     if not _vq.get("allow", True):
      note(f"vq_skip ticket={str(it[4].get('id') or '')} reason={_vq.get('reason')}"); continue
   except Exception:
    pass
   if _AA_BUDGET_ON:
    _ulane=_ticket_usage_lane(it[4])
    if _ulane=="heavy" and not _AA_BUDGET.get("heavy_ok"): continue
    if _ulane=="light" and not _AA_BUDGET.get("light_ok"): continue
   if (not _AA_BUDGET_ON) and str(a).startswith(_HEAVY_BLOCK_PREFIXES) and str(it[4].get("tier") or "").strip().lower() == "heavy":
    continue  # 261228-18: 무료 일꾼(hermes*)은 tier: heavy 티켓을 받지 않는다
   # 261228 PROJ3-DIFFICULTY-ROUTE-MEM-V1: 난이도 판정 관찰(기본)·선택 보조(ENFORCE=1 일 때만 skip). 롤백: DIFFICULTY_ROUTE_MEM_V1=0
   if str(a).startswith(_HEAVY_BLOCK_PREFIXES) and not str(it[4].get("tier") or "").strip():
    _drm=_drm_tier_for(it[4])
    if _drm and _drm.get("tier")=="tier2":
     _drm_tid=str(it[4].get("id") or "")
     if _drm_tid not in _DRM_NOTED:
      _DRM_NOTED.add(_drm_tid); note(f"drm_tier2_observe agent={a} ticket={_drm_tid} score={_drm.get('score')} reason={_drm.get('reason','')}")
     if str(os.environ.get("DIFFICULTY_ROUTE_MEM_ENFORCE_V1","1")).strip().lower() in ("1","true","on","yes"):  # 261230 보물B-5: 기본 ON 승격 · 1초 롤백 DIFFICULTY_ROUTE_MEM_ENFORCE_V1=0
      continue
   if a in assist_only:
    _st=(it[4].get('stage') or '')+' '+(it[4].get('tier') or '')+' '+(it[4].get('title') or '')+' '+(it[4].get('tags') or '')
    if not any(k in _st for k in ('선작업','검수','정리','light')): continue
   pick=it; break
  if not pick: continue
  _pick_idx=items.index(pick); items.pop(_pick_idx); pr,_pw,mt,f,_=pick
  dest=os.path.join(dpath,os.path.basename(f))
  if _AA_DRY:
   moved.append('DRY:'+a+':'+os.path.basename(f)[:36])
   _aa_pass_done.add(a)
   try:
    _DRY_COMPARE.append({"ticket":str(pick[4].get("id") or os.path.basename(f)),"recommended_worker":a,
     "basis":{"owner":_desig or "any","priority":pick[4].get("priority") or pick[4].get("prio") or "",
              "lane":_ticket_usage_lane(pick[4]),
              "perf_score":(_PERF_SCORES.get(str(a).lower()) if "_PERF_SCORES" in globals() else None),
              "context_affinity":bool(_aa_ctx_tokens(pick[4]) & _aa_ctx_worker_files(a)),
              "router_rec":_aa_router_recommendation(pick[4])},
     "current_claim":{"status":pick[4].get("status") or "","claimed_by":pick[4].get("claimed_by") or "",
                      "leased_by":pick[4].get("leased_by") or "","lease_until":pick[4].get("lease_until") or ""}})
   except Exception:
    pass
   continue
  _tid = str(pick[4].get("id") or "").strip()
  _claim_state,_claim_reason = _canonical_auto_claim(_tid,a,f,dest,Q)
  if _claim_state != "ok":
   note(f"canonical_claim agent={a} ticket={_tid} result={_claim_reason}")
   _aa_hive_note(pick[4],"recovery",_tid)
   if _claim_state == "stop": break
   if _claim_reason == "canonical_one_ticket_limit": items.insert(_pick_idx,pick)
   continue
  if _snap_on(): _snap().note_moved(f,a)
  _les=_aa_hive_note(pick[4],"route",_tid)
  if _les:
   try:
    _dt=open(dest,encoding="utf-8",errors="ignore").read()
    if "hive_lesson_context_270101-355" not in _dt:
     with open(dest,"a",encoding="utf-8") as _df:
      _df.write("\n\n## 관련 교훈 (hive_lesson_context_270101-355, 배정 시 자동 조회)\n")
      for _x in _les: _df.write("- [교훈 %s/%s] %s → %s%s%s\n" % (_x["id"],_x["scope"],_x["symptom"],_x["fix"]," · 쓸 때: "+_x["apply"] if _x.get("apply") else ""," · 쓰지 말 때: "+_x["skip"] if _x.get("skip") else ""))
   except Exception:
    pass
  _rrec=_aa_router_recommendation(pick[4])
  if _rrec:
   note("assign_reason agent=%s ticket=%s router_selected=%s router_reason=%s" % (a, _tid, _rrec.get("selected",""), _rrec.get("reason","")))
  moved.append(a+':'+os.path.basename(f)[:40])
  _aa_pass_done.add(a)
 except Exception:
  continue
_waiting_n=_snap().wait_count() if _snap_on() else len(glob.glob(wait+'/*.md'))
if os.getenv("AA_INSTALL_DRIFT_V1","1")!="0":
 try:
  import bundle_gate_scan as _bgs, io as _io, contextlib as _cl
  _buf=_io.StringIO()
  with _cl.redirect_stdout(_buf):
   _bgs.drift(days=2)
  _raw=_buf.getvalue().strip()
  _dr=json.loads(_raw.splitlines()[-1]) if _raw else {}
  _mm=_dr.get("installed_queue_mismatch") or []
  note("install_drift_check unapplied=%s mismatch=%s ids=%s" % (_dr.get("unapplied_count"), len(_mm), ",".join(str(x) for x in _mm)[:200]))
 except Exception as _e:
  note("install_drift_check unavailable %s" % type(_e).__name__)
if len(moved)==0 and os.getenv("AA_ZERO_RECOVERY_V1","1")!="0":
 _rec={_k:_v for _k,_v in _AA_BLOCK_COUNTS.items() if (_k.startswith("준비 미달") or _k.startswith("종류:선점금지") or _k=="임대 확인 필요")}
 note("assign0_recovery candidates " + json.dumps(_rec, ensure_ascii=False))
if _AA_DRY:
 _gf_en=sum(1 for r in _GF_WORKERS_ROWS if r[2]==1)
 _aged_n=sum(1 for it in items if (now.timestamp()-it[2])>=1800)
 note(f"dry_run_rehearsal gf_workers={_gf_en}/{len(_GF_WORKERS_ROWS)} waiting={_waiting_n} eligible_items={len(items)} aged_30m={_aged_n} pingpong_blocked={len(_PINGPONG_BLOCKED)} assigned={len(moved)} {moved}")
 _bc=dict(sorted(_AA_BLOCK_COUNTS.items(), key=lambda kv:(-kv[1], kv[0]))[:8])
 if _bc:
  _bline="dry_run_blocked_reasons "+json.dumps({"blocked_total":sum(_AA_BLOCK_COUNTS.values()),"distinct":len(_AA_BLOCK_COUNTS),"reasons":_bc}, ensure_ascii=False, allow_nan=False)
  note(_bline); print(_bline)
 for _row in _DRY_COMPARE:
  _cl="dry_run_compare "+json.dumps(_row, ensure_ascii=False, allow_nan=False)
  note(_cl); print(_cl)
else:
 note(f"assigned={len(moved)} {moved} waiting={_waiting_n} roster={len(agents)}")
print(len(moved),moved)
