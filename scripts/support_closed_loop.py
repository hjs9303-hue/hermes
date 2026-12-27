#!/usr/bin/env python3
"""3-stage closed-loop for free support LLM pool (P0 complaints / P1 external summaries / P2 self-improvement well).
[261225 P2 v2 gate] P2_V2_ENABLED=1일 때만 자원보호·NO_EVIDENCE_NO_TICKET·중복억제·자기반문·동적규칙 게이트를 켠다. P2_V2_ENABLED=0(기본)이면 기존 읽기 전용 경로 그대로 1초 롤백."""
import ast, glob, hashlib, json, os, py_compile, re, shutil, sys, tempfile, time
from datetime import datetime
sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import free_llm_helper as flh
BASE_COLLAB = "/mnt/nas_10tb/hermes/04_에이전트_협업"
SCRIPTS_DIR, STATE_DIR = "/home/fred9303/.hermes/scripts", "/home/fred9303/.hermes/state"
YOUTUBE_GLOB = "/home/fred9303/.hermes/data/youtube_archive/**/*.txt"
IDEAS_PATH, STATE_PATH = f"{STATE_DIR}/support_improvement_ideas.json", f"{STATE_DIR}/support_closed_loop_state.json"
SUPPRESSED_PATH = f"{STATE_DIR}/p2_suppressed.json"  # p2_suppressed.json (TTL 30일 · 5MB/1000건 상한)
DYNAMIC_RULES_PATH = "/home/fred9303/.hermes/config/dynamic_gate_rules.json"
IMMUNITY_PATH = f"{STATE_DIR}/error_immunity.json"
P2_LOAD5_MAX, P2_MIN_MEM_KB = 999.0, 819200  # 무료 API 호출은 CPU load5 면제, MemAvailable<800MB만 스킵
P2_TTL_DAYS, P2_SUPPRESS_MAX, P2_SUPPRESS_MAX_BYTES = 30, 1000, 5 * 1024 * 1024
P2_YIELD_WINDOWS = ((7 * 60, 9 * 60 + 30), (22 * 60, 23 * 60))  # 07:00~09:30 · 22:00~23:00 양보
QUEUE_WAIT_DIR = "/home/fred9303/.hermes/local_queue/백로그_큐/대기"
P2_IDEAS_MAX = int(os.getenv("P2_IDEAS_MAX", "25") or 25)  # 제안함 미처리 과포화 시 P2 스로틀
DEVIL_CITE_KEYS = ("free_llm_helper", "redis", "duckdb", "policy_gate", "run_all_gates", "queue_board", "timer_hub_core038",
                   "dynamic_gate_rules", "error_immunity", "support_closed_loop", "hermes_support_daily", "p2_suppressed", "zero_token_hub_sync", "unified_zero_scan")
def _now(): return datetime.now()
def _load_json(p, default):
    try: return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else default
    except Exception: return default
def _atomic_save(path, obj):
    d = os.path.dirname(path) or "."
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp_", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f: json.dump(obj, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except Exception:
        try: os.unlink(tmp)
        except OSError: pass
        raise
def _valid(txt): return isinstance(txt, str) and len(txt.strip()) >= 15
def p2_enabled(): return os.getenv("P2_V2_ENABLED", "0") == "1"
def p2_skip_reason():
    if not p2_enabled(): return ""
    try:
        import load_gate as _lg_scl
        load5 = float(_lg_scl.check(persist=False).get("load1") or 0.0)  # 261227 load_gate 정본
    except Exception: load5 = 0.0
    if load5 > P2_LOAD5_MAX: return f"load5={load5:.2f}>{P2_LOAD5_MAX}"
    try:
        with open("/proc/meminfo", encoding="utf-8") as f:
            for ln in f:
                if ln.startswith("MemAvailable:"):
                    kb = int(ln.split()[1])
                    if kb < P2_MIN_MEM_KB: return f"MemAvailable={kb}kB<{P2_MIN_MEM_KB}kB"
                    break
    except OSError: pass
    t = _now(); m = t.hour * 60 + t.minute
    for a, b in P2_YIELD_WINDOWS:
        if a <= m < b: return f"yield_window={a // 60:02d}:{a % 60:02d}~{b // 60:02d}:{b % 60:02d}"
    return ""
def sync_nas_to_digest(limit=2):
    inbox = "/home/fred9303/.hermes/data/auto_digest_inbox"; os.makedirs(inbox, exist_ok=True)
    files = []
    for d in ["/mnt/nas_10tb/hermes/02_투자_자산/브리프", "/mnt/nas_10tb/hermes/02_투자_자산/리서치"]:
        files.extend(glob.glob(f"{d}/*.md"))
    for f in sorted(files, key=os.path.getmtime, reverse=True)[:limit]:
        dst = os.path.join(inbox, "nas_" + os.path.basename(f))
        if not os.path.exists(dst): shutil.copy2(f, dst)
