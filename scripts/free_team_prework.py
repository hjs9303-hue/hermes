#!/usr/bin/env python3
import os, sys
if os.environ.get("PREWORK_LEGACY_ENABLE") != "1": sys.exit(0)
"""무료팀(엔비디아팀 10명·오픈라우터팀 6명) 선작업 자동 운용.

규칙 (2026-12-17 지우님 확정):
- 엔비디아팀: 평소 동시 6개, 선작업 후보가 쌓이면(10건 이상) 동시 10개. 긴 선작업 담당.
- 엔비디아 출력 한도: 짧은 선작업 800(속도 유지), 긴 지원 업무(자료수집·사실확인·문서정리·검수보조) 1600.
- 오픈라우터팀: 동시 3개 이하, 짧은 요약·분류만, 출력 한도 1000 이상.
- 선작업 대기열: 대기 앞줄(우선순위·오래된 순) 곧 시작할 티켓만. 본티켓 하나에 팀별 1회만.
- 길 건강 기록: 성공률·속도·한도(429) 응답을 기록하고, 한도/실패/느린 길은 쉬게 한다.
- 본티켓 선점·완료 판단 금지: 티켓을 옮기거나 닫지 않고 결과 블록만 붙인다.
- 쉬지 않는 루프(2026-12-17): 감독관 주기마다 선작업으로 못 채운 동시 슬롯을
  자료수집·문서정리·사실확인·검수보조·요약·분류·초안·관계망 정리·고립 파일 분류·
  제안함 분류 순서로 채우고, 그마저 없으면 새 선작업 후보를 찾는다.
  지원 결과는 티켓을 건드리지 않고 공유 일일 결과 파일에만 남긴다.
  동시 개수·하루 상한(선작업+지원 합산)·길 건강 기록은 그대로 지킨다.
키 값은 ~/.hermes/.env 에서 이름으로만 읽고 어디에도 출력하지 않는다.
조사지도 연동(2026-12-17): 선작업·지원 프롬프트 전에 공유/조사지도를 먼저 조회해
기확인 사실을 넣고(중복 조사 금지), 결과는 핵심 사실 3줄로 조사지도에 적재한다.
NAS 원본은 밖으로 올리지 않는다. 외부 보조도구(Anara·SciSpace·ChatPDF·Recall)
결과는 survey_tool_ingest.py 로 같은 조사지도에 적재한다.
"""

# === SINGLE_INSTANCE_FLOCK (pickle_2 2026-12-20) ===
import fcntl as _fcntl, sys as _sys
try:
    _lock_fp = open("/tmp/free_team_prework.flock", "w")
    _fcntl.flock(_lock_fp, _fcntl.LOCK_EX | _fcntl.LOCK_NB)
except OSError:
    _sys.exit(0)
# === /SINGLE_INSTANCE_FLOCK ===
import concurrent.futures, datetime, json, os, pathlib, re, sys, time
try:
    from dynamic_load_limit import get_load_limit as _dyn_load_limit
except Exception:
    _dyn_load_limit = lambda b=15.0: b

import urllib.request, urllib.error

HOME = pathlib.Path.home()
Q = pathlib.Path(os.environ.get("PREWORK_SUPPLY_ROOT",
    "/home/fred9303/.hermes/local_queue/백로그_큐"))
WAIT = Q / "대기"
STATE = HOME / ".hermes/state"
HEALTH_F = STATE / "free_lane_health.json"
LOOP_F = STATE / "free_prework_loop.json"
METRICS_F = STATE / "free_prework_metrics.jsonl"
LATE_WAIT_MIN = 30  # 앞줄 후보가 이보다 오래 붙지 않으면 늦음
BURST_EARLY_AT = 6  # 늦음 방지: 후보 6건부터 엔비디아 10개 동시
KST = datetime.timezone(datetime.timedelta(hours=9))

NVIDIA_CONCURRENCY = 6
NVIDIA_BURST = 10
NVIDIA_BURST_AT = 10          # 후보가 이만큼 쌓이면 10개 동시
OPENROUTER_CONCURRENCY = 3
OPENROUTER_MAX_TOKENS = 1000  # 1000 미만이면 빈 응답 (2026-12-17 실측)
NVIDIA_SHORT_MAX_TOKENS = 2500  # 261220-990: 추론 토큰이 800을 다 써 content=null 실패 83%
NVIDIA_LONG_MAX_TOKENS = 3500   # 261220-990: 긴 지원도 추론 토큰 몫을 포함해 상향
# FLAG=NEMO_SAFE_PARSE_V1 (261222-CMD-2-NEMOPARSE): 끄려면 환경변수 NEMO_SAFE_PARSE_V1=0
NEMO_SAFE_PARSE_V1 = os.environ.get("NEMO_SAFE_PARSE_V1", "1") not in ("0", "false", "False", "off", "")
LITE_PROMPT_CAP = 1600
NEMO_RETRY_MAX_TOKENS = 3500
LONG_SUPPORT_KINDS = {"long", "긴지원", "자료수집", "사실확인", "문서정리", "검수보조",
                      "초안", "관계망 정리", "고립 파일 분류", "새 선작업 후보 찾기"}
# 선작업이 끝나면 순서대로 맡길 지원 업무. 긴 일은 엔비디아, 짧은 일은 오픈라우터.
SUPPORT_ORDER = {
    "nvidia_team": ["자료수집", "문서정리", "사실확인", "검수보조", "초안",
                    "관계망 정리", "고립 파일 분류"],
    "openrouter_team": ["요약", "분류", "초안", "제안함 분류"],
}
SUPPORT_LOG = lambda: Q.parent / f"무료팀_지원루프_결과_{now().strftime('%Y-%m-%d')}.md"
CANDIDATE_SCAN_MIN = 30  # 새 후보 찾기는 30분에 한 번까지만 (결과 파일 도배 방지)
FRONT_N = 12                  # 곧 시작할 앞줄만
JIT_PREWORK_TOP_N = 5         # JIT_PREWORK_V1: prio<=1 & ready=true 상위 5건만 선작업


def should_run_free_prework(ticket: dict, rank: int, daily_done: int, daily_cap: int) -> bool:
    if os.environ.get("JIT_PREWORK_V1", "1") == "0":
        return True
    if daily_done >= daily_cap:
        return False
    try:
        pr = int(ticket.get("prio", 3))
    except (TypeError, ValueError):
        pr = 3
    return (
        ticket.get("status") == "wait"
        and ticket.get("ready") is True
        and pr <= 1
        and rank < JIT_PREWORK_TOP_N
        and not ticket.get("prework_attached")
    )
