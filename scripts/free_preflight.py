#!/usr/bin/env python3
"""Universal 0-won SLOT PACK generator for all Pickles (pickle~pickle_4).

261228 SLOT_PRECHECK_V1 — 출발 전 1초 사전 검사:
  python3 free_preflight.py --slot-precheck <파일> [<파일> ...]
  → 한 줄 JSON {status: GO|WAIT|MISSING, holders, sha8, mtime, bytes, wait_s}. 읽기 전용·LLM 0회·<1초.
  롤백: SLOT_PRECHECK_V1=0 (기존 동작 그대로).

261228 C2-NAS-SHA-CACHE — C2 대상 중 NAS 공유문서(공유/...) SHA 는 stat(size+mtime_ns) 키
  로컬 캐시(~/.hermes/state/c2_nas_sha_cache.json, priority10_guards.local_sha 안에서 동작)를 쓴다.
  롤백: C2_NAS_SHA_CACHE_V1=0. /mnt/nas_10tb/인우 접근은 문자열 판정으로 절대 차단.
"""
import argparse, glob, json, os, re, subprocess, sys, time

HOME = os.path.expanduser("~")
HERMES = os.path.join(HOME, ".hermes")
SCRIPTS = os.path.join(HERMES, "scripts")
DASHBOARD = os.path.join(HERMES, "services", "runtime", "dashboard")
# 261228-GHOST-OBS-C2-NASPATH-SLOT2: '공유/...' 상대경로는 NAS 공유문서(04_에이전트_협업/공유)에서도 찾는다.
#   /mnt/nas_10tb/인우(개인 폴더)는 어떤 경우에도 접근·탐색하지 않는다(문자열 판정만, stat 금지).
#   롤백(1초): GHOST_OBS_C2_NASPATH_V1=0
NAS_SHARE_ROOT = "/mnt/nas_10tb/hermes/04_에이전트_협업"
NAS_SHARE_DIR = "공유"
NAS_BLOCKED_PREFIX = "/mnt/nas_10tb/인우"
PROJECTS = os.path.join(HERMES, "projects")
# 261227 fix: 실제 큐를 먼저 본다 (진행중/대기/보류/완료). 옛 projects는 뒤에서 호환용으로만.
QUEUE_ROOT = os.environ.get("HERMES_QUEUE_ROOT") or os.path.join(HERMES, "local_queue", "백로그_큐")
QB = os.path.join(SCRIPTS, "queue_board.py")
FREE_LLM = os.path.join(SCRIPTS, "free_llm_helper.py")

EXEC_GUARD = (
    "[고정 실행 가드]\n"
    "1) 조회·패치·검증은 n100_exec.py 1방 묶음(왕복 최소화, 통파일 출력 금지)\n"
    "2) 초안·분류·JSON 매핑은 free_llm_helper.py(Cloudflare/NVIDIA) 1순위 사용\n"
    "3) 완료는 실동작 증거(py_compile / ui_dynamic_gate / 전후 크기·캡처) 필수, 444 잠금 직접 수정 금지\n"
    "4) 새 파일 만들기 전 아래 [기존 부품·DB 실측] 목록의 재사용/연결 가능 여부 먼저 확인"
)


def run_cmd(cmd, timeout=20):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return (r.stdout or "").strip(), r.returncode
    except Exception as e:
        return f"[ERR] {e}", 1


def _z04_preflight_brief(raw_ctx, goal=""):
    """261231-680 z04: SLOT PACK 8줄 브리프 0토큰 추출. ZERO_PREFLIGHT_BRIEF_V1=0/ENV=0/예외면 None -> 기존 LLM subprocess."""
    try:
        _neon = os.path.join(SCRIPTS, "neon_live_c")
        if _neon not in sys.path:
            sys.path.insert(0, _neon)
        from zero_token_replacements.z04_preflight_brief_parser import build_preflight_brief_zero_token
        out = build_preflight_brief_zero_token(raw_ctx, goal=goal or "")
        return out.strip() if isinstance(out, str) and out.strip() else None
    except Exception:
        return None


def _ticket_name_match(tid, fn):
    if not fn.endswith(".md"):
        return False
    stem = fn[:-3]
    return stem == tid or tid in stem.split("_")


def _find_ticket_under(root, tid):
    if not os.path.isdir(root):
        return None
    for sub in ("진행중", "대기", "보류", "대기_격리", "완료"):
        base = os.path.join(root, sub)
        if not os.path.isdir(base):
            continue
        for dp, dirs, files in os.walk(base):
            dirs[:] = sorted(d for d in dirs if d not in ("backups", "__pycache__", "_아카이브", "아카이브", "_backup"))
            for fn in sorted(files):
                if _ticket_name_match(tid, fn):
                    return os.path.join(dp, fn)
    return None