# ---------- P2 v2 게이트: 엄격 라인 프로토콜 · 0토큰 2단 검증 · 중복 억제 · 자기반문 · 동적규칙 ----------
P2_KEYS = ("STATUS", "TAG", "LOCATION", "CONFIDENCE", "IMPACT", "EVIDENCE", "CHANGE_DIFF", "EFFECT_1LINE")
P2_TAGS = ("버그", "낭비", "중복", "체감개선")
P2_AUDIT_RULE = ("[엄격 필터] 주석/네이밍/포맷 지적 금지. 1) 런타임 크래시·무한대기·파일충돌 버그 2) 유료/불필요 토큰 낭비 "
                 "3) 공용허브(free_llm_helper/Redis/DuckDB) 미사용 중복 4) 속도·안정성 2배 개선 중 명확한 증거가 있을 때만 ISSUE.\n")
P2_PROTOCOL = ("[출력 프로토콜] 설명·마크다운·코드펜스 없이 아래 라인만 출력하라.\n"
               "문제 없으면 정확히 1줄: STATUS: NO_ISSUE\n"
               "문제 있으면 정확히 8줄: STATUS: ISSUE / TAG: 버그|낭비|중복|체감개선 / LOCATION: 파일명:줄번호 / "
               "CONFIDENCE: 1~5 / IMPACT: 1~5 / EVIDENCE: 문제 코드 1줄 | 재현 시나리오 / CHANGE_DIFF: 1줄 수정안 / EFFECT_1LINE: 좋아지는 점 1줄\n")
P2_DEVIL_PROMPT = ("[2단 자기반문 Devil's Advocate] 아래 1차 지적을 3문항으로 반박 검증하라.\n"
                   "1) 5-Why: 표면증상→근본원인이 맞는가?\n"
                   "2) 보유부품 결속: 기존 공용허브/스크립트/0토큰감시와 100% 결속해 복리로 만들 방법은?\n"
                   "3) 5년 감시·롤백: 5년 자동감시와 1초 롤백 장치는 무엇인가?\n"
                   "마지막 줄에 정확히 'DEVIL_1LINE: <더 나은 구조 1줄>' 출력.\n")
def parse_p2_output(ans):
    """엄격 라인 프로토콜만 허용. ('NO_ISSUE',None) / ('ISSUE',item) / ('INVALID',None)."""
    if not isinstance(ans, str): return "INVALID", None
    lines = [ln.strip() for ln in ans.replace("```", "").splitlines() if ln.strip()]
    if len(lines) == 1 and re.fullmatch(r"STATUS\s*:\s*NO_ISSUE", lines[0]): return "NO_ISSUE", None
    vals = {}
    for ln in lines:
        m = re.match(r"^(" + "|".join(P2_KEYS) + r")\s*:\s*(.+)$", ln)
        if not m or m.group(1) in vals: return "INVALID", None
        vals[m.group(1)] = m.group(2).strip()
    if vals.get("STATUS", "").upper() != "ISSUE" or any(not vals.get(k) for k in P2_KEYS[1:]): return "INVALID", None
    tag = vals["TAG"].split()[0]
    if tag not in P2_TAGS: return "INVALID", None
    try: conf, imp = int(vals["CONFIDENCE"][0]), int(vals["IMPACT"][0])
    except (IndexError, ValueError): return "INVALID", None
    if not (1 <= conf <= 5 and 1 <= imp <= 5) or not re.fullmatch(r"[^\s:]+:\d+", vals["LOCATION"]): return "INVALID", None
    if len(vals["EVIDENCE"]) < 8 or len(vals["EFFECT_1LINE"]) < 5: return "INVALID", None
    return "ISSUE", {**vals, "TAG": tag, "confidence": conf, "impact": imp}