def _core_count():
    """실효 코어 수. nproc(할당 코어) 우선, 없으면 affinity, 마지막으로 cpu_count."""
    try:
        import subprocess as _sp
        _r = _sp.run(["nproc"], capture_output=True, text=True, timeout=5)
        _n = int((_r.stdout or "").strip())
        if _n > 0:
            return _n
    except Exception:
        pass
    try:
        return len(os.sched_getaffinity(0))
    except Exception:
        return os.cpu_count() or 3
# 261220-EXEC2 keyring_5: 코어 수 x2 를 하드 상한으로 둔다(동적 한도는 더 낮출 수만 있음).
CPU_CORES = _core_count()
LOAD_HARD_MAX = float(CPU_CORES * 2) if os.environ.get("FREE_PREWORK_LOAD15_V1", "1") == "0" else 15.0  # 15.0 통일 (롤백 FREE_PREWORK_LOAD15_V1=0)
LOAD_MAX = min(_dyn_load_limit(15.0), LOAD_HARD_MAX)
REST_429_MIN, REST_FAIL_MIN, REST_SLOW_MIN, SLOW_SEC = 30, 10, 10, 25
# 261225-P1-STORAGE: 최근 창 성공률 서킷브레이커 — 누적 70% 실패 레인 자동 격리
LANE_WIN, LANE_QUAR_MIN, LANE_MIN_OK_RATE, LANE_QUAR_MINUTES = 10, 5, 0.35, 60
DAILY_ATTACH_CAP = {"nvidia_team": 2000, "openrouter_team": 36}

TEAMS = {
    "nvidia_team": {
        "label": "엔비디아팀", "size": 10,
        "key_names": [f"NVIDIA_API_KEY_{i}" for i in range(1, 11)],
        "url": "http://127.0.0.1:18081/v1/chat/completions",
        "endpoint": "nvidia",
        "model": os.environ.get("FREE_NVIDIA_MODEL",
                                "nvidia/nemotron-3.5-super-vl-120b-a12b"),
        "max_tokens": NVIDIA_SHORT_MAX_TOKENS,
        "long_max_tokens": NVIDIA_LONG_MAX_TOKENS, "kind": "긴 선작업",
    },
    "openrouter_team": {
        "label": "오픈라우터팀", "size": 6,
        "key_names": ["OPENROUTER_API_KEY"] + [f"OPENROUTER_API_KEY_{i}" for i in range(1, 6)],
        "url": "http://127.0.0.1:18081/v1/chat/completions",
        "endpoint": "openrouter",
        "model": os.environ.get("FREE_OPENROUTER_MODEL", "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free"),
        "max_tokens": OPENROUTER_MAX_TOKENS, "kind": "짧은 요약·분류",
    },
}


def now():
    return datetime.datetime.now(KST)