def _guard_on():
    """261228 FREE_PREFLIGHT_GUARD_V1(기본 1, =0 롤백): 무토큰 작업팩의 무료 LLM 자동호출·티켓 폴더 전수탐색 차단."""
    return os.getenv("FREE_PREFLIGHT_GUARD_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _find_ticket_db(tid):
    """queue.db(읽기 전용)에서 티켓 파일 경로를 바로 찾는다 — 폴더 전수 os.walk 대신."""
    try:
        import sqlite3
        for db in (os.getenv("QUEUE_DB_PATH"), os.path.join(HERMES, "state", "queue.db"),
                   os.path.join(QUEUE_ROOT, "queue.db")):
            if not db or not os.path.isfile(db):
                continue
            con = sqlite3.connect("file:" + db + "?mode=ro", uri=True, timeout=1)
            try:
                row = con.execute("SELECT filename FROM tickets WHERE id=? LIMIT 1", (tid,)).fetchone()
            finally:
                con.close()
            if row and row[0]:
                p = os.path.join(QUEUE_ROOT, str(row[0]))
                if os.path.isfile(p) and _ticket_name_match(tid, os.path.basename(p)):
                    return p
    except Exception:
        _ = None  # noqa: BLE001,S110 — 261229-612 best-effort(실패해도 본 흐름과 무관함을 명시)
    return None


def find_ticket_md(tid):
    if not tid:
        return None
    if _guard_on():
        hit = _find_ticket_db(tid)
        if hit:
            return hit
    hit = _find_ticket_under(QUEUE_ROOT, tid)
    if hit:
        return hit
    return _find_ticket_under(PROJECTS, tid)


def find_lessons(query_text, limit=3):
    kws = list(dict.fromkeys(w.lower() for w in re.findall(r"[가-힣a-zA-Z0-9_]{2,}", query_text)))[:12]
    lesson_files = [
        os.path.join(HERMES, "lessons_learned.md"),
        os.path.join(HERMES, "state", "lessons_learned.md"),
        os.path.join(HERMES, "state", "lessons_work_core.md"),
        os.path.join(HERMES, "projects", "lessons_learned.md"),
    ]
    candidates = []
    for p in lesson_files:
        if not os.path.exists(p):
            continue
        try:
            for line in open(p, encoding="utf-8", errors="ignore"):
                s = line.strip()
                if len(s) < 12 or s.startswith("#"):
                    continue
                low = s.lower()
                score = sum(1 for k in kws if k in low)
                if score > 0:
                    candidates.append((score, s[:140]))
        except Exception:
            _ = None  # noqa: BLE001,S110 — 261229-612 best-effort(실패해도 본 흐름과 무관함을 명시)
    candidates.sort(key=lambda x: (-x[0], len(x[1])))
    out, seen = [], set()
    for _, s in candidates:
        if s in seen:
            continue
        seen.add(s)
        out.append("- " + s)
        if len(out) >= limit:
            break
    return out



_KO_EN_PART_HINTS = {
    "큐": ["queue", "qb_", "dep_", "hold", "unblock"],
    "고리": ["dep_", "hold", "unblock", "flow"],
    "의존": ["dep_", "deadlock"],
    "보류": ["hold", "ttl", "archive"],
    "정리": ["ttl", "archive", "diet", "prune", "cleanup"],
    "아카이브": ["archive", "safe_archive", "ttl"],
    "백업": ["backup", "archive", "restic"],
    "에러": ["error_", "sentinel", "immunity", "ratchet"],
    "오류": ["error_", "sentinel", "immunity"],
    "재발": ["immunity", "ratchet", "regression"],
    "캐시": ["cache", "slim", "snapshot"],
    "경량": ["slim", "cache", "diet", "fast"],
    "부하": ["load_", "gate", "throttle"],
    "감시": ["timer_hub", "sentinel", "ops_checks", "watch"],
    "타이머": ["timer_hub", "ops_checks"],
    "검색": ["search", "fts", "core_kit", "pgvector", "kg_"],
    "교훈": ["kg_", "lesson", "pgvector"],
    "법령": ["law", "legal", "rail", "ops_checks"],
    "철도": ["rail", "shift", "ops_checks"],
    "디자인": ["ui_", "design", "taste", "theme"],
    "잠금": ["lock", "core_lock", "lease"],
    "원자": ["atomic", "core_kit", "safe_archive"],
    "임대": ["lease", "claim", "next"],
}


def _no_full_glob_on():
    """261228 PREFLIGHT_NO_FULL_GLOB_V1(기본 1, =0 롤백): find_existing_parts 전수 glob 대신
    scandir + 상한(PREFLIGHT_PARTS_SCAN_MAX, 기본 300) + 최신 mtime 우선으로 스캔을 제한한다."""
    return os.getenv("PREFLIGHT_NO_FULL_GLOB_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _scandir_part_files(d, pat, cap):
    """glob 전수 대신 scandir 로 pat 매칭 파일만 찾는다(stat 은 상한 초과 시에만).
    상한 초과면 최신 mtime 우선으로 cap 개만 남긴다. 반환: 파일 경로 목록."""
    suffix = pat[1:] if pat.startswith("*") else pat
    rows = []
    try:
        with os.scandir(d) as it:
            for ent in it:
                if ent.name.startswith(".") or not ent.name.endswith(suffix):
                    continue
                try:
                    if not ent.is_file():
                        continue
                except OSError:
                    continue
                rows.append((ent.name, ent.path))
    except OSError:
        return []
    if cap > 0 and len(rows) > cap:
        def _mt(row):
            try:
                return os.path.getmtime(row[1])
            except OSError:
                return 0.0
        rows = sorted(rows, key=lambda r: (-_mt(r), r[0]))[:cap]
    return [p for _n, p in rows]


def find_existing_parts(query_text, limit=12):
    """0-won live scan of existing scripts/modules/DBs to prevent duplicate work."""
    if os.getenv("PREFLIGHT_PARTS_SCAN_V1", "1").strip().lower() in ("0", "false", "off", "no"):
        return []
    raw_kws = list(dict.fromkeys(w.lower() for w in re.findall(r"[가-힣a-zA-Z0-9_]{2,}", query_text)))[:20]
    kws = set()
    for k in raw_kws:
        if len(k) >= 3 and re.search(r"[a-z]", k):
            kws.add(k)
        for ko, ens in _KO_EN_PART_HINTS.items():
            if ko in k:
                kws.update(ens)
    # Remove overly generic tokens that match everything
    kws -= {"py", "md", "json", "txt", "test", "fix", "add", "run", "the", "and", "for", "new", "old", "v1", "v2"}
    if not kws:
        return []

    scan_dirs = [
        ("scripts", SCRIPTS, "*.py"),
        ("zr_modules", os.path.join(SCRIPTS, "zr_modules"), "*.py"),
        ("error_sentinel_modules", os.path.join(SCRIPTS, "error_sentinel_modules"), "*.py"),
        ("state", os.path.join(HERMES, "state"), "*.db"),
    ]
    _no_glob = _no_full_glob_on()
    try:
        _scan_cap = int(os.getenv("PREFLIGHT_PARTS_SCAN_MAX", "300") or 300)
    except ValueError:
        _scan_cap = 300
    scored = []
    for label, d, pat in scan_dirs:
        if not os.path.isdir(d):
            continue
        if _no_glob:
            _files = _scandir_part_files(d, pat, _scan_cap)
        else:
            _files = sorted(glob.glob(os.path.join(d, pat)))
        for fp in _files:
            fn = os.path.basename(fp)
            low = fn.lower()
            score = sum(2 if k in low else 0 for k in kws)
            if score > 0:
                if label == "state":
                    try:
                        sz = os.path.getsize(fp) / (1024 * 1024)
                        item = f"{label}/{fn} ({sz:.1f}MB)"
                    except OSError:
                        item = f"{label}/{fn}"
                else:
                    item = f"{label}/{fn}"
                scored.append((score, label == "state", item))
    scored.sort(key=lambda x: (-x[0], not x[1], x[2]))
    out = []
    seen = set()
    for _, _, item in scored:
        if item in seen:
            continue
        seen.add(item)
        out.append("- " + item)
        if len(out) >= limit:
            break
    if out:
        try:
            st_cnt = len(os.listdir(os.path.join(HERMES, "state")))
            out.append(f"- [실측] state/ 항목 수: {st_cnt}개")
        except OSError:
            pass
    return out



def find_core_kit_context(query_text, paths=None):
    """0-won auto-wire of research map (find_top3_reuse), parts map (find_part),
    impact analysis (impact_check), and router core snapshot."""
    if os.getenv("PREFLIGHT_CORE_KIT_V1", "1").strip().lower() in ("0", "false", "off", "no"):
        return []
    out = []
    # A) Router core snapshot (tiny JSON reads)
    try:
        lr_path = os.path.join(HERMES, "state", "llm_router.json")
        if os.path.exists(lr_path):
            import json as _json
            lr = _json.load(open(lr_path, encoding="utf-8"))
            fast = (lr.get("roles") or {}).get("fast") or []
            out.append(f"[라우터코어] roles.fast={fast}")
    except Exception:
        _ = None  # noqa: BLE001,S110 — 261229-612 best-effort(실패해도 본 흐름과 무관함을 명시)

    # B) core_kit: 조사지도 TOP 3 + 부품맵 + 영향도
    try:
        if SCRIPTS not in sys.path:
            sys.path.insert(0, SCRIPTS)
        from zr_modules import core_kit as _ck

        # 조사지도 TOP 3
        try:
            top3 = _ck.find_top3_reuse(query_text[:120], limit=3) or []
            items = top3 if isinstance(top3, list) else (top3.get("hits") or top3.get("items") or top3.get("results") or [])
            if items:
                out.append("[조사지도 TOP 3 — 로컬 미러]")
                for it in items[:3]:
                    if isinstance(it, dict):
                        lbl = it.get("title") or it.get("name") or it.get("path") or str(it)[:90]
                        src_p = it.get("path") or it.get("file") or ""
                        out.append(f"- {lbl}" + (f" ({src_p})" if src_p and src_p not in lbl else ""))
                    else:
                        out.append(f"- {str(it)[:110]}")
        except Exception as _e:
            out.append(f"[조사지도] skip ({type(_e).__name__})")

        # 부품맵 (parts_index.json)
        try:
            kws = [w for w in re.findall(r"[가-힣a-zA-Z0-9_]{2,}", query_text) if len(w) >= 2][:4]
            seen_p, p_lines = set(), []
            for kw in kws:
                res = _ck.find_part(kw, limit=2) or {}
                rows = res if isinstance(res, list) else (res.get("hits") or res.get("parts") or res.get("items") or res.get("matches") or [])
                for r in rows[:2]:
                    name = (r.get("name") or r.get("path") or r.get("id") or str(r)[:80]) if isinstance(r, dict) else str(r)[:80]
                    if name not in seen_p:
                        seen_p.add(name)
                        p_lines.append(f"- {name}")
                if len(p_lines) >= 5:
                    break
            if p_lines:
                out.append("[부품맵 매칭 — parts_index.json]")
                out.extend(p_lines[:5])
        except Exception as _e:
            out.append(f"[부품맵] skip ({type(_e).__name__})")

        # 영향도 조사 (dependency_mesh / impact_check)
        targets = []
        for x in (paths or []):
            bn = os.path.basename(str(x).strip())
            if bn and bn.endswith((".py", ".js", ".html", ".json")):
                targets.append(bn)
        if not targets:
            for m in re.findall(r"[A-Za-z0-9_.-]+\.(?:py|js|html|json)", query_text):
                if m not in targets:
                    targets.append(m)
        if targets:
            out.append("[영향도 조사 — impact_check]")
            for tgt in targets[:2]:
                try:
                    imp = _ck.impact_check(tgt, write_receipt=False, timeout_s=2.0) or {}
                    if isinstance(imp, dict):
                        callers = imp.get("callers") or imp.get("dependents") or imp.get("impacted") or []
                        risk = imp.get("risk") or imp.get("level") or ""
                        cnt = len(callers) if isinstance(callers, list) else callers
                        sample = (", ".join(os.path.basename(str(c)) for c in callers[:3])) if isinstance(callers, list) else ""
                        out.append(f"- {tgt}: dependents={cnt}" + (f" risk={risk}" if risk else "") + (f" ({sample})" if sample else ""))
                    else:
                        out.append(f"- {tgt}: {str(imp)[:100]}")
                except Exception as _e:
                    out.append(f"- {tgt}: skip ({type(_e).__name__})")
    except Exception as _e:
        out.append(f"[core_kit] skip ({type(_e).__name__})")
    return out



def _load_cached_map(path):
    """Read-only JSON snapshots. Never reuse on metadata alone."""
    import hashlib
    with open(path, "rb") as stream:
        st = os.fstat(stream.fileno())
        raw = stream.read()
    if not _pf_cache_on() or len(raw) > 8388608:
        return json.loads(raw.decode("utf-8"))
    identity = (path, st.st_mtime_ns, st.st_size, hashlib.sha256(raw).digest())
    cached = getattr(_load_cached_map, "_last", None)
    if cached and cached[0] == identity:
        return cached[1]
    obj = json.loads(raw.decode("utf-8"))
    _load_cached_map._last = (identity, obj)
    return obj


def _independent_reads(q):
    # Keep the same order, limits and exception semantics. No writes in workers.
    if _pf_cache_on():
        from concurrent.futures import ThreadPoolExecutor
        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                lessons = pool.submit(find_lessons, q, limit=3)
                parts = pool.submit(find_existing_parts, q, limit=10)
                mesh = find_regression_and_mesh(q)
                return lessons.result(), parts.result(), mesh
        except RuntimeError:
            pass  # resource exhaustion: original synchronous path
    return (find_lessons(q, limit=3), find_existing_parts(q, limit=10),
            find_regression_and_mesh(q))


def find_regression_and_mesh(query_text, limit_reg=3, limit_mesh=3):
    """0-won fast (<0.1s) lookup of regression_cases.json & knowledge_mesh_cache.json (정본 직결, 롤백 PREFLIGHT_KMESH_LIVE_V1=0)."""
    if os.getenv("PREFLIGHT_4LINK_V1", "1").strip().lower() in ("0", "false", "off", "no"):
        return []
    import json as _json
    kws = [w.lower() for w in re.findall(r"[가-힣a-zA-Z0-9_]{2,}", query_text)][:12]
    out = []
    # 1) regression_cases.json (tiny ~1.2KB)
    try:
        rp = os.path.join(HERMES, "state", "regression_cases.json")
        if os.path.exists(rp):
            data = _json.load(open(rp, encoding="utf-8"))
            cases = data.get("cases") or []
            hits = []
            for c in cases:
                if not isinstance(c, dict):
                    continue
                blob = f"{c.get('ticket_id','')} {c.get('reason','')} {c.get('detail','')}".lower()
                sc = sum(1 for k in kws if k in blob)
                if sc > 0 or len(cases) <= 5:
                    hits.append((sc, f"- [{c.get('ticket_id','')}] {c.get('reason','')}: {str(c.get('detail',''))[:90]}"))
            hits.sort(key=lambda x: -x[0])
            if hits:
                out.append("[회귀 오답노트 — regression_cases.json]")
                out.extend(x[1] for x in hits[:limit_reg])
    except Exception:
        _ = None  # noqa: BLE001,S110 — 261229-612 best-effort(실패해도 본 흐름과 무관함을 명시)
    # 2) knowledge_mesh_cache.json (정본·15분마다 갱신, duplicate ticket prevention)
    #    261228 KMESH-LIVE: slim 캐시는 12-27 21:24 이후 stale → 정본 직결. 롤백: PREFLIGHT_KMESH_LIVE_V1=0 → slim.
    try:
        _kmesh_live = os.getenv("PREFLIGHT_KMESH_LIVE_V1", "1").strip().lower() not in ("0", "false", "off", "no")
        mp = os.path.join(HERMES, "state", "knowledge_mesh_cache.json" if _kmesh_live else "knowledge_mesh_cache_slim.json")
        if os.path.exists(mp):
            mdata = _load_cached_map(mp)
            entries = (mdata.get("entries") or {}) if isinstance(mdata, dict) else {}
            mhits = []
            for _, v in entries.items():
                rec = (v.get("rec") or {}) if isinstance(v, dict) else {}
                title = str(rec.get("title") or "")
                lane = str(rec.get("lane") or "")
                tid = str(rec.get("id") or "")
                low = (title + " " + tid).lower()
                sc = sum(1 for k in kws if k in low)
                if sc >= 2:
                    mhits.append((sc, f"- [{lane}] {tid} {title[:80]}"))
            mhits.sort(key=lambda x: -x[0])
            if mhits:
                out.append("[유사 기존 티켓 — 중복 방지]")
                out.extend(x[1] for x in mhits[:limit_mesh])
    except Exception:
        _ = None  # noqa: BLE001,S110 — 261229-612 best-effort(실패해도 본 흐름과 무관함을 명시)
    return out


# ───────────────── 261228 SLOT_PRECHECK_V1: 출발 전 1초 사전 검사 ─────────────────
#  사용: python3 free_preflight.py --slot-precheck <파일> [<파일> ...]
#  출력: 한 줄 JSON {"tag":"SLOT_PRECHECK_V1","status":"GO|WAIT|MISSING","wait_s":..,
#                     "holders":[..],"files":[{path,status,holders,sha8,mtime,bytes,..}],"ms":..}
#  원칙: exact path만 stat/해시(전체 탐색 0) · 읽기 전용 · LLM 0회 · 1초 안.
#  롤백: SLOT_PRECHECK_V1=0 → 1초 롤백(기존 동작 그대로, 이 옵션은 비활성 안내만).
SLOT_PRECHECK_TAG = "SLOT_PRECHECK_V1"


def _slot_precheck_on():
    """SLOT_PRECHECK_V1(기본 1). 0/false/off/no 면 1초 롤백(기존 동작 그대로)."""
    return os.getenv("SLOT_PRECHECK_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _pc_iso(ts):
    try:
        import datetime
        return datetime.datetime.fromtimestamp(float(ts)).astimezone().isoformat(timespec="seconds")
    except Exception:
        return None


def _pc_dt(s):
    try:
        import datetime
        d = datetime.datetime.fromisoformat(str(s).strip())
        if d.tzinfo is None:
            d = d.astimezone()
        return d
    except Exception:
        return None


def _nas_path_blocked(path):
    """개인 NAS 폴더(/mnt/nas_10tb/인우) 또는 그 하위인가 — 문자열만으로 판정(파일 접근 금지)."""
    try:
        s = str(path or "").replace("\\", "/")
        if not s:
            return False
        norm = os.path.normpath(s)
        b = NAS_BLOCKED_PREFIX
        return norm == b or norm.startswith(b + "/")
    except Exception:
        return True


def _nas_share_on():
    """261228: NAS 공유문서 탐색 스위치(기본 1, =0 1초 롤백)."""
    return os.getenv("GHOST_OBS_C2_NASPATH_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _nas_share_candidate(rel):
    """'공유/...' 상대경로 → NAS 공유문서 후보 경로(문자열만; 금지 구역·상위탈출이면 None)."""
    if not _nas_share_on():
        return None
    r = str(rel or "").replace("\\", "/")
    while r.startswith("./"):
        r = r[2:]
    if not r.startswith(NAS_SHARE_DIR + "/") or ".." in r.split("/"):
        return None
    root = os.path.normpath(NAS_SHARE_ROOT)
    if _nas_path_blocked(root) or _nas_path_blocked(r):
        return None
    c = os.path.normpath(os.path.join(root, r))
    if not c.startswith(root + "/" + NAS_SHARE_DIR + "/"):
        return None
    if _nas_path_blocked(c):
        return None
    return c


# ───────────────── 261228 PC-NAS-RESOLVE-CACHE: NAS 경로 해석 로컬 캐시 ─────────────────
#  _pc_resolve 가 '공유/...' 상대경로를 NAS(CIFS)에서 os.path.exists 로 찾는 부분이 호출마다
#  수 초를 쓴다(실측: NAS stat 1회 수 초). 해석 결과(성공 경로/없음)를 로컬 파일에 캐시해
#  다음 호출부터는 stat 없이 바로 돌려준다.
#  키 = NAS 후보 절대경로(루트가 바뀌면 자동 분리) · 양성 TTL 6h · 음성 TTL 5분 · 최대 500항목.
#  롤백(1초): PC_NAS_RESOLVE_CACHE_V1=0 (캐시 읽기/쓰기 없이 종전처럼 매번 stat).
#  캐시 파일: ~/.hermes/state/pc_nas_resolve_cache.json (PC_NAS_RESOLVE_CACHE_PATH 로 변경).
#  '/mnt/nas_10tb/인우'는 종전처럼 문자열 판정(_nas_path_blocked)으로 절대 접근하지 않는다(캐시에도 안 남는다).
PC_NAS_CACHE_MAX = 500


def _pc_nas_cache_on():
    return os.getenv("PC_NAS_RESOLVE_CACHE_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _pc_nas_cache_path():
    return os.getenv("PC_NAS_RESOLVE_CACHE_PATH") or os.path.join(HERMES, "state", "pc_nas_resolve_cache.json")


def _pc_nas_cache_ttl(ok):
    key = "PC_NAS_RESOLVE_CACHE_TTL" if ok else "PC_NAS_RESOLVE_CACHE_NEG_TTL"
    dflt = 21600.0 if ok else 300.0
    try:
        return float(os.getenv(key, str(dflt)))
    except ValueError:
        return dflt


def _pc_nas_cache_load():
    try:
        with open(_pc_nas_cache_path(), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _pc_nas_cache_save(data):
    try:
        p = _pc_nas_cache_path()
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
        os.replace(tmp, p)
    except Exception:
        _ = None  # noqa: BLE001,S110 — 261229-612 best-effort(실패해도 본 흐름과 무관함을 명시)


def _pc_nas_cache_get(nc):
    """캐시 조회 — 히트면 항목 dict({ok, path, ts}), 없으면 None. 캐시 꺼짐/TTL 만료도 None."""
    if not _pc_nas_cache_on():
        return None
    try:
        ent = _pc_nas_cache_load().get(nc)
        if not isinstance(ent, dict):
            return None
        ok = bool(ent.get("ok"))
        ttl = _pc_nas_cache_ttl(ok)
        ts = float(ent.get("ts") or 0)
        if ttl <= 0 or ts <= 0 or (time.time() - ts) > ttl:
            return None
        return ent
    except Exception:
        return None


def _pc_nas_cache_put(nc, ok, path=""):
    """해석 결과 저장 — 양성은 경로, 음성은 빈 경로. 실패는 조용히 무시."""
    if not _pc_nas_cache_on():
        return
    try:
        data = _pc_nas_cache_load()
        data[nc] = {"ok": bool(ok), "path": str(path or ""), "ts": time.time()}
        if len(data) > PC_NAS_CACHE_MAX:
            keep = sorted(data.items(), key=lambda kv: float((kv[1] or {}).get("ts") or 0), reverse=True)[:PC_NAS_CACHE_MAX]
            data = dict(keep)
        _pc_nas_cache_save(data)
    except Exception:
        pass


def _c2_skip_missing_target_on():
    """270102 제안1079(C2 기준선 경로 정규화 오류):
    맨이름 상대경로 하위폴더 유일 실물 해석 + 실물 없는 CWD 유령 경로·MISSING 기록 제외(기본 ON).
    롤백(1초): C2_PREFLIGHT_SKIP_MISSING_TARGET_V1=0 → 종전 동작.
    """
    return os.getenv("C2_PREFLIGHT_SKIP_MISSING_TARGET_V1", "1").strip().lower() not in ("0", "false", "off", "no")


_PC_SUBDIR_SKIP_DIRS = (".git", "__pycache__", "node_modules", "backups", ".bak", "_archive", "legacy_unused")


def _pc_resolve_subdir_unique(rel):
    """맨이름 파일('causal_report.py' 등)을 dashboard·scripts 하위(깊이<=2)에서 유일 실물 1건일 때만 찾는다."""
    if not rel or "/" in rel or "\\" in rel:
        return ""
    if not _c2_skip_missing_target_on():
        return ""
    if (os.path.abspath(SCRIPTS) == "/home/fred9303/.hermes/scripts"
            and os.path.abspath(DASHBOARD) == "/home/fred9303/.hermes/services/runtime/dashboard"):
        try:
            if SCRIPTS not in sys.path:
                sys.path.insert(0, SCRIPTS)
            from zr_modules import queue_index as _qi
            _got = _qi.resolve_target_name(rel)
            if _got is not None:
                if (_got and not _nas_path_blocked(_got)
                        and not any(seg in _PC_SUBDIR_SKIP_DIRS for seg in _got.split(os.sep))
                        and os.path.isfile(_got)):
                    return os.path.abspath(_got)
                return ""
        except Exception:
            pass
    hits = []
    for _root_dir in (DASHBOARD, SCRIPTS):
        if not _root_dir or _nas_path_blocked(_root_dir) or not os.path.isdir(_root_dir):
            continue
        _base_depth = _root_dir.rstrip(os.sep).count(os.sep)
        for _dp, _dn, _fn in os.walk(_root_dir):
            _dn[:] = [x for x in _dn if x not in _PC_SUBDIR_SKIP_DIRS]
            if _dp.rstrip(os.sep).count(os.sep) - _base_depth > 2:
                _dn[:] = []
                continue
            if rel in _fn:
                _cand = os.path.join(_dp, rel)
                if not _nas_path_blocked(_cand):
                    hits.append(os.path.realpath(_cand))
    hits = list(dict.fromkeys(hits))
    if len(hits) == 1 and os.path.isfile(hits[0]):
        return os.path.abspath(hits[0])
    return ""


def _pc_resolve(raw):
    """입력 경로 → 실제 경로(존재하면). ~ 확장, 상대경로는 대시보드·scripts/·~/.hermes/ 순 실물 탐색(정본).
    261228 C2-RELPATH: services/runtime/dashboard/(·static/shared)·scripts/(·zr_modules)·~/.hermes/(·state) 순.
    261228 GHOST-OBS-C2-NASPATH: 로컬에 없는 '공유/...' 만 NAS 공유문서에서 실물 탐색(인우 폴더 절대 차단).
    270102 제안1079: 6개 기본 위치에 없는 맨이름은 dashboard·scripts 하위(깊이<=2) 유일 실물 1건을 추가 탐색."""
    disp = str(raw).strip().strip('"').strip("'")
    if not disp:
        return disp, disp
    p = os.path.abspath(os.path.expanduser(disp))
    if _nas_path_blocked(p) or _nas_path_blocked(disp):
        return p, disp  # 개인 NAS 폴더는 존재 확인조차 하지 않는다
    if os.path.exists(p):
        return p, disp
    if os.path.isabs(disp) or disp.startswith("~"):
        return p, disp
    rel = disp[2:] if disp.startswith("./") else disp
    if "/" not in rel:
        cands = [os.path.join(DASHBOARD, rel),
                 os.path.join(DASHBOARD, "static", "shared", rel),
                 os.path.join(SCRIPTS, rel), os.path.join(SCRIPTS, "zr_modules", rel),
                 os.path.join(HERMES, rel), os.path.join(HERMES, "state", rel)]
    else:
        cands = [os.path.join(DASHBOARD, rel), os.path.join(SCRIPTS, rel), os.path.join(HERMES, rel)]
    for c in cands:
        try:
            if _nas_path_blocked(c):
                continue
            if os.path.exists(c):
                return os.path.abspath(c), disp
        except Exception:
            continue
    if "/" not in rel and "\\" not in rel:
        _sub = _pc_resolve_subdir_unique(rel)
        if _sub:
            return _sub, disp
    nc = _nas_share_candidate(rel)
    if nc:
        ent = _pc_nas_cache_get(nc)
        if ent is not None:
            if ent.get("ok") and ent.get("path"):
                return str(ent["path"]), disp
            return p, disp  # 음성 캐시 히트 — NAS stat 생략
        try:
            if os.path.exists(nc):
                real = os.path.realpath(nc)
                if not _nas_path_blocked(real):
                    _pc_nas_cache_put(nc, True, os.path.abspath(nc))
                    return os.path.abspath(nc), disp
            _pc_nas_cache_put(nc, False, "")
        except Exception:
            pass
    return p, disp


def _pc_sha8(path, size):
    """sha256 앞 8자(읽기 전용). 기본 8MB 이하 전체, 큰 파일은 앞 1MB만(sha_scope='head1m')."""
    import hashlib
    try:
        full_max = int(os.getenv("SLOT_PRECHECK_SHA_FULL_MAX", str(8 * 1024 * 1024)) or 8 * 1024 * 1024)
    except ValueError:
        full_max = 8 * 1024 * 1024
    try:
        with open(path, "rb") as fh:
            if size is not None and size > full_max:
                return hashlib.sha256(fh.read(1024 * 1024)).hexdigest()[:8], "head1m"
            h = hashlib.sha256()
            for chunk in iter(lambda: fh.read(262144), b""):
                h.update(chunk)
            return h.hexdigest()[:8], "full"
    except Exception:
        return None, "error"


def _pc_lease_map(queue_root=None):
    """진행중 활성 티켓 머리의 id→lease 정보(진행중 폴더만 — 전체 탐색 아님)."""
    out = {}
    try:
        root = os.path.join(queue_root or QUEUE_ROOT, "진행중")
        if not os.path.isdir(root):
            return out
        files = sorted(glob.glob(os.path.join(root, "*", "*.md")) + glob.glob(os.path.join(root, "*.md")))
    except Exception:
        return out
    for fp in files[:200]:
        try:
            head = open(fp, "rb").read(4096).decode("utf-8", "ignore")
        except Exception:
            continue
        meta = {}
        for key in ("id", "lease_until", "claimed_at", "claimed_by", "leased_by"):
            m = re.search(r"^" + key + r":\s*(.+)$", head, re.M)
            if m:
                meta[key] = m.group(1).strip().strip('"').strip("'")
        if meta.get("id"):
            out[meta["id"]] = meta
    return out


def _pc_ticket_paths(ticket_body):
    """티켓 머리(frontmatter)의 files/target_file → 정확한 파일 경로 목록."""
    paths = []
    if not ticket_body:
        return paths
    for key in ("files", "target_file"):
        m = re.search(r"^" + key + r":\s*(.+)$", ticket_body, re.M)
        if not m:
            continue
        for x in m.group(1).strip().strip('"').strip("'").split(","):
            x = x.strip().strip('"').strip("'")
            if x and x not in paths:
                paths.append(x)
    return paths


def slot_precheck(paths):
    """출발 전 1초 사전 검사(읽기 전용·LLM 0회). exact path 1~N개 → 판정 dict."""
    import datetime
    t0 = time.monotonic()
    now = datetime.datetime.now().astimezone()

    # 0) 존재·stat 먼저 — core_lock import 전이라 MISSING만 있으면 즉시 반환(가장 빠름).
    pre = []
    for raw in (paths or []):
        p, disp = _pc_resolve(raw)
        it = {"p": p, "disp": disp, "exists": False, "st": None, "isdir": False}
        try:
            if p and os.path.exists(p):
                it["st"] = os.stat(p)
                it["exists"] = True
                it["isdir"] = os.path.isdir(p)
        except Exception:
            pass
        pre.append(it)
    if not any(it["exists"] for it in pre):
        rows = [{"path": it["disp"], "status": "MISSING", "holders": [], "sha8": None,
                 "mtime": None, "bytes": None} for it in pre]
        return {"tag": SLOT_PRECHECK_TAG, "status": "MISSING", "wait_s": None, "wait": None,
                "holders": [], "files": rows, "ms": int(round((time.monotonic() - t0) * 1000))}

    try:
        if SCRIPTS not in sys.path:
            sys.path.insert(0, SCRIPTS)
        import core_lock as _cl
    except Exception as e:
        return {"tag": SLOT_PRECHECK_TAG, "status": "WAIT", "wait_s": None, "holders": [],
                "error": "core_lock import: %s" % str(e)[:100], "files": [],
                "ms": int(round((time.monotonic() - t0) * 1000))}

    reservations = {}
    try:
        for r in ((_cl.list_reservations() or {}).get("reservations") or []):
            if r.get("file"):
                reservations[r["file"]] = r
    except Exception:
        reservations = {}

    # 잠금 해제 로그(core_lock_log.jsonl, 수백KB)와 기준선은 '쓰기 가능한 파일'이 있을 때만 읽는다.
    # 444 핵심 파일은 해제 lease가 있을 수 없으므로(해제는 항상 chmod 644) 대부분 읽지 않는다.
    need_open_log = any(it["exists"] and bool(it["st"].st_mode & 0o222) for it in pre)
    open_recs = {}
    baseline_keys = set()
    if need_open_log:
        try:
            open_recs = _cl.open_records() or {}
        except Exception:
            open_recs = {}
        try:
            baseline_keys = set((_cl.baseline() or {}).keys())
        except Exception:
            baseline_keys = set()

    leases_cache = {}

    def _get_leases():
        if "m" not in leases_cache:
            try:
                leases_cache["m"] = _pc_lease_map(str(_cl.QUEUE_ROOT))
            except Exception:
                leases_cache["m"] = {}
        return leases_cache["m"]

    all_holders = []
    rows = []
    for it in pre:
        p, disp = it["p"], it["disp"]
        row = {"path": disp, "status": "MISSING", "holders": [], "sha8": None, "mtime": None, "bytes": None}
        if not it["exists"]:
            rows.append(row)
            continue
        st = it["st"]
        row["bytes"] = st.st_size
        row["mtime"] = _pc_iso(st.st_mtime)
        waits = []
        reasons = []

        # ① 티켓 보유자 — core_lock.file_holders 재사용
        try:
            raw_holders = _cl.file_holders(p) or []
        except Exception:
            raw_holders = []
        hout = []
        if raw_holders:
            leases = _get_leases()
            for h in raw_holders:
                hh = dict(h)
                lz = leases.get(str(h.get("id") or ""))
                if lz and lz.get("lease_until"):
                    hh["lease_until"] = lz["lease_until"]
                    d = _pc_dt(lz["lease_until"])
                    if d is not None:
                        rem = (d - now).total_seconds()
                        hh["remaining_s"] = int(rem + 0.999) if rem > 0 else 0
                        if rem > 0:
                            waits.append(rem)
                hh["path"] = disp
                hout.append(hh)
                all_holders.append(hh)
        row["holders"] = hout
        if hout:
            reasons.append("holder")

        # ② core_lock 정식 해제 lease(유효한 unlock 기록)
        try:
            key = _cl._norm(p)
        except Exception:
            key = p
        if need_open_log:
            rec = open_recs.get(key)
            if rec:
                d = _pc_dt(rec.get("deadline") or "")
                if d is not None and now < d:
                    rem = (d - now).total_seconds()
                    waits.append(rem)
                    rem_s = int(rem + 0.999)
                    row["open_lease"] = {"who": rec.get("who"), "why": rec.get("why"),
                                         "deadline": rec.get("deadline"), "remaining_s": rem_s}
                    all_holders.append({"path": disp, "id": "", "owner": rec.get("who") or "",
                                        "title": "unlock lease: " + str(rec.get("why") or "")[:60],
                                        "claimed_by": rec.get("who") or "", "lease_until": rec.get("deadline"),
                                        "remaining_s": rem_s})
                    reasons.append("open_lease")

        # ③ 쓰기 점유(state_reservation)
        rr = reservations.get(key)
        if rr:
            d = _pc_dt(rr.get("deadline") or "")
            if d is not None and now < d:
                rem = (d - now).total_seconds()
                waits.append(rem)
                rem_s = int(rem + 0.999)
                row["reservation"] = {"who": rr.get("who"), "why": rr.get("why"),
                                      "deadline": rr.get("deadline"), "remaining_s": rem_s}
                all_holders.append({"path": disp, "id": "", "owner": rr.get("who") or "",
                                    "title": "reservation: " + str(rr.get("why") or "")[:60],
                                    "claimed_by": rr.get("who") or "", "lease_until": rr.get("deadline"),
                                    "remaining_s": rem_s})
                reasons.append("reservation")

        # ④ 보호 기준선 핵심 파일이 lease 없이 열려 있음(644) → 안전하게 WAIT
        write_open = bool(st.st_mode & 0o222)
        row["write_open"] = write_open
        if write_open and key in baseline_keys and not reasons:
            reasons.append("write_open_unleased")
            waits.append(0.0)

        if not it["isdir"]:
            row["sha8"], row["sha_scope"] = _pc_sha8(p, row["bytes"])
        else:
            row["sha_scope"] = "dir"

        if reasons:
            row["status"] = "WAIT"
            row["reason"] = ",".join(reasons)
            wmax = max(waits) if waits else 0.0
            row["wait_s"] = int(wmax + 0.999) if wmax > 0 else 0
        else:
            row["status"] = "GO"
        rows.append(row)

    statuses = [r["status"] for r in rows]
    if "MISSING" in statuses:
        overall = "MISSING"
    elif "WAIT" in statuses:
        overall = "WAIT"
    else:
        overall = "GO"
    w_all = [r.get("wait_s") for r in rows if r["status"] == "WAIT" and isinstance(r.get("wait_s"), int)]
    wait_s = max(w_all) if w_all else (0 if overall == "WAIT" else None)
    return {"tag": SLOT_PRECHECK_TAG, "status": overall, "wait_s": wait_s,
            "wait": ("%02d:%02d" % divmod(int(wait_s), 60)) if isinstance(wait_s, int) else None,
            "holders": all_holders, "files": rows,
            "ms": int(round((time.monotonic() - t0) * 1000))}


def find_conveyor_ready_line(limit=5):
    """261228 CODEPACK_PREP_LINK_V1: 컨베이어 원장 READY_TO_PLUG 항목을 work_core.prep 밀키트 1줄로 연결(읽기 전용·롤백 CODEPACK_PREP_LINK_V1=0)."""
    if os.getenv("CODEPACK_PREP_LINK_V1", "1").strip().lower() in ("0", "false", "off", "no"):
        return ""
    try:
        with open(os.path.join(HERMES, "state", "cloud_comm_receipts.tsv"), encoding="utf-8", errors="ignore") as fh:
            rows = [c[1] + "(" + c[3][:8] + ")" for c in (ln.rstrip("\n").split("\t") for ln in fh) if len(c) >= 5 and c[4] == "READY_TO_PLUG"]
        rows = list(dict.fromkeys(rows))
    except OSError:
        return ""
    return ("[컨베이어 READY_TO_PLUG %d건] %s -> 적용 전 CODEPACK_NEEDED_NOW.json already_live 확인" % (len(rows), " · ".join(rows[-limit:]))) if rows else ""


# 261228 PROJ3-IMPACT-SIM-SUCCESS-V1: SLOT PACK 3줄 변경 영향 요약(관찰 전용·캐시 6h·전역 30분 스로틀·예외 시 무해). 롤백: IMPACT_SIM_SUCCESS_V1=0
def _impact_sim_lines_from_res(res):
    try:
        if not isinstance(res, dict) or res.get("status") != "OK":
            return ["[영향 시뮬 IMPACT_SIM_SUCCESS_V1] 결과 없음 (%s)" % str((res or {}).get("status") or (res or {}).get("error") or "?")[:90]]
        sm = res.get("summary") or {}
        l1 = "[영향 시뮬 IMPACT_SIM_SUCCESS_V1] 대상 %s/%s · 최고위험 %s · 재검사 %s · 보호 %d · 롤백필요 %s" % (
            sm.get("targets_resolved"), sm.get("targets_requested"), sm.get("highest_risk"),
            sm.get("union_retest"), len(sm.get("protected_targets") or []), "Y" if sm.get("rollback_needed") else "N")
        parts = []
        for _t in (res.get("targets") or [])[:2]:
            _im = _t.get("impact") or {}
            _rk = _t.get("risk") or {}
            parts.append("%s=%s(호출%d·시험%d·타이머%d)" % (_t.get("file"), _rk.get("level"), _im.get("callers_direct") or 0,
                                                         _im.get("tests_affected") or 0, _im.get("timers_affected") or 0))
        l2 = ("  - " + " · ".join(parts)) if parts else "  - 대상 해석 0"
        _rs = []
        for _t in (res.get("targets") or [])[:1]:
            for _r in ((_t.get("risk") or {}).get("reasons") or [])[:2]:
                _rs.append(str(_r))
        l3 = "  - 근거: " + (" · ".join(_rs) if _rs else "위험 근거 없음") + " (관찰·캐시 6h)"
        return [l1, l2, l3]
    except Exception:
        return []


def _impact_sim_slotpack_lines(paths):
    try:
        if str(os.environ.get("IMPACT_SIM_SUCCESS_V1", "1")).strip().lower() in ("0", "false", "off", "no", ""):
            return []
        tgs = []
        for _p in (paths or []):
            _ep = os.path.expanduser(str(_p))
            if _ep and _ep not in tgs:
                tgs.append(_ep)
        if not tgs:
            return []
        import hashlib
        key = hashlib.sha256(("|".join(sorted(tgs))).encode("utf-8")).hexdigest()[:16]
        cpath = os.path.join(HERMES, "state", "impact_sim_slotpack_cache.json")
        now_ts = time.time()
        try:
            ttl = float(os.environ.get("IMPACT_SIM_CACHE_TTL_SEC", "21600") or 21600)
            thr = float(os.environ.get("IMPACT_SIM_THROTTLE_SEC", "1800") or 1800)
        except Exception:
            ttl, thr = 21600.0, 1800.0
        try:
            with open(cpath, encoding="utf-8") as _fh:
                cache = json.load(_fh)
        except Exception:
            cache = {}
        if not isinstance(cache, dict):
            cache = {}
        ent = (cache.get("keys") or {}).get(key)
        if isinstance(ent, dict) and ent.get("lines") and (now_ts - float(ent.get("ts") or 0)) < ttl:
            return list(ent.get("lines") or [])
        last = float(cache.get("last_run_ts") or 0)
        if now_ts - last < thr:
            return ["[영향 시뮬 IMPACT_SIM_SUCCESS_V1] 캐시 없음 · 최근 계산 %d초 전이라 이번은 생략(스로틀 %d초)" % (int(now_ts - last), int(thr))]
        try:
            if SCRIPTS not in sys.path:
                sys.path.insert(0, SCRIPTS)
            import impact_sim_and_success_patterns as _IS
            res = _IS.simulate_change(list(tgs), root=HERMES, hops=int(os.environ.get("IMPACT_SIM_HOPS", "2") or 2))
        except Exception as _e:
            res = {"status": "ERROR", "error": "%s: %s" % (type(_e).__name__, str(_e)[:120])}
        lines = _impact_sim_lines_from_res(res)
        cache["keys"] = cache.get("keys") if isinstance(cache.get("keys"), dict) else {}
        cache["keys"][key] = {"ts": now_ts, "lines": lines, "targets": tgs}
        cache["last_run_ts"] = now_ts
        try:
            tmp = cpath + ".tmp.%d" % os.getpid()
            with open(tmp, "w", encoding="utf-8") as _fh:
                json.dump(cache, _fh, ensure_ascii=False)
            os.replace(tmp, cpath)
        except Exception:
            _ = None  # noqa: BLE001,S110 — 261229-612 best-effort(실패해도 본 흐름과 무관함을 명시)
        return lines
    except Exception:
        return []


# ───────── 261229 COMBO-A: 짧은 TTL 캐시 + 동시 1회 실행(single-flight) ─────────
#   목적: free_preflight ↔ work_core.prep 이 같은 티켓으로 연달아(또는 동시에) 불릴 때
#         무거운 탐색(레슨·기존부품·조사지도·회귀망·영향시뮬)을 두 번 돌리지 않는다.
#   캐시하는 것: 본문(티켓·경로·교훈·기존부품·조사지도·회귀·영향시뮬)만.
#   캐시하지 않는 것: [SLOT_PRECHECK](파일 잠금 실시간) · QA 정적검사 · C2_PREFLIGHT 승인대조(rc 4) — 매번 새로.
#   롤백(1초): PREFLIGHT_TTL_CACHE_V1=0 → 예전처럼 매번 전체 계산.
_PF_CACHE_MAX_ITEMS = 80


def _pf_cache_on():
    return os.getenv("PREFLIGHT_TTL_CACHE_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _pf_cache_ttl():
    try:
        return float(os.getenv("PREFLIGHT_TTL_CACHE_TTL_S", "120") or 120)
    except Exception:
        return 120.0


def _pf_cache_path():
    return os.getenv("PREFLIGHT_TTL_CACHE_PATH") or os.path.join(HERMES, "state", "preflight_ttl_cache.json")


def _pf_cache_key(args, t_path, t_body):
    import hashlib
    parts = [str(args.goal or ""), str(args.ticket or ""), "1" if args.no_llm else "0",
             "\x1f".join(str(p) for p in (args.paths or []))]
    if t_path:
        try:
            st = os.stat(t_path)
            parts.append("%s:%d:%d" % (t_path, st.st_size, int(st.st_mtime_ns)))
        except OSError:
            parts.append(str(t_path))
    for p in (args.paths or []):
        ep = os.path.expanduser(str(p))
        try:
            st = os.stat(ep)
            parts.append("%s:%d:%d" % (ep, st.st_size, int(st.st_mtime_ns)))
        except OSError:
            parts.append(ep + ":missing")
    for k in ("PREFLIGHT_CORE_KIT_V1", "PREFLIGHT_4LINK_V1", "PREFLIGHT_KMESH_LIVE_V1",
              "IMPACT_SIM_SUCCESS_V1", "PREFLIGHT_PARTS_SCAN_V1", "PREFLIGHT_PARTS_SCAN_MAX",
              "HIVEMIND_MEMORY_V1", "HIVEMIND_CONTEXT_V1"):
        parts.append("%s=%s" % (k, os.getenv(k, "")))
    if _node_dedup_on():
        parts.append("NODE_DEDUP_REUSE_V1=1")
        parts.append("d10=%s" % (_node_d10_sha20() or "missing"))
    return hashlib.sha256("|".join(parts).encode("utf-8", "ignore")).hexdigest()[:24]


def _pf_cache_get(key):
    if not key:
        return None, None
    try:
        with open(_pf_cache_path(), encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception:
        return None, None
    ent = ((d or {}).get("items") or {}).get(key) if isinstance(d, dict) else None
    if not isinstance(ent, dict):
        return None, None
    try:
        age = time.time() - float(ent.get("ts") or 0)
    except Exception:
        return None, None
    if age < 0 or age > _pf_cache_ttl():
        return None, age
    body = ent.get("body")
    return (body if isinstance(body, str) and body else None), age



def _pf_cache_file_lock_acquire(path):
    """270102-176: 캐시 파일 전체 잠금. 키별 잠금만으로는 다른 키 동시 저장이
    같은 파일을 통째로 덮어 서로의 키를 지운다. 롤백 PF_CACHE_FILE_LOCK_V1=0."""
    if os.getenv("PF_CACHE_FILE_LOCK_V1", "1").strip().lower() in ("0", "false", "off", "no"):
        return None
    try:
        import fcntl
        fh = open(path + ".lock", "a+", encoding="utf-8")
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        return fh
    except Exception:
        return None


def _pf_cache_file_lock_release(fh):
    if fh is None:
        return
    try:
        import fcntl
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    except Exception:
        pass
    try:
        fh.close()
    except Exception:
        pass


def _pf_cache_put(key, body):
    if not key or not isinstance(body, str) or not body:
        return
    path = _pf_cache_path()
    _lk = None
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        _lk = _pf_cache_file_lock_acquire(path)
        try:
            with open(path, encoding="utf-8") as fh:
                d = json.load(fh)
        except Exception:
            d = {}
        if not isinstance(d, dict) or not isinstance(d.get("items"), dict):
            d = {"version": 1, "items": {}}
        now_ts = time.time()
        keep_win = max(_pf_cache_ttl(), 3600.0)
        items = {k: v for k, v in d["items"].items()
                 if isinstance(v, dict) and (now_ts - float(v.get("ts") or 0)) <= keep_win}
        items[key] = {"ts": now_ts, "body": body[:60000]}
        if len(items) > _PF_CACHE_MAX_ITEMS:
            items = dict(sorted(items.items(), key=lambda kv: float((kv[1] or {}).get("ts") or 0), reverse=True)[:_PF_CACHE_MAX_ITEMS])
        payload_out = {"version": 1, "items": items}
        if isinstance(d.get("node_reuse"), dict):
            payload_out["node_reuse"] = d["node_reuse"]
        if isinstance(d.get("node_reuse_stats"), dict):
            payload_out["node_reuse_stats"] = d["node_reuse_stats"]
        tmp = "%s.tmp.%d" % (path, os.getpid())
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload_out, fh, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        _ = None  # noqa: BLE001,S110 — 261229-612 best-effort(실패해도 본 흐름과 무관함을 명시)
    finally:
        _pf_cache_file_lock_release(_lk)


def _pf_cache_lock_acquire(key, wait_s=25.0):
    """같은 키(티켓·입력)를 두 프로세스가 동시에 계산하지 않도록 키별 파일 잠금."""
    _seen = None
    if not key:
        return None
    try:
        import fcntl
        lkdir = os.path.join(HERMES, "state", "preflight_ttl_locks")
        os.makedirs(lkdir, exist_ok=True)
        fh = open(os.path.join(lkdir, key + ".lock"), "a+", encoding="utf-8")
    except Exception:
        return None
    deadline = time.time() + max(0.0, wait_s)
    while True:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fh
        except BlockingIOError:
            if time.time() >= deadline:
                try:
                    fh.close()
                except OSError:
                    pass
                return None
            if os.getenv("V02_PREFLIGHT_POLL","1") != "0":
                try:
                    _st = os.stat(_pf_cache_path())
                    _rev = (_st.st_ino, _st.st_mtime_ns)
                except OSError:
                    _rev = None
                _new = _rev != _seen
                _seen = _rev
                if _new and _pf_cache_get(key)[0] is not None:
                    fh.close()
                    return None
                time.sleep(min(0.05, max(0.0, deadline-time.time())))
            else:
                time.sleep(0.15)
        except OSError:
            try:
                fh.close()
            except OSError:
                pass
            return None


def _pf_cache_lock_release(fh):
    if fh is None:
        return
    try:
        import fcntl
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    except Exception:
        pass
    try:
        fh.close()
    except Exception:
        pass


def _node_dedup_on():
    return os.getenv("NODE_DEDUP_REUSE_V1", "0").strip().lower() in ("1", "true", "on", "yes")


def _node_is_blocked(path):
    p = str(path or "")
    return p.startswith("/mnt/nas_10tb/인우") or "/인우" in p


def _node_sha20(path):
    import hashlib
    if not path or _node_is_blocked(path) or not os.path.isfile(path):
        return None
    try:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for ch in iter(lambda: fh.read(65536), b""):
                h.update(ch)
        return h.hexdigest()[:20]
    except Exception:
        return None


def _node_d10_sha20():
    sp = os.getenv("HERMES_D10_SWITCHES") or os.path.join(HERMES, "config", "d10_switches.env")
    return _node_sha20(sp)


def _node_build_fingerprint(query_text, ticket, paths=None):
    """파일 지문 + d10_switches.env + hive_deps 역의존 지문을 조합(판단 불가는 ok=False)."""
    import hashlib
    env_sha = _node_d10_sha20()
    if not env_sha:
        return None, "unknown_evidence:d10_switches_missing"
    file_shas = {}
    for p in (paths or []):
        ep = os.path.expanduser(str(p or ""))
        if not ep or _node_is_blocked(ep):
            return None, "unknown_evidence:blocked_path"
        sh = _node_sha20(ep)
        if not sh:
            return None, "unknown_evidence:file_missing:%s" % os.path.basename(ep)
        file_shas[os.path.basename(ep)] = sh
    dep_shas = {}
    try:
        if SCRIPTS not in sys.path:
            sys.path.insert(0, SCRIPTS)
        from zr_modules import zr_core_ssot_a as _ssot_a
        kg_db = os.getenv("HERMES_KG_DB") or os.path.join(HERMES, "data", "kg.db")
        if paths and hasattr(_ssot_a, "hive_brief_reverse_deps"):
            for p in paths:
                for dp in (_ssot_a.hive_brief_reverse_deps(os.path.basename(str(p)), kg_db=kg_db) or []):
                    if _node_is_blocked(dp):
                        continue
                    cand = dp if os.path.isabs(dp) else os.path.join(SCRIPTS, dp)
                    dsh = _node_sha20(cand) or _node_sha20(os.path.join(HERMES, dp))
                    if dsh:
                        dep_shas[dp] = dsh
    except Exception:
        pass
    base_key = hashlib.sha256(("%s|%s" % (str(ticket or "").strip(), str(query_text or "").strip())).encode("utf-8", "ignore")).hexdigest()[:20]
    fp_blob = json.dumps({"env": env_sha, "files": file_shas, "deps": dep_shas}, sort_keys=True, ensure_ascii=False)
    fp_sha = hashlib.sha256(fp_blob.encode("utf-8")).hexdigest()[:20]
    return {"base_key": base_key, "fp_sha": fp_sha, "env": env_sha, "files": file_shas, "deps": dep_shas}, "ok"


def _node_cache_load():
    try:
        with open(_pf_cache_path(), encoding="utf-8") as fh:
            d = json.load(fh)
        if isinstance(d, dict):
            return d
    except Exception:
        pass
    return {"version": 1, "items": {}}


def _node_cache_save(d):
    # 270102-176: d는 호출자가 먼저 읽은 사본이라 그대로 덮으면 그 사이 다른
    # 프로세스가 넣은 items/node_reuse 키가 사라진다. 파일 잠금 안에서 현재
    # 파일을 다시 읽어 합친 뒤 원자 교체한다(통계 카운터는 큰 값 유지).
    path = _pf_cache_path()
    _lk = None
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        _lk = _pf_cache_file_lock_acquire(path)
        try:
            with open(path, encoding="utf-8") as fh:
                cur = json.load(fh)
        except Exception:
            cur = {}
        if not isinstance(cur, dict):
            cur = {}
        out = dict(cur)
        if isinstance(d, dict):
            if not isinstance(out.get("items"), dict) and isinstance(d.get("items"), dict):
                out["items"] = d["items"]
            nr = dict(cur.get("node_reuse") or {}) if isinstance(cur.get("node_reuse"), dict) else {}
            if isinstance(d.get("node_reuse"), dict):
                nr.update(d["node_reuse"])
            if len(nr) > _PF_CACHE_MAX_ITEMS:
                nr = dict(sorted(nr.items(), key=lambda kv: float((kv[1] or {}).get("ts") or 0), reverse=True)[:_PF_CACHE_MAX_ITEMS])
            if nr:
                out["node_reuse"] = nr
            st = dict(cur.get("node_reuse_stats") or {}) if isinstance(cur.get("node_reuse_stats"), dict) else {}
            if isinstance(d.get("node_reuse_stats"), dict):
                for k, v in d["node_reuse_stats"].items():
                    if isinstance(v, (int, float)) and isinstance(st.get(k), (int, float)):
                        st[k] = max(st[k], v)
                    else:
                        st[k] = v
            if st:
                out["node_reuse_stats"] = st
        out.setdefault("version", 1)
        out.setdefault("items", {})
        tmp = "%s.tmp.%d.%d" % (path, os.getpid(), int(time.time() * 1000000) % 1000000)
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        pass
    finally:
        _pf_cache_file_lock_release(_lk)


def _clamp_ctx(text, line, limit_chars):
    lim = int(limit_chars or 1200)
    if not line:
        return (text[:lim - 1].rstrip() + "…") if len(text) > lim else text
    base = (text or "").strip()
    joined = ("%s\n%s" % (base, line)) if base else line
    if len(joined) <= lim:
        return joined
    keep = max(0, lim - len(line) - 2)
    return ("%s…\n%s" % (base[:keep].rstrip(), line))[:lim]


def find_hivemind_context(query_text, ticket="", limit_chars=1200, paths=None):
    """261230 HIVEMIND_MEMORY_V1: 3종 기억(일화·의미·절차) 짧은 문맥 — 자동 문맥 제공.
    전체 대화록 대신 관련 결정·실패 사례·검증된 해결법·관련 대화만 짧게. 롤백 HIVEMIND_CONTEXT_V1=0."""
    if os.getenv("HIVEMIND_CONTEXT_V1", "1").strip().lower() in ("0", "false", "off", "no"):
        return ""
    try:
        if SCRIPTS not in sys.path:
            sys.path.insert(0, SCRIPTS)
        from zr_modules import hivemind_memory_v1 as _hm
        if not _node_dedup_on():
            return _hm.context_block(query_text, ticket=ticket, limit_chars=limit_chars) or ""

        fp, fp_reason = _node_build_fingerprint(query_text, ticket, paths=paths)
        if fp is None:
            raw = _hm.context_block(query_text, ticket=ticket, limit_chars=limit_chars) or ""
            return _clamp_ctx(raw, "[노드 재사용] reuse=0 saved_ms=0 reason=%s" % fp_reason, limit_chars)

        lock_fh = _pf_cache_lock_acquire("nd_" + fp["base_key"], wait_s=10.0)
        try:
            d = _node_cache_load()
            nr = d.setdefault("node_reuse", {})
            st = d.setdefault("node_reuse_stats", {"hits": 0, "misses": 0, "saved_ms": 0})
            prev = nr.get(fp["base_key"])
            if isinstance(prev, dict) and prev.get("fp_sha") == fp["fp_sha"] and isinstance(prev.get("text"), str):
                saved_ms = max(1, int(prev.get("cost_ms") or 20))
                st["hits"] = int(st.get("hits") or 0) + 1
                st["saved_ms"] = int(st.get("saved_ms") or 0) + saved_ms
                st["last_hit_ts"] = time.time()
                _node_cache_save(d)
                try:
                    _hm._stat(None, "node_reuse_hit", 1)
                    _hm._stat(None, "node_reuse_saved_ms", saved_ms)
                except Exception:
                    pass
                return _clamp_ctx(prev["text"], "[노드 재사용] reuse=1 saved_ms=%d reason=unchanged" % saved_ms, limit_chars)

            miss_reason = "first_seen"
            if isinstance(prev, dict):
                if prev.get("env") != fp["env"]:
                    miss_reason = "env_changed:d10_switches.env"
                elif prev.get("files") != fp["files"]:
                    miss_reason = "file_changed"
                elif prev.get("deps") != fp["deps"]:
                    miss_reason = "dep_changed"
            t0 = time.time()
            raw = _hm.context_block(query_text, ticket=ticket, limit_chars=limit_chars) or ""
            cost_ms = max(1, int((time.time() - t0) * 1000))
            nr[fp["base_key"]] = {
                "fp_sha": fp["fp_sha"], "env": fp["env"], "files": fp["files"], "deps": fp["deps"],
                "text": raw[:int(limit_chars or 1200)], "cost_ms": cost_ms, "ts": time.time(),
            }
            if len(nr) > _PF_CACHE_MAX_ITEMS:
                nr_sorted = sorted(nr.items(), key=lambda kv: float((kv[1] or {}).get("ts") or 0), reverse=True)[:_PF_CACHE_MAX_ITEMS]
                d["node_reuse"] = dict(nr_sorted)
            st["misses"] = int(st.get("misses") or 0) + 1
            _node_cache_save(d)
            return _clamp_ctx(raw, "[노드 재사용] reuse=0 saved_ms=0 reason=%s" % miss_reason, limit_chars)
        finally:
            _pf_cache_lock_release(lock_fh)
    except Exception:
        return ""


# ── 270101-ADV2-DECISION-CACHE: 증거 기반 판단 재사용 엔진 (kg.db hive_lessons·hive_deps 확장) ──
def _decision_kg_db_path(kg_db=None):
    if kg_db:
        return os.path.expanduser(str(kg_db))
    env_p = (os.getenv("HERMES_KG_DB") or "").strip()
    if env_p:
        return os.path.expanduser(env_p)
    cand = os.path.join(HERMES, "data", "kg.db")
    if os.path.isfile(cand):
        return cand
    real_cand = "/home/fred9303/.hermes/data/kg.db"
    if os.path.isfile(real_cand):
        return real_cand
    return cand


def _decision_ensure_schema(con):
    cols = {r[1] for r in con.execute("PRAGMA table_info(hive_lessons)")}
    if not cols:
        return False
    add_cols = (
        ("decision_id", "TEXT DEFAULT ''"),
        ("apply_condition", "TEXT DEFAULT ''"),
        ("evidence_fp", "TEXT DEFAULT ''"),
        ("disproof_condition", "TEXT DEFAULT ''"),
        ("dep_nodes", "TEXT DEFAULT '[]'"),
        ("reuse_count", "INTEGER DEFAULT 0"),
        ("saved_cost", "INTEGER DEFAULT 0"),
    )
    for col, ctype in add_cols:
        if col not in cols:
            con.execute(f"ALTER TABLE hive_lessons ADD COLUMN {col} {ctype}")
    return True


def _decision_now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S+09:00", time.localtime())


def build_decision_fingerprint(query_text, ticket="", paths=None, kg_db=None, switches_path=None):
    """코드(대상 파일) + 설정(d10_switches.env) + 데이터/의존 노드(kg.db hive_deps·hive_lessons) 근거 지문 생성."""
    import hashlib
    import sqlite3

    db_path = _decision_kg_db_path(kg_db)
    if switches_path:
        sp = os.path.expanduser(str(switches_path))
        if _node_is_blocked(sp):
            return None, "unknown_evidence:blocked_switches"
        env_sha = _node_sha20(sp)
        if not env_sha:
            return None, "unknown_evidence:d10_switches_missing"
    else:
        env_exp = (os.getenv("HERMES_D10_SWITCHES") or "").strip()
        if env_exp:
            sp = os.path.expanduser(env_exp)
            if _node_is_blocked(sp):
                return None, "unknown_evidence:blocked_switches"
            env_sha = _node_sha20(sp)
            if not env_sha:
                return None, "unknown_evidence:d10_switches_missing"
        else:
            sp = os.path.join(HERMES, "config", "d10_switches.env")
            if not os.path.isfile(sp):
                sp = "/home/fred9303/.hermes/config/d10_switches.env"
            env_sha = _node_sha20(sp) or "missing"

    file_shas = {}
    norm_paths = []
    for p in (paths or []):
        ep = os.path.expanduser(str(p or ""))
        if not ep or _node_is_blocked(ep):
            return None, "unknown_evidence:blocked_path"
        sh = _node_sha20(ep)
        if not sh:
            return None, "unknown_evidence:file_missing:%s" % os.path.basename(ep)
        bn = os.path.basename(ep)
        file_shas[bn] = sh
        norm_paths.append(bn)
    norm_paths = sorted(set(norm_paths))

    dep_shas = {}
    dep_db_shas = {}
    data_sig = {"deps_cnt": 0, "lessons_cnt": 0}
    if os.path.isfile(db_path) and not _node_is_blocked(db_path):
        try:
            con = sqlite3.connect("file:%s?mode=ro" % db_path, uri=True, timeout=1.0)
            try:
                tbls = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if "hive_deps" in tbls:
                    data_sig["deps_cnt"] = int(con.execute("SELECT COUNT(*) FROM hive_deps").fetchone()[0] or 0)
                    for fp_col, sh_col, imp_col in con.execute("SELECT file_path, sha256, imports_json FROM hive_deps"):
                        fp_s = str(fp_col or "")
                        imp_s = str(imp_col or "")
                        if any(bn in fp_s or bn in imp_s for bn in norm_paths):
                            dep_db_shas[fp_s] = str(sh_col or "")[:20]
                            if not _node_is_blocked(fp_s):
                                for base_dir in (SCRIPTS, HERMES, "/home/fred9303/.hermes/scripts", "/home/fred9303/.hermes"):
                                    cand = fp_s if os.path.isabs(fp_s) else os.path.join(base_dir, fp_s)
                                    dsh = _node_sha20(cand)
                                    if dsh:
                                        dep_shas[fp_s] = dsh
                                        break
                if "hive_lessons" in tbls:
                    row_l = con.execute(
                        "SELECT COUNT(*), COALESCE(MAX(id), 0) FROM hive_lessons "
                        "WHERE archived=0 AND COALESCE(scope,'') != 'decision_cache'"
                    ).fetchone()
                    if row_l:
                        data_sig["lessons_cnt"] = int(row_l[0] or 0)
                        data_sig["lessons_max_id"] = int(row_l[1] or 0)
            finally:
                con.close()
        except Exception:
            pass

    key_blob = "%s|%s|%s" % (str(ticket or "").strip(), str(query_text or "").strip(), ",".join(norm_paths))
    fp_key = "dc_" + hashlib.sha256(key_blob.encode("utf-8", "ignore")).hexdigest()[:20]
    decision_id = "DEC-" + fp_key[3:15].upper()
    fp_payload = {
        "code": file_shas,
        "config": env_sha,
        "deps": dep_shas,
        "dep_db": dep_db_shas,
        "data": data_sig,
    }
    evidence_fp = hashlib.sha256(json.dumps(fp_payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:24]
    dep_nodes = sorted(set(list(dep_shas.keys()) + list(dep_db_shas.keys())))
    apply_cond = {
        "ticket": str(ticket or "").strip(),
        "paths": norm_paths,
        "query": str(query_text or "").strip()[:120],
    }
    return {
        "fp_key": fp_key,
        "decision_id": decision_id,
        "evidence_fp": evidence_fp,
        "code": file_shas,
        "config": env_sha,
        "deps": dep_shas,
        "dep_nodes": dep_nodes,
        "norm_paths": norm_paths,
        "apply_condition": json.dumps(apply_cond, ensure_ascii=False, sort_keys=True),
        "disproof_condition": "evidence_fp_changed|code_changed|d10_switches_changed|dep_node_changed|kg_data_changed",
        # Store only the ticket label when context starts with YAML or carries preflight output.
        "symptom": ("[%s] %s" % (str(ticket or "preflight").strip(),
                    "preflight context" if _decision_cache_payload_is_poison(query_text) else str(query_text or "").strip()[:100])).strip(),
        "kg_db": db_path,
    }, "ok"


def decision_cache_lookup(query_text, ticket="", paths=None, kg_db=None, switches_path=None, step_cost=None):
    """시간 경과가 아니라 근거 지문(evidence_fp) 일치 여부로 기존 판단 재사용 또는 자동 무효화."""
    import sqlite3

    fp, reason = build_decision_fingerprint(
        query_text, ticket=ticket, paths=paths, kg_db=kg_db, switches_path=switches_path
    )
    if fp is None:
        return {"hit": False, "stale_reuse": 0, "invalidated": False, "reason": reason, "fp": None}

    db_path = fp["kg_db"]
    if not os.path.isfile(db_path) or _node_is_blocked(db_path):
        return {"hit": False, "stale_reuse": 0, "invalidated": False, "reason": "kg_db_missing", "fp": fp}

    try:
        con = sqlite3.connect(db_path, timeout=2.0)
        try:
            if not _decision_ensure_schema(con):
                return {"hit": False, "stale_reuse": 0, "invalidated": False, "reason": "hive_lessons_missing", "fp": fp}
            row = con.execute(
                "SELECT id, decision_id, apply_condition, evidence_fp, fix, disproof_condition, "
                "dep_nodes, reuse_count, saved_cost, hits, state, archived "
                "FROM hive_lessons WHERE fingerprint=? LIMIT 1",
                (fp["fp_key"],),
            ).fetchone()
            if not row:
                con.commit()
                return {"hit": False, "stale_reuse": 0, "invalidated": False, "reason": "first_seen", "fp": fp}

            (rid, dec_id, app_cond, ev_fp, fix_txt, disproof, dep_json, r_cnt, s_cost, hits, state, archived) = row
            if archived == 0 and (state or "active") == "active" and ev_fp == fp["evidence_fp"] and fix_txt:
                unit_cost = 25
                try:
                    ac_obj = json.loads(app_cond or "{}")
                    if isinstance(ac_obj, dict) and int(ac_obj.get("unit_cost_ms") or 0) > 0:
                        unit_cost = int(ac_obj["unit_cost_ms"])
                except Exception:
                    pass
                inc_cost = max(1, int(step_cost) if step_cost is not None else unit_cost)
                new_rc = int(r_cnt or 0) + 1
                new_sc = int(s_cost or 0) + inc_cost
                now_s = _decision_now_iso()
                con.execute(
                    "UPDATE hive_lessons SET reuse_count=?, saved_cost=?, hits=COALESCE(hits,0)+1, "
                    "last_verified_at=?, updated_ts=? WHERE id=?",
                    (new_rc, new_sc, now_s, now_s, rid),
                )
                con.commit()
                try:
                    deps_list = json.loads(dep_json or "[]")
                except Exception:
                    deps_list = []
                return {
                    "hit": True,
                    "stale_reuse": 0,
                    "invalidated": False,
                    "reason": "evidence_fp_match",
                    "decision_id": dec_id or fp["decision_id"],
                    "evidence_fp": ev_fp,
                    "fix": fix_txt,
                    "apply_condition": app_cond,
                    "disproof_condition": disproof or fp["disproof_condition"],
                    "dep_nodes": deps_list,
                    "reuse_count": new_rc,
                    "saved_cost": new_sc,
                    "fp": fp,
                }
            con.commit()
            return {
                "hit": False,
                "stale_reuse": 0,
                "invalidated": True,
                "reason": "evidence_fp_changed",
                "prev_evidence_fp": ev_fp or "",
                "fp": fp,
            }
        finally:
            con.close()
    except Exception as e:
        return {"hit": False, "stale_reuse": 0, "invalidated": False, "reason": "db_err:%s" % type(e).__name__, "fp": fp}



def _decision_cache_payload_is_poison(text):
    """Central reject list for ticket/preflight output accidentally saved as a lesson."""
    s = str(text or '')
    head = s.lstrip()[:200]
    upper = s.upper()
    return (head.startswith('---') or __import__('re').search(r'(?m)^---\s*$', s[:600]) is not None or __import__('re').search(r'(?m)^\[[^]\n]+\]\s+---\s*$', s[:600]) is not None or '[컨베이어' in s or 'READY_TO_PLUG' in upper
            or '=== SLOT PACK' in upper or '[TICKET FILE:' in upper
            or '[TICKET QB ' in upper)

def decision_cache_store(fp, fix_text, cost_ms=1, kg_db=None):
    """판단 결과를 kg.db hive_lessons에 근거 지문·적용/반증 조건·의존 노드와 함께 저장/갱신."""
    import sqlite3

    if not isinstance(fp, dict) or not fix_text:
        return False
    # DECISION_CACHE_POISON_GUARD_V1=0 restores the previous behavior for rollback.
    _poison_guard = os.getenv("DECISION_CACHE_POISON_GUARD_V1", "1").strip().lower() not in ("0", "false", "off", "no")
    if _poison_guard and (_decision_cache_payload_is_poison(fix_text) or _decision_cache_payload_is_poison(fp.get("symptom", ""))):
        print("[DECISION_CACHE] skipped contaminated lesson payload", file=sys.stderr)
        return False
    db_path = _decision_kg_db_path(kg_db or fp.get("kg_db"))
    if not os.path.isfile(db_path) or _node_is_blocked(db_path):
        return False

    try:
        ac_obj = json.loads(fp.get("apply_condition") or "{}")
    except Exception:
        ac_obj = {}
    if isinstance(ac_obj, dict):
        ac_obj["unit_cost_ms"] = max(1, int(cost_ms or 1))
    ac_json = json.dumps(ac_obj, ensure_ascii=False, sort_keys=True)
    dep_json = json.dumps(fp.get("dep_nodes") or [], ensure_ascii=False)
    tf_json = json.dumps(fp.get("norm_paths") or [], ensure_ascii=False)
    now_s = _decision_now_iso()
    ev_fp = str(fp.get("evidence_fp") or "")

    try:
        con = sqlite3.connect(db_path, timeout=2.0)
        try:
            if not _decision_ensure_schema(con):
                return False
            row = con.execute("SELECT id FROM hive_lessons WHERE fingerprint=? LIMIT 1", (fp["fp_key"],)).fetchone()
            if row:
                con.execute(
                    "UPDATE hive_lessons SET decision_id=?, apply_condition=?, evidence_fp=?, "
                    "fix=?, disproof_condition=?, dep_nodes=?, target_files=?, sig_hash=?, "
                    "state='active', archived=0, confidence=0.9, hits=COALESCE(hits,0)+1, "
                    "last_verified_at=?, updated_ts=? WHERE id=?",
                    (
                        fp["decision_id"], ac_json, ev_fp, str(fix_text)[:60000],
                        fp["disproof_condition"], dep_json, tf_json, "ev:" + ev_fp,
                        now_s, now_s, row[0],
                    ),
                )
            else:
                con.execute(
                    "INSERT INTO hive_lessons "
                    "(fingerprint, scope, symptom, fix, target_files, hits, archived, updated_ts, "
                    "state, confidence, last_verified_at, sig_hash, pinned, "
                    "decision_id, apply_condition, evidence_fp, disproof_condition, dep_nodes, reuse_count, saved_cost) "
                    "VALUES (?, 'decision_cache', ?, ?, ?, 1, 0, ?, 'active', 0.9, ?, ?, 0, ?, ?, ?, ?, ?, 0, 0)",
                    (
                        fp["fp_key"], fp["symptom"], str(fix_text)[:60000], tf_json, now_s,
                        now_s, "ev:" + ev_fp,
                        fp["decision_id"], ac_json, ev_fp, fp["disproof_condition"], dep_json,
                    ),
                )
            con.commit()
            return True
        finally:
            con.close()
    except Exception:
        return False


# ── 270101 연결선⑤: 재발연결 영수증(state/temporal_recurrence_last.json) → 작업 입구(preflight) 표시 ──
#   temporal_recurrence_link.py --write-receipt 가 30분마다 갱신한 '과거 완료 티켓 재발 의심' 중
#   지금 --ticket 의 것만 짧게 보여준다(읽기 전용 · 0토큰 · 새 파일 0). 롤백(1초): RECURRENCE_ENTRY_V1=0
def _recurrence_entry_on():
    return os.getenv("RECURRENCE_ENTRY_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _recurrence_entry_lines(ticket):
    tid = str(ticket or "").strip()
    if not tid:
        return []
    try:
        p = os.getenv("TEMPORAL_RECURRENCE_PATH") or os.path.join(HERMES, "state", "temporal_recurrence_last.json")
        with open(p, encoding="utf-8") as fh:
            rec = json.load(fh)
        if not isinstance(rec, dict):
            return []
        for m in (rec.get("matches") or []):
            tk = (m or {}).get("ticket") or {}
            if str(tk.get("id") or "") != tid:
                continue
            lines = []
            for c in ((m.get("past") or [])[:3]):
                title = " ".join(str(c.get("title") or "").split())
                if len(title) > 64:
                    title = title[:63] + "…"
                toks = list(c.get("strong_matches") or []) + list(c.get("normal_matches") or [])
                lines.append("- %s %s [완료] %s (score %.1f · 겹침: %s)" % (
                    c.get("no") or "-", c.get("id") or "", title, float(c.get("score") or 0),
                    ", ".join(str(t) for t in toks[:4])))
            if lines:
                return ["[🔁 재발연결 — 과거 완료 티켓 재발 의심 (영수증 %s · 과거 기록 무수정)]" % str(rec.get("ts") or "-")] + lines
            return []
    except Exception:
        return []
    return []


def _pf_body(args, t_path=None, t_body=None):
    """SLOT PACK 본문 출력을 문자열로 만든다(기존 main() 출력 코드 그대로 · 캐시 대상)."""
    import contextlib
    import io
    if t_path is None:
        t_path = find_ticket_md(args.ticket)
    if t_body is None:
        t_body = ""
        if t_path:
            try:
                with open(t_path, encoding="utf-8", errors="ignore") as f:
                    t_body = "".join(f.readline() for _ in range(60))
            except OSError:
                t_body = ""
    _buf = io.StringIO()
    with contextlib.redirect_stdout(_buf):
        chunks = []
        if args.goal:
            chunks.append(f"GOAL: {args.goal}")

        if t_path:
            chunks.append(f"[TICKET FILE: {t_path}]\n{t_body[:2400]}")
        elif args.ticket and os.path.exists(QB):
            out, rc = run_cmd([sys.executable, QB, "context", args.ticket], timeout=12)
            if out:
                chunks.append(f"[TICKET QB {args.ticket} rc={rc}]\n{out[:1600]}")

        import stat as _stat
        # D10_PREP (기본 ON · D10_PREP=0/false/off/no 면 종전 동작 100% 동일):
        #   expanduser()/realpath() 로 정규화한 뒤 중복 경로를 제거하고, 경로당 stat 을 1회만 호출한다.
        _d10_prep = os.getenv("D10_PREP", "1").strip().lower() not in ("0", "false", "off", "no")
        _d10_seen = set()
        for p in args.paths:
            ep = os.path.expanduser(p)
            if _d10_prep:
                try:
                    _d10_key = os.path.realpath(ep) if ep else ""
                except Exception:
                    _d10_key = os.path.abspath(ep) if ep else ""
                if _d10_key in _d10_seen:
                    continue
                _d10_seen.add(_d10_key)
                try:
                    _st = os.stat(ep)
                except OSError:
                    chunks.append(f"[PATH MISSING] {ep}")
                    continue
            elif not os.path.exists(ep):
                chunks.append(f"[PATH MISSING] {ep}")
                continue
            if (_stat.S_ISDIR(_st.st_mode) if _d10_prep else os.path.isdir(ep)):
                names = sorted(os.listdir(ep))
                chunks.append(f"[DIR {ep}] {len(names)} items: {', '.join(names[:25])}")
            else:
                sz = _st.st_size if _d10_prep else os.path.getsize(ep)
                with open(ep, encoding="utf-8", errors="ignore") as f:
                    head = "".join(f.readline() for _ in range(25))
                chunks.append(f"[FILE {ep}] {sz}B\n{head[:700]}")

        raw_ctx = "\n\n".join(chunks)[:5000]
        _q = (args.goal or "") + " " + t_body[:800]
        lessons, existing_parts, reg_mesh_ctx = _independent_reads(_q)
        core_kit_ctx = find_core_kit_context(_q, paths=args.paths)
        hv_ctx = find_hivemind_context(_q, ticket=getattr(args, "ticket", "") or "", paths=getattr(args, "paths", None))

        # 261228 FREE_PREFLIGHT_GUARD_V1(=0 롤백): 무료 LLM은 --llm 또는 FREE_PREFLIGHT_ALLOW_LLM=1 로 명시 요청할 때만 부른다(기본 0원·무호출).
        _guard = _guard_on()
        _llm_ok = (not _guard) or bool(getattr(args, "llm", False)) or \
            os.getenv("FREE_PREFLIGHT_ALLOW_LLM", "0").strip().lower() in ("1", "true", "on", "yes")
        _cpl = find_conveyor_ready_line()
        if _cpl:
            print(_cpl)
        _z04_out = None if (args.no_llm or not _llm_ok) else _z04_preflight_brief(raw_ctx, goal=args.goal)
        if args.no_llm or not os.path.exists(FREE_LLM) or not _llm_ok:
            print("=== SLOT PACK (NO-LLM) ===")
            print(raw_ctx[:2000])
        elif _z04_out:
            print("=== SLOT PACK (0토큰 z04 · 261231-680) ===")
            print(_z04_out)
        else:
            prompt = (
                "아래 실제 티켓과 폴더 정보에 있는 사실만 사용해 실행 슬롯용 8줄 이내 핵심 브리프를 한국어 개조식으로 써라. "
                "없는 과목명·파일명은 절대 지어내지 말고, 과목·범위·금지사항·첫 단계만 정확히 적어라.\n\n" + raw_ctx
            )
            out, rc = run_cmd([sys.executable, FREE_LLM, "--role", "role-1", prompt], timeout=35)
            if rc == 0 and out and len(out) > 10:
                print(f"=== SLOT PACK (0원 · rc={rc}) ===")
                lines=[l for l in out.splitlines() if re.match(r"^(?:[0-9]+[.)]|[-*•])", l.strip()) and re.search(r"[가-힣]", l)]; print(chr(10).join(lines[:10]) if lines else out[:1200])
            else:
                print(f"=== SLOT PACK FALLBACK (LLM rc={rc}) ===")
                print(raw_ctx[:1500])

        # 261228 PROJ3-IMPACT-SIM-SUCCESS-V1: SLOT PACK 에 변경 영향 3줄 요약(관찰 전용·캐시)
        try:
            _isim_paths = list(args.paths or ()) or (_pc_ticket_paths(t_body) if t_body else [])
            _isim_lines = _impact_sim_slotpack_lines(_isim_paths) if _isim_paths else []
            if _isim_lines:
                print("\n" + "\n".join(_isim_lines))
        except Exception:
            pass

        if core_kit_ctx:
            print("\n" + "\n".join(core_kit_ctx))

        if reg_mesh_ctx:
            print("\n" + "\n".join(reg_mesh_ctx))

        if hv_ctx:
            print("\n" + hv_ctx)

        if _recurrence_entry_on():
            try:
                _rec_lines = _recurrence_entry_lines(getattr(args, "ticket", "") or "")
            except Exception:
                _rec_lines = []
            if _rec_lines:
                print("\n" + "\n".join(_rec_lines))

        if existing_parts:
            print("\n[기존 부품·DB 실측 — 재사용 우선]")
            print("\n".join(existing_parts))

        if lessons:
            print("\n[과거 교훈 TOP 3]")
            print("\n".join(lessons))

        print("\n" + EXEC_GUARD)
    return _buf.getvalue(), t_path, t_body


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--goal", default="")
    ap.add_argument("--ticket", default="")
    ap.add_argument("--paths", nargs="*", default=[])
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--llm", action="store_true", help="무료 LLM 브리프 생성을 명시 요청 (FREE_PREFLIGHT_GUARD_V1=1 기본은 호출 안 함)")
    ap.add_argument("--slot-precheck", nargs="+", default=None, metavar="PATH",
                    help="261228 출발 전 1초 사전 검사: 정확한 파일 경로 1~N개 → 한 줄 JSON(status GO|WAIT|MISSING, holders, sha8, mtime, bytes). 읽기 전용·LLM 0회 (SLOT_PRECHECK_V1=0 롤백)")
    ap.add_argument("--c2-refresh", action="store_true",
                    help="261231-795(제안1033): 승인 기준선을 현재 실물 SHA 로 다시 기록")
    ap.add_argument("--reason", default="", help="--c2-refresh 사유(감사 로그에 남는다)")
    args = ap.parse_args()

    # 261231-795(제안1033): 수정 뒤 재기준선 출구 — 여기서만 하고 바로 종료(탐색·LLM 0회).
    if getattr(args, "c2_refresh", False):
        _tp = find_ticket_md(args.ticket) if args.ticket else ""
        if not _tp:
            print("[C2_REFRESH] " + json.dumps({"ok": False, "error": "ticket_not_found"}, ensure_ascii=False))
            return 4
        _rr = c2_refresh_approved(_tp, reason=str(getattr(args, "reason", "") or ""))
        print("[C2_REFRESH] " + json.dumps(_rr or {"ok": False, "error": "refresh_unavailable"}, ensure_ascii=False, separators=(",", ":")))
        return 0 if (_rr or {}).get("ok") else 4

    # 261228 SLOT_PRECHECK_V1: 단독 1초 사전 검사 모드 — 이것만 하고 바로 종료(LLM·탐색 0회).
    if args.slot_precheck is not None:
        if not _slot_precheck_on():
            print(json.dumps({"tag": SLOT_PRECHECK_TAG, "ok": False, "disabled": True,
                              "reason": "SLOT_PRECHECK_V1=0"}, ensure_ascii=False))
            return 1
        pc = slot_precheck(args.slot_precheck)
        print(json.dumps(pc, ensure_ascii=False, separators=(",", ":")))
        return 0 if pc.get("status") == "GO" else (2 if pc.get("status") == "WAIT" else 3)

    # 261229 COMBO-A: 티켓·본문을 한 번만 읽어 캐시 키와 본문 계산에 같이 쓴다.
    _probe = os.getenv("V02_PREFLIGHT_TIMING", "0") == "1"
    _checkpoint = time.monotonic()
    def _elapsed(label):
        nonlocal _checkpoint
        end = time.monotonic()
        if _probe:
            print("PREFLIGHT_MS %s=%.1f" % (label, (end-_checkpoint)*1000), file=sys.stderr, flush=True)
        _checkpoint = end
    t_path = find_ticket_md(args.ticket)
    _elapsed("ticket_db_or_walk")
    t_body = ""
    if t_path:
        try:
            with open(t_path, encoding="utf-8", errors="ignore") as f:
                t_body = "".join(f.readline() for _ in range(60))
        except OSError:
            t_body = ""

    # 270101-ADV2-DECISION-CACHE: 근거 지문 기반 판단 재사용 조회 (--llm 명시 호출 제외)
    _dc_res = None
    _dc_q = (args.goal or "") + " " + t_body[:800]
    if not getattr(args, "llm", False):
        _dc_res = decision_cache_lookup(_dc_q, ticket=getattr(args, "ticket", "") or "", paths=getattr(args, "paths", None))

    # 261229 COMBO-A TTL 캐시 + single-flight — 같은 티켓 이중 기동을 1회 계산으로 합친다.
    #   --llm 명시 호출은 캐시하지 않는다(LLM 결과는 부를 때마다 새로). 롤백 PREFLIGHT_TTL_CACHE_V1=0
    _pf_key = None
    _pf_body_txt = None
    _pf_lk = None
    if isinstance(_dc_res, dict) and _dc_res.get("hit") and isinstance(_dc_res.get("fix"), str):
        _dc_line = (
            "[DECISION_CACHE] hit=1 decision_id=%s evidence_fp=%s reuse_count=%d saved_cost=%d stale_reuse=0 reason=%s\n"
            % (_dc_res.get("decision_id", ""), _dc_res.get("evidence_fp", ""),
               int(_dc_res.get("reuse_count") or 0), int(_dc_res.get("saved_cost") or 0),
               _dc_res.get("reason", "evidence_fp_match"))
        )
        _pf_body_txt = _dc_res["fix"].rstrip("\n") + "\n" + _dc_line
    elif _pf_cache_on() and not getattr(args, "llm", False) and not (isinstance(_dc_res, dict) and _dc_res.get("invalidated")):
        try:
            _pf_key = _pf_cache_key(args, t_path, t_body)
            _pf_body_txt, _pf_age = _pf_cache_get(_pf_key)
        except Exception:
            _pf_key, _pf_body_txt = None, None
        if _pf_body_txt is None and _pf_key:
            _elapsed("key_and_cache")
            # 261230 ARCH-R1: 락 밖에서 무거운 _pf_body I/O를 먼저 계산하고,
            #   캐시 쓰기 구간(<2ms)만 짧게 잠가 꼬리 지연(p95 14~16s, max 59.4s)을 구조적으로 제거한다.
            #   롤백: BOARD_LOCK_IO_GUARD_V1=0 → 기존 single-flight 락 보유 방식 복원.
            _io_sep_on = os.environ.get("BOARD_LOCK_IO_GUARD_V1", "1").strip().lower() not in ("0", "false", "no", "off", "")
            if not _io_sep_on:
                try:
                    _pf_wait = float(os.getenv("PREFLIGHT_TTL_WAIT_S", "25") or 25)
                except Exception:
                    _pf_wait = 25.0
                _pf_lk = _pf_cache_lock_acquire(_pf_key, wait_s=_pf_wait)
                _elapsed("flock")
                _pf_body_txt, _pf_age = _pf_cache_get(_pf_key)
            else:
                _elapsed("flock_skipped_for_io")
    if _pf_body_txt is None:
        _dc_t0 = time.monotonic()
        _pf_body_txt, t_path, t_body = _pf_body(args, t_path, t_body)
        _dc_cost_ms = max(1, int((time.monotonic() - _dc_t0) * 1000))
        if isinstance(_dc_res, dict) and isinstance(_dc_res.get("fp"), dict):
            decision_cache_store(_dc_res["fp"], _pf_body_txt, cost_ms=_dc_cost_ms)
            _dc_line = (
                "[DECISION_CACHE] hit=0 decision_id=%s evidence_fp=%s reuse_count=0 saved_cost=0 stale_reuse=0 reason=%s\n"
                % (_dc_res["fp"].get("decision_id", ""), _dc_res["fp"].get("evidence_fp", ""),
                   _dc_res.get("reason", "first_seen"))
            )
            _pf_body_txt = _pf_body_txt.rstrip("\n") + "\n" + _dc_line
        if _pf_key:
            if _pf_lk is None:
                _pf_lk = _pf_cache_lock_acquire(_pf_key, wait_s=2.0)
            try:
                from zr_modules import lock_io_guard_v1 as _lio_v1
            except ImportError:
                _lio_v1 = None
            if _lio_v1 is not None and _lio_v1.guard_enabled():
                with _lio_v1.critical_lock_section("preflight_cache_put"):
                    _pf_cache_put(_pf_key, _pf_body_txt)
            else:
                _pf_cache_put(_pf_key, _pf_body_txt)
    _pf_cache_lock_release(_pf_lk)
    _elapsed("context_or_hit")
    sys.stdout.write(_pf_body_txt)
    sys.stdout.flush()

    # 261228 SLOT_PRECHECK_V1: 출발 전 1초 사전 검사 — 기존 --paths(없으면 --ticket 대상파일)에 자동 연결.
    if _slot_precheck_on():
        pc_paths = list(args.paths or [])
        if not pc_paths and t_body:
            pc_paths = _pc_ticket_paths(t_body)
        if pc_paths:
            try:
                pc = slot_precheck(pc_paths)
                print("\n[SLOT_PRECHECK] " + json.dumps(pc, ensure_ascii=False, separators=(",", ":")))
            except Exception as _e:
                print("\n[SLOT_PRECHECK] ERROR %s" % type(_e).__name__)

    # [QA_UPGRADE_V1 훅] 정적 검사 관문 — 경고 전용(warn_only): 출력만 하고 rc는 절대 바꾸지 않는다(차단 0).
    if _qa_static_on():
        try:
            _qa_static_gate(args.paths)
        except Exception as _qe:
            print("\n[QA_UPGRADE_V1] ERROR %s" % type(_qe).__name__)

    # 261228 P10 가드 연결(C2_PREFLIGHT_V1, 기본 ON): 승인 기준선 ↔ 현재 티켓·실물 SHA 대조.
    #   실패(Hold 포함)면 rc 4 로 멈춘다(fail-closed). ENV=0 이면 이 블록은 실행되지 않는다.
    _elapsed("slot_checks")
    if t_path and _c2_preflight_on():
        _c2rc = _c2_preflight_main(t_path, t_body)
        _elapsed("approval")
        if _c2rc:
            return _c2rc


# ───────────────── 261228 P10 가드 연결: priority10_guards.preflight (C2_PREFLIGHT_V1) ─────────────────
#  기본 ON(261228 C2-PREFLIGHT-ON 승격) — 미설정=ON, 명시 C2_PREFLIGHT_V1=0/빈값 = 1초 롤백(OFF).
#  흐름: claim 문맥(qb_split_claim._c2_guard_claim_context)이 c2_record_approved 로 승인 기준선
#        (scope·argv·done_check·ui·dynamic_smoke·files_sha256)을 state/c2_preflight_approved.json 에
#        기록하고, 여기 c2_preflight_check 가 현재 티켓 머리말과 실물 SHA 를 그 기준선에 대조한다.
#  실패·입력오류·Hold 는 모두 ok=False(보류) 로 남긴다(통과로 해석하지 않는다).
_C2_ROOT = "/"


def _c2_preflight_on():
    return os.getenv("C2_PREFLIGHT_V1", "1").strip() == "1"


def _c2_preflight_p10():
    """priority10_guards 부품 지연 import (없으면 None)."""
    try:
        from zr_modules import priority10_guards as _m
        return _m
    except Exception:
        try:
            import priority10_guards as _m2
            return _m2
        except Exception:
            return None


# ───────────────── 261228 C2-NAS-SHA-CACHE: NAS 공유문서 SHA 캐시 (stat size+mtime_ns 키) ─────────────────
#  /mnt/nas_10tb/hermes/04_에이전트_협업/공유/... 파일은 CIFS 위에서 priority10_guards.local_sha 가
#  매 호출마다 파일을 열어 읽는다(직전 슬롯 실측 4.2~6.4초/파일). 실제 캐시는 단일 초크포인트인
#  priority10_guards.local_sha 안에서 stat(size+mtime_ns) 키로 동작한다(파일 열기·읽기 0회 캐시 히트).
#  free_preflight 쪽 C2 진입로(c2_record_approved·c2_preflight_check)는 모두 그 local_sha 를 탄다.
#  롤백(1초): C2_NAS_SHA_CACHE_V1=0 (캐시 읽기/쓰기 없이 종전처럼 항상 계산).
#  캐시 파일: ~/.hermes/state/c2_nas_sha_cache.json (C2_NAS_SHA_CACHE_PATH 로 변경 가능).
#  '/mnt/nas_10tb/인우'는 종전처럼 문자열 판정으로 절대 접근하지 않는다(통과·탐색 0).
def _c2_nas_sha_cache_on():
    return os.getenv("C2_NAS_SHA_CACHE_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _c2_nas_sha_cache_path():
    return os.getenv("C2_NAS_SHA_CACHE_PATH") or os.path.join(HERMES, "state", "c2_nas_sha_cache.json")


def _c2_nas_sha(p10, root, rel):
    """C2 대상 파일 SHA — NAS 공유문서는 priority10_guards.local_sha 의 stat 키 캐시를 경유한다."""
    if p10 is None:
        return None
    return p10.local_sha(root, rel)


def _c2_preflight_state_path():
    return os.getenv("C2_PREFLIGHT_STATE") or os.path.join(HERMES, "state", "c2_preflight_approved.json")


def _c2_preflight_load_state():
    try:
        with open(_c2_preflight_state_path(), encoding="utf-8") as _fh:
            _d = json.load(_fh)
        return _d if isinstance(_d, dict) else {}
    except Exception:
        return {}


def _c2_preflight_save_state(data):
    _p = _c2_preflight_state_path()
    try:
        _dir = os.path.dirname(_p) or "."
        os.makedirs(_dir, exist_ok=True)
        _tmp = _p + ".tmp"
        with open(_tmp, "w", encoding="utf-8") as _fh:
            json.dump(data, _fh, ensure_ascii=False)
        os.replace(_tmp, _p)
    except Exception:
        _ = None  # noqa: BLE001,S110 — 261229-612 best-effort(실패해도 본 흐름과 무관함을 명시)


# 261228 C2-PREFLIGHT-RECLAIM-REFRESH: 반납 표지 시그니처 — 하나라도 바뀌면 새 선점 사이클.
_PREFLIGHT_RETURN_KEYS = ("return_count", "returned_at", "last_returned_at", "released_at",
                          "block_bounce_count", "rework_count")
# 270101-164(제안1029): 재선점 표지에 선점 세대(lease_epoch·reclaim_count_v1)도 넣는다.
#   반납 표지가 그대로인 채 회수·재선점만 반복되면 return_sig 가 안 바뀌어 옛 기준선이 보존되고,
#   스캐너가 다시 쓴 state 파일과 SHA 가 어긋나 PREFLIGHT_HOLD(missing_verify_target) 가 반복됐다.
#   선점마다 1씩 오르는 lease_epoch 를 넣어 새 선점이면 기준선을 새로 찍는다
#   (같은 선점 사이클의 중복 호출은 종전처럼 첫 기준선을 보존한다).
#   롤백(1초): C2_PREFLIGHT_RECLAIM_SIG_V2=0 → 종전 여섯 키만 사용.
_PREFLIGHT_RECLAIM_SIG_KEYS = ("lease_epoch", "reclaim_count_v1")


def _c2_preflight_return_keys():
    if os.getenv("C2_PREFLIGHT_RECLAIM_SIG_V2", "1").strip().lower() in ("0", "false", "off", "no"):
        return _PREFLIGHT_RETURN_KEYS
    return _PREFLIGHT_RETURN_KEYS + _PREFLIGHT_RECLAIM_SIG_KEYS


def _c2_preflight_return_sig(fm):
    _vals = [str((fm or {}).get(k) or "").strip() for k in _c2_preflight_return_keys()]
    if not any(_vals):
        return ""
    return "|".join(_vals)


def _c2_preflight_state_lock(_p):
    """기준선 상태파일 읽기-수정-쓰기 직렬화(프로세스 간 flock). 실패해도 동작은 계속(최선 노력)."""
    try:
        import fcntl as _fc
        _lp = _p + ".lock"
        _d = os.path.dirname(_lp) or "."
        os.makedirs(_d, exist_ok=True)
        _fh = open(_lp, "a+", encoding="utf-8")
        _fc.flock(_fh.fileno(), _fc.LOCK_EX)
        return _fh
    except Exception:
        return None


def _c2_preflight_state_unlock(_fh):
    try:
        if _fh is not None:
            import fcntl as _fc
            _fc.flock(_fh.fileno(), _fc.LOCK_UN)
            _fh.close()
    except Exception:
        pass


def _c2_preflight_parse_fm(text):
    """티켓 머리말(key: value) 파싱 — 정본 큐 파서와 같은 관용(261228 C2-PREFLIGHT-PARSE1).

    첫 줄이 ---가 아니고 앞에 빈 줄·'제안 번호: N' 줄이 끼어도 앞 6줄 안의 첫 --- 줄부터
    머리말을 읽는다(qb_split_store._parse_uncached · ticket_bug_scan._parse_fm 과 같은 규칙 · 261223-QUEUE-PARSE1).
    롤백(1초): C2_PREFLIGHT_FM_STRICT_V1=1 → 예전처럼 첫 줄 ^--- 만 읽는다.
    """
    _fm = {}
    _t = str(text or "").lstrip("\ufeff")
    _m = re.match(r"^---\s*\n(.*?)\n---\s*\n", _t, re.S)
    if not _m and os.getenv("C2_PREFLIGHT_FM_STRICT_V1", "0") != "1":
        _ls = _t.splitlines(keepends=True)
        for _i, _ln in enumerate(_ls[:6]):
            if _ln.startswith("---"):
                _m = re.match(r"^---\s*\n(.*?)\n---\s*\n", "".join(_ls[_i:]), re.S)
                break
    if _m:
        for _line in _m.group(1).splitlines():
            _mm = re.match(r"^([\w가-힣]+):\s*(.*)$", _line)
            if _mm:
                _fm[_mm.group(1)] = _mm.group(2).strip().strip('"').strip("'")
    return _fm


# 261228 C2-RELPATH: 티켓 files/target_file 의 빈칸·자리표시 토큰은 파일 경로가 아니다(예: files: auto).
_C2_PLACEHOLDER_FILES = {"", "-", "auto", "자동", "없음", "미지정", "tbd", "todo", "none", "null", "미확인", "해당없음"}
# 261228 C2-PREFLIGHT-PLACEHOLDER: '미지정/코드팩' 같은 자리표시 경로(코드팩 자동접수 fallback 문구가
# ticket_bug_scan 자동보충으로 target_file 에 들어온 것)도 파일 경로가 아니다 — 첫 경로조각이
# 자리표시 말이면 대상에서 뺀다(대상 없음 = preflight 대상 아님·skip).
# 261228-STRUCT22-SLOT2: 기본 ON을 양성 스위치 C2_PREFLIGHT_PLACEHOLDER_V1=1 로 명시.
#   1초 롤백: C2_PREFLIGHT_PLACEHOLDER_V1=0 (또는 종전 이름 C2_PREFLIGHT_PLACEHOLDER_STRICT_V1=1).
_C2_PLACEHOLDER_SEGS = {"미지정", "미확인", "없음", "미정", "해당없음", "tbd", "todo", "none", "null", "auto", "자동"}


def _c2_placeholder_filter_on():
    """자리표시 경로조각 제외 필터 — 기본 ON(1). 0 이면 필터 OFF(종전 STRICT_V1=1 과 같은 롤백)."""
    if os.getenv("C2_PREFLIGHT_PLACEHOLDER_STRICT_V1", "0") == "1":
        return False
    return os.getenv("C2_PREFLIGHT_PLACEHOLDER_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _c2_is_placeholder_token(raw):
    _t = str(raw or "").strip().strip('"').strip("'")
    if _t.lower() in _C2_PLACEHOLDER_FILES:
        return True
    if not _c2_placeholder_filter_on():
        return False
    _head = _t.replace("\\", "/").split("/")[0].strip().lower()
    return _head in _C2_PLACEHOLDER_SEGS


def _c2_disambiguate_ambiguous(raw_files, fm):
    """261228: 맨이름 'build.py'처럼 앱별 *_src/build.py(13개)와 겹치는 대상은
    티켓 자신의 verify_cmd·target_file 맥락으로 하나를 고른다(맥락 없으면 건드리지 않는다)."""
    out = []
    for f in raw_files:
        tok = str(f).strip().strip('"').strip("'")
        if os.path.basename(tok) == "build.py" and "/" not in tok.replace("\\", "/"):
            pick = ""
            vc = str(fm.get("verify_cmd") or "")
            for m in re.finditer(r"(/[^\s'\"`]+/build\.py)", vc):
                c = m.group(1)
                if os.path.isfile(c):
                    pick = c
                    break
            if not pick:
                tf = str(fm.get("target_file") or "")
                for m in re.finditer(r"([A-Za-z0-9_]+)\.html\b", tf):
                    c = os.path.join(DASHBOARD, m.group(1) + "_src", "build.py")
                    if os.path.isfile(c):
                        pick = c
                        break
            if pick:
                out.append(pick)
                continue
        out.append(f)
    return out


def _c2_preflight_rel(abs_path):
    """입력 경로 → 고정 root('/') 기준 상대경로(가드 relative() 규칙: POSIX·'..' 없음).
    상대경로는 정본 해석기(_pc_resolve: 대시보드·scripts/·~/.hermes/·하위폴더 유일 실물 탐색)로 푼다.
    270102 제안1079: 상대경로가 어떤 정본 경로에도 실물이 없으면 cwd 파생 유령 경로를 만들지 않고 '' 반환."""
    import pathlib as _pl
    _raw = str(abs_path).strip().strip('"').strip("'")
    if not _raw:
        return ""
    _res, _disp = _pc_resolve(_raw)
    _p = os.path.abspath(os.path.expanduser(str(_res or _raw).strip()))
    if not _p or ".." in _pl.Path(_p).parts or "\\" in _p:
        return ""
    if _c2_skip_missing_target_on():
        _is_rel_input = not os.path.isabs(_raw) and not _raw.startswith("~")
        if _is_rel_input and not _nas_path_blocked(_p):
            try:
                _exists = os.path.exists(_p)
            except OSError:
                _exists = False
            if not _exists:
                _head = _raw.replace("\\", "/").split("/")[0].strip().lower()
                if not (not _c2_placeholder_filter_on() and _head in _C2_PLACEHOLDER_SEGS):
                    return ""
    return _pl.Path(_p).as_posix().lstrip("/")


def _c2_preflight_meta(t_path, t_body=None):
    """티켓 머리말 → priority10_guards.preflight 입력 meta (없는 값은 빈 문자열로 남긴다)."""
    _text = ""
    try:
        with open(t_path, encoding="utf-8", errors="ignore") as _fh:
            _text = _fh.read(65536)
    except Exception:
        _text = t_body or ""
    _fm = _c2_preflight_parse_fm(_text)
    _tid = str(_fm.get("id") or "").strip()
    _vc = str(_fm.get("verify_cmd") or "").strip()
    _argv = []
    if _vc:
        try:
            import shlex as _sh
            _argv = _sh.split(_vc)
        except Exception:
            _argv = _vc.split()
    _raw_files = _pc_ticket_paths(_text)
    if not _raw_files and _fm.get("files"):
        _raw_files = _pc_ticket_paths("files: " + _fm["files"])
    _raw_files = [_f for _f in _raw_files if not _c2_is_placeholder_token(_f)]
    _raw_files = _c2_disambiguate_ambiguous(_raw_files, _fm)
    _targets = sorted({_r for _r in (_c2_preflight_rel(_f) for _f in _raw_files) if _r})
    _ui = any(str(_f).lower().endswith((".html", ".htm", ".js")) for _f in _raw_files)
    return {
        "ticket": _tid,
        "done_check": _vc,
        "argv": _argv,
        "scope": str(_fm.get("stage") or "ticket").strip() or "ticket",
        "ui": _ui,
        "dynamic_smoke": "ui_dynamic_gate" if _ui else "",
        "targets": _targets,
    }


def c2_record_approved(t_path, t_body=None, root=None):
    """claim 시점 승인 기준선 스냅샷 기록(첫 기준선 보존·멱등). 실패하면 None."""
    _root = root or _C2_ROOT
    _p10 = _c2_preflight_p10()
    if _p10 is None:
        return None
    _skip_missing = _c2_skip_missing_target_on()
    _meta = _c2_preflight_meta(t_path, t_body)
    if not _meta.get("ticket"):
        return None
    if not _meta.get("targets"):
        if _skip_missing:
            try:
                _txt0 = ""
                try:
                    with open(t_path, encoding="utf-8", errors="ignore") as _fh0:
                        _txt0 = _fh0.read(65536)
                except Exception:
                    _txt0 = t_body or ""
                _fm0 = _c2_preflight_parse_fm(_txt0)
                _rf0 = _pc_ticket_paths(_txt0)
                if not _rf0 and _fm0.get("files"):
                    _rf0 = _pc_ticket_paths("files: " + _fm0["files"])
                _rf0 = [_f for _f in _rf0 if not _c2_is_placeholder_token(_f)]
                if _rf0:
                    sys.stderr.write("[C2_PREFLIGHT] 대상 실물 없음 — 기준선 기록 건너뜀(%s): %s\n" % (
                        _meta["ticket"], ", ".join(_rf0[:5])))
            except Exception:
                pass
        return None
    _files = {}
    _missing = []
    _strict_missing = os.getenv("C2_PREFLIGHT_MISSING_TARGET_STRICT_V1", "0").strip() == "1"
    for _rel in _meta["targets"]:
        try:
            _files[_rel] = _c2_nas_sha(_p10, _root, _rel)
        except Exception:
            if _strict_missing:
                return None
            if _skip_missing:
                # 270102 제안1079: 실물 없는 대상에 MISSING 해시를 넣어 PREFLIGHT_HOLD 를 유발하지 않는다.
                # 롤백(1초): C2_PREFLIGHT_SKIP_MISSING_TARGET_V1=0 → 종전(261231-231 MISSING 표기).
                _missing.append(_rel)
                try:
                    sys.stderr.write("[C2_PREFLIGHT] 대상 실물 없음 — 기준선 제외(%s): %s\n" % (
                        _meta["ticket"], _rel))
                except Exception:
                    pass
                continue
            # 261231-231(제안1019): 없는 target_file 예외로 기준선 None → approved_missing 영구 정지 방지.
            # 롤백(1초): C2_PREFLIGHT_MISSING_TARGET_STRICT_V1=1 → 종전(None 반환).
            _files[_rel] = "MISSING"
            _missing.append(_rel)
    if _skip_missing:
        if not _files:
            try:
                sys.stderr.write("[C2_PREFLIGHT] 실물 대상 0건 — 기준선 기록 건너뜀(%s)\n" % _meta["ticket"])
            except Exception:
                pass
            return None
        _meta = dict(_meta, targets=sorted(_files))
    # 261228 C2-PREFLIGHT-RECLAIM-REFRESH: 반납 뒤 다시 선점된 티켓은 새 승인 사이클이다.
    #   반납 표지(return_count·returned_at·released_at·block_bounce_count·rework_count)가
    #   기준선 기록 시점과 달라졌으면 그 시점 실물 SHA 로 기준선을 새로 찍는다.
    #   같은 사이클의 중복 호출이면 종전처럼 첫 기준선을 보존한다(claim→prep 사이 드리프트 검지 유지).
    #   롤백(1초): C2_PREFLIGHT_RECLAIM_REFRESH_V1=0 → 종전(첫 기준선 항상 보존).
    _text = ""
    try:
        with open(t_path, encoding="utf-8", errors="ignore") as _fh:
            _text = _fh.read(65536)
    except Exception:
        _text = t_body or ""
    _ret_sig = _c2_preflight_return_sig(_c2_preflight_parse_fm(_text))
    _lfh = _c2_preflight_state_lock(_c2_preflight_state_path())
    try:
        _state = _c2_preflight_load_state()
        _old = _state.get(_meta["ticket"])
        _refresh = os.getenv("C2_PREFLIGHT_RECLAIM_REFRESH_V1", "1") != "0"
        if isinstance(_old, dict) and (_old.get("files_sha256") or _old.get("missing_targets")):
            _old_has_missing = _skip_missing and any(
                _v == "MISSING" for _v in (_old.get("files_sha256") or {}).values())
            if not _old_has_missing and not (_refresh and _ret_sig and _old.get("return_sig") != _ret_sig):
                return _old  # 첫 승인 기준선 보존(같은 승인 사이클)
        _approved = dict(_meta, files_sha256=_files, missing_targets=_missing,
                         return_sig=_ret_sig, recorded_at=int(time.time()))
        _state[_meta["ticket"]] = _approved
        if len(_state) > 500:  # 최근 400건만 유지(무한 증가 방지 — 최신 기록 기준)
            _state = dict(sorted(_state.items(),
                                 key=lambda kv: float((kv[1] or {}).get("recorded_at") or 0))[-400:])
        _c2_preflight_save_state(_state)
        return _approved
    finally:
        _c2_preflight_state_unlock(_lfh)


def c2_refresh_approved(t_path, t_body=None, root=None, reason=""):
    """261231-795(제안1033): 수정 뒤 승인 기준선을 현재 실물 SHA 로 다시 찍는 정식 출구.

    c2_record_approved 는 같은 승인 사이클(반납 표지 불변)에서는 첫 기준선을 보존하므로,
    선점 뒤 파일을 고친 일꾼은 work_core prep 에서 PREFLIGHT_HOLD 로 막혔다.
    이 함수는 그 출구다 — 현재 SHA 를 기준선에 다시 기록하고
    ~/.hermes/state/c2_preflight_refresh.jsonl 에 before/after·사유를 남긴다.
    롤백(1초): C2_PREFLIGHT_REFRESH_V1=0 → None(갱신 거부).
    """
    if os.getenv("C2_PREFLIGHT_REFRESH_V1", "1").strip().lower() in ("0", "false", "off", "no"):
        return None
    _root = root or _C2_ROOT
    _p10 = _c2_preflight_p10()
    if _p10 is None:
        return None
    _skip_missing = _c2_skip_missing_target_on()
    _meta = _c2_preflight_meta(t_path, t_body)
    if not _meta.get("ticket") or not _meta.get("targets"):
        return None
    _files = {}
    _missing = []
    for _rel in _meta["targets"]:
        try:
            _files[_rel] = _c2_nas_sha(_p10, _root, _rel)
        except Exception:
            if _skip_missing:
                _missing.append(_rel)
                try:
                    sys.stderr.write("[C2_PREFLIGHT] 대상 실물 없음 — 재기준선 제외(%s): %s\n" % (
                        _meta["ticket"], _rel))
                except Exception:
                    pass
                continue
            _files[_rel] = "MISSING"
            _missing.append(_rel)
    if _skip_missing:
        if not _files:
            return None
        _meta = dict(_meta, targets=sorted(_files))
    _text = ""
    try:
        with open(t_path, encoding="utf-8", errors="ignore") as _fh:
            _text = _fh.read(65536)
    except Exception:
        _text = t_body or ""
    _ret_sig = _c2_preflight_return_sig(_c2_preflight_parse_fm(_text))
    _lfh = _c2_preflight_state_lock(_c2_preflight_state_path())
    try:
        _state = _c2_preflight_load_state()
        _old = _state.get(_meta["ticket"])
        _before = dict(_old.get("files_sha256") or {}) if isinstance(_old, dict) else {}
        _cnt = int(_old.get("refresh_count") or 0) + 1 if isinstance(_old, dict) else 1
        _now = int(time.time())
        _approved = dict(_meta, files_sha256=_files, missing_targets=_missing,
                         return_sig=_ret_sig, recorded_at=_now,
                         refreshed_at=_now, refresh_count=_cnt,
                         refresh_reason=str(reason or "")[:200])
        _state[_meta["ticket"]] = _approved
        if len(_state) > 500:
            _state = dict(sorted(_state.items(),
                                 key=lambda kv: float((kv[1] or {}).get("recorded_at") or 0))[-400:])
        _c2_preflight_save_state(_state)
        try:
            _lp = os.path.join(HERMES, "state", "c2_preflight_refresh.jsonl")
            with open(_lp, "a", encoding="utf-8") as _lf:
                _lf.write(json.dumps({"ts": _now, "ticket": _meta["ticket"],
                                      "reason": str(reason or "")[:200],
                                      "before": _before, "after": _files,
                                      "refresh_count": _cnt}, ensure_ascii=False) + "\n")
        except Exception:
            _ = None
        return {"ok": True, "ticket": _meta["ticket"], "files_sha256": _files,
                "refresh_count": _cnt, "reason": str(reason or "")[:200]}
    finally:
        _c2_preflight_state_unlock(_lfh)


def c2_preflight_check(t_path, t_body=None, root=None):
    """현재 티켓 meta ↔ 승인 기준선 대조. 꺼짐이면 None, 아니면 {"ok","ticket","errors"}."""
    if not _c2_preflight_on():
        return None
    _root = root or _C2_ROOT
    _p10 = _c2_preflight_p10()
    _skip_missing = _c2_skip_missing_target_on()
    _meta = _c2_preflight_meta(t_path, t_body)
    _tid = _meta.get("ticket") or ""
    # 261228 C2-PREFLIGHT-NOTARGET-SKIP: 대상 파일이 없는 티켓(files: auto·빈칸)은 c2_record_approved 가
    # 기준선을 만들지 않는다(대상 없음) → 여기서 approved_missing 으로 보류하지 않고 대상 아님(skip)으로 건너뛴다.
    # 롤백(1초): C2_PREFLIGHT_NOTARGET_STRICT_V1=1 → 예전처럼 approved_missing 보류.
    if not _meta.get("targets") and os.getenv("C2_PREFLIGHT_NOTARGET_STRICT_V1", "0") != "1":
        return None
    if _p10 is None:
        return {"ok": False, "hold": True, "ticket": _tid, "errors": ["priority10_guards_missing"]}
    _approved = _c2_preflight_load_state().get(_tid)
    if not isinstance(_approved, dict):
        if _skip_missing and os.getenv("C2_PREFLIGHT_NOTARGET_STRICT_V1", "0") != "1":
            def _rel_exists(_rel):
                _full = os.path.join(_root, _rel)
                if _nas_path_blocked(_full):
                    return True
                try:
                    return os.path.exists(_full)
                except OSError:
                    return False
            if not any(_rel_exists(_r) for _r in _meta["targets"]):
                return None
        return {"ok": False, "hold": True, "ticket": _tid, "errors": ["approved_missing"]}
    try:
        _check_meta = _meta
        if _skip_missing:
            _app_files = _approved.get("files_sha256") or {}
            _app_miss = set(_approved.get("missing_targets") or []) - set(_app_files)
            if _app_miss:
                _filtered = [t for t in (_meta.get("targets") or []) if t not in _app_miss]
                _check_meta = dict(_meta, targets=_filtered)
        _errs = _p10.preflight(_check_meta, _approved, _root)
        _res = {"ok": not _errs, "ticket": _tid, "errors": list(_errs)}
        _miss = _approved.get("missing_targets") or []
        if _miss:
            _res["missing_targets"] = list(_miss)
        if "missing_verify_target" in _errs:
            # 261231-795(제안1033): 왜 막혔는지 — 기준선 SHA 와 현재 SHA 를 함께 보여준다.
            _det = {}
            try:
                for _rel, _h in (_approved.get("files_sha256") or {}).items():
                    try:
                        _cur = _c2_nas_sha(_p10, _root, _rel)
                    except Exception:
                        _cur = None
                    _det[_rel] = {"approved": str(_h)[:12], "current": str(_cur)[:12],
                                  "same": bool(_cur and _cur == _h)}
            except Exception:
                _det = {}
            _res["detail"] = _det
            _res["hint"] = ("승인 기준선 SHA 와 현재 파일 SHA 가 다릅니다 — 선점 뒤 파일을 고쳤으면 "
                            "free_preflight.py --c2-refresh --ticket <ID> --reason \"사유\" 로 재기준선을 "
                            "찍거나 반납 후 재선점하세요 (롤백 C2_PREFLIGHT_REFRESH_V1=0)")
        return _res
    except Exception as _exc:
        return {"ok": False, "hold": True, "ticket": _tid,
                "errors": [str(_exc) or type(_exc).__name__]}


def _c2_preflight_main(t_path, t_body=None):
    _res = c2_preflight_check(t_path, t_body)
    if _res is None:
        return 0
    print("\n[C2_PREFLIGHT] " + json.dumps(_res, ensure_ascii=False, separators=(",", ":")))
    return 0 if _res.get("ok") else 4


# ── QA_UPGRADE_V1 훅(preflight → 정적 검사 관문, 경고 전용) · 롤백: QA_UPGRADE_V1=0 ──
_QA_EXCLUDE_FILE = "/home/fred9303/.hermes/data/qa_upgrade_exclusions.json"


def _qa_static_on():
    return os.getenv("QA_UPGRADE_V1", "0").strip() == "1"


def _qa_static_gate(paths):
    """파일별 1회 qa_incremental_runner 실행 · 경고 전용(warn_only).
    경고만 출력하고 무슨 일이 있어도 차단(rc!=0)하지 않는다(항상 0 반환)."""
    targets = [p for p in (paths or [])
               if str(p).endswith((".html", ".js", ".json", ".mjs", ".cjs"))]
    if not targets:
        return 0
    mod = "/home/fred9303/.hermes/scripts/qa_upgrade_modules/qa_incremental_runner.py"
    env = dict(os.environ)
    env["QA_UPGRADE_V1"] = "1"
    env["QA_DB"] = os.path.expanduser("~/.hermes/data/shared_explain_cache.db")
    env["QA_EXCLUDE_FILE"] = _QA_EXCLUDE_FILE
    rules = "/home/fred9303/.hermes/data/qa_upgrade_rules"
    header_done = False
    warned = 0
    for p in targets:
        domain = ("study" if "/study" in p else
                  "invest" if "/invest" in p else
                  "public" if p.endswith(".html") else "core")
        argv = [sys.executable, mod, "--domain", domain, "--rules", rules]
        if p.endswith(".html"):
            argv.append("--full-html")
        argv.append(p)
        try:
            r = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=30)
        except Exception as _se:
            if not header_done:
                print("\n[QA_UPGRADE_V1 경고전용 — 차단 0] 정적 검사 경고 출력(통과에는 영향 없음)")
                header_done = True
            print("[QA_UPGRADE_V1 경고전용] 스캔 건너뜀 %s (%s)" % (p, type(_se).__name__))
            continue
        out_lines = [ln for ln in (r.stdout or "").splitlines()
                     if ln.strip() and not ln.startswith(("PASS ", "CACHE_PASS "))]
        err_lines = [ln for ln in (r.stderr or "").splitlines() if ln.strip()]
        if out_lines or err_lines:
            if not header_done:
                print("\n[QA_UPGRADE_V1 경고전용 — 차단 0] 정적 검사 경고 출력(통과에는 영향 없음)")
                header_done = True
            for ln in out_lines:
                print(ln)
                if "] WARN" in ln or "] BLOCK" in ln:
                    warned += 1
            for ln in err_lines:
                print(ln)
                if ln.strip().endswith("] UNVERIFIED") or "] BLOCK" in ln:
                    warned += 1
        # 주의: r.returncode(2=BLOCK, 3=UNVERIFIED)는 경고 판단에만 쓰고 이탈코드로 절대 쓰지 않는다.
    if header_done:
        print("[QA_UPGRADE_V1 경고전용] 경고 %d건 · 차단 0건 · rc 변경 없음" % warned)
    return 0




# ══════════════════ 261231 GEMINI NEON ARCH R3: 중복 프리플라이트 디듀프 + 커널 상한(4) 가드 ══════════════════
def neon_preflight_dedupe_enabled():
    if os.getenv("ENV", "").strip() == "0":
        return False
    if os.getenv("NEON_ARCH_R3", "1").strip() == "0":
        return False
    if os.getenv("NEON_R3_SCHED", "1").strip() == "0":
        return False
    return True


def neon_preflight_dedupe_gate(pf_key, stamp_dir=None, ttl_s=None, active_kernels=0, max_session_kernels=None, now_ts=None):
    """같은 (ticket, paths) 키의 동시 중복 프리플라이트를 원자적 스탬프로 합치고 커널 상한(4)을 지킨다."""
    if not neon_preflight_dedupe_enabled():
        return {"admit": True, "deduped": False, "rollback": True, "reason": "NEON_R3_SCHED=0"}
    cap_k = int(max_session_kernels if max_session_kernels is not None else os.getenv("NEON_MAX_SESSION_KERNELS", "4"))
    if int(active_kernels or 0) >= cap_k:
        return {"admit": False, "deduped": False, "reason": "kernel_cap_reached:%d/%d" % (int(active_kernels), cap_k)}
    ttl = float(ttl_s if ttl_s is not None else os.getenv("NEON_PREFLIGHT_DEDUPE_TTL_S", "60"))
    now = float(now_ts if now_ts is not None else time.time())
    from pathlib import Path as _NeonPath
    import hashlib as _nhash
    sdir = _NeonPath(stamp_dir) if stamp_dir else _NeonPath(os.getenv("NEON_PREFLIGHT_STAMP_DIR", "/dev/shm/neon_pf_dedupe"))
    sdir.mkdir(parents=True, exist_ok=True)
    safe_key = _nhash.sha256(str(pf_key).encode("utf-8")).hexdigest()[:24]
    stamp = sdir / ("%s.stamp" % safe_key)
    if stamp.is_file():
        try:
            prev_ts = float(stamp.read_text(encoding="utf-8").strip() or "0")
            if (now - prev_ts) < ttl:
                return {"admit": False, "deduped": True, "age_s": round(now - prev_ts, 2), "reason": "duplicate_preflight_coalesced"}
        except Exception:
            pass
    try:
        stamp.write_text(str(now), encoding="utf-8")
    except OSError:
        pass
    return {"admit": True, "deduped": False, "reason": "ok"}


if __name__ == "__main__":
    sys.exit(main() or 0)