# ── 261226-Z27-WIRE: Z27(LLM JSON 유효성·코드펜스 제거기)을 P2 응답 파싱 입구에 비파괴 보강 ──
#   parse_p2_output 이 이미 성공한 응답은 그대로 두고, INVALID(DROPPED_INVALID_FORMAT)로 버려지던
#   코드펜스/앞뒤 잡음 낀 JSON 응답만 Z27 PASS 확인 뒤 기존 라인 프로토콜로 되돌려 같은 검증을 재적용한다.
#   1초 롤백: Z27_WIRE_V1=0 (Z27 자체 롤백 LLM_JSON_GUARD=0 / ZERO_GUARDS_TOP10_V1=0 도 그대로 유효).
Z27_WIRE_KEYS = ("STATUS", "TAG", "LOCATION", "CONFIDENCE", "IMPACT", "EVIDENCE", "CHANGE_DIFF", "EFFECT_1LINE")
Z27_WIRE_STATS = {"checked": 0, "salvaged": 0, "rejected": 0, "errors": 0}
def _z27_load_json(ans):
    """Z27 이 PASS 판정한 원문에서 JSON 값 추출(Z27 과 같은 순서: 직접 → 코드펜스 → 바깥 괄호)."""
    import zero_guards_top10 as zgt
    cleaned = str(ans or "").strip()
    try: return json.loads(cleaned)
    except Exception: pass
    fenc = getattr(zgt, "_CODE_FENCE_RE", None)
    if fenc is not None:
        fm = fenc.search(cleaned)
        if fm:
            try: return json.loads(fm.group(1).strip())
            except Exception: pass
    cands = []
    os_, oe = cleaned.find("{"), cleaned.rfind("}")
    as_, ae = cleaned.find("["), cleaned.rfind("]")
    if os_ != -1 and oe > os_: cands.append(cleaned[os_:oe + 1])
    if as_ != -1 and ae > as_: cands.append(cleaned[as_:ae + 1])
    for c in cands:
        try: return json.loads(c)
        except Exception: pass
    return None
def z27_salvage_p2(ans):
    """parse_p2_output 이 INVALID 로 버린 LLM 응답만 Z27 으로 살려 본다. -> (kind, item, via)."""
    if os.getenv("Z27_WIRE_V1", "1") == "0": return "INVALID", None, ""
    Z27_WIRE_STATS["checked"] += 1
    try:
        import zero_guards_top10 as zgt
        res = zgt.check_z27_llm_json(ans, expected_format="json")
    except Exception:
        Z27_WIRE_STATS["errors"] += 1; return "INVALID", None, ""
    via = "Z27:" + str((res.get("metrics") or {}).get("extracted_via", ""))
    parsed = _z27_load_json(ans) if res.get("status") == "PASS" else None
    if isinstance(parsed, list) and len(parsed) == 1 and isinstance(parsed[0], dict): parsed = parsed[0]
    vals = {}
    if isinstance(parsed, dict):
        for k, v in parsed.items():
            kk = str(k).strip().upper()
            if kk in Z27_WIRE_KEYS and v is not None and not isinstance(v, (dict, list)):
                vals[kk] = str(v).replace("\r", " ").replace("\n", " ").strip()
    if vals.get("STATUS", "").upper() in ("ISSUE", "NO_ISSUE"): vals["STATUS"] = vals["STATUS"].upper()
    kind, item = ("INVALID", None)
    if vals.get("STATUS"):
        kind, item = parse_p2_output("\n".join(f"{k}: {vals[k]}" for k in Z27_WIRE_KEYS if vals.get(k)))
    if kind == "INVALID":
        Z27_WIRE_STATS["rejected"] += 1; return "INVALID", None, ""
    Z27_WIRE_STATS["salvaged"] += 1
    return kind, item, via
def verify_finding(item, base=None):
    """0토큰 2단 검증 ① 파일:줄 실재 ② py_compile 통과 + CONF+IMPACT>=8 + EFFECT_1LINE."""
    fname, _, lno_s = item["LOCATION"].rpartition(":")
    path = fname if os.path.isabs(fname) else os.path.join(base or SCRIPTS_DIR, fname)
    if not os.path.isfile(path): return False, "LOCATION_FILE_MISSING"
    try: n, lno = len(open(path, encoding="utf-8", errors="ignore").read().splitlines()), int(lno_s)
    except (OSError, ValueError): return False, "LOCATION_BAD"
    if not (1 <= lno <= n): return False, "LOCATION_LINE_OUT_OF_RANGE"
    cdir = tempfile.mkdtemp(prefix="p2gate_")
    try: py_compile.compile(path, cfile=os.path.join(cdir, "c.pyc"), doraise=True)
    except Exception: return False, "PY_COMPILE_FAIL"
    finally: shutil.rmtree(cdir, ignore_errors=True)
    if item["confidence"] + item["impact"] < 8: return False, "LOW_SCORE"
    if not str(item.get("EFFECT_1LINE", "")).strip(): return False, "NO_EFFECT_1LINE"
    return True, "OK"
def _file_hashes(path):
    raw = open(path, "rb").read(); sha = hashlib.sha256(raw).hexdigest()
    try: ah = hashlib.sha256(ast.dump(ast.parse(raw.decode("utf-8", "ignore")), include_attributes=False).encode()).hexdigest()[:16]
    except Exception: ah = sha[:16]
    return sha, ah