def load_env_keys():
    keys = {}
    try:
        for line in (HOME / ".hermes/.env").read_text(encoding="utf-8", errors="ignore").splitlines():
            m = re.match(r"^([A-Z0-9_]+)=(.*)$", line.strip())
            if m and m.group(2).strip():
                keys[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    except OSError:
        pass
    return keys


def load_health():
    try:
        return json.loads(HEALTH_F.read_text(encoding="utf-8"))
    except Exception:
        return {"lanes": {}, "rr": {}}


def save_health(h):
    STATE.mkdir(parents=True, exist_ok=True)
    HEALTH_F.write_text(json.dumps(h, ensure_ascii=False, indent=1), encoding="utf-8")


def lane_state(h, team, idx):
    st = h["lanes"].setdefault(f"{team}:{idx}",
        {"ok": 0, "fail": 0, "rate_limited": 0, "avg_sec": 0.0, "rest_until": None, "last": None,
         "recent": []})
    if not isinstance(st.get("recent"), list):
        # 261225-P1-STORAGE: 개통 이래 누적 카운터는 legacy 로 보존, 최근 창을 새로 잰다.
        if (st.get("ok") or 0) + (st.get("fail") or 0) > 0 and "legacy" not in st:
            st["legacy"] = {"ok": st.get("ok", 0), "fail": st.get("fail", 0),
                            "rate_limited": st.get("rate_limited", 0),
                            "length_cut": st.get("length_cut", 0)}
            st["ok"] = 0; st["fail"] = 0; st["rate_limited"] = 0; st["length_cut"] = 0
        st["recent"] = []
    return st


def pick_lanes(h, team, count, available):
    """라운드로빈 + 건강 기록: 쉬는 길은 건너뛴다."""
    if count <= 0:
        return [], 0
    n = TEAMS[team]["size"]
    start = h["rr"].get(team, 0)
    picked, skipped_rest = [], 0
    for step in range(n):
        idx = (start + step) % n + 1
        if idx not in available:
            continue
        st = lane_state(h, team, idx)
        if st.get("rest_until") and st["rest_until"] > now().isoformat():
            skipped_rest += 1
            continue
        _rec = st.get("recent") or []
        if len(_rec) >= LANE_QUAR_MIN and (sum(_rec) / len(_rec)) < LANE_MIN_OK_RATE:
            st["rest_until"] = (now() + datetime.timedelta(minutes=LANE_QUAR_MINUTES)).isoformat(timespec="seconds")
            skipped_rest += 1
            continue
        picked.append(idx)
        if len(picked) >= count:
            break
    if not picked and skipped_rest:
        # 전부 쉬면 가장 먼저 깨어날 길부터 최대 3개를 시험 삼아 깨운다 (2026-12-17 뮤즈1)
        resting = []
        for idx in available:
            st = lane_state(h, team, idx)
            _rec = st.get("recent") or []
            if len(_rec) >= LANE_QUAR_MIN and (sum(_rec) / len(_rec)) < LANE_MIN_OK_RATE:
                continue
            if st.get("rest_until"):
                resting.append((st["rest_until"], idx))
        for _, idx in sorted(resting)[:min(3, count)]:
            lane_state(h, team, idx)["rest_until"] = None
            picked.append(idx)
    if picked:
        h["rr"][team] = picked[-1] % n
    return picked, skipped_rest



def load_loop():
    try:
        d=json.loads(LOOP_F.read_text(encoding="utf-8"))
    except Exception:
        d={}
    d.setdefault("candidates",{}); d.setdefault("attached",{})
    d.setdefault("started",{}); d.setdefault("late_missed",{})
    d.setdefault("totals",{"runs":0,"attempted":0,"attached":0,"late_missed":0,"rate_limited":0})
    d.setdefault("review_min_samples",[])
    d.setdefault("support_done",{}); d.setdefault("support_cursor",{})
    d.setdefault("support_totals",{"attempted":0,"ok":0,"by_kind":{}})
    d.setdefault("last_candidate_scan",None)
    return d

def save_loop(d):
    STATE.mkdir(parents=True,exist_ok=True)
    LOOP_F.write_text(json.dumps(d,ensure_ascii=False,indent=1),encoding="utf-8")

def _parse_iso(v):
    try: return datetime.datetime.fromisoformat(v)
    except Exception: return None

def scan_started(loop):
    """붙은 뒤 시작까지 걸린 시간(검수·시작 속도 대용)과 시작 전 미붙음을 센다."""
    doing=Q/"진행중"; seen=set(); new_late=0
    if doing.exists():
        for f in list(doing.rglob("*.md"))[:400]:
            pid=tid(f.name)
            if not pid or pid in seen: continue
            seen.add(pid)
            key_n=f"nvidia_team:{pid}"
            if key_n in loop["attached"] and pid not in loop["started"]:
                at=_parse_iso(loop["attached"][key_n].get("at",""))
                if at:
                    mins=round((now()-at).total_seconds()/60,2)
                    loop["started"][pid]={"at":now().isoformat(timespec="seconds"),"review_start_min":mins}
                    loop["review_min_samples"]=(loop["review_min_samples"]+[mins])[-100:]
            elif key_n in loop["candidates"] and pid not in loop["late_missed"]:
                # 후보였는데 붙기 전에 본티켓이 시작됨 = 늦음
                loop["late_missed"][pid]=now().isoformat(timespec="seconds")
                loop["totals"]["late_missed"]+=1; new_late+=1
    return new_late

def loop_summary(loop):
    samples=loop.get("review_min_samples",[])
    avg_review=round(sum(samples)/len(samples),2) if samples else None
    t=loop["totals"]
    ratio=round(t["attached"]/t["attempted"],3) if t["attempted"] else None
    return {"attach_ratio_total":ratio,"late_missed_total":t["late_missed"],
            "avg_review_start_min":avg_review,"review_samples":len(samples)}

def field(t, k):
    m = re.search(rf"(?m)^{k}:\s*\"?([^\"\n]+)\"?\s*$", t)
    return m.group(1).strip() if m else ""


def _ready_false_orphan(t):
    """261225: ready:false인데 not_ready_reason·depends_on·status:split 등 차단 사유가 전혀 없으면 고아(차단 아님)."""
    if (field(t, "ready") or "").strip().lower() != "false":
        return False
    if field(t, "not_ready_reason"):
        return False
    if field(t, "depends_on").strip().strip('"') not in ("", "[]", "none", "null"):
        return False
    if (field(t, "status") or "").strip().lower() == "split":
        return False
    for k in ("blocked_reason", "hold_reason", "gate_reason", "hq_hold", "blocked_by", "decision_owner", "resume_after", "fail_reason"):
        if (field(t, k) or "").strip().strip('"') not in ("", "none", "null"):
            return False
    if (field(t, "wait_human") or "").strip().lower() in ("1", "true", "yes", "y"):
        return False
    if (field(t, "no_reclaim") or "").strip().strip('"').lower() not in ("", "0", "false", "no", "n"):
        return False
    return True


def tid(name):
    m = re.match(r"(?:auto_)?(\d{6}-[\w-]+?)(?:_|\.md$)", name)
    return m.group(1) if m else ""


def front_tickets(team, loop=None):
    """선작업 대기열: 앞줄 곧 시작할 티켓만, 팀별 1회만."""
    marker = f"free_prework_{team}:"
    cands = []
    jit_on = os.environ.get("JIT_PREWORK_V1", "1") != "0"
    for f in WAIT.glob("*.md"):
        t = f.read_text(encoding="utf-8", errors="ignore")
        pid = tid(f.name)
        if not pid or field(t, "prework") or field(t, "wait_human") == "yes":
            continue
        ready_val = (field(t, "ready") or "").strip().lower()
        if _ready_false_orphan(t):
            ready_val = "true"  # 261225: 고아 ready:false는 차단으로 보지 않는다
        if ready_val == "false" or "status: 보류" in t:
            continue
        if jit_on and ready_val != "true":
            continue
        # 261219-503: 어느 팀이든 선작업 결과가 붙은 티켓은 후보에서 제외(중복 헛바퀴 방지, 빈 슬롯은 지원 업무로 전환)
        if "free_prework_" in t or "선작업 결과" in t:
            continue
        try:
            pr = int(field(t, "prio") or field(t, "priority") or "2")
        except ValueError:
            pr = 2
        if jit_on and pr > 1:
            continue
        cands.append((pr, f.stat().st_mtime, f, t, pid))
    if loop is not None:
        for pr, mt, f, t, pid in cands:
            loop["candidates"].setdefault(f"{team}:{pid}",
                {"first_seen": now().isoformat(timespec="seconds"), "prio": pr})
    # Skip any pid already in 진행중/ or 완료/
    active_pids = set()
    for sub in ("진행중", "완료"):
        sdir = Q / sub
        if sdir.exists():
            for mf in sdir.rglob("*.md"):
                mpid = tid(mf.name)
                if mpid:
                    active_pids.add(mpid)
    cands = [x for x in cands if x[4] not in active_pids]

    def dyn_key(x):
        pr, mt, f, txt, pid = x
        q_raw = (field(txt, "quadrant") or field(txt, "사분면") or "").upper()
        if "Q1" in q_raw or "1사분면" in q_raw: qr = 0
        elif "Q2" in q_raw or "2사분면" in q_raw: qr = 1
        elif "Q3" in q_raw or "3사분면" in q_raw: qr = 2
        elif "Q4" in q_raw or "4사분면" in q_raw: qr = 3
        else: qr = 2
        is_proj = 0 if (field(txt, "project") or field(txt, "parent") or "[프로젝트]" in txt or "-PJ" in f.name) else 1
        return (pr, qr, is_proj, mt)
    cands.sort(key=dyn_key)
    top_n = JIT_PREWORK_TOP_N if jit_on else FRONT_N
    return cands[:top_n]


def _wait_pool():
    pool = []
    for f in sorted(WAIT.glob("*.md"), key=lambda x: x.stat().st_mtime):
        t = f.read_text(encoding="utf-8", errors="ignore")
        pid = tid(f.name)
        if not pid or field(t, "prework") or field(t, "wait_human") == "yes":
            continue
        if (field(t, "ready") == "false" and not _ready_false_orphan(t)) or "status: 보류" in t:
            continue
        pool.append((f, t, pid))
    return pool


def support_jobs(team, loop, count):
    """빈 슬롯을 지원 업무 순서대로 채운다. 같은 (팀,종류,대상)은 한 번만."""
    if count <= 0:
        return []
    order = SUPPORT_ORDER[team]
    start = loop["support_cursor"].get(team, 0)
    kinds = [order[(start + i) % len(order)] for i in range(len(order))]
    pool = _wait_pool()
    jobs, used = [], set()
    for kind in kinds:
        if len(jobs) >= count:
            break
        cand = None
        if kind == "제안함 분류":
            prop = Q / "제안함"
            files = sorted(prop.glob("*.md"), key=lambda x: x.stat().st_mtime) if prop.exists() else []
            for f in files:
                t = f.read_text(encoding="utf-8", errors="ignore")
                pid = tid(f.name) or f.stem[:40]
                if f"{team}:{kind}:{pid}" not in loop["support_done"]:
                    cand = (f, t, pid); break
        elif kind in ("관계망 정리", "고립 파일 분류"):
            pid = "relation-graph"
            if f"{team}:{kind}:{pid}" not in loop["support_done"]:
                rep = Q.parent / "2026-12-17_관계망_활용_보고서.md"
                body = rep.read_text(encoding="utf-8", errors="ignore")[:4000] if rep.exists() else ""
                if body:
                    cand = (rep, body, pid)
        else:
            for f, t, pid in pool:
                if f"{team}:{kind}:{pid}" not in loop["support_done"]:
                    cand = (f, t, pid); break
        if cand:
            f, t, pid = cand
            used.add(pid)
            jobs.append({"kind": kind, "file": f, "body": t, "pid": pid,
                         "title": field(t, "title") or f.name})
    if jobs:
        loop["support_cursor"][team] = (start + len(jobs)) % len(order)
    if len(jobs) < count:
        # 일이 없으면 새 선작업 후보를 찾는다 (30분에 한 번까지).
        last = _parse_iso(loop.get("last_candidate_scan") or "")
        if not last or (now() - last).total_seconds() >= CANDIDATE_SCAN_MIN * 60:
            lines = []
            for f in sorted(WAIT.glob("*.md"), key=lambda x: x.stat().st_mtime)[:80]:
                t = f.read_text(encoding="utf-8", errors="ignore")
                pid = tid(f.name)
                if pid and f"free_prework_{team}:" not in t:
                    lines.append(f"- {pid} {field(t,'title') or f.name} ready={field(t,'ready')}")
            if lines:
                jobs.append({"kind": "새 선작업 후보 찾기", "file": WAIT,
                             "body": "\n".join(lines[:60]), "pid": "candidate-scan",
                             "title": "새 선작업 후보 찾기"})
                loop["last_candidate_scan"] = now().isoformat(timespec="seconds")
    return jobs[:count]


def attach_support(team, job, r):
    cfg = TEAMS[team]
    block = (f"\n\n## 지원 결과 — {cfg['label']} · {job['kind']} · {job['pid']} "
             f"({now().strftime('%Y-%m-%d %H:%M')} KST)\n"
             f"> 지원 보조 결과예요. 본티켓 선점·완료 판단·코드·화면 수정·삭제는 하지 않았고, 검수는 총괄팀·큐잉이 합니다.\n\n"
             f"{r['text']}\n")
    with SUPPORT_LOG().open("a", encoding="utf-8") as fh:
        fh.write(block)
    survey_record(cfg['label'], job.get('pid','support'), job.get('title', job.get('kind','')), r.get('text',''), job.get('kind','지원'))


def max_tokens_for(team, task_kind=None):
    cfg = TEAMS[team]
    if team == "nvidia_team" and task_kind in LONG_SUPPORT_KINDS:
        return cfg["long_max_tokens"]
    return cfg["max_tokens"]


# --- 조사지도 연동 (2026-12-17, 대표 티켓 261217-DB19) ---
SURVEY_DIR = Q.parent / "조사지도"
try:
    sys.path.insert(0, str(HOME / ".hermes/scripts"))
    import research_db as _research_db
except Exception:
    _research_db = None

def survey_lookup_block(title, body, pid=None):
    """선작업 전에 조사지도·조사DB를 먼저 조회해 기확인 사실 블록을 만든다."""
    hits = []
    seen = set()
    query_txt = f"{title}\n{(body or '')[:1500]}"
    if _research_db is not None:
        con = None
        try:
            con = _research_db.connect()
            for c in _research_db.lookup_for_text(con, "prework", query_txt, ticket_id=pid, days=7):
                k = c.get("key", "")
                if k and k not in seen:
                    seen.add(k)
                    hits.append(f"- {c.get('claim', '')[:220]} ({k})")
        except Exception:
            pass
        finally:
            if con is not None:
                try: con.close()
                except Exception: pass
        try:
            for h in _research_db.search_survey_map(query_txt, limit=3):
                k = f"조사지도/{h.get('file', '')}"
                if k not in seen:
                    seen.add(k)
                    hits.append(f"- {h.get('summary','')[:220]} ({k})")
        except Exception:
            pass
    if not hits:
        return "조사지도 먼저 조회: 기확인 기록 없음. 새 조사 결과는 핵심 사실로 남기세요.\n"
    lines = ["조사지도 먼저 조회: 아래 기확인 사실을 근거로 쓰고 중복 조사하지 마세요."] + hits[:4]
    return "\n".join(lines) + "\n"

# --- 지식 그물망 연동 (261219-889, pickle_2) ---
# zero_routines r26 이 만든 dependency_mesh.json 에서 [관련 조사지도 + 영향 파일 + 최근 교훈]을
# 0원으로 즉시 뽑아 선작업·지원 프롬프트 앞에 붙인다. 파일 없으면 아무것도 붙이지 않는다.
MESH_STATE = STATE / "dependency_mesh.json"


def _mesh_load():
    try:
        return json.loads(MESH_STATE.read_text(encoding="utf-8"))
    except Exception:
        return None


def mesh_lookup_block(title, body, pid=None):
    """지식 그물망에서 관련 조사지도·영향 파일·최근 교훈을 0원 주입한다."""
    m = _mesh_load()
    if not m:
        return ""
    text = "%s\n%s" % (title or "", (body or "")[:2000])
    files = m.get("files") or {}
    hits = []
    for key, node in files.items():
        base = key.split("/")[-1]
        if key in text or (len(base) > 4 and base in text):
            hits.append((node.get("score") or 0, key, node))
    if not hits:
        return ""
    hits.sort(key=lambda x: -x[0])
    maps, affected, lessons, tickets = [], [], [], []
    for _score, key, node in hits[:4]:
        maps.extend(node.get("maps") or [])
        affected.extend(node.get("affected") or [])
        lessons.extend(node.get("lessons") or [])
        tickets.extend(node.get("active_tickets") or [])
    def _uniq(xs, n):
        out = []
        for x in xs:
            if x and x not in out:
                out.append(x)
        return out[:n]
    maps, affected, lessons, tickets = _uniq(maps, 4), _uniq(affected, 6), _uniq(lessons, 3), _uniq(tickets, 4)
    lines = ["지식 그물망(0원 즉시 주입): 아래 기존 지식·영향 범위를 먼저 활용하고 같은 조사를 반복하지 마세요."]
    if maps:
        lines.append("- 관련 조사지도: " + " · ".join("[[" + str(x)[:-3] + "]]" if str(x).endswith(".md") else "[[" + str(x) + "]]" for x in maps))
    if affected:
        lines.append("- 영향 파일: " + ", ".join(str(x) for x in affected))
    if lessons:
        lines.append("- 최근 교훈: " + " / ".join(str(x)[:140] for x in lessons))
    if tickets:
        lines.append("- 관련 활성 티켓: " + ", ".join(str(x) for x in tickets))
    return "\n".join(lines) + "\n"


def survey_record(tool_label, pid, title, text, kind="선작업"):
    """보조도구·무료팀 결과를 핵심 사실 3줄로 조사지도에 적재한다. 중복은 건너뛴다."""
    try:
        SURVEY_DIR.mkdir(parents=True, exist_ok=True)
        out = SURVEY_DIR / f"보조도구_자동적재_{now().strftime('%Y-%m-%d')}.md"
        existing = out.read_text(encoding="utf-8", errors="ignore") if out.exists() else ""
        marker = f"### [{pid}] {tool_label} · {kind}"
        if marker in existing:
            return "dup"
        clean = _research_db._clean if _research_db is not None else (lambda s: s)
        facts = [clean(x.strip(" -·")) for x in (text or "").splitlines() if x.strip()]
        facts = [f for f in facts if f][:3] or ["결과 없음"]
        block = (f"{marker}\n"
                 f"- 결론: {' / '.join(facts)[:300]}\n"
                 f"- 대상·증거: {clean(str(title))[:160]} · 티켓 {pid}\n"
                 f"- 확인: {now().strftime('%Y-%m-%d %H:%M')} · 도구 {tool_label} · {kind}\n\n")
        with out.open("a", encoding="utf-8") as fh:
            if not existing:
                fh.write(f"# 보조도구 핵심 사실 자동 적재 ({now().strftime('%Y-%m-%d')})\n\n")
            fh.write(block)
        if _research_db is not None:
            con = None
            try:
                con = _research_db.connect()
                _research_db.record_survey_ingest(
                    con, tool_label, pid, title, facts,
                    source=str(out), evidence_path=str(out),
                )
            except Exception:
                pass
            finally:
                if con is not None:
                    try: con.close()
                    except Exception: pass
            try: _research_db.sync_survey_index()
            except Exception: pass
        return "saved"
    except Exception:
        return "error"


def _prompt_for_base(team, pid, title, body, task_kind=None):
    if task_kind and task_kind != "선작업":
        guide = {
            "자료수집": "필요한 출처와 확인할 자료 목록을 근거와 '미확인'으로 나눠 적으세요. 없는 출처를 만들지 마세요.",
            "문서정리": "핵심만 표나 목록으로 정리하고 중복·낡은 내용을 표시하세요.",
            "사실확인": "주장마다 근거 있음/없음을 나누고, 모르는 것은 '미확인'으로 적으세요.",
            "검수보조": "어긋난 곳과 빠진 증거만 찾으세요. 완료 여부는 판단하지 마세요.",
            "요약": "두 줄 이내로 요약하세요.",
            "분류": "종류 하나와 이유 한 줄만 적으세요.",
            "초안": "짧은 초안을 쓰고 확정 표현은 피하세요.",
            "관계망 정리": "연결이 많은 핵심과 고립된 것을 나눠 다음 조치를 제안하세요.",
            "고립 파일 분류": "고립 파일을 종류별로 나누고 지우지 말고 보관·연결 후보만 표시하세요.",
            "제안함 분류": "제안을 채택 후보/보류/중복으로 나누고 이유를 한 줄씩 적으세요. 삭제하지 마세요.",
            "새 선작업 후보 찾기": "선작업을 붙이면 도움 될 후보를 우선순위 순으로 고르고 이유를 한 줄씩 적으세요.",
        }.get(task_kind, "근거와 '미확인'을 나눠 적으세요.")
        return (f"다음 지원 업무({task_kind})만 하세요. {guide} "
                f"본티켓 선점·완료 판단·코드·화면 수정·삭제 금지.\n"
                f"대상 {pid}: {title}\n{body[:4000]}")
    if team == "nvidia_team" and task_kind in LONG_SUPPORT_KINDS:
        return (f"다음 지원 업무({task_kind})만 하세요. 코드 수정·삭제·완료 판단 금지. "
                f"근거와 '미확인'을 나눠 적고, 모르는 사실은 만들지 마세요.\n"
                f"티켓 {pid}: {title}\n{body[:4000]}")
    head = body[:1500]
    if team == "nvidia_team":
        return (f"다음 티켓의 실행 전 선작업만 하세요. 코드 수정·삭제·완료 판단 금지. "
                f"확인할 파일 자리, 겹침, 주의점, 모르는 것은 '미확인'으로 5줄 이내로 적으세요.\n"
                f"티켓 {pid}: {title}\n{head}")
    return (f"다음 티켓을 한 줄 요약하고 종류(조사/문서/코드/화면/기타) 하나만 고르세요. "
            f"두 줄 이내.\n티켓 {pid}: {title}\n{head[:600]}")


def prompt_for(team, pid, title, body, task_kind=None):
    return (mesh_lookup_block(title, body, pid=pid) + survey_lookup_block(title, body, pid=pid)
            + _prompt_for_base(team, pid, title, body, task_kind))

def build_lite_prompt(team, pid, title, body, task_kind=None, cap=LITE_PROMPT_CAP):
    """네모트론용 가벼운 프롬프트. 전체 길이를 1,600자 이하로 캡한다."""
    cap = max(200, min(int(cap or LITE_PROMPT_CAP), LITE_PROMPT_CAP))
    base = _prompt_for_base(team, pid, title, body, task_kind)
    try:
        extra = mesh_lookup_block(title, body, pid=pid) + survey_lookup_block(title, body, pid=pid)
    except Exception:
        extra = ""
    if extra:
        extra = extra[:400]
        return (extra + base[:cap - len(extra)])[:cap]
    return base[:cap]


def parse_nemotron_reply(data):
    """방탄 파서. 빈 content는 절대 ok가 아니고, 추론만 남은 빈 응답은 length_cut이다."""
    choice, msg = {}, {}
    if isinstance(data, dict):
        if isinstance(data.get("choices"), list) and data["choices"]:
            choice = data["choices"][0] or {}
        elif "message" in data or "finish_reason" in data:
            choice = data
        else:
            msg = data
        if choice:
            msg = choice.get("message") or {}
    elif isinstance(data, str):
        msg = {"content": data}
    content = msg.get("content") if isinstance(msg, dict) else ""
    if isinstance(content, list):
        content = "".join(str(x.get("text", "")) if isinstance(x, dict) else str(x) for x in content)
    text = content.strip() if isinstance(content, str) else ""
    reasoning = msg.get("reasoning_content") if isinstance(msg, dict) else None
    if not text:
        if reasoning or (isinstance(choice, dict) and choice.get("finish_reason") == "length"):
            return {"ok": False, "text": "", "error": "length_cut", "data": None}
        return {"ok": False, "text": "", "error": "empty", "data": None}
    parsed = None
    s, e = text.find("{"), text.rfind("}")
    if 0 <= s < e:
        try:
            parsed = json.loads(text[s:e + 1])
        except Exception:
            parsed = None
    return {"ok": True, "text": text, "error": "", "data": parsed}


def call_lane(team, idx, key, pid, title, body, task_kind=None):
    cfg = TEAMS[team]
    if team == "openrouter_team" and not str(cfg.get("model", "")).endswith(":free"):
        return {"team": team, "lane": idx, "pid": pid, "ok": False,
                "status": 403, "sec": 0.0, "text": ""}
    mt = max_tokens_for(team, task_kind)
    prompt = (build_lite_prompt(team, pid, title, body, task_kind) if NEMO_SAFE_PARSE_V1
              else prompt_for(team, pid, title, body, task_kind))
    t0 = time.time()
    # 261225: 503 잦은 NVIDIA 단독 1순위 → 무료 라운드로빈 우선, 실패 시 기존 NVIDIA 직접 호출로 폴백
    # 261228-ZERO-TOKEN-ALL-PICKLES: openrouter_team 도 같은 주력(Cloudflare·NVIDIA) 라운드로빈을 먼저 탄다.
    #   죽은 openrouter 직접 호출은 기본에서 제거(재호출 0건). 1초 롤백: FREE_PREWORK_CFNV_V1=0.
    _cfnv_all = os.environ.get("FREE_PREWORK_CFNV_V1", "1").strip() != "0"
    if os.environ.get("FREE_PREWORK_RR_V1", "1") != "0" and (team == "nvidia_team" or _cfnv_all):
        try:
            import free_llm_helper as _flh
            _rr = _flh.free_round_robin(prompt, max_tokens=mt, timeout=20, agent="free_team_prework", max_tries=2,
                ticket_id=pid if os.getenv("V02_USAGE_CONTEXT","1") != "0" else None)
            if _rr and _rr.strip():
                return {"team": team, "lane": idx, "pid": pid, "ok": True, "status": 200,
                        "sec": round(time.time() - t0, 2), "max_tokens": mt, "error": "",
                        "task_kind": task_kind, "text": _rr.strip()[:4000], "via": "free_round_robin"}
        except Exception:
            pass
    # 261226-P1-LLM-PROXY-UNIFY-4: 외부 LLM API 직통 호출 폐지 → free_llm_helper 단일 경유
    #   서킷브레이커·실패 레인 격리·모델 격리를 helper 와 공유한다(직통 url 호출 0건).
    _eid = cfg.get("endpoint") or ("nvidia" if team == "nvidia_team" else "openrouter")
    _mdl = cfg["model"]
    if team != "nvidia_team" and _cfnv_all:
        _eid, _mdl = "gemini", "gemini-3.5-flash-lite"
    for attempt in range(2):
        try:
            import free_llm_helper as _flh
            _res = _flh._call_endpoint(
                _eid, [{"role": "user", "content": prompt}], model=_mdl,
                max_tokens=mt, timeout=60, temperature=0.2,
                **({"agent":"free_team_prework","ticket_id":pid} if os.getenv("V02_USAGE_CONTEXT","1") != "0" else {}))
        except Exception:
            _res = {"ok": False, "text": "", "status": 0, "error": "free_llm_helper_exc"}
        if not _res.get("ok"):
            try:
                _st = int(_res.get("status") or 0)
            except (TypeError, ValueError):
                _st = 0
            return {"team": team, "lane": idx, "pid": pid, "ok": False,
                    "status": _st, "sec": round(time.time() - t0, 2), "text": ""}
        data = {"choices": [{"message": {"content": _res.get("text") or ""}}]}
        if NEMO_SAFE_PARSE_V1:
            parsed = parse_nemotron_reply(data)
            text, parse_error = parsed["text"], parsed["error"]
            length_cut = parse_error == "length_cut"
        else:
            choice = (data.get("choices") or [{}])[0] or {}
            msg = choice.get("message") or {}
            text = msg.get("content") or ""
            length_cut = False
            parse_error = "" if text.strip() else "empty"
        # 빈 응답은 ok 금지. 길이 초과면 max_tokens=3500으로 1회만 재시도한다.
        if length_cut and attempt == 0 and mt < NEMO_RETRY_MAX_TOKENS:
            mt = NEMO_RETRY_MAX_TOKENS
            continue
        cap = 4000 if mt > NVIDIA_SHORT_MAX_TOKENS else 1200
        return {"team": team, "lane": idx, "pid": pid, "ok": bool(text.strip()),
                "status": 200, "sec": round(time.time() - t0, 2), "max_tokens": mt,
                "error": parse_error,
                "task_kind": task_kind, "text": text.strip()[:cap]}


def record_health(h, r):
    st = lane_state(h, r["team"], r["lane"])
    total = st["ok"] + st["fail"]
    st["avg_sec"] = round((st["avg_sec"] * total + r["sec"]) / (total + 1), 2)
    st["last"] = now().isoformat(timespec="seconds")
    rec = st.get("recent") or []
    rec.append(1 if r["ok"] else 0)
    st["recent"] = rec[-LANE_WIN:]
    rest = 0
    if r["status"] == 429:
        st["rate_limited"] += 1; st["fail"] += 1; rest = REST_429_MIN
    elif r["ok"]:
        st["ok"] += 1
        if r["sec"] > SLOW_SEC:
            rest = REST_SLOW_MIN
    elif r.get("error") in ("length", "length_cut"):
        # 261220-990: 길이 초과는 길(키) 잘못이 아니라 한도 문제라 쉬게 하지 않는다.
        st["fail"] += 1; st["length_cut"] = st.get("length_cut", 0) + 1; rest = 0
    else:
        st["fail"] += 1; rest = REST_FAIL_MIN
    if rest:
        st["rest_until"] = (now() + datetime.timedelta(minutes=rest)).isoformat(timespec="seconds")
    rec = st.get("recent") or []
    if (not r["ok"]) and len(rec) >= LANE_QUAR_MIN and (sum(rec) / len(rec)) < LANE_MIN_OK_RATE:
        st["rest_until"] = (now() + datetime.timedelta(minutes=LANE_QUAR_MINUTES)).isoformat(timespec="seconds")
        st["quarantined_at"] = now().isoformat(timespec="seconds")


def attach(team, f, pid, r):
    cfg = TEAMS[team]
    block = (f"\n\n## 선작업 결과 — {cfg['label']} ({now().strftime('%Y-%m-%d %H:%M')} KST)\n"
             f"free_prework_{team}: 1\n"
             f"> 선작업 보조 결과예요. 본티켓 선점·완료 판단은 하지 않았고, 검수는 총괄팀·큐잉이 합니다.\n\n"
             f"{r['text']}\n")
    if not f.exists():  # 261213-1057: 완료·이동 뒤 옛 대기 경로에 유령 파일 재생성 금지
        return
    with f.open("a", encoding="utf-8") as fh:
        fh.write(block)
    survey_record(cfg['label'], pid, f.name, r.get('text',''), "선작업")


def update_status(team, concurrency, note):
    p = HOME / ".hermes/worker_status" / f"{team}.json"
    try:
        s = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        s = {"worker": team, "display_name": TEAMS[team]["label"], "team_size": TEAMS[team]["size"]}
    s.update({"status": "idle", "ticket": None, "concurrency": concurrency,
              "role": "선작업·지원 보조만 (쉬지 않는 루프)", "source": "free-team-prework",
              "restrictions": ["본티켓 선점 금지", "완료 판단 금지", "코드·화면 수정 금지", "삭제 금지"],
              "note": note, "updated_at": now().isoformat(timespec="seconds"),
              "last_seen": now().isoformat(timespec="seconds")})
    p.write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")



# === [RULE_PREWORK_V1] 소형·단순 티켓 규칙 기반 0원 선작업 (kr3 2026-12-22, LLM 호출 생략) ===
RULE_PREWORK_V1 = os.environ.get("RULE_PREWORK_V1", "1") not in ("0", "false", "False", "off", "")


def _rule_prework_text(t):
    """size: 작음 + 사실 카드에 확인된 파일이 있으면 LLM 없이 로컬 템플릿을 돌려준다. 아니면 ''."""
    if not RULE_PREWORK_V1:
        return ""
    sz = (field(t, "size") or field(t, "규모") or "").strip()
    if sz not in ("작음", "소형", "작은"):
        return ""
    if "## 🧾 지원팀 사실 카드" not in t:
        return ""
    card = t.split("## 🧾 지원팀 사실 카드", 1)[1][:4000]
    if "### 확인한 것" not in card:
        return ""
    conf = card.split("### 확인한 것", 1)[1].split("###", 1)[0]
    # Confirm each file in its own fact-card evidence row; mixed or unknown
    # rows must use ordinary prework, never the zero-token shortcut.
    files = []
    for line in conf.splitlines():
        mentioned = re.findall(r"`([\w\-./]+\.(?:py|js|html))`", line)
        if not mentioned:
            continue
        confirmed = re.fullmatch(r"\s*[-*]\s+`([\w\-./]+\.(?:py|js|html))`\s+있음(?:\s*·[^\n]*|\s*)", line)
        if not confirmed or len(mentioned) != 1:
            return ""
        if confirmed.group(1) not in files:
            files.append(confirmed.group(1))
    if not files:
        return ""
    verify_hint = ("수정 후 `python3 -m py_compile` 확인." if all(f.endswith(".py") for f in files)
                   else "수정 후 티켓의 대상 확장자별 기존 검증 명령으로 확인.")
    return ("규칙 기반 0원 선작업(LLM 미호출): 대상 파일 " + ", ".join("`%s`" % f for f in files[:3]) +
            " — 사실 카드 '확인한 것' 칸 근거. 수정 전 `.bak_YYYYMMDD` 백업, " + verify_hint)
# === /RULE_PREWORK_V1 ===

def run_team(team, keys, h, limit=None, dry=False, loop=None):
    cfg = TEAMS[team]
    if loop is None:
        loop = load_loop()
    available = {i + 1 for i, name in enumerate(cfg["key_names"]) if keys.get(name)}
    cands = front_tickets(team, loop)
    # [RULE_PREWORK_V1] 소형·단순 티켓은 LLM 대신 규칙 템플릿을 붙인다(0토큰)
    if not dry and RULE_PREWORK_V1:
        _keep = []
        for _c in cands:
            _txt = _rule_prework_text(_c[3])
            if _txt and _c[2].parent.name == "대기" and _c[2].exists():
                attach(team, _c[2], _c[4], {"text": _txt})
                loop.setdefault("rule_prework", {})["%s:%s" % (team, _c[4])] = now().isoformat(timespec="seconds")
            else:
                _keep.append(_c)
        cands = _keep
    late_waiting=0
    for pr,mt,f,t,pid in cands:
        seen=_parse_iso(loop["candidates"].get(f"{team}:{pid}",{}).get("first_seen",""))
        if seen and (now()-seen).total_seconds()/60 > LATE_WAIT_MIN:
            late_waiting+=1
    if team == "nvidia_team":
        conc = NVIDIA_BURST if (len(cands) >= BURST_EARLY_AT or late_waiting>0) else NVIDIA_CONCURRENCY
    else:
        conc = OPENROUTER_CONCURRENCY
    today = now().strftime("%Y-%m-%d")
    done_today = h.setdefault("daily", {}).setdefault(today, {}).get(team, 0)
    # 하루 상한은 선작업+지원 합산으로 그대로 지킨다.
    conc = min(conc, len(available), max(0, DAILY_ATTACH_CAP[team] - done_today))
    if conc <= 0 and done_today >= DAILY_ATTACH_CAP[team]:
        # 상한이 차면 후보 점유를 풀어 다른 팀이 가져가게 한다 (2026-12-17 지우님 지시)
        for pr, mt, f, t, pid in cands:
            loop["candidates"].pop(f"{team}:{pid}", None)
    if limit is not None:
        conc = min(conc, limit)
    pre_n = min(conc, len(cands))
    # 쉬지 않는 루프: 선작업으로 못 채운 슬롯은 지원 업무로 채운다.
    s_jobs = support_jobs(team, loop, conc - pre_n)
    total_jobs = pre_n + len(s_jobs)
    lanes, skipped = pick_lanes(h, team, total_jobs, available)
    # 쉬는 길 때문에 자리가 줄면 선작업부터 우선한다.
    pre_n = min(pre_n, len(lanes))
    s_jobs = s_jobs[:max(0, len(lanes) - pre_n)]
    base = {"team": team, "candidates": len(cands), "concurrency": conc,
            "lanes": lanes, "skipped_rest": skipped, "late_waiting": late_waiting,
            "support_planned": [j["kind"] for j in s_jobs],
            "daily_done": done_today, "daily_cap": DAILY_ATTACH_CAP[team]}
    if dry or not lanes:
        return {**base, "ok": 0, "attached": 0, "attempted": 0, "attach_ratio": None,
                "support_attempted": 0, "support_ok": 0, "rate_limited": 0, "results": []}
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(lanes)) as ex:
        futs = {}
        for idx, (pr, mt, f, t, pid) in zip(lanes[:pre_n], cands):
            title = field(t, "title") or f.name
            fut = ex.submit(call_lane, team, idx, keys[cfg["key_names"][idx - 1]], pid, title, t)
            futs[fut] = ("prework", f, None)
        for idx, job in zip(lanes[pre_n:], s_jobs):
            fut = ex.submit(call_lane, team, idx, keys[cfg["key_names"][idx - 1]],
                            job["pid"], job["title"], job["body"], job["kind"])
            futs[fut] = ("support", job["file"], job)
        for fut in concurrent.futures.as_completed(futs):
            r = fut.result()
            record_health(h, r)
            mode, f, job = futs[fut]
            r["mode"] = mode
            if mode == "prework":
                if r["ok"] and f.parent.name == "대기" and f.exists():
                    attach(team, f, r["pid"], r)
                    r["attached"] = True
                    seen=_parse_iso(loop["candidates"].get(f"{team}:{r['pid']}",{}).get("first_seen",""))
                    lat=round((now()-seen).total_seconds(),1) if seen else None
                    loop["attached"][f"{team}:{r['pid']}"]={"at":now().isoformat(timespec="seconds"),"attach_latency_sec":lat,"late":bool(lat and lat>LATE_WAIT_MIN*60)}
                elif r["ok"]:
                    r["late_started"] = True
            else:
                r["kind"] = job["kind"]
                loop["support_totals"]["attempted"] += 1
                if r["ok"]:
                    attach_support(team, job, r)
                    r["support_ok"] = True
                    loop["support_done"][f"{team}:{job['kind']}:{job['pid']}"] = now().isoformat(timespec="seconds")
                    loop["support_totals"]["ok"] += 1
                    bk = loop["support_totals"]["by_kind"]
                    bk[job["kind"]] = bk.get(job["kind"], 0) + 1
            results.append(r)
    ok = sum(1 for r in results if r["ok"])
    attached_n = sum(1 for r in results if r.get("attached"))
    support_ok = sum(1 for r in results if r.get("support_ok"))
    day = h.setdefault("daily", {}).setdefault(now().strftime("%Y-%m-%d"), {})
    day[team] = day.get(team, 0) + attached_n + support_ok
    attempted=len(results)
    pre_attempted = sum(1 for r in results if r["mode"] == "prework")
    return {**base, "ok": ok, "attached": attached_n, "attempted": attempted,
            "attach_ratio": round(attached_n/pre_attempted,3) if pre_attempted else None,
            "late_started": sum(1 for r in results if r.get("late_started")),
            "support_attempted": sum(1 for r in results if r["mode"] == "support"),
            "support_ok": support_ok,
            "support_kinds": [r.get("kind") for r in results if r["mode"] == "support"],
            "avg_sec": round(sum(r["sec"] for r in results)/attempted,2) if attempted else None,
            "rate_limited": sum(1 for r in results if r["status"] == 429),
            "results": [{k: r.get(k) for k in ("lane", "pid", "ok", "status", "sec", "mode", "kind")} for r in results]}

