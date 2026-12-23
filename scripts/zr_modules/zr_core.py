"""Shared imports, constants, and helpers for zero_routines (ZR_4SPLIT_V1)."""
import pathlib


"""zero_routines.py — 5분야 10종 0원 자동 루틴 러너 (261218-42).

토큰 0원. LLM 안 부른다. 새 타이머·서비스도 만들지 않는다 —
queue_auto_triage.py --routines 로 부르거나 손으로 한 번 돌린다.

기본은 미리보기(--apply 없으면 아무것도 바꾸지 않는다). 각 루틴은 이미 있는
0원 스크립트를 '부르는' 것이 원칙이고, 없던 검사만 여기서 직접 한다.

분야·10종
 1 큐·일꾼  (1) 유령/멈춤 일꾼 회수 점검   (2) 선행 완료 후속 자동 승격 (hold_unblock)
 2 앱        (3) 4대 앱 HTTP/API 0원 건강검진  (4) MuseWave 재생불가 곡 교체 후보 (zero_music_match)
 3 문서·색인 (5) .bak_*·미진행 서류 아카이브 후보  (6) 조사지도 INDEX·Meilisearch 동기화 (meili_sync)
 4 서버·NAS  (7) 폭주 고아 프로세스 컷 점검  (8) /dev/shm 캐시 유지 (shm_index_sync) · 코어 잠금 재잠금 (core_lock due)
 5 생활·돈   (9) 만료·실손·DIA 변화 사전 추출  (10) 교번앱 2호선 시각표 캐시 일일 갱신 (shift_line2_sync) · (11) 공부앱 오늘의 10문제 생성 (study_weak_plan today10)

쓰기: python3 zero_routines.py            # 미리보기(읽기만)
      python3 zero_routines.py --apply    # 안전한 것만 실제 적용
      python3 zero_routines.py --json

알림 시험(실제 폰 발송 없이): --notify-cmd=echo 또는 환경변수 ZERO_ROUTINES_NOTIFY_CMD=echo
      python3 zero_routines.py --only=r15 --apply --notify-cmd=echo
결과 상태: ~/.hermes/state/zero_routines.json (마지막 실행)
"""


import json


import pathlib


import os


import re


import subprocess


import sys


import time


import urllib.request


from datetime import datetime, date


SCRIPTS = "/home/fred9303/.hermes/scripts"


PY = "/usr/bin/python3"


STATE = "/home/fred9303/.hermes/state/zero_routines.json"


DASH = "/home/fred9303/.hermes/services/runtime/dashboard"


QROOT = "/home/fred9303/.hermes/local_queue/백로그_큐"


SHM_CACHE = "/dev/shm/n100_cache"


def _run(cmd, timeout=60):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        out = (p.stdout or "") + (p.stderr or "")
        return p.returncode, out.strip()
    except Exception as e:
        return -1, "%s: %s" % (type(e).__name__, str(e)[:120])


CORE31_ERR_LOG = "/home/fred9303/.hermes/state/core31_err.jsonl"


def log_structured_error(error_code, module, detail="", exc=None, log_path=None):
    """261223-CORE-031: 침묵 예외(except: pass) 대체용 1줄 JSONL 구조화 에러 로그.

    CORE31_V1=0 이면 즉시 비활성화(롤백). 비밀값은 기록하지 않는다.
    """
    if os.getenv("CORE31_V1", "1") == "0":
        return False
    p = pathlib.Path(log_path or CORE31_ERR_LOG)
    msg = str(detail or "")
    if exc is not None:
        emsg = "%s: %s" % (type(exc).__name__, str(exc))
        msg = ("%s | %s" % (msg, emsg)).strip(" |") if msg else emsg
    rec = {
        "ts": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "error_code": str(error_code or "ERR_UNKNOWN")[:48],
        "module": str(module or "zr")[:32],
        "detail": msg[:300],
    }
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.exists() and p.stat().st_size > 2 * 1024 * 1024:
            rot = p.with_suffix(".jsonl.1")
            os.replace(str(p), str(rot))
        with open(str(p), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return True
    except OSError as _log_exc:
        sys.stderr.write("core31_err_log_fail: %s\n" % type(_log_exc).__name__)
        return False


def scan_silent_excepts(py_dir=None):
    """261223-CORE-031: zr_modules 내 except: pass AST 전수 스캔."""
    import ast as _ast
    d = pathlib.Path(py_dir or (pathlib.Path(__file__).resolve().parent))
    by_file = {}
    total = 0
    for f in sorted(d.glob("zr_*.py")):
        hits = []
        try:
            tree = _ast.parse(f.read_text(encoding="utf-8", errors="ignore"))
            for node in _ast.walk(tree):
                if isinstance(node, _ast.ExceptHandler):
                    if len(node.body) == 1 and isinstance(node.body[0], _ast.Pass):
                        hits.append(node.lineno)
        except (OSError, SyntaxError) as _scan_exc:
            log_structured_error("AST_SCAN_ERR", "zr_core", f.name, exc=_scan_exc)
        ro = (os.stat(str(f)).st_mode & 0o222) == 0
        by_file[f.name] = {"count": len(hits), "read_only": ro, "lines": sorted(hits)[:20]}
        total += len(hits)
    return {"total": total, "by_file": by_file}


REAL_NOTIFY = ("n100-notify", "/home/fred9303/.hermes/bin/n100-notify",
               "/usr/local/bin/n100-notify")


def _notify_cmd():
    """알림 발송 명령. --notify-cmd=... 또는 ZERO_ROUTINES_NOTIFY_CMD 로 갈아 끼운다.

    시험(--notify-cmd=echo)일 때는 실제 폰으로 아무것도 나가지 않고,
    발송 쿨다운 상태(sent)도 쓰지 않는다 — 시험이 진짜 알림을 막지 않게.
    """
    for a in sys.argv:
        if a.startswith("--notify-cmd="):
            return a.split("=", 1)[1]
        if a == "--no-notify":
            return "echo"
    env_cmd = os.environ.get("ZERO_ROUTINES_NOTIFY_CMD")
    if env_cmd:
        return env_cmd
    import shutil as _sh
    found = _sh.which("n100-notify")
    if found:
        return found
    for cand in REAL_NOTIFY:
        if cand.startswith("/") and os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return "n100-notify"  # 261221-1913


def _is_real_notify(cmd):

    return os.path.basename(str(cmd).strip()) in [os.path.basename(x) for x in REAL_NOTIFY]


DEDUPE_MD = "/home/fred9303/.hermes/state/nas_dedupe_report.md"


DEDUPE_JSON = "/home/fred9303/.hermes/state/nas_dedupe_report.json"


DATA_DIR = os.path.join(DASH, "data")


STUDY_MIRROR_DIR = os.path.join("/home/fred9303", "hot_cache", "nas_mirror", "study")


STUDY_SRC_DIR = "/mnt/nas_10tb/hermes/01_부산교통공사_운전직"


DIVERGE_JSON = "/home/fred9303/.hermes/state/study_data_divergence.json"


RADAR = "/home/fred9303/.hermes/runtime/state/chabun_radar_last.json"


ENTRY_STATE = "/home/fred9303/.hermes/state/invest_entry_alert.json"


ENTRY_BOARD = "/home/fred9303/.hermes/state/invest_entry_board.json"


RADAR_COOLDOWN = "/tmp/radar_ntfy_cooldown.json"


ENTRY_COOL = 600        # 같은 종목 같은 신호는 10분에 한 번만


ENTRY_MAX_STALE = 1200  # 레이더 자료가 20분보다 낡으면 알림 없음


ENTRY_MAX_ALERTS = 5    # 한 번에 최대 5건


ENTRY_RADAR_DEDUP = 1200  # 레이더가 같은 신호를 20분 안에 이미 보냈으면 중복 발송하지 않는다


def _entry_signal_text(r):
    """신호 문구 → 짧은 한글 이름 (같은 뜻은 같은 열쇠로 묶는다)."""
    out = []
    for sg in (r.get("signals") or []):
        t = str(sg)
        if "볼린저 하단" in t:
            out.append("볼밴하단")
        elif "EMA20 리테스트" in t:
            out.append("EMA20리테스트")
        elif "과매도" in t:
            out.append("RSI과매도")
        elif "과열" in t:
            out.append("RSI과열")
        elif "볼륨스파이크" in t:
            out.append("볼륨스파이크")
        elif "저항" in t:
            out.append("저항돌파")
        elif "저점" in t:
            out.append("저점지지")
        else:
            out.append(t[:16])
    return out


def _radar_sent_recently(sym, raw_signals, now):
    """레이더(chabun_live_radar)가 같은 종목·같은 신호를 최근에 직접 보냈는지.
    레이더는 숫자만 다른 같은 신호를 한 신호로 보므로 그 규칙(괄호 숫자 제거·정렬)을 그대로 따른다."""
    try:
        cd = json.load(open(RADAR_COOLDOWN, encoding="utf-8")) or {}
    except Exception:
        return False
    norm = sorted(re.sub(r"\([\d.,]+\)", "", str(s)).strip() for s in (raw_signals or []))
    t = cd.get("%s:%s" % (sym, "|".join(norm)))
    try:
        return bool(t) and (now - float(t)) < ENTRY_RADAR_DEDUP
    except Exception:
        return False


DB_INTEG_STATE = "/home/fred9303/.hermes/state/zero_db_backup_integrity.json"


DB_INTEG_DIR = "/home/fred9303/.hermes/state/db_backup_integrity"


DB_INTEG_PERIOD = 24 * 3600


DB_INTEG_KEEP = 3


DB_INTEG_TARGETS = [
    ("state.db", "/home/fred9303/.hermes/state.db"),
    ("tickets_wal.db", "/home/fred9303/.hermes/state/tickets_wal.db"),
    ("queue.db", "/home/fred9303/.hermes/state/queue.db"),
    ("shift_dia.db", "/home/fred9303/.hermes/services/runtime/dashboard/shift_dia.db"),
    ("investigation_log.db", "/home/fred9303/.hermes/investigation_log.db"),
    ("music_search.db", "/home/fred9303/.hermes/services/runtime/dashboard/music_search.db"),
    ("life_items.db", "/home/fred9303/.hermes/services/runtime/dashboard/life_items.db"),
]


CHROME_CLEANUP_SAFE_UNITS = (
    "pickle-bridge.service", "hermes-dashboard-web.service",
    "hermes-queue-watcher.service", "hermes-queue-push.service",
    "hermes-wake-subscriber.service", "hermes-presence-sync.service",
    "hermes-backlog-worker.service", "hermes-pipeline-meta-loop.service",
)


def _chrome_parent_comm(ppid):
    try:
        return open("/proc/%d/comm" % ppid, encoding="utf-8").read().strip()
    except Exception:
        return ""


def _chrome_cgroup_unit(pid):
    try:
        txt = open("/proc/%d/cgroup" % pid, encoding="utf-8").read()
    except Exception:
        return ""
    tail = txt.replace("\n", "").split("::")[-1]
    parts = [x.strip() for x in tail.split("/") if x.strip()]
    return parts[-1] if parts else ""


def _chrome_is_orphan(ppid, pid):
    """부모가 없거나(ppid=1) systemd(user) 로 재부모화된 고아만 True.
    실제 서비스 유닛(.service)에 속한 프로세스는 고아 모양이어도 건드리지 않는다(오살 방지)."""
    if ppid != 1:
        if os.path.exists("/proc/%d" % ppid) and _chrome_parent_comm(ppid) != "systemd":
            return False
    unit = _chrome_cgroup_unit(pid)
    if unit.endswith(".service") and unit not in CHROME_CLEANUP_SAFE_UNITS:
        return False
    return True


def _run_zero_script(script_name, routine_name, field, apply=False):
    sp = os.path.join(SCRIPTS, script_name)
    if not os.path.exists(sp):
        return {"name": routine_name, "field": field, "ok": False,
                "summary": f"{script_name} 없음", "detail": []}
    cmd = ["python3", sp] + (["--apply"] if apply else [])
    rc, out = _run(cmd, timeout=45)
    line = (out or "").strip().splitlines()[-1] if (out or "").strip() else f"rc={rc}"
    return {"name": routine_name, "field": field, "ok": (rc == 0),
            "summary": line[:180], "detail": [] if rc == 0 else [out[:300]]}


PUMP_STATE = "/home/fred9303/.hermes/state/idle_p0_pump.json"


def _pump_state():
    try:
        return json.load(open(PUMP_STATE, encoding="utf-8"))
    except Exception:
        return {}


def _pump_save(d):
    try:
        os.makedirs(os.path.dirname(PUMP_STATE), exist_ok=True)
        tmp = PUMP_STATE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(tmp, PUMP_STATE)
    except OSError as _e:
        log_structured_error("ZR_CORE_IO_ERR_L343", "zr_core", exc=_e)


def idle_workers():
    """지금 빈손으로 일을 받을 수 있는 일꾼(worker_verdict 기준·진행중 없음·선작업 전용 제외)."""
    try:
        import worker_verdict as _wv
        import ticket_wake as _tw
    except Exception:
        return []
    try:
        names = _tw.roster()
    except Exception:
        return []
    out = []
    for w in names:
        if str(w or "").strip().lower() in ("gemini_agent", "gemini_web"):
            continue
        try:
            if _tw.holds_ticket(w) or _tw._is_prework_only(w):
                continue
            if _tw.is_blocked_status(_tw.worker_status(w)):
                continue
            v = _wv.judge(w)
            if not v.get("assignable") or v.get("working"):
                continue
        except Exception:
            continue
        out.append(w)
    return out


def p0_ready_tickets():
    """대기/ 의 ready P0(priority<=1) 티켓."""
    try:
        import queue_board as _qb
    except Exception:
        return []
    out = []
    wdir = os.path.join(QROOT, "대기")
    try:
        names = sorted(n for n in os.listdir(wdir) if n.endswith(".md") and ".bak" not in n)
    except OSError:
        return []
    for fn in names:
        p = os.path.join(wdir, fn)
        try:
            meta, _body = _qb.parse(pathlib.Path(p))
        except Exception:
            continue
        if str(meta.get("ready", "")).strip().lower() != "true":
            continue
        try:
            pr = _qb.meta_prio(meta, 50)
        except Exception:
            continue
        if pr > 1:
            continue
        out.append({"id": str(meta.get("id") or fn.split("_")[0]), "file": fn,
                    "owner": str(meta.get("owner") or "any").strip(), "prio": pr})
    return out


def _pump_launch(w):
    env = dict(os.environ)
    env.setdefault("XDG_RUNTIME_DIR", "/run/user/%d" % os.getuid())
    try:
        p = subprocess.run(["systemctl", "--user", "start", "--no-block",
                            "agent-wake@%s.service" % w],
                           capture_output=True, text=True, timeout=10, env=env)
        return p.returncode == 0
    except Exception:
        return False


def _pump_notify(msg):
    try:
        subprocess.run([PY, SCRIPTS + "/team_bus.py", "send", "#총괄", msg,
                        "--from", "zero_routines", "--kind", "wake"],
                       capture_output=True, text=True, timeout=15)
        return True
    except Exception:
        return False


def pump_idle_p0(apply=False, min_interval_sec=300, _idle=None, _tickets=None,
                 _launch=None, _notify=None, _now=None):
    """유휴 일꾼과 P0 ready 대기 티켓이 함께 있으면 즉시 깨운다(0토큰). 결과 dict."""
    now = time.time() if _now is None else _now
    st = _pump_state()
    if min_interval_sec and now - float(st.get("last_run") or 0) < min_interval_sec:
        return {"ok": True, "skipped": "throttle", "idle": 0, "p0": 0, "woken": []}
    try:
        import load_gate as _lg
        _g = _lg.check()
        if not _g.get("allowed", True):
            return {"ok": True, "skipped": "load_gate", "load1": _g.get("load1"),
                    "d_state": _g.get("d_state"), "reason": _g.get("reason"), "woken": []}
        if _g.get("jitter_s"):
            time.sleep(_g["jitter_s"])
    except Exception:
        try:
            import dynamic_load_limit as _dll
            load1 = os.getloadavg()[0]
            lim = _dll.get_load_limit(15.0)
            if load1 > lim:
                return {"ok": True, "skipped": "load", "load1": round(load1, 1), "limit": lim, "woken": []}
        except Exception as _e:
            log_structured_error("ZR_CORE_EXC_ERR_L449", "zr_core", exc=_e)
    idle = idle_workers() if _idle is None else list(_idle)
    tickets = p0_ready_tickets() if _tickets is None else list(_tickets)
    matches = []
    if idle and tickets:
        try:
            import queue_board as _qb
        except Exception:
            _qb = None
        used_files = set()
        for w in idle:
            if str(w or "").strip().lower() in ("gemini_agent", "gemini_web"):
                continue
            for t in tickets:
                if t["file"] in used_files:
                    continue
                if t.get("owner") not in ("any", "", w, "미정", "none", "null"):
                    continue
                if _qb is not None:
                    try:
                        p = os.path.join(QROOT, "대기", t["file"])
                        meta, _body = _qb.parse(pathlib.Path(p))
                        if not _qb.usable(p, meta, w):
                            continue
                    except Exception as _e:
                        log_structured_error("ZR_CORE_EXC_ERR_L472", "zr_core", exc=_e)
                matches.append((w, t["id"], t["file"]))
                used_files.add(t["file"])
                break
    if matches and os.getenv("ARCH_5Y_34_V1", "1") != "0":
        _reg = n100_load_regulator(base_workers=len(matches))
        matches = matches[:_reg["worker_cap"]]
    launch = _pump_launch if _launch is None else _launch
    notify = _pump_notify if _notify is None else _notify
    woken = []
    lw = dict(st.get("last_wake") or {})
    for w, tid, fn in matches:
        if now - float(lw.get(w) or 0) < 300:
            continue
        if apply:
            ok = bool(launch(w))
            if not ok:
                continue
            lw[w] = now
            woken.append(w)
            notify("[P0펌프] 유휴 %s → P0 %s 즉시 깨움" % (w, tid))
    if apply:
        st["last_run"] = now
        st["last_wake"] = lw
        _pump_save(st)
    return {"ok": True, "idle": len(idle), "idle_names": idle[:6], "p0": len(tickets),
            "matched": len(matches), "woken": woken, "apply": bool(apply)}


SHARE_DIR = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유"


MAP_DIR = SHARE_DIR + "/조사지도"


RECIPE_FILE = QROOT + "/성공레시피.json"


LESSON_FILE = SHARE_DIR + "/lessons_learned.jsonl"


MESH_PATH = "/home/fred9303/.hermes/state/dependency_mesh.json"


MESH_CACHE = "/home/fred9303/.hermes/state/knowledge_mesh_cache.json"


MESH_MAP_CACHE = "/home/fred9303/.hermes/state/knowledge_mesh_mapcache.json"


MESH_MAP_MD = MAP_DIR + "/그래프_맵.md"


MESH_DONE_LIMIT = 300


MESH_ACTIVE_LANES = ("대기", "진행중", "보류")


MESH_DOMAINS = (
    ("1) 협업큐·코어", ("queue_board.py", "factory_supervisor.py", "ticket_wake.py", "team_bus.py")),
    ("2) 8082 대시보드·통합관제", ("index.html", "server.py", "routes/system.py", "routes/collab.py")),
    ("3) 교번표 앱", ("shift.html", "routes/shift.py")),
    ("4) 뮤직앱 MuseWave", ("music.html", "routes/music.py")),
    ("5) 공부앱·교재", ("study.html", "routes/study.py")),
    ("6) 투자 데스크", ("invest.html", "routes/investment.py")),
    ("7) 0원 루틴·청소·절전", ("zero_routines.py", "queue_auto_triage.py", "auto_queue_self_heal.py")),
    ("8) 선작업·지원팀·레시피·교훈", ("free_team_prework.py", "compound_loop.py", "lesson_store.py")),
    ("9) 지식 API·유튜브·조사지도", ("knowledge_compound_ingest.py", "research_db.py")),
    ("10) 생활·돈·보안", ("life.html", "aptech.html", "ledger.html", "routes/life.py")),
)


_MESH_FILE_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./\-]*\.(?:py|html|js|json|jsonl|db|sh|css|yaml|yml|sql)")


_MESH_LINK_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]")


_MESH_TID_RE = re.compile(r"(?:2612\d\d|PROP-\d{8}|AA\d{3})[-A-Za-z0-9_]*")


def _mesh_read(path, limit=300000):
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as fh:
            return fh.read(limit)
    except Exception:
        return ""