def _sig(sha, tag, ah): return hashlib.sha1(f"{sha}|{tag}|{ah}".encode()).hexdigest()[:20]
def load_suppressed():
    d = _load_json(SUPPRESSED_PATH, {"version": 1, "items": []})
    if not isinstance(d, dict) or not isinstance(d.get("items"), list): d = {"version": 1, "items": []}
    now = time.time()
    d["items"] = [e for e in d["items"] if isinstance(e, dict) and (e.get("permanent") or float(e.get("expires_at", 0)) > now)]
    return d
def suppressed_hit(sup, sha, ah, tag=None):
    return any(e.get("sha256") == sha and e.get("ast_hash") == ah and e.get("sig") and (tag is None or e.get("tag") == tag)
               for e in sup.get("items", []))
def save_suppressed(sup):
    sup = {**sup, "items": sup.get("items", [])[-P2_SUPPRESS_MAX:], "updated_at": _now().strftime("%Y-%m-%d %H:%M:%S")}
    blob = json.dumps(sup, ensure_ascii=False).encode()
    while len(blob) > P2_SUPPRESS_MAX_BYTES and sup["items"]:
        sup["items"] = sup["items"][1:]; blob = json.dumps(sup, ensure_ascii=False).encode()
    _atomic_save(SUPPRESSED_PATH, sup)
def add_suppressed(sup, path, tag, reason, permanent=False):
    try: sha, ah = _file_hashes(path)
    except OSError: return None
    sig = _sig(sha, tag, ah)
    if any(e.get("sig") == sig for e in sup.get("items", [])): return sig
    sup.setdefault("items", []).append({"sig": sig, "sha256": sha, "tag": tag, "ast_hash": ah, "target": os.path.basename(path),
        "reason": str(reason)[:200], "at": _now().strftime("%Y-%m-%d %H:%M:%S"),
        "expires_at": time.time() + P2_TTL_DAYS * 86400, "permanent": bool(permanent), "ttl_days": P2_TTL_DAYS})
    return sig
def add_dynamic_rule(pattern, title, source="p2_audit"):
    if not pattern or len(pattern) > 200: return None
    data = _load_json(DYNAMIC_RULES_PATH, {"version": 1, "updated_at": "", "owner": "policy_gate.py", "rules": []})
    rules = data.get("rules") if isinstance(data, dict) else None
    if not isinstance(rules, list) or any(r.get("pattern") == pattern for r in rules if isinstance(r, dict)): return None
    ids = {str(r.get("id")) for r in rules if isinstance(r, dict)}; n = 1
    while f"DYN-{n:03d}" in ids: n += 1
    rid = f"DYN-{n:03d}"
    rules.append({"id": rid, "title": str(title or "P2 자동 규칙")[:120], "kind": "text_pattern", "pattern": pattern,
                  "scope": "scripts/**/*.py", "exclude": ["_archive", "_archive_261222", "_archive_261224_slim", "_backups",
                  "backups", "__pycache__", "archive_unused", "_staging", "_restore_bak_20261224"],
                  "severity": "warn", "added_at": _now().strftime("%Y-%m-%d"), "added_by": source})
    data["updated_at"] = _now().strftime("%Y-%m-%d")
    _atomic_save(DYNAMIC_RULES_PATH, data)
    return rid
def sync_immunity_rules(state):
    """error_immunity.json 신규 교훈(정규식 pattern 보유분)을 동적 규칙으로 편입."""
    learned, seen, added = _load_json(IMMUNITY_PATH, []), set(state.get("immunity_seen_ids", [])), []
    if isinstance(learned, list):
        for e in learned:
            if not isinstance(e, dict) or not e.get("id") or e["id"] in seen: continue
            seen.add(e["id"]); pat = str(e.get("pattern") or "").strip()
            if pat:
                rid = add_dynamic_rule(pat, e.get("root_cause") or e.get("fix") or e["id"], "error_immunity")
                if rid: added.append(rid)
    state["immunity_seen_ids"] = sorted(seen)[-500:]
    return added


# ── 261227-WAVE2E-22: 오답노트(면역지도) 직접 소비 ────────────────────────────
#   재발한 오류·파일 해시가 error_immunity.json(오답노트) 또는 p2_suppressed.json(같은 해시 재발)에
#   있으면 모델 호출 0으로 과거 수정 근거(root_cause/fix/gate/test, 직전 억제 사유)를 바로 반환한다.
#   1초 롤백: IMMUNE_FIX_HINT_V1=0 (기존처럼 조용히 스킵).
def immune_fix_hint_enabled():
    return os.getenv("IMMUNE_FIX_HINT_V1", "1").strip() != "0"


