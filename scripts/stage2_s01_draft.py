#!/usr/bin/env python3
"""261225-STUDY-STAGE2-PARENT — Stage 2 초안 생성기 (라이브 무수정, 초안 전용).

무료 LLM(free_llm_helper.free_round_robin)으로 needs_rewrite 항목을
'~이다/~한다' 명료체 초안으로 다시 쓴다. 출력은 candidates/study_stage2/ 에만 쓴다.

사용:
  python3 stage2_s01_draft.py --slice S01 [--limit N] [--workers 3]

특징
  - 이어하기: ~/.hermes/state/stage2_draft_progress_<slice>.json 에 완료 id 기록.
  - 원자적 쓰기: temp 파일에 쓰고 os.replace. 실패하면 기존 출력 파일을 건드리지 않는다.
  - 라이브 JSON 은 읽기만 한다.
  - 261228 폭주 차단(롤백 1초: STUDY_STAGE2_BACKOFF_V1=0 → 아래 전부 꺼짐, 예전 동작):
      STUDY_STAGE2_MAX_CALLS(기본 150) 실행 1회 호출 상한 · STUDY_STAGE2_COOLDOWN_SEC(기본 2.0)
      호출 간 쿨다운 · STUDY_STAGE2_FAIL_LIMIT(기본 3) 연속 실패 상한 · 주력 레인 회로 OPEN 시 즉시 중단.
"""
import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import free_llm_helper as fh  # noqa: E402
try:
    import shared_explain_cache as _sec  # noqa: E402
except Exception:
    _sec = None

DATA = "/home/fred9303/.hermes/services/runtime/dashboard/data/study_jinri_concepts.json"
OUTDIR = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사지도/candidates/study_stage2"
STATE_DIR = "/home/fred9303/.hermes/state"

POLITE_RE = re.compile(r"(해요|예요|이에요|습니다|합니다|이죠|하죠|거든요|는데요|네요)(?=[\s.,!?)\n]|$)")


def style_warnings(text, orig_len):
    w = []
    if POLITE_RE.search(text):
        w.append("polite_ending")
    if len(text) < max(80, int(orig_len * 0.4)):
        w.append("too_short")
    if "```" in text:
        w.append("code_fence")
    return w


def build_prompt(c):
    return (
        "너는 한국 기계 기술사 학습 자료의 편집자다. 아래 개념 카드 본문을 다시 쓴다.\n\n"
        "규칙:\n"
        "1. 문체는 '~이다 / ~한다' 명료체다. '해요/예요/습니다/합니다' 같은 존댓말·구어체는 쓰지 않는다.\n"
        "2. 담백한 개조식으로 쓴다. 핵심 요약 1줄과 쉬운 원리나 비유 1줄을 넣는다.\n"
        "3. 숫자·수식·단위·기호·정답 번호·출처 표기는 원문 그대로 둔다. 새 사실을 지어내지 않는다.\n"
        "4. 원문의 내용을 빠뜨리지 않는다. 길이를 억지로 줄이지 않는다.\n"
        "5. 사람 이름·가족·기관 언급은 넣지 않는다.\n"
        "6. 다시 쓴 본문만 출력한다. 머리말·설명·코드블록·따옴표는 붙이지 않는다.\n\n"
        f"제목: {c.get('title', '')}\n"
        "원문:\n"
        f"{c.get('body_md', '')}\n"
    )


def clean_text(t):
    t = (t or "").strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z]*\n?", "", t)
        t = re.sub(r"\n?```$", "", t).strip()
    return t


def atomic_write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp.%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


# ───────── 261230 STUDY-STAGE2 L0 캐시 (같은 입력 → LLM 0회) ─────────
#   목적: 같은 프롬프트(정규화 SHA-256)를 두 번 모델에 보내지 않는다.
#   저장: ~/.hermes/state/study_stage2_l0_cache.json 경량 JSON 1개(새 DB·서버·데몬 0).
#         preflight_ttl_cache.json 과 같은 모양(items[키]={ts, body})·원자적 교체·fail-open.
#   롤백(1초): STUDY_STAGE2_L0_CACHE_V1=0 → 조회·저장 0, 예전 동작 그대로(출력 키도 안 붙음).
L0_CACHE_VERSION = "stage2_s01/v1"
_L0_MAX_ITEMS = 600