def _mesh_frontmatter(text):
    meta = {}
    if not text or not text.startswith("---"):
        return meta, text or ""
    end = text.find("\n---", 3)
    if end == -1:
        return meta, text
    head = text[3:end]
    body = text[end + 4:]
    for line in head.splitlines():
        if ":" not in line or line.startswith((" ", "\t")):
            continue
        k, v = line.split(":", 1)
        k = k.strip()
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        if k:
            meta[k] = v
    return meta, body


def _mesh_norm_file(raw):
    s = str(raw or "").strip().strip("\"'`").strip()
    if not s or s in ("없음", "미지정", "-", "none", "None", "null"):
        return ""
    s = s.replace("\\", "/")
    for pre in ("/home/fred9303/.hermes/services/runtime/dashboard/", DASH + "/"):
        if s.startswith(pre):
            s = "dash:" + s[len(pre):]
            break
    for pre in ("/home/fred9303/.hermes/scripts/", SCRIPTS + "/"):
        if s.startswith(pre):
            s = "script:" + s[len(pre):]
            break
    s = s.lstrip("./")
    if s.startswith("dash:"):
        return s[len("dash:"):].split("/")[-1] if "/" not in s[len("dash:"):] else s[len("dash:"):]
    if s.startswith("script:"):
        return s[len("script:"):].split("/")[-1] if "/" not in s[len("script:"):] else s[len("script:"):]
    return s


def _mesh_file_key(raw):
    s = _mesh_norm_file(raw)
    if not s:
        return ""
    if ("/" in s and not _mesh_exists_cached(os.path.join(DASH, s))
            and _mesh_exists_cached(os.path.join(SCRIPTS, s.split("/")[-1]))):
        return s.split("/")[-1]
    return s


_MESH_EXISTS_CACHE = {}


_MESH_DIRLIST = {}


def _mesh_dirlist(root, max_depth=3):
    """root 아래 상대경로 집합. 한 회차 안에서 한 번만 만든다(캐시)."""
    key = (root, max_depth)
    got = _MESH_DIRLIST.get(key)
    if got is not None:
        return got
    files = set()
    base_depth = str(root).rstrip("/").count("/")
    try:
        for dirpath, dirnames, filenames in os.walk(root):
            if str(dirpath).rstrip("/").count("/") - base_depth >= max_depth:
                dirnames[:] = []
            dirnames[:] = [d for d in dirnames
                           if d not in ("node_modules", "__pycache__", ".git", "backups", "_티켓백업")]
            rel = os.path.relpath(dirpath, root)
            for fn in filenames:
                files.add(fn if rel == "." else os.path.join(rel, fn))
    except OSError as _e:
        log_structured_error("ZR_CORE_IO_ERR_L636", "zr_core", exc=_e)
    _MESH_DIRLIST[key] = files
    return files


def _mesh_exists_cached(path):
    """경로 존재 여부. DASH·SCRIPTS 아래면 디렉터리 목록으로, 그 밖은 stat 으로 판정한다."""
    v = _MESH_EXISTS_CACHE.get(path)
    if v is not None:
        return v
    for _root in (DASH, SCRIPTS):
        _pre = _root.rstrip("/") + "/"
        if path.startswith(_pre):
            v = os.path.relpath(path, _root) in _mesh_dirlist(_root)
            break
    else:
        try:
            v = os.path.exists(path)
        except OSError:
            v = False
    _MESH_EXISTS_CACHE[path] = v
    return v


def _mesh_file_exists(key):
    if not key:
        return False
    if "." not in key.split("/")[-1]:
        return False
    return (_mesh_exists_cached(os.path.join(DASH, key))
            or _mesh_exists_cached(os.path.join(SCRIPTS, key.split("/")[-1])))


def _mesh_skip(path):
    p = str(path)
    if any(x in p for x in ("_티켓백업", "/_archive", "/_아카이브", "/backups", "/백업", "/완료_아카이브", "/취소")):
        return True
    name = os.path.basename(p)
    return name.startswith(".") or ".bak" in name


def _mesh_split_ids(raw):
    out = []
    for x in re.split(r"[,\s]+", str(raw or "")):
        x = x.strip().strip("\"'[]")
        if x and _MESH_TID_RE.fullmatch(x) and x not in out:
            out.append(x)
    return out


def _mesh_files_in_text(text):
    out = []
    for m in _MESH_FILE_RE.finditer(text or ""):
        k = _mesh_file_key(m.group(0))
        if k and k not in out and len(k) <= 90:
            out.append(k)
    return out


def _mesh_wiki(name):
    s = str(name or "")
    if s.endswith(".md"):
        s = s[:-3]
    return s


def _mesh_ticket_paths():
    root = pathlib.Path(QROOT)
    out = []
    for lane in MESH_ACTIVE_LANES:
        d = root / lane
        if not d.exists():
            continue
        try:
            for p in sorted(d.rglob("*.md")):
                if not _mesh_skip(p):
                    out.append((lane, p))
        except OSError as _e:
            log_structured_error("ZR_CORE_IO_ERR_L714", "zr_core", exc=_e)
    done = root / "완료"
    if done.exists():
        cands = []
        try:
            for p in done.rglob("*.md"):
                if _mesh_skip(p):
                    continue
                try:
                    cands.append((p.stat().st_mtime, p))
                except OSError:
                    continue
        except OSError as _e:
            log_structured_error("ZR_CORE_IO_ERR_L727", "zr_core", exc=_e)
        cands.sort(key=lambda x: -x[0])
        for _mt, p in cands[:MESH_DONE_LIMIT]:
            out.append(("완료", p))
    return out


def _mesh_load_mapcache():
    """261220-904: 조사지도 md 파싱 결과를 mtime·size 로 캐시한다(CIFS 재읽기 제거)."""
    try:
        return json.loads(_mesh_read(MESH_MAP_CACHE, 4000000) or "{}").get("entries") or {}
    except Exception:
        return {}


def _mesh_load_cache():
    try:
        return json.loads(_mesh_read(MESH_CACHE, 8000000) or "{}").get("entries") or {}
    except Exception:
        return {}


def _mesh_parse_ticket(lane, path, text):
    meta, body = _mesh_frontmatter(text)
    tid = str(meta.get("id") or "").strip()
    if not tid:
        m = _MESH_TID_RE.search(os.path.basename(str(path)))
        tid = (m.group(0).rstrip("_") if m else os.path.splitext(os.path.basename(str(path)))[0][:32])
    files = []
    for x in [meta.get("target_file") or ""] + str(meta.get("files") or "").split(","):
        k = _mesh_file_key(x)
        if k and k not in files:
            files.append(k)
    deps = []
    for k in ("depends_on", "after", "parent", "representative_ticket"):
        for x in _mesh_split_ids(meta.get(k)):
            if x != tid and x not in deps:
                deps.append(x)
    body_files = [k for k in _mesh_files_in_text(body) if _mesh_file_exists(k)]
    links = [m.group(1).strip() for m in _MESH_LINK_RE.finditer(body) if m.group(1).strip()]
    dur = None
    try:
        if str(meta.get("duration_min") or "").strip() != "":
            dur = float(meta.get("duration_min"))
            dur = int(dur) if dur == int(dur) else dur
    except Exception:
        dur = None
    rec = {
        "id": tid,
        "lane": lane,
        "title": str(meta.get("title") or os.path.splitext(os.path.basename(str(path)))[0])[:120],
        "project": str(meta.get("project") or "")[:40],
        "target_file": _mesh_file_key(meta.get("target_file") or ""),
        "files": files,
        "body_files": body_files[:12],
        "depends_on": deps,
        "chain": str(meta.get("chain") or "")[:160],
        "worker": str(meta.get("completed_by") or meta.get("claimed_by") or meta.get("owner") or "").strip().lower(),
        "claim_worker": str(meta.get("claimed_by") or meta.get("owner") or "").strip().lower(),
        "duration_min": dur,
        "used_research_map": str(meta.get("used_research_map") or "").strip().lower(),
        "recipe_id": str(meta.get("recipe_id") or "").strip(),
        "llm_calls": None,
        "tokens_est": None,
        "completed_at": str(meta.get("completed_at") or meta.get("verified_at") or "")[:19],
        "links": links[:40],
        "has_map_ref": ("## 조사지도 참조" in body) or ("조사지도 참조" in body),
        "path": str(path),
    }
    return tid, rec, body


def _mesh_collect():
    """티켓·조사지도·레시피·교훈을 읽는다. 캐시(mtime·size)로 바뀐 파일만 다시 읽는다(증분)."""
    cache = _mesh_load_cache()
    new_cache = {}
    tickets = {}
    bodies = {}
    for lane, p in _mesh_ticket_paths():
        sp = str(p)
        try:
            stt = p.stat()
            sig = [int(stt.st_mtime), stt.st_size]
        except OSError:
            continue
        ent = cache.get(sp)
        if ent and ent.get("sig") == sig and ent.get("rec"):
            tid, rec, body_head = ent.get("tid"), ent.get("rec"), ent.get("body_head") or ""
        else:
            text = _mesh_read(sp)
            if not text:
                continue
            tid, rec, body = _mesh_parse_ticket(lane, p, text)
            body_head = body[:5000]
            ent = {"sig": sig, "tid": tid, "rec": rec, "body_head": body_head}
        new_cache[sp] = ent
        rec = dict(rec)
        rec["lane"] = lane
        if tid in tickets:
            continue
        tickets[tid] = rec
        bodies[tid] = ent.get("body_head") or ""

    maps = {}
    new_map_cache = {}
    map_dir = pathlib.Path(MAP_DIR)
    if map_dir.exists():
        map_cache = _mesh_load_mapcache()
        for p in sorted(map_dir.glob("*.md")):
            name = p.name
            if name in ("INDEX.md", "그래프_맵.md") or ".bak" in name or name.startswith("."):
                continue
            try:
                _mst = p.stat()
                _msig = [int(_mst.st_mtime), _mst.st_size]
            except OSError:
                continue
            _ment = map_cache.get(str(p))
            if _ment and _ment.get("sig") == _msig and _ment.get("rec"):
                maps[name] = _ment["rec"]
                new_map_cache[str(p)] = _ment
                continue
            text = _mesh_read(str(p), 200000)
            title = ""
            for ln in text.splitlines():
                s = ln.strip().lstrip("#").strip()
                if s and not s.startswith("---"):
                    title = s[:90]
                    break
            mfiles = [k for k in _mesh_files_in_text(text) if _mesh_file_exists(k)]
            mtids = []
            for m in _MESH_TID_RE.finditer(text):
                t = m.group(0)
                if t not in mtids and len(t) <= 24:
                    mtids.append(t)
            links = [m.group(1).strip() for m in _MESH_LINK_RE.finditer(text) if m.group(1).strip()]
            _rec = {"name": name, "stem": name[:-3], "title": title, "files": mfiles[:25],
                    "tickets": mtids[:30], "links": links[:30]}
            maps[name] = _rec
            new_map_cache[str(p)] = {"sig": _msig, "rec": _rec}
    map_stems = {v["stem"]: k for k, v in maps.items()}

    recipes = {}
    try:
        rj = json.loads(_mesh_read(RECIPE_FILE, 4000000) or "{}")
        for r in rj.get("recipes") or []:
            key = str(r.get("key") or "").strip()
            if not key:
                continue
            rfiles = []
            for f in r.get("files") or []:
                k = _mesh_file_key(f)
                if k and k not in rfiles:
                    rfiles.append(k)
            for k in _mesh_files_in_text(r.get("증거") or ""):
                if _mesh_file_exists(k) and k not in rfiles:
                    rfiles.append(k)
            recipes[key] = {"key": key, "ticket": str(r.get("ticket") or "").strip(),
                            "title": str(r.get("title") or "")[:100], "files": rfiles[:8],
                            "added": str(r.get("added") or "")[:19],
                            "다시쓸것": str(r.get("다시쓸것") or "")[:160]}
    except Exception:
        recipes = {}

    lessons = []
    try:
        for ln in _mesh_read(LESSON_FILE, 2000000).splitlines():
            ln = ln.strip()
            if not ln:
                continue
            try:
                j = json.loads(ln)
            except Exception:
                continue
            if isinstance(j, dict):
                lessons.append({"ts": str(j.get("ts") or "")[:19], "ticket": str(j.get("ticket") or "").strip(),
                                "area": str(j.get("area") or "")[:30], "lesson": str(j.get("lesson") or "")[:200]})
    except Exception:
        lessons = []
    # 연쇄(후속) 티켓 파일명으로 부모를 훑는다 — 보류_중복정리·취소에 간 후속까지 '있음'으로 본다.
    chain_parents = set()
    root = pathlib.Path(QROOT)
    for sub in ("대기", "진행중", "보류", "완료", "취소", "보류_중복정리"):
        d = root / sub
        if not d.exists():
            continue
        try:
            for p in d.rglob("auto_chain_*.md"):
                m = re.match(r"auto_chain_(.+?)_\d+_", p.name)
                if m:
                    chain_parents.add(m.group(1))
        except OSError as _e:
            log_structured_error("ZR_CORE_IO_ERR_L919", "zr_core", exc=_e)
    return tickets, bodies, maps, map_stems, recipes, lessons, new_cache, chain_parents, new_map_cache


def _mesh_build(apply=False):
    tickets, bodies, maps, map_stems, recipes, lessons, new_cache, chain_parents, new_map_cache = _mesh_collect()
    files = {}

    def _node(key):
        n = files.get(key)
        if n is None:
            kind = "기타"
            if key.startswith("routes/") or key.endswith(".html") or key in ("server.py", "index.html"):
                kind = "대시보드"
            elif _mesh_exists_cached(os.path.join(SCRIPTS, key.split("/")[-1])):
                kind = "스크립트"
            path = ""
            for cand in (os.path.join(DASH, key), os.path.join(SCRIPTS, key.split("/")[-1])):
                if _mesh_exists_cached(cand):
                    path = cand
                    break
            n = {"name": key, "path": path, "kind": kind, "tickets": [], "active_tickets": [],
                 "recent_done": [], "maps": [], "recipes": [], "lessons": [],
                 "affected": [], "score": 0}
            files[key] = n
        return n

    # 도메인 대표 파일은 항상 등록
    for _label, names in MESH_DOMAINS:
        for nm in names:
            k = _mesh_file_key(nm)
            if k and _mesh_file_exists(k):
                _node(k)

    # 티켓 → 파일·맵·레시피·교훈 연결
    ticket_maps = {}
    for tid, t in tickets.items():
        fkeys = []
        for f in list(t.get("files") or []) + list(t.get("body_files") or []):
            k = _mesh_file_key(f) if f else ""
            if k and k not in fkeys:
                fkeys.append(k)
        t["files"] = fkeys[:14]
        body = bodies.get(tid, "")
        for name, m in maps.items():
            if name in body or (m["stem"] and m["stem"] in body):
                ticket_maps.setdefault(tid, []).append(name)
        t["maps"] = ticket_maps.get(tid, [])[:8]
        t["links_resolved"] = []
        for l in t.get("links") or []:
            k = _mesh_file_key(l)
            if k in files:
                t["links_resolved"].append(k)
            elif l in map_stems:
                if map_stems[l] not in t["maps"]:
                    t["maps"].append(map_stems[l])
            elif l in tickets and l != tid:
                t["links_resolved"].append("ticket:" + l)
        for k in fkeys:
            n = _node(k)
            if tid not in n["tickets"]:
                n["tickets"].append(tid)
            if t.get("lane") == "완료":
                if tid not in n["recent_done"]:
                    n["recent_done"].append(tid)
            else:
                if tid not in n["active_tickets"]:
                    n["active_tickets"].append(tid)
        for mn in t.get("maps") or []:
            m = maps.get(mn)
            if m and tid not in m["tickets"]:
                m["tickets"].append(tid)

    # 조사지도 → 파일 연결
    for name, m in maps.items():
        for k in m.get("files") or []:
            if k not in files:
                continue
            n = files[k]
            if name not in n["maps"]:
                n["maps"].append(name)
    # 맵이 가리키는 파일이 아직 노드가 아니면 등록(존재하는 파일만)
    for name, m in maps.items():
        for k in m.get("files") or []:
            if k not in files and _mesh_file_exists(k):
                _node(k)
                files[k]["maps"].append(name)

    # 레시피 → 파일·티켓 연결
    for key, r in recipes.items():
        tid = r.get("ticket") or ""
        if tid and tid in tickets:
            if not tickets[tid].get("recipe_id"):
                tickets[tid]["recipe_id"] = key
            r["tickets"] = [tid]
        else:
            r["tickets"] = []
        for k in r.get("files") or []:
            if k not in files:
                _node(k)
            n = files[k]
            if key not in n["recipes"]:
                n["recipes"].append(key)

    # 교훈 → 티켓·파일 연결
    for ls in lessons:
        tid = ls.get("ticket") or ""
        ls["files"] = []
        t = tickets.get(tid)
        if t:
            ls["files"] = [k for k in (t.get("files") or []) if k in files]
        for k in _mesh_files_in_text(ls.get("lesson") or ""):
            if k in files and k not in ls["files"]:
                ls["files"].append(k)
        label = "[%s] %s · %s" % ((ls.get("ts") or "")[:10], tid or ls.get("area") or "-", (ls.get("lesson") or "")[:110])
        ls["label"] = label
        for k in ls["files"]:
            files[k]["lessons"].append(label)

    # 파일 간 영향(동시 등장) 계산
    co = {}

    def _pair(keys):
        keys = [k for k in keys if k in files]
        if len(keys) > 15:
            keys = keys[:15]
        for a in keys:
            s = co.setdefault(a, {})
            for b in keys:
                if a != b:
                    s[b] = s.get(b, 0) + 1
    for tid, t in tickets.items():
        _pair(t.get("files") or [])
    for name, m in maps.items():
        _pair(m.get("files") or [])
    for key, r in recipes.items():
        _pair(r.get("files") or [])
    for k, n in files.items():
        aff = sorted(co.get(k, {}).items(), key=lambda kv: -kv[1])
        n["affected"] = [a for a, _c in aff[:12]]
        n["score"] = (len(n["tickets"]) + 3 * len(n["active_tickets"]) + 2 * len(n["maps"])
                      + 2 * len(n["recipes"]) + 3 * len(n["lessons"]) + len(n["affected"]))
        n["tickets"] = sorted(n["tickets"], key=lambda x: (tickets[x].get("lane") != "완료", x))[:30]
        n["active_tickets"] = n["active_tickets"][:10]
        n["recent_done"] = n["recent_done"][:10]
        n["maps"] = n["maps"][:10]
        n["recipes"] = n["recipes"][:6]
        n["lessons"] = n["lessons"][-5:]

    # 티켓 depends_on/after 해석 + 고아 티켓·누락 후속
    done_ids = {tid for tid, t in tickets.items() if t.get("lane") == "완료"}
    for tid, t in tickets.items():
        t["depends_on_resolved"] = [d for d in (t.get("depends_on") or []) if d in tickets]
    orphan_tickets = []
    for tid, t in tickets.items():
        if t.get("lane") in ("대기", "진행중"):
            linked = bool(t.get("files") or t.get("maps") or t.get("recipe_id"))
            if not linked:
                orphan_tickets.append({"id": tid, "lane": t.get("lane"), "title": t.get("title", "")[:90],
                                       "project": t.get("project", "")})
    orphan_tickets.sort(key=lambda x: x["id"])
    children_of = {}
    for tid, t in tickets.items():
        for d in t.get("depends_on") or []:
            if d != tid:
                children_of.setdefault(d, set()).add(tid)
    missing_followups = []
    for tid, t in tickets.items():
        if t.get("lane") != "완료":
            continue
        ch = t.get("chain") or ""
        if "[후속]" in ch and not children_of.get(tid) and tid not in chain_parents:
            missing_followups.append({"id": tid, "title": t.get("title", "")[:90],
                                      "expected": ch[:120]})

    # 측정 집계(#888 연계): duration_min·used_research_map + recipe_id·llm_calls·tokens_est
    metrics = _mesh_metrics(tickets, files, maps, recipes, lessons)

    # 직렬화
    out_tickets = {}
    for tid, t in sorted(tickets.items()):
        out_tickets[tid] = t
    out_files = {}
    for k in sorted(files, key=lambda x: -files[x]["score"]):
        out_files[k] = files[k]
    stats = {
        "files": len(out_files), "tickets": len(out_tickets), "maps": len(maps),
        "recipes": len(recipes), "lessons": len(lessons),
        "active_tickets": sum(1 for t in tickets.values() if t.get("lane") != "완료"),
        "done_tickets_in_mesh": sum(1 for t in tickets.values() if t.get("lane") == "완료"),
        "orphan_tickets": len(orphan_tickets), "missing_followups": len(missing_followups),
    }
    mesh = {
        "schema": "hermes.knowledge-mesh.v1",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "generated_ts": time.time(),
        "stats": stats,
        "scope": {"done_limit": MESH_DONE_LIMIT, "active_lanes": list(MESH_ACTIVE_LANES),
                  "sources": [MAP_DIR, RECIPE_FILE, LESSON_FILE, QROOT]},
        "metrics": metrics,
        "files": out_files,
        "tickets": out_tickets,
        "maps": maps,
        "recipes": recipes,
        "lessons": lessons,
        "orphan_tickets": orphan_tickets[:40],
        "missing_followups": missing_followups[:40],
    }

    if apply:
        os.makedirs(os.path.dirname(MESH_PATH), exist_ok=True)
        tmp = MESH_PATH + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(mesh, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, MESH_PATH)
        with open(MESH_CACHE, "w", encoding="utf-8") as fh:
            json.dump({"updated_at": mesh["generated_at"], "entries": new_cache}, fh, ensure_ascii=False)
        try:
            _mtmp = MESH_MAP_CACHE + ".tmp.%d" % os.getpid()
            with open(_mtmp, "w", encoding="utf-8") as fh:
                json.dump({"updated_at": mesh["generated_at"], "entries": new_map_cache}, fh, ensure_ascii=False)
            os.replace(_mtmp, MESH_MAP_CACHE)
        except OSError as _e:
            log_structured_error("ZR_CORE_IO_ERR_L1142", "zr_core", exc=_e)
        try:
            os.makedirs(MAP_DIR, exist_ok=True)
            tmpm = MESH_MAP_MD + ".tmp.%d" % os.getpid()
            with open(tmpm, "w", encoding="utf-8") as fh:
                fh.write(_mesh_render_md(mesh))
            os.replace(tmpm, MESH_MAP_MD)
        except OSError as _e:
            log_structured_error("ZR_CORE_IO_ERR_L1150", "zr_core", exc=_e)
    return mesh, stats, orphan_tickets, missing_followups