def immune_fix_hint(path_or_name, sha=None, ast_hash=None, tag=None, error_text=""):
    """동일 오류·파일 해시 재발 시 과거 수정 근거 1건을 모델 호출 0으로 반환(없으면 None)."""
    if not immune_fix_hint_enabled():
        return None
    bn = os.path.basename(str(path_or_name or ""))
    content = ""
    if bn and os.path.isfile(str(path_or_name or "")):
        try:
            with open(path_or_name, encoding="utf-8", errors="ignore") as fh:
                content = fh.read(4000)
        except OSError:
            content = ""
    text = str(error_text or "")
    # ① 같은 파일 해시 재발(p2_suppressed.json): 정확 해시 일치를 우선해 직전 억제 사유 반환
    if sha and ast_hash:
        sup = load_suppressed()
        for ent in reversed(sup.get("items", [])):
            if not isinstance(ent, dict):
                continue
            if ent.get("sha256") == sha and ent.get("ast_hash") == ast_hash and (tag is None or ent.get("tag") == tag):
                return {"source": "p2_suppressed", "sig": str(ent.get("sig") or ""), "module": bn,
                        "target": str(ent.get("target") or bn), "tag": str(ent.get("tag") or ""),
                        "reason": str(ent.get("reason") or "")[:240], "at": str(ent.get("at") or ""),
                        "match": "file_hash"}
    # ② 오답노트(error_immunity.json): 같은 모듈(파일명) · 같은 정규식 패턴 · 같은 오류 유형
    entries = _load_json(IMMUNITY_PATH, [])
    if isinstance(entries, list):
        for e in reversed(entries):
            if not isinstance(e, dict):
                continue
            mods = e.get("modules") if isinstance(e.get("modules"), list) else []
            mod_names = [os.path.basename(str(m)) for m in mods if str(m).strip()]
            if str(e.get("module") or "").strip():
                mod_names.append(os.path.basename(str(e.get("module"))))
            mod_hit = bool(bn) and bn in mod_names
            pat = str(e.get("pattern") or "").strip()
            pat_hit = False
            if pat and content:
                try:
                    pat_hit = re.search(pat, content) is not None
                except re.error:
                    pat_hit = False
            typ = str(e.get("type") or "").strip()
            err_hit = bool(typ and text and typ.lower() in text.lower())
            if mod_hit or pat_hit or err_hit:
                return {"source": "error_immunity", "id": str(e.get("id") or ""), "module": bn,
                        "type": typ, "root_cause": str(e.get("root_cause") or "")[:240],
                        "fix": str(e.get("fix") or "")[:240], "gate": str(e.get("gate") or "")[:160],
                        "test": str(e.get("test") or "")[:160],
                        "recurrence_count": int(e.get("recurrence_count") or 0),
                        "match": "module" if mod_hit else ("pattern" if pat_hit else "error_type")}
    return None


def _record_immune_hint(state, bn, hint):
    row = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "id": bn, **hint}
    state["last_immune_hint"] = row
    state["immune_hits"] = (state.get("immune_hits", []) + [row])[-100:]
    state["immune_hint_count"] = state.get("immune_hint_count", 0) + 1
    print("IMMUNE_FIX_HINT " + bn + " :: " + json.dumps(hint, ensure_ascii=False))


def queue_ready_depth():
    n, fs = 0, glob.glob(f"{QUEUE_WAIT_DIR}/*.md")
    for f in fs:
        try: head = open(f, encoding="utf-8", errors="ignore").read(1200)
        except OSError: continue
        if re.search(r'^ready:\s*"?true"?\s*$', head, re.M): n += 1
    return n
def devil_has_citation(text, scripts_dir=None):
    """80탄: 실제 N100 부품명/파일명 인용이 없는 공허한 일반론은 폐기."""
    t, sd = str(text or "").lower(), scripts_dir or SCRIPTS_DIR
    if any(k in t for k in DEVIL_CITE_KEYS): return True
    for m in re.findall(r"[a-z0-9_\-]+\.(?:py|sh|json|service|timer)", t):
        if os.path.exists(os.path.join(sd, m)) or os.path.exists(f"/home/fred9303/.hermes/config/{m}") or os.path.exists(f"{STATE_DIR}/{m}"): return True
    return False