def _l0_enabled():
    return os.getenv("STUDY_STAGE2_L0_CACHE_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _l0_norm(text):
    """프롬프트 정규화: CRLF·줄끝 공백·앞뒤 공백 차이를 지워 같은 입력은 같은 키가 되게 한다."""
    t = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(line.rstrip() for line in t.split("\n")).strip()


def _l0_key(prompt):
    import hashlib
    blob = L0_CACHE_VERSION + "\x1f" + _l0_norm(prompt)
    return hashlib.sha256(blob.encode("utf-8", "ignore")).hexdigest()


def _l0_path():
    return os.getenv("STUDY_STAGE2_L0_CACHE_PATH") or os.path.join(STATE_DIR, "study_stage2_l0_cache.json")


def _l0_load():
    """캐시 파일 1회 읽기. 파일이 없거나 깨졌으면 빈 캐시로 안전 폴백(예외 없음)."""
    try:
        with open(_l0_path(), encoding="utf-8") as f:
            d = json.load(f)
        items = d.get("items") if isinstance(d, dict) else None
        if isinstance(items, dict):
            return items
    except Exception:
        pass
    return {}


def _l0_get(cache, key):
    """메모리 캐시에서 본문 1건. 없거나 깨진 항목이면 None(미스와 같게 처리)."""
    ent = (cache or {}).get(key)
    if isinstance(ent, dict):
        t = ent.get("text")
        if isinstance(t, str) and t.strip():
            return t
    return None


def _l0_store(key, text, meta=None):
    """캐시 1건 저장 — 다른 슬라이스와 동시에 돌아도 잃지 않게 파일 잠금 + 병합 + 원자 교체.
    어떤 실패든 조용히 넘어간다(캐시는 본 흐름을 막지 않는다)."""
    if not key or not isinstance(text, str) or not text.strip():
        return False
    path = _l0_path()
    try:
        import fcntl
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".lock", "a+") as lf:
            fcntl.flock(lf, fcntl.LOCK_EX)
            try:
                try:
                    with open(path, encoding="utf-8") as f:
                        cur = json.load(f)
                except Exception:
                    cur = {}
                items = cur.get("items") if isinstance(cur, dict) and isinstance(cur.get("items"), dict) else {}
                m = meta or {}
                items[key] = {"ts": time.time(), "text": text[:8000],
                              "model": str(m.get("model") or "")[:60],
                              "slice": str(m.get("slice") or "")[:20],
                              "item_id": str(m.get("item_id") or "")[:160]}
                if len(items) > _L0_MAX_ITEMS:
                    items = dict(sorted(items.items(), key=lambda kv: float((kv[1] or {}).get("ts") or 0),
                                        reverse=True)[:_L0_MAX_ITEMS])
                stats = cur.get("stats") if isinstance(cur, dict) and isinstance(cur.get("stats"), dict) else {}
                stats["puts"] = int(stats.get("puts") or 0) + 1
                stats["last_put"] = time.strftime("%Y-%m-%dT%H:%M:%S")
                tmp = path + ".tmp.%d" % os.getpid()
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump({"version": 1, "items": items, "stats": stats}, f, ensure_ascii=False)
                os.replace(tmp, path)
            finally:
                fcntl.flock(lf, fcntl.LOCK_UN)
        return True
    except Exception:
        return False


# ───────── 261230 STUDY-STAGE2 RETRY (too_short → max_tokens 1회 상향 · 단 1회 재시도) ─────────
#   문제: 짧은 초안(too_short)이 나와도 같은 조건(max_tokens 고정)으로 최대 3회 다시 불러 토큰이 샜다.
#   수정: too_short 면 같은 조건 반복 대신 max_tokens 를 1회 올려 딱 1회만 재시도한다.
#   롤백(1초): STUDY_STAGE2_RETRY_V1=0 → 예전 그대로(같은 조건 반복). L0 캐시는 건드리지 않는다.
_RETRY_MAX_TOKENS_BUMP = 600
_RETRY_MAX_TOKENS_CAP = 3000