def _mesh_tokens_est(tickets):
    """완료 티켓별 tokens_est·llm_calls를 0원으로 추정(#888 연계).
    token_estimate.estimate(day)의 에이전트별 배분액을, 그날 그 에이전트가 완료한 티켓들의
    소요시간(duration_min) 비중으로 나눈다(소요시간이 없으면 활동량 가중치 3으로 나눔)."""
    day_cache = {}
    try:
        import token_estimate as _te
    except Exception:
        _te = None
    days = sorted({(t.get("completed_at") or "")[:10] for t in tickets.values()
                   if t.get("lane") == "완료" and t.get("duration_min") is not None and t.get("completed_at")})
    for day in days[:5]:
        if _te is None:
            day_cache[day] = None
            continue
        try:
            day_cache[day] = _te.estimate(day)
        except Exception:
            day_cache[day] = None
    groups = {}
    for t in tickets.values():
        if t.get("lane") != "완료":
            continue
        day = (t.get("completed_at") or "")[:10]
        est = day_cache.get(day)
        if not est:
            continue
        who = t.get("worker") or t.get("claim_worker") or ""
        row = None
        for a in est.get("agents") or []:
            if a.get("agent") == who:
                row = a
                break
        if not row or (row.get("weight") or 0) <= 0 or (row.get("tokens") or 0) <= 0:
            continue
        g = groups.setdefault((day, who), {"tokens": row["tokens"], "weight": row["weight"],
                                           "avg": est.get("avg_tokens_per_call") or 0, "tickets": []})
        g["tickets"].append(t)
    for (_day, _who), g in groups.items():
        ts = g["tickets"]
        durs = [t.get("duration_min") for t in ts if isinstance(t.get("duration_min"), (int, float))]
        sum_dur = sum(durs)
        avg = g.get("avg") or 0
        for t in ts:
            d = t.get("duration_min")
            if isinstance(d, (int, float)) and sum_dur > 0:
                per = int(round(g["tokens"] * float(d) / sum_dur))
                t["tokens_est_method"] = "duration_share"
            else:
                per = int(round(g["tokens"] * 3.0 / g["weight"]))
                t["tokens_est_method"] = "activity_weight"
            t["tokens_est"] = per
            t["llm_calls"] = max(1, int(round(per / avg))) if avg and per > 0 else 0
    return day_cache