def devil_advocate(item, code):
    prompt = (P2_DEVIL_PROMPT + f"파일: {item['LOCATION']} · TAG: {item['TAG']}\n지적: {item['EVIDENCE']}\n"
              f"수정안: {item['CHANGE_DIFF']}\n코드:\n{code[:900]}")
    try: ans = flh.summarize_3lines(prompt)
    except Exception: ans = ""
    if not isinstance(ans, str) or not ans.strip(): return item["EFFECT_1LINE"]
    m = re.search(r"DEVIL_1LINE\s*:\s*(.+)", ans)
    return m.group(1).strip()[:200] if m else ans.strip().splitlines()[-1][:200]
def _evidence_pattern(item):
    code = str(item.get("EVIDENCE", "")).split("|", 1)[0].strip().strip("`").strip()
    return re.escape(code) if 10 <= len(code) <= 120 else ""
def _p2_audit_gated(state, ideas, done_this_tick, batch_limit, scripts, deadline=None):
    budget_v1 = os.getenv("SUPPORT_LOOP_BUDGET_V1", "1") != "0"  # 0이면 예산·연속 INVALID 차단 모두 끄고 기존 동작 그대로
    try: max_invalid = int(os.getenv("SUPPORT_LOOP_MAX_INVALID", "4") or 4) if budget_v1 else None
    except ValueError: max_invalid = 4 if budget_v1 else None
    ideas_cnt = len(ideas)
    if ideas_cnt > P2_IDEAS_MAX:  # 제안함 미처리 과포화 시만 P2 스로틀
        state["p2_last_skip"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "reason": f"ideas={ideas_cnt}>{P2_IDEAS_MAX}"}
        state["p2_llm_calls"] = 0; print(f"P2_THROTTLE ideas={ideas_cnt}>{P2_IDEAS_MAX}")
        return
    sup = load_suppressed(); scanned = set(state.get("scanned_scripts", []))
    if len(scanned) >= len(scripts): scanned = set()
    llm_calls = 0; consec_invalid = 0
    for sp in scripts:
        if deadline is not None and time.monotonic() >= deadline:  # SUPPORT_LOOP_BUDGET_V1: 틱 벽시계 예산 소진
            state["budget_stop"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "P2", "reason": "deadline"}; break
        bn = os.path.basename(sp)
        if bn in scanned: continue
        if len(done_this_tick) >= batch_limit: break
        try:
            sha, ah = _file_hashes(sp); code = open(sp, encoding="utf-8", errors="ignore").read()[:1400]
        except OSError: continue
        if suppressed_hit(sup, sha, ah):  # 중복 서명: LLM 호출 전 0토큰 스킵
            state["suppressed_skips"] = state.get("suppressed_skips", 0) + 1; scanned.add(bn)
            if immune_fix_hint_enabled():  # 261227-WAVE2E-22: 같은 해시 재발 → 직전 수정·억제 근거 즉시 반환
                _hint = immune_fix_hint(sp, sha, ah)
                if _hint: _record_immune_hint(state, bn, _hint)
            continue
        if immune_fix_hint_enabled():  # 261227-WAVE2E-22: 오답노트에 있는 모듈이면 모델 호출 없이 과거 수정 근거 반환
            _hint = immune_fix_hint(sp, sha, ah)
            if _hint:
                _record_immune_hint(state, bn, _hint)
                done_this_tick.append({"tier": "P2_IMMUNE", "id": bn,
                    "summary": (_hint.get("fix") or _hint.get("reason") or _hint.get("root_cause") or _hint.get("id") or "")[:90]})
                scanned.add(bn); continue
        ans = flh.summarize_3lines(f"파일: {bn}\n{P2_AUDIT_RULE}{P2_PROTOCOL}코드:\n{code}")
        llm_calls += 1; scanned.add(bn); kind, item = parse_p2_output(ans)
        if kind == "INVALID":  # 261226-Z27-WIRE: 코드펜스·앞뒤 잡음 JSON 응답만 Z27 으로 구제(기존 성공 경로 무변경)
            kind, item, _z27via = z27_salvage_p2(ans)
            if kind != "INVALID":
                state["z27_salvaged"] = state.get("z27_salvaged", 0) + 1
                state["z27_log"] = (state.get("z27_log", []) + [{"at": _now().strftime("%Y-%m-%d %H:%M"), "id": bn, "via": _z27via}])[-100:]
        if kind == "NO_ISSUE":
            consec_invalid = 0
            done_this_tick.append({"tier": "P2_CLEAN", "id": bn, "summary": "NO_ISSUE"}); continue
        if kind == "INVALID":
            state["dropped_invalid_format"] = state.get("dropped_invalid_format", 0) + 1
            state["dropped"] = (state.get("dropped", []) + [{"at": _now().strftime("%Y-%m-%d %H:%M"), "id": bn, "gate": "DROPPED_INVALID_FORMAT"}])[-100:]
            print(f"NO_EVIDENCE_NO_TICKET DROPPED_INVALID_FORMAT {bn}")
            consec_invalid += 1
            if max_invalid is not None and consec_invalid >= max_invalid:  # SUPPORT_LOOP_BUDGET_V1: 연속 INVALID/빈 응답 상한
                state["budget_stop"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "P2", "reason": f"invalid_streak={consec_invalid}"}
                print(f"SUPPORT_LOOP_INVALID_STREAK {consec_invalid} break"); break
            continue
        consec_invalid = 0
        ok, why = verify_finding(item, os.path.dirname(sp))
        if not ok:
            state["no_evidence_blocks"] = state.get("no_evidence_blocks", 0) + 1
            state["gate_log"] = (state.get("gate_log", []) + [{"at": _now().strftime("%Y-%m-%d %H:%M"), "id": bn, "gate": "NO_EVIDENCE_NO_TICKET", "reason": why}])[-100:]
            print(f"NO_EVIDENCE_NO_TICKET BLOCK {bn} {why}"); continue
        devil = devil_advocate(item, code); llm_calls += 1
        if not devil_has_citation(devil, os.path.dirname(sp)):  # 80탄: 공허한 일반론 Devil 답 폐기
            state["devil_rejections"] = state.get("devil_rejections", 0) + 1
            state["gate_log"] = (state.get("gate_log", []) + [{"at": _now().strftime("%Y-%m-%d %H:%M"), "id": bn, "gate": "DEVIL_NO_CITATION", "reason": devil[:120]}])[-100:]
            print(f"NO_EVIDENCE_NO_TICKET DEVIL_NO_CITATION {bn}"); continue
        ideas.append({"at": _now().strftime("%Y-%m-%d %H:%M"), "target": bn, "finding": ans, "tag": item["TAG"],
                      "location": item["LOCATION"], "confidence": item["confidence"], "impact": item["impact"],
                      "evidence": item["EVIDENCE"], "change_diff": item["CHANGE_DIFF"],
                      "effect_1line": item["EFFECT_1LINE"], "devil_1line": devil, "sig": _sig(sha, item["TAG"], ah)})
        add_suppressed(sup, sp, item["TAG"], item["EFFECT_1LINE"])
        done_this_tick.append({"tier": "P2_AUDIT", "id": bn, "summary": item["EFFECT_1LINE"][:90]})
        rid = add_dynamic_rule(_evidence_pattern(item), item["EFFECT_1LINE"], "p2_audit")
        if rid: state["dynamic_rules_added"] = (state.get("dynamic_rules_added", []) + [rid])[-100:]
    state["scanned_scripts"] = list(scanned)[-600:]; state["p2_llm_calls"] = llm_calls
    save_suppressed(sup)
