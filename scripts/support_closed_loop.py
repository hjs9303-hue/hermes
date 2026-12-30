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


# ── 261228 SUPPORT_LOOP_SKIP_NOISSUE_V1: 동일 sha NO_ISSUE 캐시(기본 24h) → 순환 재스캔 재호출 0토큰 스킵 ──
#  ① P2 가 NO_ISSUE 로 판정한 파일의 sha256 을 p2_noissue_cache.json 에 TTL(기본 24h)로 기억한다.
#  ② 같은 sha 가 다시 스캔되면(하루 지난 뒤 순환·scanned 초기화) LLM 호출 없이 스킵.
#  1초 롤백: SUPPORT_LOOP_SKIP_NOISSUE_V1=0. TTL 변경: SUPPORT_LOOP_NOISSUE_TTL_H(기본 24).
NOISSUE_CACHE_PATH = f"{STATE_DIR}/p2_noissue_cache.json"
NOISSUE_CACHE_MAX = 2000


def skip_noissue_enabled():
    return os.getenv("SUPPORT_LOOP_SKIP_NOISSUE_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def noissue_ttl_sec():
    try:
        return max(0.0, float(os.getenv("SUPPORT_LOOP_NOISSUE_TTL_H", "24") or 24)) * 3600.0
    except ValueError:
        return 24 * 3600.0


def load_noissue_cache():
    d = _load_json(NOISSUE_CACHE_PATH, {"version": 1, "items": {}})
    if not isinstance(d, dict) or not isinstance(d.get("items"), dict):
        d = {"version": 1, "items": {}}
    now = time.time()
    d["items"] = {k: v for k, v in d["items"].items() if isinstance(v, (int, float)) and float(v) > now}
    return d


def noissue_hit(cache, sha, now=None):
    if not skip_noissue_enabled():
        return False
    exp = (cache.get("items") or {}).get(sha)
    return bool(exp and float(exp) > (time.time() if now is None else now))


def noissue_add(cache, sha):
    if not skip_noissue_enabled() or not sha:
        return
    items = cache.setdefault("items", {})
    items[sha] = time.time() + noissue_ttl_sec()
    if len(items) > NOISSUE_CACHE_MAX:
        for k in sorted(items, key=lambda x: items[x])[: len(items) - NOISSUE_CACHE_MAX]:
            items.pop(k, None)


def save_noissue_cache(cache):
    cache["updated_at"] = _now().strftime("%Y-%m-%d %H:%M:%S")
    _atomic_save(NOISSUE_CACHE_PATH, cache)


# ── 261228 INNERLEAD 5대 교차검증 가드 연결 (토큰 급증 차단 · SUPPORT_LOOP_TOKEN_GUARD_V1=0 1초 롤백) ──
#  ① 동일 호출 이중 기록 제거: free_llm_helper.summarize_3lines 는 프록시 실측행(agent=support_closed_loop.py)과
#     자체 추정행(agent=free_llm_chain) 2행을 남긴다 → 이 스크립트 호출 동안만 FREE_LLM_USAGE_LOG_V1=0 으로 추정행만 차단.
#  ② 실패·INVALID·재시도 포함 토큰 예산: innerlead_compound_guard.check_token_budget(원칙 7)로 합산, 상한(기본 8000/틱) 초과 시 중단.
#  ③ 같은 파일·같은 해시 재호출 금지: 날짜별 call_id(파일:sha16) 장부 — 하루 1회만 호출(INVALID 포함).
#  롤백: SUPPORT_LOOP_TOKEN_GUARD_V1=0 (①②③ 전부 해제) · 부품별 SUPPORT_LOOP_DEDUP_LOG_V1=0 / SUPPORT_LOOP_DAY_DEDUP_V1=0
try:
    from zr_modules import innerlead_compound_guard as _icg
except Exception:
    try:
        import innerlead_compound_guard as _icg
    except Exception:
        _icg = None


def _sl_env_on(name):
    return os.getenv(name, "1").strip().lower() not in ("0", "false", "off", "no")


def _p2_job_id(call_id):
    if os.getenv("ARCH_SURGERY_R1", "0") != "1":
        return None
    from v02_usage_context import job_id
    return job_id("support_p2", call_id)


def _summarize(prompt, public_data=False, job_id=None):
    """지원팀 LLM 호출 단일 래퍼 — 동일 호출 이중 기록(프록시 실측 1행 + 추정 1행)의 추정행을 차단."""
    identity = {"ticket_id": job_id} if job_id else {}
    if _sl_env_on("SUPPORT_LOOP_TOKEN_GUARD_V1") and _sl_env_on("SUPPORT_LOOP_DEDUP_LOG_V1"):
        prev = os.environ.get("FREE_LLM_USAGE_LOG_V1")
        os.environ["FREE_LLM_USAGE_LOG_V1"] = "0"
        try:
            return flh.summarize_3lines(prompt, public_data=public_data, **identity)
        finally:
            if prev is None: os.environ.pop("FREE_LLM_USAGE_LOG_V1", None)
            else: os.environ["FREE_LLM_USAGE_LOG_V1"] = prev
    return flh.summarize_3lines(prompt, public_data=public_data, **identity)


def _sl_est_tokens(prompt, ans):
    """보수적 토큰 추정(입력 4자/토큰 + 출력 4자/토큰)."""
    try:
        return max(1, len(str(prompt)) // 4 + len(str(ans or "")) // 4)
    except Exception:
        return 1


def _sl_token_cap():
    if not _sl_env_on("SUPPORT_LOOP_TOKEN_GUARD_V1"): return None
    try:
        return int(os.getenv("SUPPORT_LOOP_TOKEN_CAP", "8000") or 8000)
    except ValueError:
        return 8000


def _sl_budget_check(runs, cap):
    """INNERLEAD 원칙 7 — 실패·INVALID·중복 포함 토큰 예산 판정(innerlead_compound_guard 위임)."""
    if cap is None:
        return {"over_cap": False, "total_tokens": 0, "wasted_tokens": 0, "deduped_tokens": 0, "waste_ratio": 0.0}
    if _icg is not None:
        try:
            return _icg.check_token_budget(list(runs), int(cap))
        except Exception:
            pass
    seen = set(); total = wasted = dedup = 0
    for r in runs:
        cid = str(r.get("call_id") or ""); tk = int(r.get("tokens") or 0)
        if cid and cid in seen:
            dedup += tk; continue
        if cid: seen.add(cid)
        total += tk
        if str(r.get("status") or "").upper() in ("INVALID", "FAILED", "RETRY_FAILED"):
            wasted += tk
    return {"over_cap": total > int(cap), "total_tokens": total, "wasted_tokens": wasted,
            "deduped_tokens": dedup, "waste_ratio": round(wasted / total, 4) if total else 0.0}


def _sl_day_seen(state, today):
    """① 당일 호출 장부(파일:sha16) 로드 — 자정 넘어가면 비운다."""
    if not (_sl_env_on("SUPPORT_LOOP_TOKEN_GUARD_V1") and _sl_env_on("SUPPORT_LOOP_DAY_DEDUP_V1")):
        return set()
    if state.get("call_dedup_day") != today:
        state["call_dedup_day"] = today; state["call_dedup_ids"] = []
    return set(state.get("call_dedup_ids") or [])


def _sl_day_add(state, day_seen, call_id):
    if _sl_env_on("SUPPORT_LOOP_TOKEN_GUARD_V1") and _sl_env_on("SUPPORT_LOOP_DAY_DEDUP_V1"):
        day_seen.add(call_id); state["call_dedup_ids"] = sorted(day_seen)[-5000:]


def tick_call_budget():
    """SUPPORT_LOOP_CALL_BUDGET_V1(기본 1, =0 롤백): 틱당 LLM 호출 총예산(기본 6회).
    성공·timeout·429·빈 응답·게이트 탈락 모두 호출 1회씩 이 예산을 소진한다."""
    if os.getenv("SUPPORT_LOOP_CALL_BUDGET_V1", "1").strip().lower() in ("0", "false", "off", "no"):
        return None
    try:
        n = int(os.getenv("SUPPORT_LOOP_TICK_MAX_CALLS", "6") or 6)
    except ValueError:
        n = 6
    return n if n > 0 else None

# ── 261228 COMBO1 SUPPORT_LOOP_HOURLY_GUARD_V1 (기본 1 · =0 1초 롤백): 1시간 실측 토큰 상한 + INVALID 포함 재호출 0 + 틱 체크포인트 ──
#  실측(12-28 llm-usage.jsonl): 15:39 가드 패치 뒤에도 15분 틱마다 4~6콜(틱당 2,946~7,416 실측토큰) × 4~4.5틱/시간
#   = support_closed_loop.py 단독 1시간 17,104~26,281토큰 → zr_hygiene 1h 경고(총 33,121) 재발.
#  ① 틱 상한 8000 은 chars/4 추정(실측의 1/4~1/5)이라 6콜(실측 ~7.4k)도 안 걸렸다 → 호출마다 llm-usage.jsonl 실측 1h 합으로 판정.
#  ② 1시간 누적 상한이 아예 없었다 → SUPPORT_LOOP_HOURLY_TOKEN_CAP(기본 6000) 이상이면 이번 틱 LLM 0콜 종료.
#  ③ INVALID(96%, dropped_invalid_format 6,852)·NO_ISSUE 캐시가 하루(24h)뿐/없음 → sha 기준 seen 캐시(기본 72h)로 날 넘은 재호출 0.
#  ④ 틱 도중 SIGKILL·타임아웃이면 call_dedup_ids 저장 전이라 같은 파일을 다음 틱에 또 호출 → 호출 직후 체크포인트 저장.
#  롤백(1초): SUPPORT_LOOP_HOURLY_GUARD_V1=0 (①②③④ 전부 off). 세부: SUPPORT_LOOP_SEEN_CACHE_V1=0 / SUPPORT_LOOP_CHECKPOINT_V1=0
SUPPORT_LOOP_USAGE_LOG = os.getenv("SUPPORT_LOOP_USAGE_LOG", f"/home/fred9303/.hermes/logs/llm-usage.jsonl")
SUPPORT_LOOP_USAGE_AGENT = "support_closed_loop.py"
SUPPORT_LOOP_SEEN_PATH = f"{STATE_DIR}/p2_call_seen_cache.json"
SUPPORT_LOOP_SEEN_MAX = 5000


def hourly_guard_enabled():
    return _sl_env_on("SUPPORT_LOOP_HOURLY_GUARD_V1")


def _sl_seen_cache_enabled():
    return hourly_guard_enabled() and _sl_env_on("SUPPORT_LOOP_SEEN_CACHE_V1")


def _sl_checkpoint_enabled():
    return hourly_guard_enabled() and _sl_env_on("SUPPORT_LOOP_CHECKPOINT_V1")


def _sl_hourly_cap():
    if not hourly_guard_enabled():
        return None
    try:
        n = int(os.getenv("SUPPORT_LOOP_HOURLY_TOKEN_CAP", "6000") or 6000)
    except ValueError:
        n = 6000
    return n if n > 0 else None


def _sl_seen_ttl_sec():
    try:
        return max(0.0, float(os.getenv("SUPPORT_LOOP_SEEN_TTL_H", "72") or 72)) * 3600.0
    except ValueError:
        return 72 * 3600.0


def _sl_usage_1h(path=None, now=None):
    """llm-usage.jsonl 실측(프록시 in+out) 최근 3600초 합 — agent=support_closed_loop.py 행만. 꼬리 512KB만 읽는다."""
    p = path or SUPPORT_LOOP_USAGE_LOG
    now_ts = time.time() if now is None else float(now)
    cutoff = now_ts - 3600.0
    total = 0
    try:
        size = os.path.getsize(p)
    except OSError:
        return 0
    try:
        with open(p, "rb") as fh:
            start = max(0, size - 512 * 1024)
            if start > 0:
                fh.seek(start)
                fh.readline()  # 잘린 첫 줄 버림
            chunk = fh.read().decode("utf-8", "ignore")
    except OSError:
        return 0
    for ln in chunk.splitlines():
        ln = ln.strip()
        if not ln:
            continue
        try:
            r = json.loads(ln)
        except Exception:
            continue
        if r.get("agent") != SUPPORT_LOOP_USAGE_AGENT:
            continue
        try:
            ts = datetime.fromisoformat(str(r.get("ts") or "").replace("Z", "+00:00")).timestamp()
        except Exception:
            continue
        if ts >= cutoff:
            total += int(r.get("in") or 0) + int(r.get("out") or 0)
    return total


def _sl_hourly_state(path=None, now=None):
    cap = _sl_hourly_cap()
    used = _sl_usage_1h(path, now) if cap is not None else 0
    return {"enabled": hourly_guard_enabled(), "used_1h": used, "cap": cap,
            "over_cap": bool(cap is not None and used >= cap)}


def _sl_conservative_tokens(prompt, ans):
    """보수 추정: 프롬프트/4 + 출력바닥 800(nvidia min max_tokens 1200 · 실측 out 199~1200)."""
    try:
        return len(str(prompt)) // 4 + max(len(str(ans or "")) // 4, 800)
    except Exception:
        return 800


def load_call_seen():
    """sha 기준 재호출 차단 캐시(기본 72h): {"version":1,"items":{"<call_id>":{"until":epoch,"kind":...}}}"""
    d = _load_json(SUPPORT_LOOP_SEEN_PATH, {"version": 1, "items": {}})
    if not isinstance(d, dict) or not isinstance(d.get("items"), dict):
        d = {"version": 1, "items": {}}
    now = time.time()
    d["items"] = {k: v for k, v in d["items"].items() if isinstance(v, dict) and float(v.get("until") or 0) > now}
    return d


def seen_hit(cache, call_id, now=None):
    if not _sl_seen_cache_enabled() or not isinstance(cache, dict):
        return False
    ent = (cache.get("items") or {}).get(call_id)
    return bool(isinstance(ent, dict) and float(ent.get("until") or 0) > (time.time() if now is None else now))


def seen_add(cache, call_id, kind="NO_ISSUE"):
    if not _sl_seen_cache_enabled() or not isinstance(cache, dict) or not call_id:
        return
    items = cache.setdefault("items", {})
    items[call_id] = {"until": time.time() + _sl_seen_ttl_sec(), "kind": str(kind),
                      "at": _now().strftime("%Y-%m-%d %H:%M:%S")}
    if len(items) > SUPPORT_LOOP_SEEN_MAX:
        for k in sorted(items, key=lambda x: float((items.get(x) or {}).get("until") or 0))[: len(items) - SUPPORT_LOOP_SEEN_MAX]:
            items.pop(k, None)


def save_call_seen(cache):
    try:
        cache["updated_at"] = _now().strftime("%Y-%m-%d %H:%M:%S")
        _atomic_save(SUPPORT_LOOP_SEEN_PATH, cache)
    except Exception:
        pass


def _sl_checkpoint(state, seen_cache=None):
    """틱 도중 종료(SIGKILL·타임아웃) 대비 호출 직후 상태 저장 — 같은 파일·해시 재호출 0."""
    if not _sl_checkpoint_enabled():
        return
    try:
        _atomic_save(STATE_PATH, state)
    except Exception:
        pass
    if seen_cache is not None:
        save_call_seen(seen_cache)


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
    try: ans = _summarize(prompt)
    except Exception: ans = ""
    if not isinstance(ans, str) or not ans.strip(): return item["EFFECT_1LINE"]
    m = re.search(r"DEVIL_1LINE\s*:\s*(.+)", ans)
    return m.group(1).strip()[:200] if m else ans.strip().splitlines()[-1][:200]
def _evidence_pattern(item):
    code = str(item.get("EVIDENCE", "")).split("|", 1)[0].strip().strip("`").strip()
    return re.escape(code) if 10 <= len(code) <= 120 else ""
def _p2_audit_gated(state, ideas, done_this_tick, batch_limit, scripts, deadline=None, calls_used=0, call_budget=None):
    if os.getenv("SUPPORT_LOOP_P2_LLM_V1", "0") == "0":  # 261228 PROJ1: P2 LLM 감사 정지(기본 0 · 4일 ISSUE 0 실측) · 롤백: SUPPORT_LOOP_P2_LLM_V1=1
        return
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
    noissue = load_noissue_cache() if skip_noissue_enabled() else {"version": 1, "items": {}}
    llm_calls = 0; consec_invalid = 0
    tok_v1 = _sl_env_on("SUPPORT_LOOP_TOKEN_GUARD_V1")
    tok_cap = _sl_token_cap(); tok_runs = []
    day_seen = _sl_day_seen(state, _now().strftime("%Y-%m-%d"))
    # 261228 COMBO1: 실측 1시간 상한(hcap) + sha seen 캐시(72h) + 보수 추정 폴백(tick_est)
    seen_cache = load_call_seen() if _sl_seen_cache_enabled() else None
    hcap = _sl_hourly_cap(); hbase = _sl_usage_1h() if hcap is not None else 0; tick_est = 0
    for sp in scripts:
        if deadline is not None and time.monotonic() >= deadline:  # SUPPORT_LOOP_BUDGET_V1: 틱 벽시계 예산 소진
            state["budget_stop"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "P2", "reason": "deadline"}; break
        if call_budget is not None and (calls_used + llm_calls) >= call_budget:  # SUPPORT_LOOP_CALL_BUDGET_V1: 결과 종류와 무관하게 모든 호출이 예산 1 소진
            state["budget_stop"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "P2", "reason": f"call_budget={calls_used + llm_calls}"}
            print(f"SUPPORT_LOOP_CALL_BUDGET {calls_used + llm_calls} break"); break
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
        if noissue_hit(noissue, sha):  # 261228 SKIP_NOISSUE: 같은 sha NO_ISSUE TTL 캐시 → LLM 호출 0
            state["noissue_skips"] = state.get("noissue_skips", 0) + 1; scanned.add(bn); continue
        if immune_fix_hint_enabled():  # 261227-WAVE2E-22: 오답노트에 있는 모듈이면 모델 호출 없이 과거 수정 근거 반환
            _hint = immune_fix_hint(sp, sha, ah)
            if _hint:
                _record_immune_hint(state, bn, _hint)
                done_this_tick.append({"tier": "P2_IMMUNE", "id": bn,
                    "summary": (_hint.get("fix") or _hint.get("reason") or _hint.get("root_cause") or _hint.get("id") or "")[:90]})
                scanned.add(bn); continue
        call_id = f"{bn}:{sha[:16]}"
        if tok_v1 and call_id in day_seen:  # ③ 당일 이미 호출한 파일·해시 → 0토큰 스킵
            state["call_dedup_skips"] = state.get("call_dedup_skips", 0) + 1; scanned.add(bn); continue
        if seen_hit(seen_cache, call_id):  # 261228 COMBO1: 같은 sha(INVALID·NO_ISSUE 포함) 72h 재호출 0
            state["seen_skips"] = state.get("seen_skips", 0) + 1; scanned.add(bn); continue
        if hcap is not None:  # 261228 COMBO1: 실측 1시간 합 + 이번 틱 보수 추정이 상한 이상이면 LLM 0콜 종료
            _eff = max(_sl_usage_1h(), hbase + tick_est)
            if _eff >= hcap:
                state["hourly_guard"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "P2",
                                         "used_1h": _eff, "cap": hcap}
                state["budget_stop"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "P2",
                                        "reason": f"hourly_cap={_eff}/{hcap}"}
                print(f"SUPPORT_LOOP_HOURLY_CAP {_eff}/{hcap} break"); break
        if tok_v1:
            _tb = _sl_budget_check(tok_runs, tok_cap)
            if _tb.get("over_cap"):  # ② 실패·INVALID 포함 토큰 예산 초과 → 중단
                state["budget_stop"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "P2",
                                        "reason": f"token_cap={_tb.get('total_tokens')}/{tok_cap}"}
                state["token_budget_last"] = _tb
                print(f"SUPPORT_LOOP_TOKEN_CAP {_tb.get('total_tokens')}/{tok_cap} break"); break
        _p2_prompt = f"파일: {bn}\n{P2_AUDIT_RULE}{P2_PROTOCOL}코드:\n{code}"
        origin = _p2_job_id(f"{bn}:{sha}:{call_id}")
        ans = _summarize(_p2_prompt, job_id=origin) if origin else _summarize(_p2_prompt)
        llm_calls += 1; scanned.add(bn); kind, item = parse_p2_output(ans)
        if kind == "INVALID":  # 261226-Z27-WIRE: 코드펜스·앞뒤 잡음 JSON 응답만 Z27 으로 구제(기존 성공 경로 무변경)
            kind, item, _z27via = z27_salvage_p2(ans)
            if kind != "INVALID":
                state["z27_salvaged"] = state.get("z27_salvaged", 0) + 1
                state["z27_log"] = (state.get("z27_log", []) + [{"at": _now().strftime("%Y-%m-%d %H:%M"), "id": bn, "via": _z27via}])[-100:]
        if tok_v1:  # ② 원칙 7: 결과 종류와 무관하게 모든 호출을 예산에 합산(INVALID = wasted)
            _tk = _sl_conservative_tokens(_p2_prompt, ans) if hourly_guard_enabled() else _sl_est_tokens(_p2_prompt, ans)
            tok_runs.append({"call_id": call_id, **({"job_id": origin} if origin else {}), "tokens": _tk,
                             "status": "OK" if kind != "INVALID" else "INVALID"})
            _sl_day_add(state, day_seen, call_id)
            state["token_budget_last"] = _sl_budget_check(tok_runs, tok_cap)
            tick_est += _tk
            if seen_cache is not None:  # 261228 COMBO1: 결과 종류 무관 sha seen 캐시(72h)
                seen_add(seen_cache, call_id, "NO_ISSUE" if kind == "NO_ISSUE" else ("INVALID" if kind == "INVALID" else "ISSUE"))
            _sl_checkpoint(state, seen_cache)  # 261228 COMBO1: 틱 도중 종료 대비 즉시 저장
        if kind == "NO_ISSUE":
            consec_invalid = 0
            noissue_add(noissue, sha)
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
        if call_budget is not None and (calls_used + llm_calls) >= call_budget:  # SUPPORT_LOOP_CALL_BUDGET_V1: devil 호출도 예산 1
            state["budget_stop"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "P2", "reason": f"call_budget={calls_used + llm_calls}"}
            print(f"SUPPORT_LOOP_CALL_BUDGET {calls_used + llm_calls} break"); break
        if hcap is not None:  # 261228 COMBO1: devil 호출 전에도 실측 1시간 상한 확인
            _eff = max(_sl_usage_1h(), hbase + tick_est)
            if _eff >= hcap:
                state["hourly_guard"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "P2:devil",
                                         "used_1h": _eff, "cap": hcap}
                state["budget_stop"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "P2:devil",
                                        "reason": f"hourly_cap={_eff}/{hcap}"}
                print(f"SUPPORT_LOOP_HOURLY_CAP {_eff}/{hcap} break"); break
        devil = devil_advocate(item, code); llm_calls += 1
        tick_est += _sl_conservative_tokens("", devil)
        if tok_v1: tok_runs.append({"call_id": call_id + ":devil", "tokens": 600, "status": "OK"})
        _sl_checkpoint(state, seen_cache)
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
    state["tick_llm_calls"] = calls_used + llm_calls
    if tok_v1: state["token_budget_last"] = _sl_budget_check(tok_runs, tok_cap)
    if skip_noissue_enabled(): save_noissue_cache(noissue)
    if seen_cache is not None: save_call_seen(seen_cache)
    save_suppressed(sup)
def _p2_audit_legacy(state, ideas, done_this_tick, batch_limit, scripts, deadline=None, calls_used=0, call_budget=None):
    llm_calls = 0
    scanned = set(state.get("scanned_scripts", []))
    if len(scanned) >= len(scripts): scanned = set()  # 한 바퀴 다 돌면 처음부터 재탐지 순환
    tok_v1 = _sl_env_on("SUPPORT_LOOP_TOKEN_GUARD_V1"); tok_cap = _sl_token_cap(); tok_runs = []
    day_seen = _sl_day_seen(state, _now().strftime("%Y-%m-%d"))
    noissue = load_noissue_cache() if skip_noissue_enabled() else {"version": 1, "items": {}}
    seen_cache = load_call_seen() if _sl_seen_cache_enabled() else None
    hcap = _sl_hourly_cap()
    for sp in scripts:
        if hcap is not None and _sl_usage_1h() >= hcap:  # 261228 COMBO1: 실측 1h 상한
            state["hourly_guard"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "P2_LEGACY",
                                     "used_1h": _sl_usage_1h(), "cap": hcap}
            print(f"SUPPORT_LOOP_HOURLY_CAP {_sl_usage_1h()}/{hcap} break"); break
        if deadline is not None and time.monotonic() >= deadline:  # SUPPORT_LOOP_BUDGET_V1: 틱 벽시계 예산 소진
            state["budget_stop"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "P2", "reason": "deadline"}; break
        if call_budget is not None and (calls_used + llm_calls) >= call_budget:  # SUPPORT_LOOP_CALL_BUDGET_V1
            state["budget_stop"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "P2", "reason": f"call_budget={calls_used + llm_calls}"}
            print(f"SUPPORT_LOOP_CALL_BUDGET {calls_used + llm_calls} break"); break
        bn = os.path.basename(sp)
        if bn in scanned: continue
        if len(done_this_tick) >= batch_limit: break
        try: _sha, _ah = _file_hashes(sp); _cid = f"{bn}:{_sha[:16]}"
        except OSError: continue
        if noissue_hit(noissue, _sha):
            state["noissue_skips"] = state.get("noissue_skips", 0) + 1; scanned.add(bn); continue
        if tok_v1 and _cid in day_seen:
            state["call_dedup_skips"] = state.get("call_dedup_skips", 0) + 1; scanned.add(bn); continue
        if seen_hit(seen_cache, _cid):
            state["seen_skips"] = state.get("seen_skips", 0) + 1; scanned.add(bn); continue
        if tok_v1:
            _tb = _sl_budget_check(tok_runs, tok_cap)
            if _tb.get("over_cap"):
                state["budget_stop"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "P2",
                                        "reason": f"token_cap={_tb.get('total_tokens')}/{tok_cap}"}
                print(f"SUPPORT_LOOP_TOKEN_CAP {_tb.get('total_tokens')}/{tok_cap} break"); break
        code = open(sp, encoding="utf-8", errors="ignore").read()[:1400]
        prompt = (f"파일: {bn}\n"
                  "[엄격 필터] 주석/네이밍/포맷 같은 사소한 지적은 절대 금지. 아래 4가지 중 명확한 증거가 있을 때만 [버그/낭비/중복/체감개선] 태그를 붙여 2줄로 답하고, 없으면 정확히 NO_ISSUE 만 출력하라.\n"
                  "1) 실제 런타임 크래시·무한대기·파일충돌 버그 2) 유료/불필요 토큰 낭비 3) 이미 있는 공용허브(free_llm_helper/Redis/DuckDB) 미사용 중복 4) 속도·안정성 2배 이상 개선\n"
                  f"코드:\n{code}")
        ans = _summarize(prompt); scanned.add(bn); llm_calls += 1
        if tok_v1:
            tok_runs.append({"call_id": _cid, "tokens": _sl_est_tokens(prompt, ans), "status": "OK" if _valid(ans) else "INVALID"})
            _sl_day_add(state, day_seen, _cid)
            if seen_cache is not None:
                seen_add(seen_cache, _cid, "OK" if (_valid(ans) and "NO_ISSUE" in ans.upper()) else "INVALID")
            _sl_checkpoint(state, seen_cache)
        if _valid(ans) and "NO_ISSUE" not in ans.upper():
            ideas.append({"at": _now().strftime("%Y-%m-%d %H:%M"), "target": bn, "finding": ans})
            done_this_tick.append({"tier": "P2_AUDIT", "id": bn, "summary": ans[:90]})
        elif _valid(ans):
            noissue_add(noissue, _sha)
            done_this_tick.append({"tier": "P2_CLEAN", "id": bn, "summary": "NO_ISSUE"})
        else: state["rejected"] += 1
    state["scanned_scripts"] = list(scanned)[-600:]
    state["p2_llm_calls"] = llm_calls; state["tick_llm_calls"] = calls_used + llm_calls
    if skip_noissue_enabled(): save_noissue_cache(noissue)
    if seen_cache is not None: save_call_seen(seen_cache)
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
    call_budget = tick_call_budget(); calls_used = 0
    # 261228 COMBO1: 1시간 실측 상한이 이미 찼으면 이번 틱은 LLM 0콜로 정상 종료(15분 틱 × 누적 급증 차단)
    _hcap_tick = _sl_hourly_cap()
    if _hcap_tick is not None:
        _hs_tick = _sl_hourly_state()
        if _hs_tick.get("over_cap"):
            state["hourly_guard"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "tick",
                                     "used_1h": _hs_tick["used_1h"], "cap": _hcap_tick}
            state["p2_llm_calls"] = 0; state["tick_llm_calls"] = 0
            state["last_tick"] = state["hourly_guard"]["at"]
            _atomic_save(STATE_PATH, state)
            print(json.dumps({"skipped": f"hourly_cap={_hs_tick['used_1h']}/{_hcap_tick}", "llm_calls": 0}, ensure_ascii=False))
            return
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
        if call_budget is not None and calls_used >= call_budget:  # SUPPORT_LOOP_CALL_BUDGET_V1
            state["budget_stop"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "P0", "reason": f"call_budget={calls_used}"}; break
        if _hcap_tick is not None and _sl_usage_1h() >= _hcap_tick:  # 261228 COMBO1: 실측 1h 상한
            state["hourly_guard"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "P0", "used_1h": _sl_usage_1h(), "cap": _hcap_tick}
            print(f"SUPPORT_LOOP_HOURLY_CAP {_sl_usage_1h()}/{_hcap_tick} break"); break
        bn = os.path.basename(f)
        if bn in state["processed_p0"]: continue
        if len(done_this_tick) >= batch_limit: break
        txt = open(f, encoding="utf-8", errors="ignore").read()[:400]
        ans = _summarize("불만함 핵심 원인 및 해결책 1~2줄:\n" + txt); calls_used += 1
        if _valid(ans): state["processed_p0"].append(bn); done_this_tick.append({"tier": "P0", "id": bn, "summary": ans[:80]})
        else: state["rejected"] += 1
    # P1: 최신 유튜브 대본
    for f in sorted(glob.glob(YOUTUBE_GLOB, recursive=True), key=os.path.getmtime, reverse=True)[:10]:
        if deadline is not None and time.monotonic() >= deadline:
            state["budget_stop"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "P1", "reason": "deadline"}; break
        if call_budget is not None and calls_used >= call_budget:  # SUPPORT_LOOP_CALL_BUDGET_V1
            state["budget_stop"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "P1", "reason": f"call_budget={calls_used}"}; break
        if _hcap_tick is not None and _sl_usage_1h() >= _hcap_tick:  # 261228 COMBO1: 실측 1h 상한
            state["hourly_guard"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "P1", "used_1h": _sl_usage_1h(), "cap": _hcap_tick}
            print(f"SUPPORT_LOOP_HOURLY_CAP {_sl_usage_1h()}/{_hcap_tick} break"); break
        bn = os.path.basename(f)
        if bn in state["processed_p1"]: continue
        if len(done_this_tick) >= batch_limit: break
        txt = open(f, encoding="utf-8", errors="ignore").read()[:600]
        ans = _summarize("유튜브 대본에서 시스템/투자에 써먹을 아이디어 2줄:\n" + txt, public_data=True); calls_used += 1
        if _valid(ans): state["processed_p1"].append(bn); done_this_tick.append({"tier": "P1", "id": bn, "summary": ans[:80]})
        else: state["rejected"] += 1
    # P2: 마르지 않는 우물 — 스크립트 정적 검사·잠재 버그 탐지·개선안 발굴
    state["tick_llm_calls"] = calls_used
    if len(done_this_tick) < batch_limit:
        if deadline is not None and time.monotonic() >= deadline:
            state["budget_stop"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "P2", "reason": "deadline"}
        elif call_budget is not None and calls_used >= call_budget:
            state["budget_stop"] = {"at": _now().strftime("%Y-%m-%d %H:%M:%S"), "stage": "P2", "reason": f"call_budget={calls_used}"}
            print(f"SUPPORT_LOOP_CALL_BUDGET {calls_used} break")
        else:
            scripts = sorted(glob.glob(f"{SCRIPTS_DIR}/*.py"))
            if p2_enabled(): _p2_audit_gated(state, ideas, done_this_tick, batch_limit, scripts, deadline=deadline, calls_used=calls_used, call_budget=call_budget)
            else: _p2_audit_legacy(state, ideas, done_this_tick, batch_limit, scripts, deadline=deadline, calls_used=calls_used, call_budget=call_budget)
    state["total_done"] = state.get("total_done", 0) + len(done_this_tick)
    state["last_tick"] = _now().strftime("%Y-%m-%d %H:%M:%S"); state["last_batch"] = done_this_tick
    state["ideas_count"] = len(ideas); state["processed_p0"] = state["processed_p0"][-200:]
    state["processed_p1"] = state["processed_p1"][-500:]; ideas = ideas[-200:]
    _atomic_save(IDEAS_PATH, ideas); _atomic_save(STATE_PATH, state)
    print(json.dumps({"tick_done": len(done_this_tick), "ideas_count": len(ideas), "batch": done_this_tick}, ensure_ascii=False))
if __name__ == "__main__":
    run_tick()