def _mesh_metrics(tickets, files, maps, recipes, lessons):
    _mesh_tokens_est(tickets)
    done = [t for t in tickets.values() if t.get("lane") == "완료"]
    dur_done = [t for t in done if isinstance(t.get("duration_min"), (int, float))]
    def _mean(vals):
        vals = [v for v in vals if isinstance(v, (int, float))]
        return round(sum(vals) / len(vals), 2) if vals else None
    def _median(vals):
        vals = sorted(v for v in vals if isinstance(v, (int, float)))
        if not vals:
            return None
        n = len(vals)
        return round(vals[n // 2] if n % 2 else (vals[n // 2 - 1] + vals[n // 2]) / 2.0, 2)
    base_dur = _mean([t.get("duration_min") for t in dur_done])
    base_dur_med = _median([t.get("duration_min") for t in dur_done])
    base_tok = _mean([t.get("tokens_est") for t in dur_done])
    base_tok_med = _median([t.get("tokens_est") for t in dur_done])

    def _savings(mean_v, base_v):
        if mean_v is None or not base_v:
            return None
        return round((base_v - mean_v) * 100.0 / base_v, 1)

    def _grp(ts):
        return {"n": len(ts), "mean_duration_min": _mean([t.get("duration_min") for t in ts]),
                "median_duration_min": _median([t.get("duration_min") for t in ts]),
                "mean_tokens_est": _mean([t.get("tokens_est") for t in ts]),
                "median_tokens_est": _median([t.get("tokens_est") for t in ts]),
                "tickets": [t.get("id") for t in ts][:12]}

    used_true = [t for t in dur_done if t.get("used_research_map") == "true"]
    used_false = [t for t in dur_done if t.get("used_research_map") == "false"]
    g_true, g_false = _grp(used_true), _grp(used_false)
    g_true["duration_savings_pct"] = _savings(g_true["mean_duration_min"], g_false["mean_duration_min"])
    g_true["token_savings_pct"] = _savings(g_true["mean_tokens_est"], g_false["mean_tokens_est"])

    by_map = {}
    for name, m in maps.items():
        ts = [tickets[tid] for tid in (m.get("tickets") or []) if tid in tickets and tickets[tid].get("lane") == "완료"
              and isinstance(tickets[tid].get("duration_min"), (int, float))]
        if not ts:
            continue
        g = _grp(ts)
        g["duration_savings_pct"] = _savings(g["mean_duration_min"], base_dur)
        g["token_savings_pct"] = _savings(g["mean_tokens_est"], base_tok)
        by_map[name] = g
    by_recipe = {}
    for key, r in recipes.items():
        tids = set(r.get("tickets") or [])
        for tid, t in tickets.items():
            if t.get("recipe_id") == key:
                tids.add(tid)
        ts = [tickets[tid] for tid in tids if tid in tickets and tickets[tid].get("lane") == "완료"
              and isinstance(tickets[tid].get("duration_min"), (int, float))]
        match = "ticket"
        if not ts and r.get("files"):
            rf = set(r.get("files") or [])
            ts = [t for t in dur_done if rf & set(t.get("files") or [])][:30]
            match = "file_overlap_fallback"
        if not ts:
            continue
        g = _grp(ts)
        g["duration_savings_pct"] = _savings(g["mean_duration_min"], base_dur)
        g["token_savings_pct"] = _savings(g["mean_tokens_est"], base_tok)
        g["title"] = r.get("title", "")
        g["match"] = match
        by_recipe[key] = g

    return {
        "note": "0원 집계 · duration_min/used_research_map은 #888이 완료 시 기록 · recipe_id는 성공레시피 연결(ticket 일치 우선, 없으면 파일 겹침 fallback) · tokens_est/llm_calls는 token_estimate.estimate(day) 에이전트 배분액을 그날 완료 티켓의 소요시간 비중으로 나눈 추정",
        "done_tickets": len(done),
        "done_with_duration": len(dur_done),
        "done_with_tokens_est": sum(1 for t in dur_done if t.get("tokens_est") is not None),
        "baseline": {"mean_duration_min": base_dur, "median_duration_min": base_dur_med,
                     "mean_tokens_est": base_tok, "median_tokens_est": base_tok_med, "n": len(dur_done)},
        "used_research_map": {"true": g_true, "false": g_false},
        "by_research_map": by_map,
        "by_recipe": by_recipe,
    }


def _mesh_render_md(mesh):
    st = mesh.get("stats") or {}
    mt = mesh.get("metrics") or {}
    files = mesh.get("files") or {}
    maps = mesh.get("maps") or {}
    recipes = mesh.get("recipes") or {}
    tickets = mesh.get("tickets") or {}
    L = []
    L.append("# 지식 그물망 그래프 맵 (자동 생성 · 0원)")
    L.append("")
    L.append("- 생성: %s · 갱신: zero_routines r26_knowledge_mesh (15분 주기)" % mesh.get("generated_at"))
    L.append("- 노드: 파일 %d · 티켓 %d · 조사지도 %d · 레시피 %d · 교훈 %d" % (
        st.get("files", 0), st.get("tickets", 0), st.get("maps", 0), st.get("recipes", 0), st.get("lessons", 0)))
    L.append("- 고아 티켓 %d · 누락 후속 %d · 활성 티켓 %d · 완료 티켓(수록) %d" % (
        st.get("orphan_tickets", 0), st.get("missing_followups", 0),
        st.get("active_tickets", 0), st.get("done_tickets_in_mesh", 0)))
    L.append("- 옵시디언에서 [[위키링크]]를 따라 파일·티켓·조사지도·레시피·교훈을 오갈 수 있습니다.")
    L.append("")
    L.append("## 10대 분야 연결 지도")
    for label, names in MESH_DOMAINS:
        parts = []
        for nm in names:
            k = _mesh_file_key(nm)
            if k in files:
                parts.append("[[%s]]" % k)
        if parts:
            L.append("- **%s**: %s" % (label, " · ".join(parts)))
    L.append("")
    L.append("## 파일별 그물망 (영향도 상위 60)")
    top = sorted(files.items(), key=lambda kv: -(kv[1].get("score") or 0))[:60]
    for k, n in top:
        L.append("")
        L.append("### [[%s]]" % k)
        L.append("- 영향도 %s · 티켓 %d(활성 %d) · 조사지도 %d · 레시피 %d · 교훈 %d · 영향 파일 %d" % (
            n.get("score"), len(n.get("tickets") or []), len(n.get("active_tickets") or []),
            len(n.get("maps") or []), len(n.get("recipes") or []), len(n.get("lessons") or []),
            len(n.get("affected") or [])))
        if n.get("active_tickets"):
            L.append("- 진행/대기 티켓: " + " · ".join("[[%s]]" % x for x in n["active_tickets"][:8]))
        if n.get("recent_done"):
            L.append("- 최근 완료 티켓: " + " · ".join("[[%s]]" % x for x in n["recent_done"][:6]))
        if n.get("maps"):
            L.append("- 조사지도: " + " · ".join("[[%s]]" % _mesh_wiki(x) for x in n["maps"][:6]))
        if n.get("recipes"):
            L.append("- 레시피: " + " · ".join("[[%s]]" % x for x in n["recipes"][:4]))
        if n.get("lessons"):
            L.append("- 최근 교훈: " + " / ".join(str(x).replace("\n", " ") for x in n["lessons"][-2:]))
        if n.get("affected"):
            L.append("- 영향 파일: " + " · ".join("[[%s]]" % x for x in n["affected"][:8]))
    L.append("")
    L.append("## 조사지도 목차 (%d개)" % len(maps))
    for name in sorted(maps):
        m = maps[name]
        L.append("- [[%s]] — %s (파일 %d · 티켓 %d)" % (_mesh_wiki(name), m.get("title", "")[:60],
                                                        len(m.get("files") or []), len(m.get("tickets") or [])))
    L.append("")
    L.append("## 최근 레시피 (%d건 중 30건)" % len(recipes))
    recs = sorted(recipes.values(), key=lambda r: r.get("added", ""), reverse=True)[:30]
    for r in recs:
        L.append("- [[%s]] — %s · 티켓 [[%s]] · 파일 %s" % (
            r.get("key"), (r.get("title") or "")[:70], r.get("ticket") or "-",
            ", ".join("[[%s]]" % x for x in (r.get("files") or [])[:4]) or "-"))
    L.append("")
    L.append("## 최근 교훈 (%d건 중 20건)" % len(mesh.get("lessons") or []))
    for ls in (mesh.get("lessons") or [])[-20:]:
        L.append("- %s" % (ls.get("label") or "").replace("\n", " "))
    L.append("")
    L.append("## 측정 (속도·토큰 절감 · 0원)")
    bl = mt.get("baseline") or {}
    L.append("- 기준선(완료 %d건 중 duration 기록 %d건): 평균 %.1f분 · 평균 tokens_est %s" % (
        mt.get("done_tickets", 0), mt.get("done_with_duration", 0),
        bl.get("mean_duration_min") or 0, bl.get("mean_tokens_est")))
    ur = (mt.get("used_research_map") or {})
    for flag in ("true", "false"):
        g = ur.get(flag) or {}
        if g.get("n"):
            L.append("- 조사지도 참조 %s: %d건 · 평균 %s분 · tokens_est %s" % (
                flag, g.get("n"), g.get("mean_duration_min"), g.get("mean_tokens_est")))
    if (ur.get("true") or {}).get("duration_savings_pct") is not None:
        L.append("- 조사지도 참조 절감율: 소요시간 %s%% · 토큰 %s%%" % (
            ur["true"].get("duration_savings_pct"), ur["true"].get("token_savings_pct")))
    bm = mt.get("by_research_map") or {}
    if bm:
        L.append("")
        L.append("### 조사지도별 (티켓이 연결된 완료 티켓 기준)")
        for name, g in sorted(bm.items(), key=lambda kv: -kv[1].get("n", 0))[:15]:
            L.append("- [[%s]]: %d건 · 평균 %s분(절감 %s%%) · tokens_est %s(절감 %s%%)" % (
                _mesh_wiki(name), g.get("n"), g.get("mean_duration_min"), g.get("duration_savings_pct"),
                g.get("mean_tokens_est"), g.get("token_savings_pct")))
    br = mt.get("by_recipe") or {}
    if br:
        L.append("")
        L.append("### 레시피별")
        for key, g in sorted(br.items(), key=lambda kv: -kv[1].get("n", 0))[:10]:
            L.append("- [[%s]] %s: %d건 · 평균 %s분(절감 %s%%) · tokens_est %s(절감 %s%%)" % (
                key, (g.get("title") or "")[:50], g.get("n"), g.get("mean_duration_min"),
                g.get("duration_savings_pct"), g.get("mean_tokens_est"), g.get("token_savings_pct")))
    L.append("")
    L.append("## 고아 티켓 (파일·조사지도·레시피 연결 없음) — %d건" % st.get("orphan_tickets", 0))
    for o in (mesh.get("orphan_tickets") or [])[:20]:
        L.append("- [[%s]] (%s) %s" % (o.get("id"), o.get("lane"), o.get("title")))
    L.append("")
    L.append("## 누락 후속 (완료 티켓에 [후속] 연쇄가 있는데 후속 티켓 없음) — %d건" % st.get("missing_followups", 0))
    for o in (mesh.get("missing_followups") or [])[:20]:
        L.append("- [[%s]] %s" % (o.get("id"), o.get("title")))
    L.append("")
    return "\n".join(L) + "\n"


def mesh_query(target, as_json=False):
    """지식 그물망에서 파일 하나를 조회한다. (노드, 출력문) 반환."""
    try:
        with open(MESH_PATH, "r", encoding="utf-8") as fh:
            mesh = json.load(fh)
    except Exception as e:
        return None, "지식 그물망 파일 없음(%s): %s" % (MESH_PATH, str(e)[:120])
    files = mesh.get("files") or {}
    t = str(target or "").strip()
    key = None
    if t in files:
        key = t
    else:
        base = os.path.basename(t)
        cands = [k for k in files if k == base or k.split("/")[-1] == base]
        if not cands and base:
            cands = [k for k in files if base in k]
        if cands:
            cands.sort(key=lambda k: -(files[k].get("score") or 0))
            key = cands[0]
    if key is None:
        return None, "지식 그물망에 '%s' 파일 없음 (예: queue_board.py, server.py, zero_routines.py)" % t
    n = files[key]
    if as_json:
        return n, json.dumps({"file": key, "node": n, "generated_at": mesh.get("generated_at")},
                             ensure_ascii=False, indent=1)
    lines = []
    lines.append("지식 그물망 조회: [[%s]]" % key)
    lines.append("  - 경로: %s" % (n.get("path") or "(파일 경로 미확인)"))
    lines.append("  - 영향도: 점수 %s · 티켓 %d건(활성 %d) · 조사지도 %d · 레시피 %d · 교훈 %d · 영향 파일 %d" % (
        n.get("score"), len(n.get("tickets") or []), len(n.get("active_tickets") or []),
        len(n.get("maps") or []), len(n.get("recipes") or []), len(n.get("lessons") or []),
        len(n.get("affected") or [])))
    lines.append("  - 연결 티켓(활성): %s" % (", ".join(n.get("active_tickets") or []) or "없음"))
    lines.append("  - 연결 티켓(최근 완료): %s" % (", ".join(n.get("recent_done") or []) or "없음"))
    lines.append("  - 조사지도: %s" % (", ".join("[[%s]]" % _mesh_wiki(x) for x in (n.get("maps") or [])[:8]) or "없음"))
    lines.append("  - 레시피: %s" % (", ".join("[[%s]]" % x for x in (n.get("recipes") or [])[:6]) or "없음"))
    lines.append("  - 최근 교훈: %s" % (" / ".join(str(x) for x in (n.get("lessons") or [])[-3:]) or "없음"))
    lines.append("  - 영향 파일: %s" % (", ".join("[[%s]]" % x for x in (n.get("affected") or [])[:10]) or "없음"))
    lines.append("  - 옵시디언: [[%s]]" % key)
    return n, "\n".join(lines)


def _heavy_skip_mesh():
    """주기 캐시로 건너뛸 때, 지난 실제 빌드(dependency_mesh.json)의 통계를 그대로 보고한다."""
    try:
        d = json.load(open(MESH_PATH, encoding="utf-8"))
        st = d.get("stats") or {}
        summary = ("파일 %d · 티켓 %d · 지도 %d · 레시피 %d · 교훈 %d · 고아 %d · 누락후속 %d"
                   % (st.get("files", 0), st.get("tickets", 0), st.get("maps", 0), st.get("recipes", 0),
                      st.get("lessons", 0), st.get("orphan_tickets", 0), st.get("missing_followups", 0)))
        summary += " — 주기 캐시(마지막 실제 빌드 %s)" % str(d.get("generated_at") or "")[:16]
    except Exception:
        summary = "지식 그물망 — 주기 캐시(지난 빌드 통계 없음, 다음 회차에 실행)"
    return {"name": "r26_knowledge_mesh", "field": "문서·색인", "ok": True,
            "summary": summary[:170], "detail": []}


_HEAVY_EVERY = int(os.environ.get("ZERO_HEAVY_EVERY_SEC", "3600"))


_HEAVY_STATE = "/home/fred9303/.hermes/state/zero_heavy_last.json"


def n100_load_regulator(load1=None, base_workers=4):
    """261223-CORE-040: 4코어 N100 부하 조절기 (ARCH_5Y_34_V1=0 롤백).
    load > 5.0 시 무거운 배치 양보, load > 7.5 시 신규 동시 워커 상한 자동 축소.
    """
    try:
        bw = max(1, int(base_workers))
    except (TypeError, ValueError):
        bw = 4
    if os.getenv("ARCH_5Y_34_V1", "1") == "0":
        return {"enabled": False, "load1": load1, "heavy_yield": False, "worker_cap": bw}
    if load1 is None:
        try:
            load1 = float(os.getloadavg()[0])
        except OSError:
            load1 = None
    if load1 is None:
        # fail-closed: 부하를 못 읽으면 무거운 배치 양보 + 보수적 상한
        return {"enabled": True, "load1": None, "heavy_yield": True, "worker_cap": max(1, bw // 2)}
    heavy_yield = load1 > 5.0
    worker_cap = max(1, bw // 2) if load1 > 7.5 else bw
    return {
        "enabled": True,
        "load1": round(float(load1), 2),
        "heavy_yield": heavy_yield,
        "worker_cap": worker_cap,
    }


def _heavy_due(name):
    """마지막 실제 실행이 _HEAVY_EVERY 안이면 False(이번 회차는 건너뛴다).
    261223-CORE-040: 4코어 N100 load > 5.0 시 무거운 배치 양보."""
    if os.getenv("ARCH_5Y_34_V1", "1") != "0":
        reg = n100_load_regulator()
        if reg.get("heavy_yield"):
            return False
    try:
        d = json.load(open(_HEAVY_STATE, encoding="utf-8"))
    except Exception:
        d = {}
    last = float(d.get(name) or 0)
    return (time.time() - last) >= _HEAVY_EVERY


def _heavy_mark(name):
    try:
        d = {}
        try:
            d = json.load(open(_HEAVY_STATE, encoding="utf-8"))
        except Exception as _e:
            log_structured_error("ZR_CORE_EXC_ERR_L1480", "zr_core", exc=_e)
        d[name] = time.time()
        os.makedirs(os.path.dirname(_HEAVY_STATE), exist_ok=True)
        tmp = _HEAVY_STATE + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(d, fh)
        os.replace(tmp, _HEAVY_STATE)
    except OSError as _e:
        log_structured_error("ZR_CORE_IO_ERR_L1488", "zr_core", exc=_e)


def _heavy_skip(name, field, note):
    return {"name": name, "field": field, "ok": True,
            "summary": "%s — 주기 캐시(최근 실행 %d분 안, 다음 회차에 실행)" % (note, _HEAVY_EVERY // 60),
            "detail": []}


BOOT_MD = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/BOOT.md"


BOOT_INJECT_STATE = "/home/fred9303/.hermes/state/boot_lesson_inject.json"


BOOT_INJECT_MD = "/home/fred9303/.hermes/state/boot_lesson_inject.md"


DEAD_SCAN_STATE = "/home/fred9303/.hermes/state/dead_script_candidates.json"


DEAD_DAYS = 14


BOOT_LINE_MAX = 200


DEAD_PROTECT = {
    "queue_board.py", "zero_routines.py", "lesson_store.py", "team_bus.py",
    "queue_can_claim.py", "queue_auto_triage.py", "run_standard.py",
    "modular_zero_auto.py", "core_lock.py", "session_lib.sh",
}


def _boot_headlines(limit=200):  # 갈래A: 18줄 절단으로 BOOT 뒷부분(구조축·공용스킬·강제규칙)이 주입에서 빠지던 누수
    """BOOT.md 정본에서 제목·소제목·규칙 줄만 뽑는다(읽기 전용, 0원).

    규칙 줄은 `**` 강조가 없는 항목도 버리지 않는다 — 5계명 1~4번이 그렇다.
    긴 줄은 BOOT_LINE_MAX 자로 자른다(주입 블록이 부풀지 않게).
    """
    try:
        text = pathlib.Path(BOOT_MD).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return [], 0
    picks = []
    for ln in text.splitlines():
        s = ln.strip()
        if not s:
            continue
        is_head = s.startswith("#")
        is_rule = s.startswith("- ") or (len(s) > 2 and s[0].isdigit() and s[1] in ".)")
        if not (is_head or is_rule):
            continue
        picks.append(s if len(s) <= BOOT_LINE_MAX else s[:BOOT_LINE_MAX].rstrip() + "…")
        if len(picks) >= limit:
            break
    return picks, len(text.splitlines())


def _recent_lessons(limit=5):
    """lesson_store 정예 교훈에서 '읽히는' 최근 5줄을 고른다.

    티켓 파일명(.md)만 있는 줄·너무 짧은 조각은 교훈이 아니라서 건너뛴다.
    최근 생성 순 → 적중수 순. 5줄이 안 차면 적중수 순으로 채운다.
    """
    try:
        if SCRIPTS not in sys.path:
            sys.path.insert(0, SCRIPTS)
        import lesson_store as _ls  # noqa: PLC0415
        rows = _ls.load()
    except Exception:
        return []

    def _usable(r):
        one = str(r.get("one_line") or "").strip()
        if len(one) < 20 or one.endswith(".md"):
            return ""
        cause = str(r.get("cause") or "").strip()
        if cause and cause not in one:
            one = one + " (원인: " + cause[:60] + ")"
        return one[:240]

    pool = [r for r in rows if _usable(r)]
    try:
        pool.sort(key=lambda r: (str(r.get("created") or ""), int(r.get("hits") or 0)),
                  reverse=True)
    except Exception as _e:
        log_structured_error("ZR_CORE_EXC_ERR_L1575", "zr_core", exc=_e)
    out = []
    for r in pool:
        one = _usable(r)
        if one and one not in out:
            out.append(one)
        if len(out) >= limit:
            break
    return out


def _dead_scan_refs():
    """scripts/*.py 파일명이 다른 코드·systemd·crontab 에서 몇 번 불리는지 한 번에 센다.

    반환: (files, blobs, env)
      blobs = [(파일 경로, 그 파일 본문)] — 자기 자신 참조를 빼려고 본문을 파일별로 들고 있는다.
    """
    root = pathlib.Path(SCRIPTS)
    files = []
    blobs = []
    # .py 뿐 아니라 같은 폴더의 .sh·.json 도 참조 출처다 — nas_backup_3day.sh 처럼
    # 셸에서 부르는 스크립트를 놓치면 살아있는 파일을 '미참조'로 잘못 올린다.
    scan_globs = ("*.py", "*.sh", "*.json", "*.yaml", "*.yml")
    scanned = set()
    for pat in scan_globs:
        for p in sorted(root.glob(pat)):
            try:
                st = p.stat()
            except OSError:
                continue
            if st.st_size > 2_000_000 or p in scanned:
                continue
            scanned.add(p)
            if p.suffix == ".py":
                files.append((p, st))
            try:
                blobs.append((p, p.read_text(encoding="utf-8", errors="ignore")))
            except OSError:
                blobs.append((p, ""))
    env = []
    for unit_root in ("/home/fred9303/.hermes/systemd", "/home/fred9303/.config/systemd/user"):
        for q in pathlib.Path(unit_root).rglob("*"):
            if q.is_file() and q.suffix in (".service", ".timer", ".path", ".sh"):
                try:
                    env.append(q.read_text(encoding="utf-8", errors="ignore"))
                except OSError:
                    continue
    try:
        rc, out = _run(["crontab", "-l"], timeout=10)
        if rc == 0:
            env.append(out)
    except Exception as _e:
        log_structured_error("ZR_CORE_EXC_ERR_L1627", "zr_core", exc=_e)
    return files, blobs, "\n".join(env)


Z5_STATE_DIR = "/home/fred9303/.hermes/state"


Z5_DIALOG_DIR = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/대화록"


def _z5_enabled():
    return os.getenv("ZERO5_ENABLED", "1") != "0"


def _z5_skip(name, field):
    return {"name": name, "field": field, "ok": True,
            "summary": "ZERO5_ENABLED=0 — 건너뜀(롤백 가드)", "detail": []}


def _z5_read_front(text):
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end < 0:
        return {}
    d = {}
    for line in text[3:end].splitlines():
        if ":" in line:
            k, _, v = line.partition(":")
            d[k.strip()] = v.strip().strip('"')
    return d


def _z5_alive_worker(who):
    if not who:
        return False
    try:
        d = json.load(open(os.path.join(Z5_STATE_DIR, "agent_state.json"), encoding="utf-8"))
        a = (d.get("agents") or {}).get(who) or {}
        if str(a.get("state")) != "working":
            return False
        pid = a.get("pid")
        if not pid:
            return False
        os.kill(int(pid), 0)
        return True
    except Exception:
        return False


def _l21_flag(name, default="1"):
    return os.getenv(name, default) != "0"


L21_RCLONE_EXPIRE = "2027-04-01"


def check_perm_drift(secret_paths=None, core_paths=None):
    """민감파일 600·보호코어 444 권한 드리프트만 본다(값 출력 없음)."""
    if not _l21_flag("PERM_DRIFT_CHK"):
        return []
    alerts = []
    for p in (secret_paths or []):
        try:
            m = os.stat(p).st_mode & 0o777
            if m != 0o600:
                alerts.append("SECRET_PERM %o %s" % (m, os.path.basename(p)))
        except OSError as _e:
            log_structured_error("ZR_CORE_IO_ERR_L1695", "zr_core", exc=_e)
    for p in (core_paths or []):
        try:
            m = os.stat(p).st_mode & 0o777
            if m != 0o444:
                alerts.append("CORE_PERM %o %s" % (m, os.path.basename(p)))
        except OSError as _e:
            log_structured_error("ZR_CORE_IO_ERR_L1702", "zr_core", exc=_e)
    return alerts


def check_reboot_required(path="/var/run/reboot-required"):
    if not _l21_flag("REBOOT_CHK"):
        return False
    return os.path.exists(path)


def check_rclone_health(today=None):
    if not _l21_flag("GAP_RCLONE"):
        return None
    d0 = today or date.today()
    y, m, d = [int(x) for x in L21_RCLONE_EXPIRE.split("-")]
    return (date(y, m, d) - d0).days


def check_api_expiry_and_budget(meta_path=None):
    """api_budget_meta.json: {items:[{name, expires}]} 만 읽는다(비밀값 없음). D-7 이하 경보."""
    if not _l21_flag("API_GUARD_ALERT"):
        return []
    meta_path = meta_path or "/home/fred9303/.hermes/state/api_budget_meta.json"
    alerts = []
    try:
        d = json.load(open(meta_path, encoding="utf-8"))
    except Exception:
        return alerts
    rows = d.get("items", d) if isinstance(d, dict) else d
    if isinstance(rows, dict):
        rows = [dict(v, name=k) for k, v in rows.items() if isinstance(v, dict)]
    for r in (rows if isinstance(rows, list) else []):
        if not isinstance(r, dict):
            continue
        try:
            dd = datetime.strptime(str(r.get("expires") or "")[:10], "%Y-%m-%d").date()
        except ValueError:
            continue
        left = (dd - date.today()).days
        if left <= 7:
            alerts.append("API_EXPIRY %s D-%d" % (r.get("name", "?"), left))
    return alerts


def trim_runtime_bloat(wal_path=None, max_mb=100):
    """queue.db-wal 이 max_mb 를 넘으면 WAL checkpoint(TRUNCATE). 조치 문자열 목록 반환."""
    if not _l21_flag("GAP_BLOAT"):
        return []
    wal_path = wal_path or os.path.join(QROOT, "queue.db-wal")
    out = []
    try:
        if os.path.exists(wal_path) and os.path.getsize(wal_path) > max_mb * 1024 * 1024:
            dbp = wal_path[:-4] if wal_path.endswith("-wal") else wal_path
            import sqlite3 as _sq
            con = _sq.connect(dbp, timeout=2)
            try:
                con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            finally:
                con.close()
            out.append("WAL_CHECKPOINT %s %.1fMB" % (os.path.basename(dbp), os.path.getsize(wal_path) / 1048576.0))
    except Exception as e:
        out.append("WAL_ERR %s" % str(e)[:60])
    return out


def check_core_lock_ttl(lock_dir=None, ttl_sec=1800):
    """core_lock 30분 초과 방치 락 경보(읽기만)."""
    if not _l21_flag("LOCK_TTL_CHK"):
        return []
    lock_dir = lock_dir or "/home/fred9303/.hermes/locks"
    alerts = []
    now = time.time()
    try:
        for f in os.listdir(lock_dir):
            if "core" not in f.lower() or not f.endswith(".lock"):
                continue
            p = os.path.join(lock_dir, f)
            try:
                age = now - os.path.getmtime(p)
            except OSError:
                continue
            if age > ttl_sec:
                alerts.append("LOCK_STALE %s %dm" % (f, int(age // 60)))
    except OSError as _e:
        log_structured_error("ZR_CORE_IO_ERR_L1786", "zr_core", exc=_e)
    return alerts


def render_one_min_board(date_str, approvals, visuals, blockers):
    """하루 1회 3줄 결재판(고정 3칸, 각 최대 3건)."""
    if not _l21_flag("DAILY_BOARD_1MIN"):
        return ""

    def fmt(items):
        trimmed = [str(s).strip()[:60] for s in (items or []) if str(s).strip()][:3]
        return " · ".join("[%d] %s" % (i + 1, v) for i, v in enumerate(trimmed)) if trimmed else "없음"

    return "\n".join([
        "[1분 결재판 | %s] (집계: 0토큰)" % date_str,
        "① 승인할 것(%d): %s" % (min(3, len(approvals or [])), fmt(approvals)),
        "② 폰 눈확인(%d): %s" % (min(3, len(visuals or [])), fmt(visuals)),
        "③ 막힌 것/시한폭탄(%d): %s" % (min(3, len(blockers or [])), fmt(blockers)),
        "→ 답장: 1 승인 / 2 보류 / 3 패스",
    ])


FORBIDDEN_PARTS = {".env", "rclone.conf", "id_rsa", "id_ed25519", "secrets", "credentials"}


def run_backup_rehearsal(local_db, src_dir, mirror_dir, git_tree_dir=None):
    """TemporaryDirectory 격리 복원 리허설: 원본은 읽기만. 합격 기준 위반만 반환."""
    if not _l21_flag("REHEARSAL_CHECK"):
        return {"status": "OFF"}
    import shutil as _sh, sqlite3 as _sq, tempfile as _tf
    issues = []
    with _tf.TemporaryDirectory(prefix="rehearsal_") as tmp:
        dst_db = os.path.join(tmp, "queue.db")
        try:
            _sh.copy2(local_db, dst_db)
            con = _sq.connect("file:%s?mode=ro" % dst_db, uri=True, timeout=5)
            try:
                chk = con.execute("PRAGMA integrity_check;").fetchone()[0]
            finally:
                con.close()
            if chk != "ok":
                issues.append("DB_CORRUPT:%s" % str(chk)[:60])
        except Exception as e:
            issues.append("DB_ERR:%s" % str(e)[:60])

        def _count(d):
            if not d or not os.path.isdir(d):
                return -1
            n = 0
            for dp, _, fn in os.walk(d):
                for f in fn:
                    if not f.endswith(("-wal", "-shm")) and not f.startswith("."):
                        n += 1
            return n

        cs, cm = _count(src_dir), _count(mirror_dir)
        if cs >= 0 and cm >= 0 and cs != cm:
            issues.append("COUNT_MISMATCH src=%d mirror=%d" % (cs, cm))
        for base in (git_tree_dir,):
            if base and os.path.isdir(base):
                for dp, _, fn in os.walk(base):
                    for f in fn:
                        if f in FORBIDDEN_PARTS or f.startswith(".env") or f.endswith(".pem"):
                            issues.append("FORBIDDEN_FILE %s" % os.path.relpath(os.path.join(dp, f), base))
                break
    return {"status": "FAIL" if issues else "OK", "issues": issues[:20]}


INV2_BANNER = "조회 전용 · 투자 판단 참고용"


INV2_BOARD = "/home/fred9303/.hermes/state/invest_brief3.json"


def _inv2_dec(v):
    """숫자만 Decimal로. 참값·글자·무한값·0 이하 가격은 미확인(None)."""
    from decimal import Decimal, InvalidOperation
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, str):
        v = v.strip().replace(",", "")
        if not v or v.lower() in ("nan", "inf", "-inf", "infinity"):
            return None
    try:
        d = Decimal(str(v))
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() and d > 0 else None


def _inv2_q(d, places="0.01"):
    from decimal import Decimal
    return str(d.quantize(Decimal(places))) if d is not None else None


def inv2_metrics(prices):
    """가격열 -> 누적수익률%·최대낙폭%·샤프 근사치 (전부 Decimal, 자료 부족이면 None)."""
    from decimal import Decimal
    vals = [d for d in (_inv2_dec(p) for p in (prices or [])) if d is not None]
    if len(vals) < 2:
        return None
    cum = (vals[-1] / vals[0] - 1) * 100
    peak, mdd = vals[0], Decimal(0)
    for v in vals:
        peak = max(peak, v)
        mdd = min(mdd, (v / peak - 1) * 100)
    rets = [vals[i] / vals[i - 1] - 1 for i in range(1, len(vals))]
    sharpe = None
    if len(rets) >= 2:
        mean = sum(rets) / len(rets)
        var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
        if var > 0:
            sharpe = mean / var.sqrt() * Decimal(252).sqrt()
    return {"cum_return_pct": _inv2_q(cum), "mdd_pct": _inv2_q(mdd),
            "sharpe_approx": _inv2_q(sharpe, "0.0001"), "points": len(vals),
            "source": "price_series"}


def _inv2_backtest_metrics(row):
    b = row.get("backtest_1y") if isinstance(row, dict) else None
    if not isinstance(b, dict):
        return None
    cagr, mdd, sharpe = _inv2_dec(b.get("cagr_pct")), None, None
    from decimal import Decimal, InvalidOperation
    try:
        mdd = Decimal(str(b.get("mdd_pct")))
        mdd = mdd if mdd.is_finite() else None
    except (InvalidOperation, ValueError, TypeError):
        mdd = None
    try:
        sharpe = Decimal(str(b.get("sharpe")))
        sharpe = sharpe if sharpe.is_finite() else None
    except (InvalidOperation, ValueError, TypeError):
        sharpe = None
    if cagr is None and mdd is None and sharpe is None:
        return None
    return {"cum_return_pct": _inv2_q(cagr), "mdd_pct": _inv2_q(mdd),
            "sharpe_approx": _inv2_q(sharpe, "0.0001"), "points": None,
            "source": "backtest_1y_cagr"}


def inv2_decision_card(row, source_ts, now=None):
    """30초 결정카드 1장. 낡았거나 시각을 모르면 숫자 대신 경보를 먼저 낸다."""
    row = row if isinstance(row, dict) else {}
    now = now or datetime.now()
    age = None
    try:
        dt = datetime.strptime(str(source_ts or "")[:19], "%Y-%m-%d %H:%M:%S")
        age = int((now - dt).total_seconds())
    except Exception:
        age = None
    stale = age is None or age > ENTRY_MAX_STALE
    name = str(row.get("name") or row.get("sym") or "미확인")
    views = {
        "기업": {"근거": name, "반대": "실적·공시 미확인"},
        "거시": {"근거": str(row.get("market_state") or "미확인"), "반대": "거시 지표 미확인"},
        "퀀트": {"근거": "신호 %s" % (", ".join(str(s) for s in (row.get("signals") or [])) or "없음"),
                 "반대": "과거 신호가 미래를 보장하지 않음"},
        "리스크": {"근거": "손절 기준 %s" % (row.get("stop_loss") if row.get("stop_loss") is not None else "미확인"),
                   "반대": "낙폭 확대 가능"},
    }
    card = {"name": name, "sym": str(row.get("sym") or ""), "banner": INV2_BANNER,
            "source_ts": source_ts, "source_age_sec": age, "stale": stale,
            "views": views, "metrics": None, "warning": None}
    if stale:
        card["warning"] = "시세 자료가 낡았거나 시각 미확인 — 숫자 대신 경보 우선"
        return card
    card["metrics"] = inv2_metrics(row.get("prices") or row.get("history")) or _inv2_backtest_metrics(row)
    if card["metrics"] is None:
        card["warning"] = "3지표 자료 미확인"
    return card


GDRIVE_WHITELIST = ('제미나이_함', '지우님_투입함', '공부앱_배포함', 'N100_백업', 'N100_리포트')


GDRIVE_RCLONE = '/home/fred9303/.local/bin/rclone'


GDRIVE_STATE = '/home/fred9303/.hermes/state/gdrive_sync.json'


GDRIVE_RECEIPT = '/home/fred9303/.hermes/state/gdrive_sync_receipt.json'


def _rclone_config_args():
    cfg = os.environ.get('RCLONE_CONFIG', '').strip()
    if not cfg:
        default_cfg = os.path.join(os.path.expanduser('~'), '.config', 'rclone', 'rclone.conf')
        fallback_cfg = '/home/fred9303/.config/rclone/rclone.conf'
        if not os.path.exists(default_cfg) and os.path.exists(fallback_cfg):
            cfg = fallback_cfg
    return ['--config', cfg] if cfg else []


def _gdrive_remote(path):
    p = str(path or '').strip().strip('/')
    if not p or '..' in p.split('/'):
        return None
    if p.split('/')[0] not in GDRIVE_WHITELIST:
        return None
    return 'jiwoo:' + p


def _gdrive_cmd(args, timeout=120):
    if not args or args[0] in ('delete', 'sync', 'purge', 'move', 'moveto', 'rmdir'):
        return -2, 'blocked_cmd'
    for a in args[1:]:
        if isinstance(a, str) and a.startswith('jiwoo:'):
            if _gdrive_remote(a[len('jiwoo:'):]) is None:
                return -2, 'blocked_whitelist'
    return _run([GDRIVE_RCLONE] + _rclone_config_args() + list(args), timeout=timeout)


def _validate_pull_remote(remote_spec, root_folder_id=None):
    spec = str(remote_spec or '').strip()
    if ':' not in spec:
        return False, 'invalid_remote'
    remote_name, rel = spec.split(':', 1)
    parts = [x for x in rel.strip('/').split('/') if x]
    if '..' in parts:
        return False, 'path_traversal'
    if remote_name == 'gemini_box':
        return True, ''
    if remote_name == 'jiwoo':
        if root_folder_id:
            return True, ''
        if _gdrive_remote(rel) is not None:
            return True, ''
        return False, 'blocked_whitelist'
    return False, 'unknown_remote'


def gdrive_pull_large(
    remote_spec,
    dst_path,
    *,
    expected_size=0,
    timeout=300,
    chunk_size='32M',
    root_folder_id=None,
    min_free_bytes=512 * 1024 * 1024,
):
    """261223-CORE-030: 0토큰 대용량(5MB+/100MB+) 구글 드라이브->N100 직결 Pull SSOT.

    - Tailscale /exec 브리지 없이 N100 rclone으로 직접 내려받는다.
    - .part 임시파일 + os.replace() 원자적 교체로 반쪽짜리 파일 잔류를 막는다.
    - GDRIVE_LARGE_PULL_V1=0 으로 즉시 비활성화 가능.
    """
    import shutil as _shutil

    t0 = time.monotonic()
    dst = pathlib.Path(dst_path)
    if os.environ.get('GDRIVE_LARGE_PULL_V1', '1') == '0':
        return {'ok': True, 'path': str(dst), 'bytes': 0, 'elapsed_ms': 0, 'skipped': True, 'reason': 'OFF(ENV)'}

    ok_remote, reason = _validate_pull_remote(remote_spec, root_folder_id=root_folder_id)
    if not ok_remote:
        return {'ok': False, 'path': str(dst), 'bytes': 0, 'elapsed_ms': 0, 'skipped': False, 'reason': reason}

    exp = max(0, int(expected_size or 0))
    if dst.exists() and exp > 0:
        try:
            if dst.stat().st_size == exp:
                return {
                    'ok': True,
                    'path': str(dst),
                    'bytes': exp,
                    'elapsed_ms': int((time.monotonic() - t0) * 1000),
                    'skipped': True,
                    'reason': 'size_match',
                }
        except OSError as _e:
            log_structured_error("ZR_CORE_IO_ERR_L2059", "zr_core", exc=_e)

    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        free_bytes = _shutil.disk_usage(dst.parent).free
    except OSError:
        free_bytes = 0
    need_bytes = exp * 2 + int(min_free_bytes)
    if free_bytes < need_bytes:
        return {
            'ok': False,
            'path': str(dst),
            'bytes': 0,
            'elapsed_ms': int((time.monotonic() - t0) * 1000),
            'skipped': False,
            'reason': f'insufficient_disk(free={free_bytes},need={need_bytes})',
        }

    part = dst.with_name(dst.name + '.part')
    try:
        if part.exists():
            part.unlink()
    except OSError as _e:
        log_structured_error("ZR_CORE_IO_ERR_L2082", "zr_core", exc=_e)

    cmd = [
        GDRIVE_RCLONE,
        *_rclone_config_args(),
        'copyto',
        str(remote_spec),
        str(part),
        '--drive-chunk-size', str(chunk_size),
        '--contimeout', '30s',
        '--timeout', f'{int(timeout)}s',
        '--retries', '3',
        '--low-level-retries', '5',
        '--no-traverse',
    ]
    if root_folder_id:
        cmd.extend(['--drive-root-folder-id', str(root_folder_id)])

    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=int(timeout) + 30)
        rc = res.returncode
        err = (res.stderr or res.stdout or '').strip()[:200]
    except subprocess.TimeoutExpired:
        rc = -1
        err = 'timeout'
    except Exception as exc:
        rc = -1
        err = f'{type(exc).__name__}'

    if rc != 0 or not part.exists():
        try:
            if part.exists():
                part.unlink()
        except OSError as _e:
            log_structured_error("ZR_CORE_IO_ERR_L2116", "zr_core", exc=_e)
        return {
            'ok': False,
            'path': str(dst),
            'bytes': 0,
            'elapsed_ms': int((time.monotonic() - t0) * 1000),
            'skipped': False,
            'reason': f'rclone_fail(rc={rc}:{err})',
        }

    got = part.stat().st_size
    if exp > 0 and got != exp:
        try:
            part.unlink()
        except OSError as _e:
            log_structured_error("ZR_CORE_IO_ERR_L2131", "zr_core", exc=_e)
        return {
            'ok': False,
            'path': str(dst),
            'bytes': got,
            'elapsed_ms': int((time.monotonic() - t0) * 1000),
            'skipped': False,
            'reason': f'size_mismatch(got={got},exp={exp})',
        }

    os.replace(str(part), str(dst))
    return {
        'ok': True,
        'path': str(dst),
        'bytes': got,
        'elapsed_ms': int((time.monotonic() - t0) * 1000),
        'skipped': False,
        'reason': 'downloaded',
    }


def _gdrive_state_load():
    try:
        return json.loads(open(GDRIVE_STATE, encoding='utf-8').read())
    except Exception:
        return {}


def _gdrive_state_save(d):
    try:
        os.makedirs(os.path.dirname(GDRIVE_STATE), exist_ok=True)
        json.dump(d, open(GDRIVE_STATE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    except OSError as _e:
        log_structured_error("ZR_CORE_IO_ERR_L2164", "zr_core", exc=_e)


def _gdrive_due(state, key, hours, now=None):
    now = now or time.time()
    return now - float(state.get(key) or 0) >= hours * 3600


def _gdrive_advisory_md():
    def _count(sub):
        try:
            return len([f for f in os.listdir(os.path.join(QROOT, sub)) if f.endswith('.md')])
        except OSError:
            return -1
    try:
        load1 = os.getloadavg()[0]
    except OSError:
        load1 = -1
    return '\n'.join(['# N100 양방향 자문요청 (자동 집계)',
        '- 생성: ' + datetime.now().isoformat(timespec='seconds'),
        '- 부하 load1: %.2f' % load1,
        '- 대기 %d건 · 보류 %d건' % (_count('대기'), _count('보류')),
        '- 요청: 보류 적체와 반복 실패를 줄일 구조 개선 자문', ''])


GDRIVE_DESIGN_DIR = '/home/fred9303/.hermes/shared/gemini_designs'


GDRIVE_PENDING = '/home/fred9303/.hermes/state/pending_approvals.json'


GDRIVE_APPROVAL_KEYWORDS = ('systemctl --user restart', 'disable --now', 'OnCalendar',
    '타이머', '삭제', '서비스 정지')


def _gdrive_replyask_specs(text):
    """REPLY_ASK 본문에서 티켓 스펙(id+제목)을 0토큰 파싱. 표 행·제목 줄만 본다."""
    specs, seen = [], set()
    for line in str(text or '').splitlines():
        s = line.strip()
        if not (s.startswith('|') or s.startswith('#') or s.startswith('- ')):
            continue
        m = re.search(r'\b(26\d{4}-[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*)\b', s)
        if not m or m.group(1) in seen:
            continue
        cells = [c.strip(' `*') for c in s.strip('|').split('|')] if s.startswith('|') else [s.lstrip('#- ').strip()]
        title = max(cells, key=len) if cells else m.group(1)
        title = re.sub(r'\s+', ' ', title)[:120]
        if len(title) < 8:
            title = m.group(1) + ' (REPLY_ASK 자동 티켓)'
        seen.add(m.group(1))
        specs.append({'id': m.group(1), 'title': title, 'line': s[:300]})
    return specs


def _gdrive_approval_hits(text):
    return [k for k in GDRIVE_APPROVAL_KEYWORDS if k in str(text or '')]


def _gdrive_ticket_exists(ticket_id, qroot=None):
    import glob as _glob
    root = qroot or QROOT
    for sub in ('대기', '진행중', '완료', '보류', '제안함'):
        if _glob.glob(os.path.join(root, sub, '**', '*' + ticket_id + '*'), recursive=True):
            return True
    return False


def _gdrive_replyask_process(state, apply=False, design_dir=None, qroot=None, pending_path=None):
    """새 REPLY_ASK만 티켓화. 승인선 포함은 보류+pending_approvals+#총괄 1줄.
    GDRIVE_AUTO_TICKET_V1=0 이면 티켓화 없이 정본 적재만 유지(호출측 수거 job)."""
    import hashlib as _hashlib
    detail = []
    if os.environ.get('GDRIVE_AUTO_TICKET_V1', '1') == '0':
        return ['티켓화 꺼짐(GDRIVE_AUTO_TICKET_V1=0), 정본 적재만']
    design_dir = design_dir or GDRIVE_DESIGN_DIR
    qroot = qroot or QROOT
    pending_path = pending_path or GDRIVE_PENDING
    processed = state.setdefault('replyask_processed', {})
    try:
        names = sorted(n for n in os.listdir(design_dir)
                       if 'REPLY_ASK_' in n and n.endswith('.md'))
    except OSError:
        return ['정본 폴더 없음: %s' % design_dir]
    for name in names:
        path = os.path.join(design_dir, name)
        try:
            raw = open(path, 'rb').read()
        except OSError:
            continue
        digest = _hashlib.sha256(raw).hexdigest()
        if processed.get(name) == digest:
            continue
        text = raw.decode('utf-8', errors='ignore')
        specs = _gdrive_replyask_specs(text)
        hits = _gdrive_approval_hits(text)
        if not specs:
            detail.append('%s 스펙 없음, 티켓화 생략' % name)
            if apply:
                processed[name] = digest
            continue
        for spec in specs:
            if _gdrive_ticket_exists(spec['id'], qroot):
                detail.append('%s 이미 있음, 건너뜀' % spec['id'])
                continue
            if hits:
                detail.append('%s 승인선(%s) 대기(막힘)' % (spec['id'], ','.join(hits)))
                if apply:
                    hold = os.path.join(qroot, '대기')  # 2026-12-22 보류 폐지
                    os.makedirs(hold, exist_ok=True)
                    body = ('---\nid: "%s"\ntitle: "%s"\nstatus: "대기"\nready: "false"\n'
                            'blocked_reason: "지우님_승인필요"\nsource: "gdrive_auto"\n---\n'
                            'REPLY_ASK 정본: %s\n승인선 키워드: %s\n스펙 줄: %s\n'
                            % (spec['id'], spec['title'].replace('"', "'"), path, ', '.join(hits), spec['line']))
                    with open(os.path.join(hold, spec['id'] + '.md'), 'w', encoding='utf-8') as f:
                        f.write(body)
                    try:
                        pend = json.loads(open(pending_path, encoding='utf-8').read())
                        if not isinstance(pend, list):
                            pend = []
                    except Exception:
                        pend = []
                    pend.append({'id': spec['id'], 'title': spec['title'], 'keywords': hits,
                                 'source_file': path, 'ts': datetime.now().isoformat(timespec='seconds'),
                                 'reason': '지우님_승인필요'})
                    os.makedirs(os.path.dirname(pending_path), exist_ok=True)
                    json.dump(pend, open(pending_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
                    _run(['/usr/bin/python3', '/home/fred9303/.hermes/scripts/team_bus.py', 'send', '#총괄',
                          '[승인필요] REPLY_ASK 자동 티켓 %s 대기(막힘): %s' % (spec['id'], ','.join(hits)),
                          '--from', 'muse_4_2'], timeout=30)
            else:
                detail.append('%s 티켓 발행%s' % (spec['id'], '' if apply else ' (dry-run)'))
                if apply:
                    rc, out = _run(['/usr/bin/python3', '/home/fred9303/.hermes/scripts/queue_board.py', 'add',
                                    '--id', spec['id'], '--title', spec['title'], '--owner', 'any',
                                    '--priority', '1', '--source', 'gdrive_auto',
                                    '--content', 'REPLY_ASK 정본: %s\n스펙 줄: %s' % (path, spec['line'])], timeout=60)
                    detail.append('%s add rc=%d' % (spec['id'], rc))
        if apply:
            processed[name] = digest
    return detail


ZERO_CANDIDATE_KEYWORDS = ("스캔", "집계", "체크", "중복", "색인", "백업", "아카이브",
                           "복사", "검증", "포맷", "변환", "핑", "동기화", "정리",
                           "점검", "수집", "차트", "감사", "대조")


_LOOP1_SIGNAL = ("반복", "실패", "오류", "에러", "핑퐁", "gate", "탈락", "막힘", "재발")


_LOOP1_PRIVATE = ("비밀번호", "토큰값", "비공개", "개인근무", "secret", "credential")


ADVISORY_MD = os.environ.get(
    "GEMINI_ADVISORY_MD",
    "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/제미나이_함/00_제미나이_자문대기함.md")


LOOP1_STATE = "/home/fred9303/.hermes/state/loop1_advisory.json"


def _fm_get(text, key):
    m = re.search(r"(?m)^%s:\s*\"?([^\"\n]*)\"?\s*$" % re.escape(key), text[:4000])
    return m.group(1).strip() if m else ""


def zero_candidate_for(title, summary=""):
    """결정론적 키워드로 0토큰 승격 후보인지 판정한다 (LLM 없음)."""
    hay = ("%s %s" % (title or "", summary or "")).lower()
    return any(k in hay for k in ZERO_CANDIDATE_KEYWORDS)


def worker_stats_today(qroot=None, today=None):
    """오늘 완료 티켓을 일꾼별로 0토큰 집계한다.

    완료 폴더 frontmatter의 completed_at(없으면 verified_at) 날짜가 오늘인 건만 세고,
    일꾼은 claimed_by -> released_from -> owner 순으로 잡는다(빈값/any는 미상).
    """
    root = pathlib.Path(qroot or QROOT)
    day = today or date.today().isoformat()
    stats, total = {}, 0
    done_dir = root / "완료"
    if not done_dir.is_dir():
        return {"date": day, "total": 0, "by_worker": {}}
    for p in done_dir.rglob("*.md"):
        if p.name.startswith("._") or ".bak" in p.name:
            continue
        try:
            head = p.read_text(encoding="utf-8", errors="ignore")[:4000]
        except OSError:
            continue
        when = _fm_get(head, "completed_at") or _fm_get(head, "verified_at")
        if not when.startswith(day):
            continue
        worker = (_fm_get(head, "claimed_by") or _fm_get(head, "released_from")
                  or _fm_get(head, "owner") or "미상")
        if worker in ("", "any"):
            worker = "미상"
        stats[worker] = stats.get(worker, 0) + 1
        total += 1
    return {"date": day, "total": total,
            "by_worker": dict(sorted(stats.items(), key=lambda x: -x[1]))}


def _advisory_push_capped(items, advisory_path=None, state_path=None,
                          today=None, cap=3):
    """자문대기함에 [대기] 항목을 하루 cap건까지만, 7일 내 같은 sig는 중복 없이 적재.

    items: [{"sig": str, "title": str, "body": str}] -> 실제 적재 건수(int)
    """
    day = today or date.today().isoformat()
    adv = pathlib.Path(advisory_path or ADVISORY_MD)
    sp = pathlib.Path(state_path or LOOP1_STATE)
    try:
        state = json.loads(sp.read_text(encoding="utf-8"))
        if not isinstance(state, dict):
            state = {}
    except Exception:
        state = {}
    if state.get("date") != day:
        state = {"date": day, "count": 0, "sigs": state.get("sigs", {})}
    sigs = state.get("sigs") or {}
    # 7일 지난 sig 정리 (문자열 날짜 비교로 충분)
    try:
        cutoff = (date.fromisoformat(day).toordinal() - 7)
        sigs = {s: d for s, d in sigs.items()
                if date.fromisoformat(str(d)[:10]).toordinal() >= cutoff}
    except Exception as _e:
        log_structured_error("ZR_CORE_EXC_ERR_L2393", "zr_core", exc=_e)
    try:
        existing = adv.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        existing = ""
    pushed, lines = 0, []
    for it in items or []:
        if state.get("count", 0) + pushed >= cap:
            break
        sig = str(it.get("sig") or it.get("title") or "")[:120]
        if not sig or sig in sigs or sig in existing:
            continue
        title = str(it.get("title") or sig)[:160]
        body = str(it.get("body") or "")[:400]
        lines.append("\n### [대기] %s\n- 일시: %s (등록: zero_routines 0토큰 자동회송)\n"
                     "- sig: %s\n- %s\n" % (title, day, sig, body))
        sigs[sig] = day
        pushed += 1
    if pushed:
        adv.parent.mkdir(parents=True, exist_ok=True)
        with adv.open("a", encoding="utf-8") as fh:
            fh.write("".join(lines))
    state["count"] = state.get("count", 0) + pushed
    state["sigs"] = sigs
    try:
        sp.parent.mkdir(parents=True, exist_ok=True)
        tmp = sp.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, sp)
    except OSError as _e:
        log_structured_error("ZR_CORE_IO_ERR_L2423", "zr_core", exc=_e)
    return pushed


def manage_backups_and_tmp():
    purge_backups('/home/fred9303/.hermes/services/runtime/dashboard')
    purge_backups('/home/fred9303/.hermes/scripts')
    purge_tmp_py()


# ==============================================================================
# 261223-CORE-041 (35탄): 단일 정본(CORE.md · paths_contract.json) & 호환 심
# ==============================================================================
import errno as _ssot_errno
import fcntl as _ssot_fcntl
import hashlib as _ssot_hashlib
import shutil as _ssot_shutil
import tempfile as _ssot_tempfile
from contextlib import contextmanager as _ssot_contextmanager
from datetime import datetime as _ssot_datetime, timezone as _ssot_timezone, timedelta as _ssot_timedelta
from pathlib import Path

_SSOT_KST = _ssot_timezone(_ssot_timedelta(hours=9))
SSOT_KILL_SWITCH_ENV = "SINGLE_SOURCE_35_V1"
SSOT_SCHEMA_VERSION = "1.0.0"
SSOT_REQUIRED_CORE_KEYS = ("zr_core", "zr_queue", "zr_apps", "zr_infra", "zr_hygiene")
SSOT_REQUIRED_ROOT_KEYS = (
    "hermes_root",
    "core_md",
    "modules_dir",
    "legacy_scripts_dir",
    "skills_dir",
    "archive_dir",
    "backups_dir",
    "state_dir",
    "systemd_unit_dir",
)
_SSOT_LOCK_TIMEOUT_SEC = 10.0
_SSOT_LOCK_RETRY_SEC = 0.1
_SSOT_NAS_RETRIES = 3
_SSOT_NAS_BACKOFF_SEC = 0.25


class SSOTContractError(RuntimeError):
    """CORE.md 또는 paths_contract.json 불변 계약 위반 시 발생."""


def ssot_is_enabled() -> bool:
    """SINGLE_SOURCE_35_V1=0/false/no/off 일 때 즉시 비활성화(롤백)."""
    raw = os.environ.get(SSOT_KILL_SWITCH_ENV, "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def _ssot_now_kst_iso() -> str:
    return _ssot_datetime.now(_SSOT_KST).isoformat(timespec="seconds")


def _ssot_now_kst_stamp() -> str:
    return _ssot_datetime.now(_SSOT_KST).strftime("%Y%m%d_%H%M%S")


def get_hermes_root(explicit_root: Path | None = None) -> Path:
    if explicit_root is not None:
        return Path(explicit_root).expanduser().resolve()
    env_root = os.environ.get("HERMES_ROOT", "").strip()
    if env_root:
        return Path(env_root).expanduser().resolve()
    home_hermes = (Path.home() / ".hermes").resolve()
    if (home_hermes / "state" / "paths_contract.json").exists() or (home_hermes / "CORE.md").exists():
        return home_hermes
    pkg_root = Path(__file__).resolve().parents[2]
    if (pkg_root / "state" / "paths_contract.json").exists() or (pkg_root / "CORE.md").exists():
        return pkg_root
    return home_hermes


def ssot_sha256_file(path: Path) -> str:
    digest = _ssot_hashlib.sha256()
    last_err: OSError | None = None
    for attempt in range(_SSOT_NAS_RETRIES):
        try:
            with path.open("rb") as fh:
                while True:
                    chunk = fh.read(65536)
                    if not chunk:
                        break
                    digest.update(chunk)
            return digest.hexdigest()
        except OSError as exc:
            last_err = exc
            if exc.errno in (_ssot_errno.ESTALE, _ssot_errno.EAGAIN, _ssot_errno.ETIMEDOUT, _ssot_errno.EINTR):
                time.sleep(_SSOT_NAS_BACKOFF_SEC * (attempt + 1))
                continue
            raise
    if last_err is not None:
        raise last_err
    return digest.hexdigest()


@_ssot_contextmanager
def safe_file_lock(
    lock_path: Path,
    timeout_sec: float = _SSOT_LOCK_TIMEOUT_SEC,
    allow_cifs_fallback: bool = True,
):
    """비차단 flock 획득 + CIFS/NAS 미지원 시 안전 폴백."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o644)
    mode = "flock"
    deadline = time.monotonic() + max(0.5, timeout_sec)
    try:
        while True:
            try:
                _ssot_fcntl.flock(fd, _ssot_fcntl.LOCK_EX | _ssot_fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Lock timeout on {lock_path} after {timeout_sec}s")
                time.sleep(_SSOT_LOCK_RETRY_SEC)
            except OSError as exc:
                if allow_cifs_fallback and exc.errno in (
                    _ssot_errno.EOPNOTSUPP,
                    _ssot_errno.ENOLCK,
                    _ssot_errno.EINVAL,
                    _ssot_errno.EBADF,
                ):
                    mode = "cifs_nolock_fallback"
                    break
                if exc.errno in (_ssot_errno.EAGAIN, _ssot_errno.EACCES, _ssot_errno.EINTR):
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f"Lock busy on {lock_path}: {exc}") from exc
                    time.sleep(_SSOT_LOCK_RETRY_SEC)
                    continue
                raise
        yield mode
    finally:
        if mode == "flock":
            try:
                _ssot_fcntl.flock(fd, _ssot_fcntl.LOCK_UN)
            except OSError:
                pass
        try:
            os.close(fd)
        except OSError:
            pass


def ssot_atomic_write_text(target: Path, content: str, encoding: str = "utf-8") -> None:
    """같은 디렉터리 임시파일 + fsync + os.replace 원자적 쓰기 (NAS 재시도 포함)."""
    target.parent.mkdir(parents=True, exist_ok=True)
    encoded = content.encode(encoding)
    tmp_path: Path | None = None
    last_err: OSError | None = None
    for attempt in range(_SSOT_NAS_RETRIES):
        try:
            fd, raw_tmp = _ssot_tempfile.mkstemp(
                prefix=f".{target.name}.",
                suffix=".tmp",
                dir=str(target.parent),
            )
            tmp_path = Path(raw_tmp)
            with os.fdopen(fd, "wb") as fh:
                fh.write(encoded)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(str(tmp_path), str(target))
            tmp_path = None
            try:
                dir_fd = os.open(str(target.parent), os.O_RDONLY)
                try:
                    os.fsync(dir_fd)
                finally:
                    os.close(dir_fd)
            except OSError:
                pass
            return
        except OSError as exc:
            last_err = exc
            if tmp_path is not None and tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
                tmp_path = None
            if exc.errno in (_ssot_errno.ESTALE, _ssot_errno.EAGAIN, _ssot_errno.ETIMEDOUT, _ssot_errno.EINTR):
                time.sleep(_SSOT_NAS_BACKOFF_SEC * (attempt + 1))
                continue
            raise
        except Exception:
            if tmp_path is not None and tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
            raise
    if last_err is not None:
        raise last_err


def ssot_atomic_write_json(target: Path, payload: dict) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n"
    ssot_atomic_write_text(target, text, encoding="utf-8")


def ssot_backup_before_edit(target: Path, backups_dir: Path) -> Path | None:
    """수정 전 타임스탬프 .bak 백업 생성 (delete=0)."""
    if not target.exists():
        return None
    backups_dir.mkdir(parents=True, exist_ok=True)
    stamp = _ssot_now_kst_stamp()
    candidate = backups_dir / f"{target.name}.{stamp}.bak"
    seq = 1
    while candidate.exists():
        candidate = backups_dir / f"{target.name}.{stamp}.{seq}.bak"
        seq += 1
    _ssot_shutil.copy2(str(target), str(candidate))
    return candidate


def archive_move_delete_zero(source: Path, archive_root: Path, reason: str) -> Path:
    """영구 삭제 대신 _archive/<timestamp>_<reason>/ 으로 이동 (delete=0)."""
    if not source.exists():
        raise FileNotFoundError(f"Cannot archive missing file: {source}")
    stamp = _ssot_now_kst_stamp()
    safe_reason = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in reason)[:48]
    dest_dir = archive_root / f"{stamp}_{safe_reason}"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / source.name
    seq = 1
    while dest.exists():
        dest = dest_dir / f"{source.stem}.{seq}{source.suffix}"
        seq += 1
    _ssot_shutil.move(str(source), str(dest))
    return dest


def validate_contract(contract: dict, hermes_root: Path, verify_hash: bool = True) -> list[str]:
    """paths_contract.json 스키마, 불변 규칙, CORE.md SHA-256 해시 검증."""
    errors: list[str] = []
    if str(contract.get("schema_version")) not in ("1.0", SSOT_SCHEMA_VERSION):
        errors.append(f"schema_version mismatch: {contract.get('schema_version')!r}")
    dp = contract.get("delete_policy") or (contract.get("safety_invariants") or {}).get("delete_policy")
    if dp not in ("forbidden_archive_only", "archive_only_no_permanent_delete"):
        errors.append(f"delete_policy violation: {dp!r}")

    roots = contract.get("roots")
    if not isinstance(roots, dict):
        errors.append("roots must be an object")
    else:
        for key in SSOT_REQUIRED_ROOT_KEYS:
            if not roots.get(key):
                errors.append(f"missing roots.{key}")

    core_modules = contract.get("core_modules")
    if not isinstance(core_modules, dict):
        errors.append("core_modules must be an object")
    else:
        for key in SSOT_REQUIRED_CORE_KEYS:
            if key not in core_modules:
                errors.append(f"missing core_modules.{key}")

    invariants = contract.get("invariants")
    if not isinstance(invariants, dict):
        errors.append("invariants must be an object")
    else:
        if invariants.get("delete_allowed") is not False:
            errors.append("invariants.delete_allowed must be false")
        if invariants.get("post_exec_allowed") is not False:
            errors.append("invariants.post_exec_allowed must be false")
        if invariants.get("investment_mode") != "READ_ONLY":
            errors.append("invariants.investment_mode must be READ_ONLY")
        if invariants.get("new_daemons_allowed") != 0:
            errors.append("invariants.new_daemons_allowed must be 0")
        if invariants.get("new_packages_allowed") != 0:
            errors.append("invariants.new_packages_allowed must be 0")

    if verify_hash and isinstance(roots, dict):
        core_md_path = hermes_root / str(roots.get("core_md", "CORE.md"))
        expected = str((contract.get("integrity") or {}).get("core_md_sha256", "")).strip()
        if not core_md_path.exists():
            errors.append(f"CORE.md missing: {core_md_path}")
        elif not expected:
            errors.append("integrity.core_md_sha256 is empty")
        else:
            actual = ssot_sha256_file(core_md_path)
            if actual != expected:
                errors.append(f"CORE.md hash drift: expected={expected[:12]} actual={actual[:12]}")
    return errors


def load_contract(hermes_root: Path | None = None, verify_hash: bool = True) -> dict:
    root = get_hermes_root(hermes_root)
    contract_path = root / "state" / "paths_contract.json"
    if not contract_path.exists():
        raise SSOTContractError(f"Missing contract: {contract_path}")
    try:
        contract = json.loads(contract_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SSOTContractError(f"Invalid JSON in {contract_path}: {exc}") from exc
    errors = validate_contract(contract, root, verify_hash=verify_hash)
    if errors:
        raise SSOTContractError("Contract validation failed: " + "; ".join(errors))
    return contract


def resolve_path(key: str, hermes_root: Path | None = None) -> Path:
    """워커·스킬·타이머·게이트 공통 단일 경로 조회기."""
    root = get_hermes_root(hermes_root)
    contract = load_contract(root, verify_hash=False)
    roots = contract["roots"]
    if key not in roots:
        raise SSOTContractError(f"Unknown path key: {key!r}")
    value = Path(str(roots[key]))
    return value if value.is_absolute() else (root / value).resolve()


def _re_safe_module_name(name: str) -> bool:
    if not name or name.startswith(".") or name.endswith("."):
        return False
    return all(part.isidentifier() for part in name.split("."))


def install_compat_shim(
    legacy_rel_path: str,
    target_module: str,
    target_callable: str = "main",
    hermes_root: Path | None = None,
    dry_run: bool = True,
) -> dict:
    """scripts/*.py 원본을 _archive/로 이동(delete=0)하고 zr_modules 전달 호환 심 설치."""
    if not ssot_is_enabled():
        return {"ok": True, "skipped": True, "reason": f"{SSOT_KILL_SWITCH_ENV}=0"}
    if not _re_safe_module_name(target_module) or not target_callable.isidentifier():
        raise SSOTContractError(f"Unsafe target: {target_module}:{target_callable}")

    root = get_hermes_root(hermes_root)
    legacy_path = (root / legacy_rel_path).resolve()
    scripts_root = (root / "scripts").resolve()
    try:
        legacy_path.relative_to(scripts_root)
    except ValueError as exc:
        raise SSOTContractError(f"Shim source must reside under scripts/: {legacy_path}") from exc
    if not legacy_path.exists():
        raise FileNotFoundError(f"Legacy script not found: {legacy_path}")

    shim_code = (
        "# -*- coding: utf-8 -*-\n"
        f"# AUTO-COMPAT-SHIM (SINGLE_SOURCE_35_V1) -> {target_module}:{target_callable}\n"
        "import importlib\n"
        "import os\n"
        "import sys\n"
        "from pathlib import Path\n\n"
        "if __name__ == '__main__':\n"
        f"    if os.environ.get('{SSOT_KILL_SWITCH_ENV}', '1').strip() == '0':\n"
        "        raise SystemExit('Compat shim disabled by SINGLE_SOURCE_35_V1=0; restore from _archive/')\n"
        "    _scripts_dir = str(Path(__file__).resolve().parent)\n"
        "    if _scripts_dir not in sys.path:\n"
        "        sys.path.insert(0, _scripts_dir)\n"
        f"    _mod = importlib.import_module('{target_module}')\n"
        f"    _fn = getattr(_mod, '{target_callable}')\n"
        "    raise SystemExit(_fn() or 0)\n"
    )
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "legacy_path": str(legacy_path),
            "target": f"{target_module}:{target_callable}",
            "shim_preview": shim_code,
        }

    contract_path = root / "state" / "paths_contract.json"
    lock_path = root / "state" / ".ssot_contract.lock"
    archive_root = root / "_archive"
    backups_dir = root / "backups" / "ssot_35"
    with safe_file_lock(lock_path) as lock_mode:
        contract = load_contract(root, verify_hash=True)
        bak_contract = ssot_backup_before_edit(contract_path, backups_dir)
        archived_to = archive_move_delete_zero(legacy_path, archive_root, reason="compat_shim")
        try:
            ssot_atomic_write_text(legacy_path, shim_code, encoding="utf-8")
            os.chmod(str(legacy_path), 0o444)
        except Exception:
            if not legacy_path.exists() and archived_to.exists():
                _ssot_shutil.move(str(archived_to), str(legacy_path))
            raise
        contract.setdefault("shim_map", {})[legacy_rel_path] = {
            "target": f"{target_module}:{target_callable}",
            "archived_original": str(archived_to),
            "installed_at": _ssot_now_kst_iso(),
        }
        ssot_atomic_write_json(contract_path, contract)
        return {
            "ok": True,
            "dry_run": False,
            "lock_mode": lock_mode,
            "legacy_path": str(legacy_path),
            "archived_original": str(archived_to),
            "contract_backup": str(bak_contract) if bak_contract else None,
        }


# ==============================================================================
# 261223-CORE-043 · 전 팀 공유 상황판 HIVE_BRIEF_36_V1 (0토큰 · 표준 라이브러리)
#   - state/hive_situation_brief.json/.md (UTF-8 1,024B 상한) 0토큰 생성·갱신
#   - 총괄(#총괄 방향 3줄+P0) · 실행(진행중/불만함 TOP3/load/lock) · 지원(제미나이_함/굿노트/kg/research)
#   - kg.db hive_lessons(오탐 해법)·hive_deps(AST 역의존) 추가 (기존 테이블 무수정)
#   - claim 시 1KB 상황판 + 최신 교훈(<=600자) + 역의존 파일 자동 주입
#   - 롤백: HIVE_BRIEF_36_V1=0 (즉시 noop) · delete=0 · 투자 READ_ONLY 고정
# ==============================================================================
HIVE_BRIEF_36_SCHEMA = "36.1"
HIVE_BRIEF_36_MAX_BYTES = 1024
HIVE_BRIEF_36_LESSON_MAX = 600
HIVE_BRIEF_36_MAX_LESSONS = 500
HIVE_BRIEF_36_SHARED = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유"
HIVE_BRIEF_36_GOODNOTES = "/mnt/nas_10tb/hermes/01_부산교통공사_운전직/아내_굿노트"
HIVE_BRIEF_36_HERMES = "/home/fred9303/.hermes"
_HIVE_BRIEF_36_COORD_FROM = (
    "pickle", "pickle_2", "pickle_3", "pickle_4",
    "muse", "muse_2", "muse_3", "muse_4",
    "gemini_agent", "gemini_web", "gemini_auto", "gemini_auto_2", "coord_duty",
)
_HIVE_BRIEF_36_NOISE = (
    "새 문서 도착", "P0펌프", "매핑불일치", "자동마감", "개입 0건", "자동조율",
    "드라이브 수거 완료", "묶음 마감 미리보기", "스테이징게이트",
    "아내 굿노트 PDF", "자료 수집", "cron 백업 실패", "핑퐁 상한",
)


def hive_brief_enabled():
    """롤백 게이트: HIVE_BRIEF_36_V1=0 이면 즉시 비활성."""
    return str(os.environ.get("HIVE_BRIEF_36_V1", "1")).strip() not in ("0", "false", "False", "off")


def hive_brief_paths(hermes_root=None):
    """단일 경로표. paths_contract.json 이 있으면 canonical 경로만 참고하고 없으면 기본값."""
    root = os.path.abspath(os.path.expanduser(str(hermes_root or HIVE_BRIEF_36_HERMES)))
    if not os.path.isdir(root):
        root = HIVE_BRIEF_36_HERMES
    state = os.path.join(root, "state")
    queue = os.path.join(root, "local_queue", "백로그_큐")
    return {
        "hermes": root,
        "state": state,
        "brief_json": os.path.join(state, "hive_situation_brief.json"),
        "brief_md": os.path.join(state, "hive_situation_brief.md"),
        "brief_lock": os.path.join(state, ".hive_situation_brief.lock"),
        "bak_dir": os.path.join(root, "archive", "hive_brief_36"),
        "live_view": os.path.join(state, "hive_live_view.json"),
        "limit_locks": os.path.join(state, "limit_locks.json"),
        "index_stamp": os.path.join(state, "hive_brief_36_index.json"),
        "wait_dir": os.path.join(queue, "대기"),
        "wip_dir": os.path.join(queue, "진행중"),
        "complaint_dir": os.path.join(HIVE_BRIEF_36_SHARED, "불만함"),
        "gemini_inbox": os.path.join(HIVE_BRIEF_36_SHARED, "제미나이_함"),
        "hq_inbox": os.path.join(HIVE_BRIEF_36_SHARED, "총괄_함"),
        "wife_goodnotes": HIVE_BRIEF_36_GOODNOTES,
        "kg_db": os.path.join(root, "data", "kg.db"),
        "research_db": os.path.join(root, "data", "research.db"),
        "zr_modules": os.path.join(root, "scripts", "zr_modules"),
        "qb_modules": os.path.join(root, "scripts", "qb_modules"),
    }


def hive_brief_now_short():
    """모바일 390px 기준: 짧은 날짜 MM/DD HH:MM."""
    return time.strftime("%m/%d %H:%M", time.localtime())


def hive_brief_utf8len(text):
    return len(str(text or "").encode("utf-8"))


def hive_brief_trunc(text, max_bytes, suffix=".."):
    """UTF-8 바이트 기준으로 한글 깨짐 없이 안전 절단."""
    if max_bytes <= 0:
        return ""
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    raw = clean.encode("utf-8")
    if len(raw) <= max_bytes:
        return clean
    sb = suffix.encode("utf-8")
    budget = max_bytes - len(sb)
    if budget <= 0:
        return raw[:max_bytes].decode("utf-8", errors="ignore")
    return raw[:budget].decode("utf-8", errors="ignore") + suffix


def hive_brief_sanitize(text, max_bytes=80):
    """비밀 마스킹 + 거친 마크다운 제거 + 바이트 상한 절단."""
    s = str(text or "")
    s = re.sub(r"(?i)(api[_-]?key|token|password|passwd|secret)\s*[:=]\s*\S+", r"\1=[MASKED]", s)
    s = re.sub(r"\b(?:sk|ghp|AIza|xoxb)-[A-Za-z0-9_\-]{8,}\b", "[MASKED]", s)
    s = s.replace("**", "").replace("`", "")
    return hive_brief_trunc(s, max_bytes, "..")


def hive_brief_json_compact(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def _hive_brief_resp_enc(*parts):
    out = ("*%d\r\n" % len(parts)).encode("ascii")
    for part in parts:
        b = str(part).encode("utf-8")
        out += ("$%d\r\n" % len(b)).encode("ascii") + b + b"\r\n"
    return out


def hive_brief_redis_lrange(key, start=-120, end=-1, host="127.0.0.1", port=6379, timeout=0.4):
    """표준 라이브러리 최소 RESP 클라이언트(LRANGE). 실패 시 None → 파일 정본 폴백."""
    import socket as _sock
    try:
        with _sock.create_connection((host, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(_hive_brief_resp_enc("LRANGE", key, str(start), str(end)))
            buf = b""
            for _ in range(8):
                try:
                    chunk = sock.recv(65536)
                except Exception:
                    break
                if not chunk:
                    break
                buf += chunk
                if not buf.startswith(b"*"):
                    continue
                nl = buf.find(b"\r\n")
                if nl < 0:
                    continue
                try:
                    n = int(buf[1:nl])
                except ValueError:
                    return None
                pos = nl + 2
                items = []
                ok = True
                for _i in range(max(0, n)):
                    if pos >= len(buf) or buf[pos:pos + 1] != b"$":
                        ok = False
                        break
                    nl2 = buf.find(b"\r\n", pos)
                    if nl2 < 0:
                        ok = False
                        break
                    try:
                        ln = int(buf[pos + 1:nl2])
                    except ValueError:
                        ok = False
                        break
                    pos = nl2 + 2
                    if len(buf) < pos + ln + 2:
                        ok = False
                        break
                    items.append(buf[pos:pos + ln].decode("utf-8", errors="ignore"))
                    pos += ln + 2
                if ok:
                    return items
            return None
    except Exception:
        return None


def hive_brief_direction_lines(max_lines=3, max_bytes=60):
    """총괄팀 최신 #총괄 방향 3줄 (Redis team:topic:#총괄 → 없으면 총괄_함 최신 문서).

    team_bus 는 LPUSH 라 index 0 이 최신이다. LRANGE 0..159 를 그대로 읽는다.
    """
    items = []
    raw = hive_brief_redis_lrange("team:topic:#총괄", 0, 159)
    if raw:
        for line in raw:
            s = line.strip()
            if not s.startswith("{"):
                continue
            try:
                d = json.loads(s)
            except Exception:
                continue
            summary = str(d.get("summary") or "").strip()
            if summary:
                items.append((str(d.get("from") or ""), str(d.get("kind") or ""), summary))

    def _clean(summary):
        first = summary.splitlines()[0] if summary else ""
        return hive_brief_sanitize(first, max_bytes)

    out = []
    # 1순위: 총괄·조율팀이 올린 info 방향글 (잡음 제외) — items 는 최신순
    for frm, kind, summary in items:
        if kind != "info" or frm not in _HIVE_BRIEF_36_COORD_FROM:
            continue
        if any(n in summary for n in _HIVE_BRIEF_36_NOISE):
            continue
        txt = _clean(summary)
        if txt and txt not in out:
            out.append(txt)
        if len(out) >= max_lines:
            break
    # 2순위: 그 밖의 비-잡음 #총괄 글
    if len(out) < max_lines:
        for frm, kind, summary in items:
            if any(n in summary for n in _HIVE_BRIEF_36_NOISE):
                continue
            txt = _clean(summary)
            if txt and txt not in out:
                out.append(txt)
            if len(out) >= max_lines:
                break
    # 3순위: Redis 불가 시 총괄_함 최신 파일
    if len(out) < max_lines:
        hq = hive_brief_paths()["hq_inbox"]
        try:
            files = [os.path.join(hq, f) for f in os.listdir(hq)
                     if f.endswith((".md", ".txt")) and f not in ("INDEX.md", "README.md")]
            files.sort(key=lambda x: os.path.getmtime(x), reverse=True)
            for f in files:
                txt = hive_brief_sanitize(os.path.splitext(os.path.basename(f))[0], max_bytes)
                if txt and txt not in out:
                    out.append(txt)
                if len(out) >= max_lines:
                    break
        except Exception:
            pass
    out = out[:max_lines]
    out.reverse()  # 시간순(오래된 → 최신)
    return out


def hive_brief_p0_groups(wait_dir, top_n=3):
    """총괄 방향: 대기/의 priority 0 티켓 프로젝트 토큰 TOP 3."""
    dist = {}
    try:
        for fn in os.listdir(wait_dir):
            if not fn.endswith(".md") or fn.startswith(".") or ".bak" in fn:
                continue
            try:
                head = open(os.path.join(wait_dir, fn), encoding="utf-8", errors="ignore").read(1500)
            except OSError:
                continue
            m = re.search(r"(?m)^priority:\s*\"?(\d+)", head)
            if not m or m.group(1) != "0":
                continue
            m2 = re.search(r"\d{6}-([A-Za-z0-9가-힣]+)", fn)
            key = m2.group(1) if m2 else "기타"
            dist[key] = dist.get(key, 0) + 1
    except Exception:
        pass
    if not dist:
        return ["코어", "공부", "투자"]
    return [k for k, _v in sorted(dist.items(), key=lambda kv: (-kv[1], kv[0]))[:top_n]]


def hive_brief_wip_distribution(wip_dir, top_n=3):
    """실행팀 진행중/ 분포(프로젝트 토큰): 진행중/<who>/*.md."""
    dist = {}
    try:
        for who in os.listdir(wip_dir):
            wdir = os.path.join(wip_dir, who)
            if not os.path.isdir(wdir):
                continue
            for fn in os.listdir(wdir):
                if not fn.endswith(".md") or fn.startswith(".") or ".bak" in fn:
                    continue
                m = re.search(r"\d{6}-([A-Za-z0-9가-힣]+)", fn)
                key = m.group(1) if m else (re.split(r"[_\-\s]", fn)[0][:8] or "etc")
                if not key.isalpha():
                    key = "기타"
                dist[key] = dist.get(key, 0) + 1
    except Exception:
        pass
    return {k: v for k, v in sorted(dist.items(), key=lambda kv: (-kv[1], kv[0]))[:top_n]}


def hive_brief_scan_recent(directory, limit=3, max_bytes=36, exclude=()):
    """디렉터리 최신 파일 stem 목록(최신순)."""
    out = []
    try:
        items = []
        for fn in os.listdir(directory):
            if fn.startswith(".") or fn in exclude:
                continue
            p = os.path.join(directory, fn)
            if os.path.isfile(p):
                try:
                    items.append((os.path.getmtime(p), fn))
                except OSError:
                    continue
        items.sort(reverse=True)
        for _mt, fn in items[:limit]:
            out.append(hive_brief_sanitize(os.path.splitext(fn)[0], max_bytes))
    except Exception:
        pass
    return out


def hive_brief_latest_gemini(inbox_dir, max_bytes=44):
    """제미나이_함 최신 회신(REPLY_* 우선, 없으면 최신 파일)."""
    items = []
    try:
        for fn in os.listdir(inbox_dir):
            if fn.startswith(".") or not os.path.isfile(os.path.join(inbox_dir, fn)):
                continue
            try:
                items.append((os.path.getmtime(os.path.join(inbox_dir, fn)), fn))
            except OSError:
                continue
    except Exception:
        return "없음"
    if not items:
        return "없음"
    replies = [x for x in items if x[1].startswith("REPLY_")]
    pick = max(replies or items)
    return hive_brief_sanitize(os.path.splitext(pick[1])[0], max_bytes)


def _hive_brief_hot_file(kg_db, max_bytes=32):
    """hive_deps 에서 가장 많이 import 되는 내부 모듈 1개(변경 영향이 큰 핫파일)."""
    try:
        import sqlite3 as _sq
        con = _sq.connect(kg_db, timeout=2.0)
        try:
            con.execute("PRAGMA busy_timeout=2000;")
            rows = con.execute("SELECT file_path, imports_json FROM hive_deps").fetchall()
        finally:
            con.close()
    except Exception:
        return "-"
    internal = set()
    for fp, _j in rows:
        stem = os.path.splitext(os.path.basename(str(fp)))[0]
        if stem and stem != "__init__":
            internal.add(stem)
    counts = {}
    for _fp, imps_json in rows:
        try:
            imps = json.loads(imps_json)
        except Exception:
            continue
        if not isinstance(imps, list):
            continue
        for name in set(str(x) for x in imps):
            if name in internal:
                counts[name] = counts.get(name, 0) + 1
    if not counts:
        return "-"
    name = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    return hive_brief_sanitize(name + ".py", max_bytes)


def hive_brief_count_files(directory, exclude=()):
    try:
        return sum(1 for fn in os.listdir(directory)
                   if not fn.startswith(".") and fn not in exclude
                   and os.path.isfile(os.path.join(directory, fn)))
    except Exception:
        return 0


def hive_brief_lock_state(limit_locks_path):
    """한도초과 잠금 파일에서 살아있는 잠금 수만 센다."""
    try:
        d = json.loads(open(limit_locks_path, encoding="utf-8").read())
        if not isinstance(d, dict):
            return "ok"
        now_t = time.time()
        live = 0
        for v in d.values():
            if isinstance(v, dict) and float(v.get("until_ts") or 0) > now_t:
                live += 1
        return "ok" if live == 0 else ("lock%d" % live)
    except Exception:
        return "ok"


def _hive_brief_db_stat(db_path, table):
    """(행 수)/(파일 MB) — 읽기 실패는 조용히 0."""
    try:
        size_mb = os.path.getsize(db_path) / (1024 * 1024)
    except OSError:
        return "0/0MB"
    rows = 0
    try:
        import sqlite3 as _sq
        con = _sq.connect(db_path, timeout=2.0)
        try:
            con.execute("PRAGMA busy_timeout=2000;")
            r = con.execute("SELECT COUNT(*) FROM \"%s\"" % table).fetchone()
            rows = int(r[0]) if r else 0
        finally:
            con.close()
    except Exception:
        rows = 0
    return "%d/%.1fMB" % (rows, size_mb)


def hive_brief_init_kg(kg_db=None):
    """hive_lessons(오탐 해법) + hive_deps(AST 의존 지도) 테이블 추가. 기존 테이블 변경 0건."""
    import sqlite3 as _sq
    dbp = kg_db or hive_brief_paths()["kg_db"]
    try:
        con = _sq.connect(dbp, timeout=3.0)
        try:
            con.execute("PRAGMA journal_mode=WAL;")
            con.execute("PRAGMA synchronous=NORMAL;")
            con.execute("PRAGMA busy_timeout=3000;")
            con.executescript(
                """
                CREATE TABLE IF NOT EXISTS hive_lessons (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    fingerprint TEXT UNIQUE NOT NULL,
                    scope TEXT NOT NULL,
                    symptom TEXT NOT NULL,
                    fix TEXT NOT NULL,
                    target_files TEXT DEFAULT '[]',
                    hits INTEGER DEFAULT 1,
                    archived INTEGER DEFAULT 0,
                    updated_ts TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_hive_lessons_scope
                    ON hive_lessons(scope, archived, hits DESC);
                CREATE TABLE IF NOT EXISTS hive_deps (
                    file_path TEXT PRIMARY KEY,
                    sha256 TEXT NOT NULL,
                    imports_json TEXT NOT NULL,
                    updated_ts TEXT NOT NULL
                );
                """
            )
            con.commit()
        finally:
            con.close()
        return True
    except Exception:
        return False


def _hive_brief_tokenize(text):
    return set(t.lower() for t in re.findall(r"[A-Za-z0-9_가-힣]{2,}", str(text or "")))


def hive_brief_record_lesson(scope, symptom, fix, target_files=None, kg_db=None):
    """hindsight 경량 패턴: 동일 오탐/해법은 fingerprint 병합, 500건 초과 시 archived=1(삭제 0)."""
    if not hive_brief_enabled():
        return {"enabled": False, "action": "noop"}
    import hashlib as _hl
    import sqlite3 as _sq
    dbp = kg_db or hive_brief_paths()["kg_db"]
    hive_brief_init_kg(dbp)
    clean_scope = hive_brief_sanitize(scope, 40) or "core"
    clean_symptom = hive_brief_sanitize(symptom, 160)
    clean_fix = hive_brief_sanitize(fix, 220)
    files = sorted({str(f).strip() for f in (target_files or []) if str(f).strip()})[:10]
    fp = _hl.sha256(("%s|%s" % (clean_scope, clean_symptom.lower())).encode("utf-8")).hexdigest()[:16]
    ts = hive_brief_now_short()
    con = _sq.connect(dbp, timeout=3.0)
    try:
        con.execute("PRAGMA busy_timeout=3000;")
        row = con.execute("SELECT id, hits FROM hive_lessons WHERE fingerprint = ?", (fp,)).fetchone()
        if row:
            new_hits = int(row[1]) + 1
            con.execute(
                "UPDATE hive_lessons SET fix = ?, target_files = ?, hits = ?, archived = 0, updated_ts = ? WHERE id = ?",
                (clean_fix, hive_brief_json_compact(files), new_hits, ts, int(row[0])),
            )
            action = "merged"
            lesson_id = int(row[0])
        else:
            cur = con.execute(
                "INSERT INTO hive_lessons(fingerprint, scope, symptom, fix, target_files, hits, archived, updated_ts) "
                "VALUES (?, ?, ?, ?, ?, 1, 0, ?)",
                (fp, clean_scope, clean_symptom, clean_fix, hive_brief_json_compact(files), ts),
            )
            action = "inserted"
            lesson_id = int(cur.lastrowid)
        active = con.execute("SELECT COUNT(*) FROM hive_lessons WHERE archived = 0").fetchone()[0]
        if int(active) > HIVE_BRIEF_36_MAX_LESSONS:
            over = int(active) - HIVE_BRIEF_36_MAX_LESSONS
            con.execute(
                "UPDATE hive_lessons SET archived = 1 WHERE id IN ("
                "SELECT id FROM hive_lessons WHERE archived = 0 ORDER BY hits ASC, id ASC LIMIT ?)",
                (over,),
            )
        con.commit()
        return {"enabled": True, "action": action, "id": lesson_id, "fingerprint": fp}
    except Exception as exc:
        return {"enabled": True, "error": str(exc)[:120]}
    finally:
        con.close()


def hive_brief_recall_lessons(query_text, max_chars=HIVE_BRIEF_36_LESSON_MAX, limit=4, kg_db=None):
    """hindsight 경량 회상: 토큰 겹침 + hits 가중 → 최대 600자."""
    if not hive_brief_enabled():
        return ""
    import sqlite3 as _sq
    dbp = kg_db or hive_brief_paths()["kg_db"]
    if not os.path.isfile(dbp):
        return ""
    hive_brief_init_kg(dbp)
    q_tokens = _hive_brief_tokenize(query_text)
    try:
        con = _sq.connect(dbp, timeout=2.0)
        try:
            con.execute("PRAGMA busy_timeout=2000;")
            rows = con.execute(
                "SELECT id, scope, symptom, fix, hits FROM hive_lessons WHERE archived = 0 "
                "ORDER BY hits DESC, id DESC LIMIT 120"
            ).fetchall()
        finally:
            con.close()
    except Exception:
        return ""
    scored = []
    for r in rows:
        doc_tokens = _hive_brief_tokenize("%s %s %s" % (r[1], r[2], r[3]))
        overlap = len(q_tokens & doc_tokens) if q_tokens else 0
        score = overlap * 3.0 + min(int(r[4] or 0), 10) * 0.2
        if not q_tokens or overlap > 0 or int(r[4] or 0) >= 2:
            scored.append((score, r))
    scored.sort(key=lambda x: (-x[0], -int(x[1][0])))
    lines = []
    for _sc, r in scored[:limit]:
        lines.append("[L%s|%s|x%s] %s -> %s" % (r[0], r[1], r[4], r[2], r[3]))
    return hive_brief_trunc("\n".join(lines), max_chars, "..")


def hive_brief_index_deps(kg_db=None, source_dirs=None):
    """graphify 경량 패턴: AST import 스캔(0토큰), SHA-256 변경 파일만 증분 갱신."""
    if not hive_brief_enabled():
        return {"enabled": False, "updated": 0, "skipped": 0}
    import ast as _ast
    import hashlib as _hl
    import sqlite3 as _sq
    p = hive_brief_paths()
    dbp = kg_db or p["kg_db"]
    hive_brief_init_kg(dbp)
    roots = source_dirs or [p["zr_modules"], p["qb_modules"]]
    scripts_root = os.path.join(p["hermes"], "scripts")
    py_files = []
    for root in roots:
        if not os.path.isdir(root):
            continue
        for dp, dn, fns in os.walk(root):
            dn[:] = [d for d in dn if d != "__pycache__"]
            for fn in sorted(fns):
                if fn.endswith(".py") and ".bak" not in fn and not fn.startswith("."):
                    py_files.append(os.path.join(dp, fn))
    py_files = py_files[:2000]
    ts = hive_brief_now_short()
    updated = skipped = errors = 0
    try:
        con = _sq.connect(dbp, timeout=3.0)
    except Exception:
        return {"enabled": True, "updated": 0, "skipped": 0, "errors": 1}
    try:
        con.execute("PRAGMA busy_timeout=3000;")
        existing = {r[0]: r[1] for r in con.execute("SELECT file_path, sha256 FROM hive_deps").fetchall()}
        for py_file in py_files:
            rel = os.path.relpath(py_file, scripts_root).replace("\\", "/")
            try:
                raw = open(py_file, "rb").read()
                sha = _hl.sha256(raw).hexdigest()[:20]
                if existing.get(rel) == sha:
                    skipped += 1
                    continue
                tree = _ast.parse(raw.decode("utf-8", errors="ignore"), filename=rel)
                imps = set()
                for node in _ast.walk(tree):
                    if isinstance(node, _ast.Import):
                        for al in node.names:
                            imps.add(al.name.split(".")[0])
                    elif isinstance(node, _ast.ImportFrom) and node.module:
                        imps.add(node.module.split(".")[-1])
                        if node.module.startswith("zr_modules"):
                            for al in node.names:
                                if al.name != "*":
                                    imps.add(al.name)
                con.execute(
                    "INSERT INTO hive_deps(file_path, sha256, imports_json, updated_ts) VALUES (?, ?, ?, ?) "
                    "ON CONFLICT(file_path) DO UPDATE SET sha256 = excluded.sha256, "
                    "imports_json = excluded.imports_json, updated_ts = excluded.updated_ts",
                    (rel, sha, hive_brief_json_compact(sorted(imps)[:60]), ts),
                )
                updated += 1
            except Exception:
                errors += 1
        con.commit()
    except Exception:
        errors += 1
    finally:
        con.close()
    return {"enabled": True, "updated": updated, "skipped": skipped, "errors": errors}


def hive_brief_reverse_deps(module_name, limit=6, kg_db=None):
    """특정 모듈을 import 하는 역의존 파일 목록."""
    if not hive_brief_enabled():
        return []
    import sqlite3 as _sq
    dbp = kg_db or hive_brief_paths()["kg_db"]
    if not os.path.isfile(dbp):
        return []
    key = os.path.splitext(os.path.basename(str(module_name or "").strip()))[0]
    if not key:
        return []
    try:
        con = _sq.connect(dbp, timeout=2.0)
        try:
            con.execute("PRAGMA busy_timeout=2000;")
            rows = con.execute("SELECT file_path, imports_json FROM hive_deps").fetchall()
        finally:
            con.close()
    except Exception:
        return []
    out = []
    for fp, imps_json in rows:
        try:
            imps = json.loads(imps_json)
        except Exception:
            continue
        if isinstance(imps, list) and key in imps:
            out.append(str(fp))
    return sorted(out)[:limit]


def hive_brief_enforce_budget(payload, max_bytes=HIVE_BRIEF_36_MAX_BYTES):
    """어떤 상황에서도 최종 JSON 직렬화가 1,024B를 넘지 않게 강제 절단."""
    data = json.loads(hive_brief_json_compact(payload))
    while hive_brief_utf8len(hive_brief_json_compact(data)) > max_bytes:
        changed = False
        for sect, key in (("lead", "n"), ("exec", "blk")):
            arr = (data.get(sect) or {}).get(key)
            if isinstance(arr, list) and arr:
                if len(arr) > 1:
                    arr.pop()
                    changed = True
                    break
                cur = arr[0]
                if isinstance(cur, str) and hive_brief_utf8len(cur) > 8:
                    arr[0] = hive_brief_trunc(cur, max(8, hive_brief_utf8len(cur) - 8), "..")
                    changed = True
                    break
        if not changed:
            for sect, key in (("sup", "gem"), ("hint", "fix")):
                val = (data.get(sect) or {}).get(key)
                if isinstance(val, str) and hive_brief_utf8len(val) > 8:
                    data[sect][key] = hive_brief_trunc(val, max(8, hive_brief_utf8len(val) - 8), "..")
                    changed = True
                    break
        if not changed:
            p0 = (data.get("lead") or {}).get("p0")
            if isinstance(p0, list) and len(p0) > 1:
                p0.pop()
                changed = True
        if not changed:
            break
    return data


def hive_brief_render_md(brief):
    """모바일 미리보기 호환 마크다운(거친 ** 없음, 짧은 날짜, 1KB 이내)."""
    lead = brief.get("lead", {}) or {}
    exe = brief.get("exec", {}) or {}
    sup = brief.get("sup", {}) or {}
    hint = brief.get("hint", {}) or {}
    wip_str = ", ".join("%s:%s" % (k, v) for k, v in (exe.get("wip") or {}).items()) or "없음"
    blk_str = " / ".join(exe.get("blk") or []) or "없음"
    n_str = " | ".join(lead.get("n") or []) or "없음"
    p0_str = ",".join(lead.get("p0") or []) or "미지정"
    load_vals = exe.get("load") or [0.0, 0.0]
    try:
        load_txt = "%.2f/%.2f" % (float(load_vals[0]), float(load_vals[1]))
    except Exception:
        load_txt = "0.00/0.00"
    lines = [
        "# 전팀 상황판 %s (%s)" % (brief.get("ts", ""), brief.get("mode", "RO")),
        "- 총괄 P0: %s" % p0_str,
        "- 공지: %s" % n_str,
        "- 실행 WIP: %s | load %s | lock %s" % (wip_str, load_txt, exe.get("lock", "none")),
        "- 막힘 TOP3: %s" % blk_str,
        "- 지원 회신: %s | 굿노트 %s건" % (sup.get("gem", "없음"), sup.get("gn", 0)),
        "- DB: kg %s | rs %s" % (sup.get("kg", "0/0MB"), sup.get("rs", "0/0MB")),
        "- 힌트: %s | 핫 %s" % (hint.get("fix", "없음"), hint.get("hot", "-")),
    ]
    md = "\n".join(lines) + "\n"
    if hive_brief_utf8len(md) > HIVE_BRIEF_36_MAX_BYTES:
        md = hive_brief_trunc(md, HIVE_BRIEF_36_MAX_BYTES - 1, "..") + "\n"
    return md


def _hive_brief_atomic_write(target, content, bak_dir):
    """delete=0 원자적 쓰기: 기존 파일 .bak 보관 → 임시파일 fsync → os.replace."""
    import shutil as _sh
    import tempfile as _tf
    tdir = os.path.dirname(target)
    os.makedirs(tdir, exist_ok=True)
    if os.path.isfile(target):
        try:
            os.makedirs(bak_dir, exist_ok=True)
            _sh.copy2(target, os.path.join(bak_dir, os.path.basename(target) + ".bak"))
        except Exception:
            pass
    fd, tmp = _tf.mkstemp(prefix="." + os.path.basename(target) + ".", suffix=".tmp", dir=tdir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        try:
            os.chmod(tmp, 0o644)
        except OSError:
            pass
        os.replace(tmp, target)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def hive_brief_build(hermes_root=None):
    """0토큰 공용 상황판 생성·원자적 저장 (JSON 정본 + MD 파생)."""
    if not hive_brief_enabled():
        return {"enabled": False, "reason": "HIVE_BRIEF_36_V1=0"}
    p = hive_brief_paths(hermes_root)
    try:
        os.makedirs(p["state"], exist_ok=True)
    except Exception:
        pass
    if os.path.isfile(p["kg_db"]):
        hive_brief_init_kg(p["kg_db"])
    try:
        l1, l5, _l15 = os.getloadavg()
        load_pair = [round(l1, 2), round(l5, 2)]
    except Exception:
        load_pair = [0.0, 0.0]

    direction = hive_brief_direction_lines(3, 60)
    p0 = hive_brief_p0_groups(p["wait_dir"], 3)
    wip = hive_brief_wip_distribution(p["wip_dir"], 3)
    blk = hive_brief_scan_recent(p["complaint_dir"], 3, 36, exclude=("README_작성규칙.md", "수집요약.md"))
    gem = hive_brief_latest_gemini(p["gemini_inbox"], 44)
    gn_cnt = hive_brief_count_files(p["wife_goodnotes"])
    kg_stat = _hive_brief_db_stat(p["kg_db"], "nodes")
    rs_stat = _hive_brief_db_stat(p["research_db"], "observation")
    lock_state = hive_brief_lock_state(p["limit_locks"])

    latest_fix = "없음"
    hot_file = "-"
    if os.path.isfile(p["kg_db"]):
        try:
            import sqlite3 as _sq
            con = _sq.connect(p["kg_db"], timeout=2.0)
            try:
                con.execute("PRAGMA busy_timeout=2000;")
                r = con.execute(
                    "SELECT id, scope, fix FROM hive_lessons WHERE archived = 0 ORDER BY id DESC LIMIT 1"
                ).fetchone()
                if r:
                    latest_fix = hive_brief_sanitize("L%s %s:%s" % (r[0], r[1], r[2]), 64)
            finally:
                con.close()
        except Exception:
            pass
        try:
            hot_file = _hive_brief_hot_file(p["kg_db"], 32)
        except Exception:
            hot_file = "-"

    raw_brief = {
        "v": HIVE_BRIEF_36_SCHEMA,
        "ts": hive_brief_now_short(),
        "mode": "RO",
        "lead": {"p0": p0, "n": direction},
        "exec": {"wip": wip, "blk": blk, "load": load_pair, "lock": lock_state},
        "sup": {"gem": gem or "없음", "gn": gn_cnt, "kg": kg_stat, "rs": rs_stat},
        "hint": {"fix": latest_fix, "hot": hot_file},
        "order_enabled": False,
    }
    brief = hive_brief_enforce_budget(raw_brief, HIVE_BRIEF_36_MAX_BYTES)
    js = hive_brief_json_compact(brief)
    md = hive_brief_render_md(brief)
    try:
        with safe_file_lock(Path(p["brief_lock"]), timeout_sec=2.0):
            _hive_brief_atomic_write(p["brief_json"], js, p["bak_dir"])
            _hive_brief_atomic_write(p["brief_md"], md, p["bak_dir"])
    except Exception as exc:
        return {"enabled": True, "error": str(exc)[:120], "json_bytes": hive_brief_utf8len(js)}
    return {
        "enabled": True,
        "json_bytes": hive_brief_utf8len(js),
        "md_bytes": hive_brief_utf8len(md),
        "brief": brief,
    }


def hive_brief_tick(hermes_root=None):
    """ticket-wake 3분 주기 훅: 상황판 갱신 + system_health 15분 동기화 + 하루 1회 AST 의존 지도 증분."""
    if not hive_brief_enabled():
        return {"ok": True, "skipped": "HIVE_BRIEF_36_V1=0"}
    res = hive_brief_build(hermes_root)
    p = hive_brief_paths(hermes_root)
    try:
        sh_path = os.path.join(p["state"], "system_health.json")
        if not os.path.isfile(sh_path) or (time.time() - os.path.getmtime(sh_path)) >= 900:
            scripts_dir = os.path.join(p["hermes"], "scripts")
            if scripts_dir not in sys.path:
                sys.path.insert(0, scripts_dir)
            import system_health_snapshot
            system_health_snapshot.refresh(max_age_s=900)
    except Exception:
        pass
    today = time.strftime("%Y-%m-%d")
    stamped = False
    try:
        if os.path.isfile(p["index_stamp"]):
            d = json.loads(open(p["index_stamp"], encoding="utf-8").read())
            stamped = (str(d.get("date")) == today)
    except Exception:
        stamped = False
    if not stamped and res.get("enabled"):
        try:
            idx = hive_brief_index_deps(p["kg_db"])
            tmp = p["index_stamp"] + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.write(hive_brief_json_compact({"date": today, "updated": idx.get("updated"),
                                                  "skipped": idx.get("skipped")}))
            os.replace(tmp, p["index_stamp"])
        except Exception:
            pass
    return res


def hive_brief_claim_context(ticket_text="", ticket_target=""):
    """claim 훅: 1KB 상황판 + kg.db 교훈(<=600자) + 역의존 지도 자동 주입."""
    if not hive_brief_enabled():
        return {"enabled": False, "brief": None, "lessons": "", "impacted_files": [], "order_enabled": False}
    p = hive_brief_paths()
    brief_obj = None
    try:
        if os.path.isfile(p["brief_json"]):
            brief_obj = json.loads(open(p["brief_json"], encoding="utf-8").read())
    except Exception:
        brief_obj = None
    if not isinstance(brief_obj, dict):
        try:
            brief_obj = hive_brief_build().get("brief")
        except Exception:
            brief_obj = None
    try:
        lessons = hive_brief_recall_lessons("%s %s" % (ticket_text or "", ticket_target or ""),
                                            HIVE_BRIEF_36_LESSON_MAX, 4)
    except Exception:
        lessons = ""
    try:
        impacted = hive_brief_reverse_deps(ticket_target) if ticket_target else []
    except Exception:
        impacted = []
    return {"enabled": True, "brief": brief_obj, "lessons": lessons,
            "impacted_files": impacted, "order_enabled": False}


def hive_brief_claim_text(ticket_text="", ticket_target=""):
    """claim 시 함께 읽는 1KB 상황판 + kg.db 교훈(<=600자) + 역의존 파일."""
    ctx = hive_brief_claim_context(ticket_text, ticket_target)
    if not ctx.get("enabled"):
        return ""
    md = hive_brief_render_md(ctx.get("brief") or {}).strip()
    lines = ["📌 [전팀 공유 상황판 · hive_situation_brief (0토큰/RO)]", md]
    if ctx.get("lessons"):
        lines.append("📚 [kg.db 교훈 · 최대 600자]")
        lines.append(ctx["lessons"])
    if ctx.get("impacted_files"):
        lines.append("🔗 [역의존 파일] " + ", ".join(ctx["impacted_files"][:4]))
    lines.append("↳ 파일: ~/.hermes/state/hive_situation_brief.md · 롤백: HIVE_BRIEF_36_V1=0")
    return "\n".join(lines)


# ============================================================================
# CB_HYSTERESIS_V1: 쿨다운·히스테리시스·원자적 쓰기 서킷 브레이커 최소 패치 블록
# 롤백 스위치: CB_HYSTERESIS_V1=0 (즉시 기존 동작으로 복귀)
# ============================================================================
import fcntl as _cb_fcntl
import json as _cb_json
import os as _cb_os
import shutil as _cb_shutil
import tempfile as _cb_tempfile
import time as _cb_time
from contextlib import contextmanager as _cb_contextmanager
from dataclasses import asdict as _cb_asdict, dataclass as _cb_dataclass, field as _cb_field
from pathlib import Path as _cb_Path
from typing import Any as _cb_Any, Callable as _cb_Callable, Dict as _cb_Dict, Iterator as _cb_Iterator, Optional as _cb_Optional, Set as _cb_Set, Tuple as _cb_Tuple

STATE_CLOSED = "closed"
STATE_OPEN = "open"
STATE_HALF_OPEN = "half_open"

DEFAULT_TRANSIENT_RC: _cb_Set[int] = {75}  # EX_TEMPFAIL / skip_lock


def cb_hysteresis_enabled() -> bool:
    val = _cb_os.environ.get("CB_HYSTERESIS_V1", "1").strip().lower()
    return val not in {"0", "false", "off", "no"}


@_cb_dataclass
class CircuitPolicy:
    fail_threshold: int = 3          # CLOSED -> OPEN 연속 실패 횟수
    success_threshold: int = 2       # HALF_OPEN -> CLOSED 연속 성공 횟수 (히스테리시스)
    base_cooldown_sec: int = 180     # 기본 쿨다운 3분
    max_cooldown_sec: int = 1800     # 최대 백오프 30분
    probe_lease_sec: int = 90        # HALF_OPEN 단일 프로브 점유 시간
    transient_skip_rcs: _cb_Tuple[int, ...] = (75,)  # 락 양보 등 중립 종료코드


@_cb_dataclass
class CircuitRecord:
    name: str
    state: str = STATE_CLOSED
    consecutive_failures: int = 0
    consecutive_successes: int = 0
    trip_count: int = 0
    opened_at: float = 0.0
    cooldown_sec: int = 180
    next_probe_at: float = 0.0
    probe_in_flight_until: float = 0.0
    last_rc: _cb_Optional[int] = None
    last_reason: str = ""
    updated_at: float = _cb_field(default_factory=_cb_time.time)


def _cb_atomic_write_json(path: _cb_Path, payload: _cb_Dict[str, _cb_Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = _cb_tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=str(path.parent),
    )
    try:
        with _cb_os.fdopen(fd, "w", encoding="utf-8") as fh:
            _cb_json.dump(payload, fh, ensure_ascii=False, indent=2, sort_keys=True)
            fh.write("\n")
            fh.flush()
            _cb_os.fsync(fh.fileno())
        _cb_os.replace(tmp_name, path)
    except Exception:
        try:
            if _cb_os.path.exists(tmp_name):
                _cb_os.unlink(tmp_name)
        except OSError:
            pass
        raise


@_cb_contextmanager
def _cb_exclusive_lock(lock_path: _cb_Path) -> _cb_Iterator[None]:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(lock_path, "a+", encoding="utf-8")
    try:
        _cb_fcntl.flock(fh.fileno(), _cb_fcntl.LOCK_EX)
        yield
    finally:
        try:
            _cb_fcntl.flock(fh.fileno(), _cb_fcntl.LOCK_UN)
        finally:
            fh.close()


def _cb_load_state_unlocked(state_path: _cb_Path) -> _cb_Dict[str, _cb_Dict[str, _cb_Any]]:
    if not state_path.exists():
        return {}
    try:
        raw = _cb_json.loads(state_path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return raw
    except (OSError, _cb_json.JSONDecodeError):
        pass
    # delete=0: 손상 파일은 삭제하지 않고 타임스탬프 백업 후 빈 상태로 복구
    ts = _cb_time.strftime("%Y%m%d_%H%M%S")
    bak_path = state_path.with_name(f"{state_path.name}.corrupt.{ts}.bak")
    try:
        _cb_shutil.copy2(state_path, bak_path)
    except OSError:
        pass
    return {}


def _cb_record_from_dict(name: str, data: _cb_Optional[_cb_Dict[str, _cb_Any]], policy: CircuitPolicy) -> CircuitRecord:
    if not isinstance(data, dict):
        return CircuitRecord(name=name, cooldown_sec=policy.base_cooldown_sec)
    return CircuitRecord(
        name=name,
        state=str(data.get("state", STATE_CLOSED)),
        consecutive_failures=int(data.get("consecutive_failures", 0)),
        consecutive_successes=int(data.get("consecutive_successes", 0)),
        trip_count=int(data.get("trip_count", 0)),
        opened_at=float(data.get("opened_at", 0.0)),
        cooldown_sec=int(data.get("cooldown_sec", policy.base_cooldown_sec)),
        next_probe_at=float(data.get("next_probe_at", 0.0)),
        probe_in_flight_until=float(data.get("probe_in_flight_until", 0.0)),
        last_rc=data.get("last_rc"),
        last_reason=str(data.get("last_reason", "")),
        updated_at=float(data.get("updated_at", _cb_time.time())),
    )


def _cb_compute_backoff_sec(trip_count: int, policy: CircuitPolicy, target_name: str) -> int:
    # 두 서킷이 동시에 열렸을 때 동일 초에 몰리지 않도록 이름 기반 결정론적 오프셋(0~29s)
    exp = min(max(trip_count - 1, 0), 6)
    base = min(policy.base_cooldown_sec * (2 ** exp), policy.max_cooldown_sec)
    jitter = sum(ord(ch) for ch in target_name) % 30
    return int(min(base + jitter, policy.max_cooldown_sec))


def cb_allow_execution(
    target_name: str,
    state_path: _cb_Path,
    policy: _cb_Optional[CircuitPolicy] = None,
    now_fn: _cb_Callable[[], float] = _cb_time.time,
) -> _cb_Tuple[bool, str, _cb_Dict[str, _cb_Any]]:
    if not cb_hysteresis_enabled():
        return True, "flag_disabled_legacy_passthrough", {"name": target_name, "state": "bypass"}

    pol = policy or CircuitPolicy()
    now = now_fn()
    state_path = _cb_Path(state_path)
    lock_path = state_path.with_suffix(state_path.suffix + ".lock")

    with _cb_exclusive_lock(lock_path):
        store = _cb_load_state_unlocked(state_path)
        rec = _cb_record_from_dict(target_name, store.get(target_name), pol)

        if rec.state == STATE_CLOSED:
            return True, "closed_allow", _cb_asdict(rec)

        if rec.state == STATE_OPEN:
            if now < rec.next_probe_at:
                return False, "open_cooldown", _cb_asdict(rec)
            rec.state = STATE_HALF_OPEN
            rec.consecutive_successes = 0
            rec.probe_in_flight_until = now + pol.probe_lease_sec
            rec.updated_at = now
            store[target_name] = _cb_asdict(rec)
            _cb_atomic_write_json(state_path, store)
            return True, "half_open_probe_acquired", _cb_asdict(rec)

        if rec.state == STATE_HALF_OPEN:
            if now < rec.probe_in_flight_until:
                return False, "half_open_probe_busy", _cb_asdict(rec)
            rec.probe_in_flight_until = now + pol.probe_lease_sec
            rec.updated_at = now
            store[target_name] = _cb_asdict(rec)
            _cb_atomic_write_json(state_path, store)
            return True, "half_open_probe_reacquired", _cb_asdict(rec)

        rec.state = STATE_HALF_OPEN
        rec.probe_in_flight_until = now + pol.probe_lease_sec
        rec.updated_at = now
        store[target_name] = _cb_asdict(rec)
        _cb_atomic_write_json(state_path, store)
        return True, "unknown_state_probe", _cb_asdict(rec)


def cb_record_result(
    target_name: str,
    rc: int,
    state_path: _cb_Path,
    reason: str = "",
    policy: _cb_Optional[CircuitPolicy] = None,
    now_fn: _cb_Callable[[], float] = _cb_time.time,
) -> _cb_Dict[str, _cb_Any]:
    if not cb_hysteresis_enabled():
        return {"name": target_name, "state": "bypass", "rc": rc, "action": "flag_disabled"}

    pol = policy or CircuitPolicy()
    now = now_fn()
    state_path = _cb_Path(state_path)
    lock_path = state_path.with_suffix(state_path.suffix + ".lock")

    with _cb_exclusive_lock(lock_path):
        store = _cb_load_state_unlocked(state_path)
        rec = _cb_record_from_dict(target_name, store.get(target_name), pol)
        rec.last_rc = int(rc)
        rec.last_reason = str(reason or "")[:200]
        rec.updated_at = now

        if int(rc) in pol.transient_skip_rcs:
            rec.probe_in_flight_until = 0.0
            store[target_name] = _cb_asdict(rec)
            _cb_atomic_write_json(state_path, store)
            return _cb_asdict(rec)

        if int(rc) == 0:
            rec.probe_in_flight_until = 0.0
            if rec.state == STATE_HALF_OPEN:
                rec.consecutive_successes += 1
                rec.consecutive_failures = 0
                if rec.consecutive_successes >= pol.success_threshold:
                    rec.state = STATE_CLOSED
                    rec.trip_count = 0
                    rec.opened_at = 0.0
                    rec.cooldown_sec = pol.base_cooldown_sec
                    rec.next_probe_at = 0.0
                    rec.consecutive_successes = 0
            elif rec.state == STATE_OPEN:
                rec.state = STATE_HALF_OPEN
                rec.consecutive_successes = 1
                rec.consecutive_failures = 0
            else:
                rec.consecutive_failures = 0
                rec.consecutive_successes = 0
        else:
            rec.probe_in_flight_until = 0.0
            rec.consecutive_successes = 0
            if rec.state == STATE_HALF_OPEN:
                rec.state = STATE_OPEN
                rec.trip_count += 1
                rec.consecutive_failures = pol.fail_threshold
                rec.opened_at = now
                rec.cooldown_sec = _cb_compute_backoff_sec(rec.trip_count, pol, target_name)
                rec.next_probe_at = now + rec.cooldown_sec
            else:
                rec.consecutive_failures += 1
                if rec.consecutive_failures >= pol.fail_threshold:
                    rec.state = STATE_OPEN
                    rec.trip_count += 1
                    rec.opened_at = now
                    rec.cooldown_sec = _cb_compute_backoff_sec(rec.trip_count, pol, target_name)
                    rec.next_probe_at = now + rec.cooldown_sec

        store[target_name] = _cb_asdict(rec)
        _cb_atomic_write_json(state_path, store)
        return _cb_asdict(rec)


def run_cb_smoke_check() -> int:
    with _cb_tempfile.TemporaryDirectory(prefix="cb_smoke_") as tmpdir:
        state_file = _cb_Path(tmpdir) / "circuit_breakers.json"
        now_box = [1000.0]
        now_fn = lambda: now_box[0]
        pol = CircuitPolicy(fail_threshold=3, success_threshold=2, base_cooldown_sec=180, max_cooldown_sec=1800, probe_lease_sec=90)

        for _ in range(5):
            cb_record_result("state-wake", 75, state_file, "skip_lock", pol, now_fn)
        ok, code, rec = cb_allow_execution("state-wake", state_file, pol, now_fn)
        assert ok and code == "closed_allow" and rec["consecutive_failures"] == 0

        cb_record_result("state-wake", 1, state_file, "err1", pol, now_fn)
        cb_record_result("state-wake", 1, state_file, "err2", pol, now_fn)
        ok, code, _ = cb_allow_execution("state-wake", state_file, pol, now_fn)
        assert ok and code == "closed_allow"

        rec = cb_record_result("state-wake", 1, state_file, "err3", pol, now_fn)
        assert rec["state"] == STATE_OPEN and rec["trip_count"] == 1

        ok, code, _ = cb_allow_execution("state-wake", state_file, pol, now_fn)
        assert (not ok) and code == "open_cooldown"

        now_box[0] = rec["next_probe_at"] + 1.0
        ok1, code1, _ = cb_allow_execution("state-wake", state_file, pol, now_fn)
        ok2, code2, _ = cb_allow_execution("state-wake", state_file, pol, now_fn)
        assert ok1 and code1 == "half_open_probe_acquired"
        assert (not ok2) and code2 == "half_open_probe_busy"

        rec2 = cb_record_result("state-wake", 1, state_file, "probe_fail", pol, now_fn)
        assert rec2["state"] == STATE_OPEN and rec2["trip_count"] == 2 and rec2["cooldown_sec"] > rec["cooldown_sec"]

        now_box[0] = rec2["next_probe_at"] + 1.0
        cb_allow_execution("state-wake", state_file, pol, now_fn)
        r_s1 = cb_record_result("state-wake", 0, state_file, "ok1", pol, now_fn)
        assert r_s1["state"] == STATE_HALF_OPEN and r_s1["consecutive_successes"] == 1
        r_s2 = cb_record_result("state-wake", 0, state_file, "ok2", pol, now_fn)
        assert r_s2["state"] == STATE_CLOSED and r_s2["trip_count"] == 0

        state_file.write_text("{corrupt", encoding="utf-8")
        ok, code, _ = cb_allow_execution("hermes-queue-auto-verify", state_file, pol, now_fn)
        assert ok and code == "closed_allow"
        baks = list(_cb_Path(tmpdir).glob("circuit_breakers.json.corrupt.*.bak"))
        assert len(baks) == 1

        prev = _cb_os.environ.get("CB_HYSTERESIS_V1")
        try:
            _cb_os.environ["CB_HYSTERESIS_V1"] = "0"
            ok_bypass, code_bypass, _ = cb_allow_execution("state-wake", state_file, pol, now_fn)
            assert ok_bypass and code_bypass == "flag_disabled_legacy_passthrough"
        finally:
            if prev is None:
                _cb_os.environ.pop("CB_HYSTERESIS_V1", None)
            else:
                _cb_os.environ["CB_HYSTERESIS_V1"] = prev

    print("CB_HYSTERESIS_V1_SMOKE_OK")
    return 0


if __name__ == "__main__":
    manage_backups_and_tmp()