def _p2_audit_legacy(state, ideas, done_this_tick, batch_limit, scripts, deadline=None):
    scanned = set(state.get("scanned_scripts", []))
    if len(scanned) >= len(scripts): scanned = set()  # 한 바퀴 다 돌면 처음부터 재탐지 순환
    for sp in scripts:
        if deadline is not None and time.monotonic() >= deadline:  # SUPPORT_LOOP_BUDGET_V1: 틱 벽시계 예산 소진
            state["budget_stop"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "P2", "reason": "deadline"}; break
        bn = os.path.basename(sp)
        if bn in scanned: continue
        if len(done_this_tick) >= batch_limit: break
        code = open(sp, encoding="utf-8", errors="ignore").read()[:1400]
        prompt = (f"파일: {bn}\n"
                  "[엄격 필터] 주석/네이밍/포맷 같은 사소한 지적은 절대 금지. 아래 4가지 중 명확한 증거가 있을 때만 [버그/낭비/중복/체감개선] 태그를 붙여 2줄로 답하고, 없으면 정확히 NO_ISSUE 만 출력하라.\n"
                  "1) 실제 런타임 크래시·무한대기·파일충돌 버그 2) 유료/불필요 토큰 낭비 3) 이미 있는 공용허브(free_llm_helper/Redis/DuckDB) 미사용 중복 4) 속도·안정성 2배 이상 개선\n"
                  f"코드:\n{code}")
        ans = flh.summarize_3lines(prompt); scanned.add(bn)
        if _valid(ans) and "NO_ISSUE" not in ans.upper():
            ideas.append({"at": _now().strftime("%Y-%m-%d %H:%M"), "target": bn, "finding": ans})
            done_this_tick.append({"tier": "P2_AUDIT", "id": bn, "summary": ans[:90]})
        elif _valid(ans): done_this_tick.append({"tier": "P2_CLEAN", "id": bn, "summary": "NO_ISSUE"})
        else: state["rejected"] += 1
    state["scanned_scripts"] = list(scanned)[-600:]