def _retry_enabled():
    return os.getenv("STUDY_STAGE2_RETRY_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _retry_max_tokens(base):
    """too_short 재시도 1회용 max_tokens 상향값(기본 +600, 상한 3000)."""
    return min(_RETRY_MAX_TOKENS_CAP, int(base) + _RETRY_MAX_TOKENS_BUMP)


def _backoff_enabled():
    """STUDY_STAGE2_BACKOFF_V1=0 이면 예전 동작(연속 실패에도 계속 시도)으로 롤백."""
    return os.getenv("STUDY_STAGE2_BACKOFF_V1", "1").strip() != "0"


# ───────── 261231-270: 기존 공용 설명 캐시 우선 조회 + 동일 모델·프롬프트 연속 실패 차단 ─────────
#   롤백(1초):
#     STUDY_STAGE2_SHARED_CACHE_V1=0 → 공용 설명 캐시 조회·저장 0, 예전 동작 그대로
#     STUDY_STAGE2_FAIL_BREAKER_V1=0 → 동일 모델·프롬프트 연속 실패 즉시 중단 비활성
_SHARED_CACHE_STYLE = "study_stage2"


def _shared_cache_enabled():
    return (_sec is not None) and os.getenv("STUDY_STAGE2_SHARED_CACHE_V1", "1").strip().lower() not in (
        "0", "false", "off", "no"
    )


def _fail_breaker_enabled():
    return os.getenv("STUDY_STAGE2_FAIL_BREAKER_V1", "1").strip().lower() not in (
        "0", "false", "off", "no"
    )


def _shared_cache_keys(prompt_text, concept):
    """공용 설명 캐시(explain_cache.source_sha256) 조회 후보 키를 우선순위대로 만든다."""
    if _sec is None:
        return []
    norm_prompt = _l0_norm(prompt_text)
    keys = [
        _sec.source_sha256(norm_prompt, _SHARED_CACHE_STYLE, ""),
        _sec.source_sha256(prompt_text, "easy_korean", ""),
        hashlib.sha256(str(prompt_text or "").encode("utf-8", "ignore")).hexdigest(),
    ]
    body = str((concept or {}).get("body_md") or "").strip()
    if body:
        keys.append(_sec.source_sha256(body, _SHARED_CACHE_STYLE, ""))
        keys.append(_sec.source_sha256(body, "easy_korean", ""))
    seen = []
    for k in keys:
        if k and k not in seen:
            seen.append(k)
    return seen


def _shared_cache_get(prompt_text, concept):
    """기존 공용 설명 캐시(shared_explain_cache.db)에서 우선 조회. 없거나 오류면 None."""
    if not _shared_cache_enabled():
        return None
    keys = _shared_cache_keys(prompt_text, concept)
    if not keys:
        return None
    try:
        dbp = _sec.resolve_db_path()
        if not dbp.exists():
            return None
        placeholders = ",".join("?" for _ in keys)
        con = sqlite3.connect(str(dbp), timeout=2.0)
        try:
            rows = con.execute(
                f"SELECT source_sha256, explain_text FROM explain_cache WHERE source_sha256 IN ({placeholders})",
                tuple(keys),
            ).fetchall()
            by_key = {r[0]: str(r[1] or "").strip() for r in rows if r and str(r[1] or "").strip()}
            for k in keys:
                txt = by_key.get(k)
                if txt and len(txt) >= 8:
                    try:
                        now_iso = datetime.now().isoformat(timespec="seconds")
                        with con:
                            con.execute(
                                "UPDATE explain_cache SET hit_count=hit_count+1, last_hit_at=? WHERE source_sha256=?",
                                (now_iso, k),
                            )
                            con.execute(
                                "INSERT INTO explain_events (ts, app_id, item_id, source_sha256, source, llm_called, llm_ok, detail)"
                                " VALUES (?,?,?,?,?,0,1,?)",
                                (now_iso, "study_stage2", str((concept or {}).get("concept_id") or ""), k,
                                 "cache_hit", "stage2_shared_lookup"),
                            )
                    except Exception:
                        pass
                    return txt
        finally:
            con.close()
    except Exception:
        pass
    return None


def _shared_cache_put(prompt_text, concept, text):
    """LLM 생성 성공 시 기존 공용 설명 캐시에도 기록(fail-open)."""
    if not _shared_cache_enabled() or not isinstance(text, str) or not text.strip():
        return False
    try:
        dbp = _sec.resolve_db_path()
        norm_prompt = _l0_norm(prompt_text)
        digest = _sec.source_sha256(norm_prompt, _SHARED_CACHE_STYLE, "")
        cid = str((concept or {}).get("concept_id") or "")
        con = _sec._connect(dbp)
        try:
            now_iso = datetime.now().isoformat(timespec="seconds")
            with con:
                con.execute(
                    "INSERT INTO explain_cache (source_sha256, app_id, item_id, style, prompt_hint,"
                    " source_preview, explain_text, llm_attempts, created_at, last_hit_at, hit_count)"
                    " VALUES (?,?,?,?,?,?,?,1,?,NULL,0)"
                    " ON CONFLICT(source_sha256) DO UPDATE SET"
                    " explain_text=excluded.explain_text, created_at=excluded.created_at,"
                    " llm_attempts=explain_cache.llm_attempts+1",
                    (digest, "study_stage2", cid, _SHARED_CACHE_STYLE, "",
                     norm_prompt[:160], text[:8000], now_iso),
                )
                con.execute(
                    "INSERT INTO explain_events (ts, app_id, item_id, source_sha256, source, llm_called, llm_ok, detail)"
                    " VALUES (?,?,?,?,?,1,1,?)",
                    (now_iso, "study_stage2", cid, digest, "llm_generated", "stage2_llm_ok"),
                )
            return True
        finally:
            con.close()
    except Exception:
        return False


def _guard_tripped(agent="study_stage2"):
    """LLM_PROXY_GUARD error_hash_stop(같은 오류 3연속) 상태면 True."""
    try:
        import llm_proxy_guard as _g
        return bool(_g.enabled() and _g.error_loop_tripped(agent))
    except Exception:
        return False


def _int_env(name, default):
    try:
        return int(float(os.getenv(name, str(default))))
    except (TypeError, ValueError):
        return default


def _float_env(name, default):
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _circuit_blocked():
    """주력 무료 레인(cloudflare·nvidia)이 모두 회로 OPEN 이면 True — 더 두들기면 한도만 태운다."""
    try:
        st = fh.circuit_status() or {}
        prov = st.get("providers") or {}
        if not prov:
            return False
        try:
            _steps = fh.router_primary_steps() if fh.cfnv_first_enabled() else []
        except Exception:
            _steps = []
        eids = [s[0] for s in (_steps or []) if s] or ["cloudflare", "nvidia"]
        eids = [e for e in eids if e in prov]
        if not eids:
            return False
        return all((prov.get(e) or {}).get("state") == "OPEN" for e in eids)
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slice", default="S01")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args()
    sl = a.slice

    src = json.load(open(DATA, encoding="utf-8"))
    items = [c for c in src["concepts"] if c.get("needs_rewrite")]
    if a.limit:
        items = items[: a.limit]

    outpath = os.path.join(OUTDIR, f"{sl}_concepts.json")
    statepath = os.path.join(STATE_DIR, f"stage2_draft_progress_{sl}.json")

    done = {}
    if os.path.exists(statepath):
        try:
            done = json.load(open(statepath, encoding="utf-8"))
        except Exception:
            done = {}

    lock = threading.Lock()
    shared_on = _shared_cache_enabled()
    shared_stats = {"hits": 0, "puts": 0}
    l0_on = _l0_enabled()
    l0_cache = _l0_load() if l0_on else {}
    l0_stats = {"hits": 0, "puts": 0}

    def _l0_block():
        """캐시가 켜졌을 때만 출력 JSON 에 통계를 붙인다(ENV=0 이면 예전과 같은 모양)."""
        out = {}
        if l0_on:
            out["l0_cache"] = {"enabled": True, "hits": l0_stats["hits"], "puts": l0_stats["puts"],
                               "path": _l0_path()}
        if shared_on:
            out["shared_cache"] = {"enabled": True, "hits": shared_stats["hits"], "puts": shared_stats["puts"],
                                   "path": str(_sec.resolve_db_path()) if _sec else ""}
        return out

    results = dict(done)
    total = len(items)
    start = time.time()
    is_backoff = _backoff_enabled()
    fail_breaker_on = _fail_breaker_enabled()
    stop_evt = threading.Event()
    fail_streak = {"n": 0}
    same_fail_streak = {}
    _same_fail_limit = max(1, _int_env("STUDY_STAGE2_SAME_FAIL_LIMIT", 2))
    try:
        _fail_limit = max(1, int(os.getenv("STUDY_STAGE2_FAIL_LIMIT", "3")))
    except ValueError:
        _fail_limit = 3
    # 261228 폭주 차단(12-27 22시대 600여 회 연속 호출): 실행 1회 호출 상한·호출 간 쿨다운·회로 OPEN 즉시 중단.
    _max_calls = max(1, _int_env("STUDY_STAGE2_MAX_CALLS", 150))
    _cooldown = max(0.0, _float_env("STUDY_STAGE2_COOLDOWN_SEC", 2.0))
    budget = {"calls": 0, "last": 0.0, "why": ""}

    def _should_stop():
        return stop_evt.is_set() or _guard_tripped() or _circuit_blocked()

    def _same_fail_blocked(mkey, pkey):
        if not fail_breaker_on:
            return False
        with lock:
            return same_fail_streak.get((mkey, pkey), 0) >= _same_fail_limit

    def _reserve_call():
        """쿨다운 간격을 지키며 호출 예산 1개를 예약한다. 상한이면 False."""
        with lock:
            if budget["calls"] >= _max_calls:
                budget["why"] = "호출 상한"
                return False
            now = time.time()
            wait = max(0.0, budget["last"] + _cooldown - now)
            budget["last"] = now + wait
            budget["calls"] += 1
        if wait > 0:
            time.sleep(wait)
        return True

    def work(c):
        cid = c["concept_id"]
        prompt_text = build_prompt(c)   # L0: 해시 키와 LLM 입력이 같은 문자열을 쓰게 1회만 만든다
        pkey = _l0_key(prompt_text)
        mkey = os.getenv("STUDY_STAGE2_MODEL_KEY", "free_round_robin")
        if shared_on:
            shared_hit = _shared_cache_get(prompt_text, c)
            if shared_hit:
                with lock:
                    shared_stats["hits"] += 1
                return cid, {
                    "id": cid,
                    "title": c.get("title", ""),
                    "reasons": c.get("rewrite_reasons") or [],
                    "orig_len": len(c.get("body_md", "")),
                    "draft_text": shared_hit,
                    "model": "shared_explain_cache",
                    "shared_cache_hit": True,
                    "style_warnings": style_warnings(shared_hit, len(c.get("body_md", ""))),
                    "at": datetime.now().isoformat(timespec="seconds"),
                }
        if l0_on:
            hit_text = _l0_get(l0_cache, pkey)
            if hit_text:
                with lock:
                    l0_stats["hits"] += 1
                return cid, {
                    "id": cid,
                    "title": c.get("title", ""),
                    "reasons": c.get("rewrite_reasons") or [],
                    "orig_len": len(c.get("body_md", "")),
                    "draft_text": hit_text,
                    "model": "l0_cache",
                    "l0_cache_hit": True,
                    "style_warnings": style_warnings(hit_text, len(c.get("body_md", ""))),
                    "at": datetime.now().isoformat(timespec="seconds"),
                }
        _retry_v1 = _retry_enabled()   # 261230: too_short → max_tokens 1회 상향 · 단 1회 재시도
        _mt = 1400
        for attempt in range(3):
            if _same_fail_blocked(mkey, pkey):
                if not budget["why"]:
                    budget["why"] = "동일 모델·프롬프트 연속 실패"
                stop_evt.set()
                return cid, None
            if is_backoff and _should_stop():
                stop_evt.set()
                return cid, None
            if is_backoff and not _reserve_call():
                stop_evt.set()
                return cid, None
            if is_backoff and _should_stop():
                stop_evt.set()
                return cid, None
            try:
                # 261231 SLOT2-GHOST: 출력 레코드에만 적던 티켓을 LLM 호출 귀속에도 넘긴다. 롤백 STUDY_STAGE2_TICKET_ATTRIB_V1=0
                _s2_tid = None if os.getenv("STUDY_STAGE2_TICKET_ATTRIB_V1", "1").strip().lower() in ("0", "false", "off", "no") else "261225-STUDY-STAGE2-PARENT"
                txt = fh.free_round_robin(prompt_text, max_tokens=_mt, timeout=60,
                                          agent="study_stage2", ticket_id=_s2_tid)
            except Exception:
                txt = ""
            txt = clean_text(txt)
            if txt and len(txt) >= 60:
                if shared_on:
                    if _shared_cache_put(prompt_text, c, txt):
                        with lock:
                            shared_stats["puts"] += 1
                if l0_on:
                    if _l0_store(pkey, txt, {"model": "free_round_robin",
                                             "slice": sl, "item_id": cid}):
                        with lock:
                            l0_stats["puts"] += 1
                with lock:
                    same_fail_streak.pop((mkey, pkey), None)
                    if is_backoff:
                        fail_streak["n"] = 0
                return cid, {
                    "id": cid,
                    "title": c.get("title", ""),
                    "reasons": c.get("rewrite_reasons") or [],
                    "orig_len": len(c.get("body_md", "")),
                    "draft_text": txt,
                    "model": "free_round_robin",
                    **({"l0_cache_hit": False} if l0_on else {}),
                    **({"shared_cache_hit": False} if shared_on else {}),
                    "style_warnings": style_warnings(txt, len(c.get("body_md", ""))),
                    "at": datetime.now().isoformat(timespec="seconds"),
                }
            if fail_breaker_on:
                with lock:
                    _sf = same_fail_streak.get((mkey, pkey), 0) + 1
                    same_fail_streak[(mkey, pkey)] = _sf
                if _sf >= _same_fail_limit:
                    if not budget["why"]:
                        budget["why"] = "동일 모델·프롬프트 연속 실패"
                    stop_evt.set()
                    return cid, None
            if _retry_v1:
                # 261230 STUDY_STAGE2_RETRY_V1: too_short(60자 미만)은 같은 조건 반복 재호출 대신
                # max_tokens 1회 상향으로 딱 1회만 재시도한다. 여기서 또 짧으면 이 항목을 접는다.
                _fs = 0
                if is_backoff:
                    with lock:
                        fail_streak["n"] += 1
                        _fs = fail_streak["n"]
                if attempt == 0 and txt and (not is_backoff or (_fs < _fail_limit and not _should_stop())):
                    _mt = _retry_max_tokens(1400)
                    continue
                if is_backoff and (_fs >= _fail_limit or _should_stop()):
                    if not budget["why"]:
                        budget["why"] = "연속 실패/회로 열림/error_hash_stop"
                    stop_evt.set()
                return cid, None
            if fail_breaker_on and not txt:
                return cid, None
            if is_backoff:
                with lock:
                    fail_streak["n"] += 1
                    _fs = fail_streak["n"]
                if _fs >= _fail_limit or _should_stop():
                    if not budget["why"]:
                        budget["why"] = "연속 실패/회로 열림/error_hash_stop"
                    stop_evt.set()
                    return cid, None
                if _cooldown > 0:
                    time.sleep(min(30.0, _cooldown * (2 ** min(attempt, 3))))
                continue
            time.sleep(3)
        return cid, None

    todo = [c for c in items if c["concept_id"] not in results]
    print(f"[{sl}] total={total} done={len(results)} todo={len(todo)} "
          + (f"l0_cache=on entries={len(l0_cache)}" if l0_on else "l0_cache=off"), flush=True)

    stopped = False
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        futs = {ex.submit(work, c): c for c in todo}
        n = 0
        for fut in as_completed(futs):
            cid, rec = fut.result()
            n += 1
            if rec:
                with lock:
                    results[cid] = rec
            if (is_backoff or fail_breaker_on) and stop_evt.is_set() and not stopped:
                stopped = True
                for _f in futs:
                    _f.cancel()
            if stopped or n % 5 == 0 or n == len(todo):
                with lock:
                    atomic_write(statepath, results)
                    out_items = [results[c["concept_id"]] for c in items if c["concept_id"] in results]
                    atomic_write(outpath, {
                        "ticket": "261225-STUDY-STAGE2-PARENT",
                        "slice": sl,
                        "generated_at": datetime.now().isoformat(timespec="seconds"),
                        "live_untouched": True,
                        "count": len(out_items),
                        "expected": total,
                        "items": out_items,
                        **_l0_block(),
                    })
                print(f"[{sl}] {n}/{len(todo)} done={len(results)} elapsed={int(time.time()-start)}s", flush=True)
                if stopped:
                    print(f"[{sl}] STOPPED({budget['why'] or '연속 실패/error_hash_stop'}) calls={budget['calls']}/{_max_calls} — 남은 작업 중단(완료분 저장)", flush=True)
                    break
    if stopped:
        return

    out_items = [results[c["concept_id"]] for c in items if c["concept_id"] in results]
    atomic_write(outpath, {
        "ticket": "261225-STUDY-STAGE2-PARENT",
        "slice": sl,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "live_untouched": True,
        "count": len(out_items),
        "expected": total,
        "items": out_items,
        **_l0_block(),
    })
    print(f"[{sl}] FINAL count={len(out_items)}/{total} -> {outpath}", flush=True)


if __name__ == "__main__":
    main()