def main():
    _args = sys.argv[1:]
    _usage = "사용법: free_team_prework.py [--dry-run]  (무인자=무료팀 선작업 실행)"
    if _args in (["-h"], ["--help"]):
        print(_usage); return 0
    if _args not in ([], ["--dry-run"]):
        print(_usage, file=sys.stderr); return 2
    dry = _args == ["--dry-run"]
    limit_n = int(os.environ["FREE_TEAM_LIMIT_NVIDIA"]) if os.environ.get("FREE_TEAM_LIMIT_NVIDIA") else None
    limit_o = int(os.environ["FREE_TEAM_LIMIT_OPENROUTER"]) if os.environ.get("FREE_TEAM_LIMIT_OPENROUTER") else None
    keys, h, loop = load_env_keys(), load_health(), load_loop()
    new_late = scan_started(loop)
    try:
        import load_gate as _lg_ftp
        _cur_load5 = float(_lg_ftp.check(persist=False).get("load1") or 0.0)
    except Exception:
        _cur_load5 = 0.0
    if _cur_load5 > LOAD_MAX and not dry:  # 261227 load_gate 정본
        # 부하가 높아도 늦음 숫자는 남긴다. 호출만 쉬고 다음 주기에 앞줄부터 붙인다.
        cands_n = front_tickets("nvidia_team", loop)
        rec={"at":now().isoformat(timespec="seconds"),"skipped_load":round(_cur_load5,2),
             "candidates_nvidia":len(cands_n),"new_late_missed":new_late, **loop_summary(loop)}
        with METRICS_F.open("a",encoding="utf-8") as fh: fh.write(json.dumps(rec,ensure_ascii=False)+"\n")
        save_loop(loop)
        print(f"free-team-skip: load5 {_cur_load5:.2f} > {LOAD_MAX} 후보 {len(cands_n)} 늦음신규 {new_late}")
        print(json.dumps(rec,ensure_ascii=False))
        return 0
    out = [run_team("nvidia_team", keys, h, limit_n, dry, loop),
           run_team("openrouter_team", keys, h, limit_o, dry, loop)]
    if not dry:
        save_health(h)
        loop["totals"]["runs"]+=1
        for r in out:
            loop["totals"]["attempted"]+=r.get("attempted",0)
            loop["totals"]["attached"]+=r.get("attached",0)
            loop["totals"]["rate_limited"]+=r.get("rate_limited",0)
        rec={"at":now().isoformat(timespec="seconds"),"load":round(_cur_load5,2),
             "new_late_missed":new_late,"teams":[{k:v for k,v in r.items() if k!="results"} for r in out],
             **loop_summary(loop)}
        with METRICS_F.open("a",encoding="utf-8") as fh: fh.write(json.dumps(rec,ensure_ascii=False)+"\n")
        save_loop(loop)
        print("free-loop "+json.dumps(rec,ensure_ascii=False))
        update_status("nvidia_team", NVIDIA_CONCURRENCY,
                      f"평소 동시 {NVIDIA_CONCURRENCY}개·쌓일 때 {NVIDIA_BURST}개, 최근 붙음 {out[0]['attached']} 지원 {out[0].get('support_ok',0)}")
        update_status("openrouter_team", OPENROUTER_CONCURRENCY,
                      f"보조 동시 {OPENROUTER_CONCURRENCY}개 이하·짧은 일만, 최근 붙음 {out[1]['attached']} 지원 {out[1].get('support_ok',0)}")
    for r in out:
        print("free-team {team}: 후보 {candidates} 동시 {concurrency} 길 {lanes} "
              "성공 {ok} 붙음 {attached} 지원 {support_ok}/{support_attempted} {support_planned} "
              "한도 {rate_limited} 쉼건너뜀 {skipped_rest}".format(**r))
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