def run_tick(batch_limit=3):
    # SUPPORT_LOOP_BUDGET_V1: 허브 120s 타임아웃 안쪽 벽시계 예산(기본 80s). 0이면 예산 없음 = 기존 동작 그대로.
    budget_v1 = os.getenv("SUPPORT_LOOP_BUDGET_V1", "1") != "0"
    deadline = None
    if budget_v1:
        try: budget_sec = int(os.getenv("SUPPORT_LOOP_BUDGET_SEC", "80") or 80)
        except ValueError: budget_sec = 80
        deadline = time.monotonic() + budget_sec
    sync_nas_to_digest(); ideas = _load_json(IDEAS_PATH, [])
    state = _load_json(STATE_PATH, {"processed_p0": [], "processed_p1": [], "scanned_scripts": [], "total_done": 0, "rejected": 0})
    if budget_v1: state.pop("budget_stop", None)
    done_this_tick = []
    if p2_enabled():
        reason = p2_skip_reason()
        if reason:  # 자원 보호 스킵: 무료 LLM 호출 0회 · 사유 기록 후 정상 종료
            state["p2_last_skip"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "reason": reason}
            state["last_tick"] = state["p2_last_skip"]["at"]; _atomic_save(STATE_PATH, state)
            print(json.dumps({"skipped": reason, "llm_calls": 0}, ensure_ascii=False)); return
        added_rules = sync_immunity_rules(state)
        if added_rules: state["dynamic_rules_added"] = (state.get("dynamic_rules_added", []) + added_rules)[-100:]
    # P0: 현장 불만함
    for f in sorted(glob.glob(f"{BASE_COLLAB}/공유/불만함/*.md"))[-5:]:
        if deadline is not None and time.monotonic() >= deadline:
            state["budget_stop"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "P0", "reason": "deadline"}; break
        bn = os.path.basename(f)
        if bn in state["processed_p0"]: continue
        if len(done_this_tick) >= batch_limit: break
        txt = open(f, encoding="utf-8", errors="ignore").read()[:400]
        ans = flh.summarize_3lines("불만함 핵심 원인 및 해결책 1~2줄:\n" + txt)
        if _valid(ans): state["processed_p0"].append(bn); done_this_tick.append({"tier": "P0", "id": bn, "summary": ans[:80]})
        else: state["rejected"] += 1
    # P1: 최신 유튜브 대본
    for f in sorted(glob.glob(YOUTUBE_GLOB, recursive=True), key=os.path.getmtime, reverse=True)[:10]:
        if deadline is not None and time.monotonic() >= deadline:
            state["budget_stop"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "P1", "reason": "deadline"}; break
        bn = os.path.basename(f)
        if bn in state["processed_p1"]: continue
        if len(done_this_tick) >= batch_limit: break
        txt = open(f, encoding="utf-8", errors="ignore").read()[:600]
        ans = flh.summarize_3lines("유튜브 대본에서 시스템/투자에 써먹을 아이디어 2줄:\n" + txt, public_data=True)
        if _valid(ans): state["processed_p1"].append(bn); done_this_tick.append({"tier": "P1", "id": bn, "summary": ans[:80]})
        else: state["rejected"] += 1
    # P2: 마르지 않는 우물 — 스크립트 정적 검사·잠재 버그 탐지·개선안 발굴
    if len(done_this_tick) < batch_limit:
        if deadline is not None and time.monotonic() >= deadline:
            state["budget_stop"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "P2", "reason": "deadline"}
        else:
            scripts = sorted(glob.glob(f"{SCRIPTS_DIR}/*.py"))
            if p2_enabled(): _p2_audit_gated(state, ideas, done_this_tick, batch_limit, scripts, deadline=deadline)
            else: _p2_audit_legacy(state, ideas, done_this_tick, batch_limit, scripts, deadline=deadline)
    state["total_done"] = state.get("total_done", 0) + len(done_this_tick)
    state["last_tick"] = _now().strftime("%Y-%m-%d %H:%M:%S"); state["last_batch"] = done_this_tick
    state["ideas_count"] = len(ideas); state["processed_p0"] = state["processed_p0"][-200:]
    state["processed_p1"] = state["processed_p1"][-500:]; ideas = ideas[-200:]
    _atomic_save(IDEAS_PATH, ideas); _atomic_save(STATE_PATH, state)
    print(json.dumps({"tick_done": len(done_this_tick), "ideas_count": len(ideas), "batch": done_this_tick}, ensure_ascii=False))
if __name__ == "__main__":
    run_tick()
