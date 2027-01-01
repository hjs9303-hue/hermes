#!/usr/bin/env python3
"""shared_explain_cache.py — "90% 무토큰 + 10% 무료 LLM 해설 1회 캐시" 공용 엔진 (2026-12-28).

한 줄 요약
  같은 자료(source_text)로 해설을 두 번 만들지 않는다.
  · 해시 일치 캐시가 있으면 → LLM 0회(0원), source="cache_hit"
  · 처음 보는 자료이고 SHARED_EXPLAIN_LLM_V1=1 이면 → 무료 LLM(free_llm_helper) 1회 호출,
    성공하면 영구 SQLite 캐시에 저장 → source="llm_generated"
  · 스위치 OFF · LLM 실패 · 타임아웃이면 → 에러 없이 fallback_summary 반환
    → source="zero_token_fallback" (앱은 절대 멈추지 않는다)

저장소
  ~/.hermes/data/shared_explain_cache.db  (SQLite, WAL, 새 서버 0, 삭제 0)
  표 explain_cache  : 해시(source_sha256)별 해설 1건
  표 explain_events : 호출 기록 → 앱별 cache_hit / llm_generated / zero_token_fallback 통계

해시
  source_sha256 = sha256(source_text + "\\x1f" + style + "\\x1f" + prompt_hint)

쓰는 법 (6개 앱 공통 · 1줄 import)
  import sys; sys.path.insert(0, "/home/fred9303/.hermes/scripts")
  from shared_explain_cache import explain
  res = explain("reading", "money-psychology", 원문, 미리만든요약,
                style="easy_korean", prompt_hint="책 핵심 해설")
  text = res["text"]   # res["source"]: cache_hit | llm_generated | zero_token_fallback

CLI
  python3 ~/.hermes/scripts/shared_explain_cache.py --selftest
  python3 ~/.hermes/scripts/shared_explain_cache.py --stats [--json]
  python3 ~/.hermes/scripts/shared_explain_cache.py explain --app-id reading --item-id money-psychology \\
      --source-file /tmp/src.txt --fallback "미리 만든 요약" [--style easy_korean] [--prompt-hint "책 핵심 해설"] [--json]

롤백(1초)
  SHARED_EXPLAIN_LLM_V1=0        → LLM 호출 0, 전부 zero_token_fallback(무토큰)로 즉시 전환
  SHARED_EXPLAIN_CACHE_DB=<경로> → 다른 캐시 파일 사용(시험용)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import sqlite3
import sys
import tempfile
import threading
import time

SCHEMA_VERSION = "shared_explain_cache/v1"
LLM_FLAG = "SHARED_EXPLAIN_LLM_V1"
TICKET_ATTRIB_FLAG = "EXPLAIN_TICKET_ATTRIB_V1"   # 261231 SLOT2-GHOST: explain 호출 귀속(롤백=0)
TTL_GUARD_FLAG = "SHARED_EXPLAIN_TTL_GUARD_V1"    # 261231 NEON-WIRE: 원본 SHA/mtime 무효화 + age_min(롤백=0)
STALE_THRESHOLD_MIN = 60
DB_ENV = "SHARED_EXPLAIN_CACHE_DB"
DEFAULT_DB_PATH = pathlib.Path(os.path.expanduser("~/.hermes/data/shared_explain_cache.db"))
DEFAULT_STYLE = "easy_korean"
MAX_SOURCE_CHARS = 1800
MAX_HINT_CHARS = 300
MAX_LLM_TEXT_CHARS = 4000
MIN_LLM_TEXT_CHARS = 8
PREVIEW_CHARS = 160
AGENT_NAME = "shared_explain_cache"

_STYLE_GUIDE = {
    "easy_korean": "핵심 결론 1문장을 먼저, 이어서 쉬운 비유 1문장, 마지막에 한 줄 요약. 쉬운 한국어 존댓말(~해요).",
    "exam_explain": "왜 그런지(또는 왜 틀렸는지)를 초보자도 바로 이해하게 2~3문장으로 설명. 쉬운 한국어 존댓말(~해요).",
    "three_lines": "핵심만 쉬운 한글 3줄 이내로 요약. 각 줄은 짧게.",
    "plain_summary": "자료의 핵심을 쉬운 말로 2~3문장 요약. 과장과 추측 금지.",
}

_INIT_DONE: set[str] = set()
_INIT_LOCK = threading.Lock()

__all__ = [
    "SCHEMA_VERSION",
    "LLM_FLAG",
    "DB_ENV",
    "explain",
    "stats",
    "source_sha256",
    "build_prompt",
    "llm_enabled",
    "ttl_guard_enabled",
    "resolve_db_path",
    "run_selftest",
    "main",
]


# ───────────────────────── 기본 도우미 ─────────────────────────
def _d10_rules_on(domain) -> bool:
    """도메인별 0토큰 규칙 스위치. D10_RULES_<DOMAIN>=1 단독 ON, 미설정 시 기존 D10_RULES=1 호환."""
    val = os.environ.get("D10_RULES_" + str(domain).upper())
    if val is not None:
        return val.strip() == "1"
    return os.environ.get("D10_RULES") == "1"


def ticket_attrib_enabled() -> bool:
    """EXPLAIN_TICKET_ATTRIB_V1 기본 1(ON). 0/false/off/no 면 ticket_id 를 넘기지 않는다(롤백)."""
    return os.environ.get(TICKET_ATTRIB_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def llm_enabled() -> bool:
    """SHARED_EXPLAIN_LLM_V1 기본 1(ON). 0/false/off/no 면 LLM 0회(즉시 무토큰 폴백)."""
    return os.environ.get(LLM_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def ttl_guard_enabled() -> bool:
    """SHARED_EXPLAIN_TTL_GUARD_V1=0 또는 ENV=0 이면 기존 캐시 동작으로 즉시 롤백."""
    if os.environ.get("ENV", "").strip() == "0":
        return False
    return os.environ.get(TTL_GUARD_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _parse_iso_epoch(ts_str: str) -> float | None:
    if not ts_str:
        return None
    try:
        return float(time.mktime(time.strptime(str(ts_str).strip()[:19], "%Y-%m-%d %H:%M:%S")))
    except Exception:
        return None


def _compute_age_min(created_at: str, now_epoch: float | None = None) -> tuple[float | None, str]:
    """Decimal 정확도로 캐시 경과 분(age_min)과 신선도 라벨을 산출한다."""
    from decimal import Decimal, ROUND_HALF_UP
    c_ep = _parse_iso_epoch(created_at)
    if c_ep is None:
        return None, "[미확인]"
    now_v = time.time() if now_epoch is None else float(now_epoch)
    diff_s = max(Decimal("0"), Decimal(str(now_v)) - Decimal(str(c_ep)))
    age = (diff_s / Decimal("60")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    label = "FRESH" if age <= Decimal(str(STALE_THRESHOLD_MIN)) else "[과거 기준선 · 최신 로컬 미확인]"
    return float(age), label


def resolve_db_path(db_path=None) -> pathlib.Path:
    if db_path:
        return pathlib.Path(str(db_path)).expanduser()
    env = os.environ.get(DB_ENV, "").strip()
    if env:
        return pathlib.Path(env).expanduser()
    return DEFAULT_DB_PATH


def source_sha256(source_text: str, style: str = DEFAULT_STYLE, prompt_hint: str = "") -> str:
    """캐시 키 = sha256(source_text + 0x1f + style + 0x1f + prompt_hint)."""
    blob = "\x1f".join([str(source_text or ""), str(style or DEFAULT_STYLE), str(prompt_hint or "")])
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _now_iso() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _preview(text, n: int = PREVIEW_CHARS) -> str:
    return " ".join(str(text or "").split())[:n]


def _clean_llm_text(raw) -> str:
    return str(raw or "").strip()[:MAX_LLM_TEXT_CHARS]


def build_prompt(source_text: str, style: str = DEFAULT_STYLE, prompt_hint: str = "") -> str:
    """무료 LLM 1회 호출에 보낼 프롬프트(한국어 해설 · 자료 밖 추측 금지)."""
    sty = str(style or DEFAULT_STYLE)
    guide = _STYLE_GUIDE.get(sty, _STYLE_GUIDE[DEFAULT_STYLE])
    hint = str(prompt_hint or "").strip()[:MAX_HINT_CHARS]
    src = str(source_text or "").strip()[:MAX_SOURCE_CHARS]
    parts = [
        "아래 자료를 읽고 한국어 해설을 써 주세요.",
        "문체 지침: " + guide,
        "규칙: 자료에 없는 내용은 지어내지 말고, 마크다운 제목·코드블록 없이 평문으로만.",
    ]
    if hint:
        parts.append("추가 지침: " + hint)
    parts.append("자료:\n" + src)
    return "\n".join(parts)


# ───────────────────────── SQLite 캐시 (WAL · 서버 0 · 삭제 0) ─────────────────────────
_DDL_CACHE = """
CREATE TABLE IF NOT EXISTS explain_cache (
    source_sha256 TEXT PRIMARY KEY,
    app_id TEXT NOT NULL,
    item_id TEXT,
    style TEXT NOT NULL,
    prompt_hint TEXT,
    source_preview TEXT,
    explain_text TEXT NOT NULL,
    llm_attempts INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    last_hit_at TEXT,
    hit_count INTEGER NOT NULL DEFAULT 0
)
"""
_DDL_EVENTS = """
CREATE TABLE IF NOT EXISTS explain_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    app_id TEXT NOT NULL,
    item_id TEXT,
    source_sha256 TEXT NOT NULL,
    source TEXT NOT NULL,
    llm_called INTEGER NOT NULL DEFAULT 0,
    llm_ok INTEGER NOT NULL DEFAULT 0,
    detail TEXT
)
"""
_DDL_INDEX = "CREATE INDEX IF NOT EXISTS idx_explain_events_app ON explain_events(app_id, source)"


def _connect(db_file=None) -> sqlite3.Connection:
    p = resolve_db_path(db_file)
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=5.0)
    conn.execute("PRAGMA busy_timeout=5000")
    key = str(p.resolve())
    if key not in _INIT_DONE:
        with _INIT_LOCK:
            if key not in _INIT_DONE:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA synchronous=NORMAL")
                conn.execute(_DDL_CACHE)
                conn.execute(_DDL_EVENTS)
                conn.execute(_DDL_INDEX)
                conn.commit()
                _INIT_DONE.add(key)
    return conn


def _insert_event(conn, ts, app_id, item_id, digest, source, llm_called, llm_ok, detail) -> None:
    conn.execute(
        "INSERT INTO explain_events (ts, app_id, item_id, source_sha256, source, llm_called, llm_ok, detail)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (ts, app_id, item_id, digest, source, int(llm_called), int(llm_ok), str(detail or "")[:160]),
    )


def _record_event(conn, app_id, item_id, digest, source, llm_called, llm_ok, detail) -> None:
    """이벤트 1건 기록(실패해도 해설 반환을 막지 않는다)."""
    if conn is None:
        return
    try:
        with conn:
            _insert_event(conn, _now_iso(), app_id, item_id, digest, source, llm_called, llm_ok, detail)
    except Exception:
        pass


def _close(conn) -> None:
    try:
        if conn is not None:
            conn.close()
    except Exception:
        pass


# ───────────────────────── 무료 LLM 1회 호출 (기존 부품 재사용) ─────────────────────────
def _default_llm_call(prompt: str, timeout: int = 30, max_tokens: int = 450,
                      ticket_id: str | None = None) -> str:
    """기존 공용 부품 free_llm_helper.free_round_robin 으로 무료 경로만 1회 호출."""
    here = str(pathlib.Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    import free_llm_helper  # 지연 import — 실패해도 explain() 이 폴백으로 받는다
    rr = getattr(free_llm_helper, "free_round_robin", None)
    if callable(rr):
        _kw = {"ticket_id": ticket_id} if (ticket_id and ticket_attrib_enabled()) else {}
        return str(rr(prompt, max_tokens=max_tokens, timeout=timeout, agent=AGENT_NAME, **_kw) or "")
    return str(free_llm_helper.summarize_3lines(prompt) or "")


# ───────────────────────── 핵심 API ─────────────────────────
def _fallback(base: dict, fallback_text: str, reason: str, llm_called: bool) -> dict:
    out = dict(base)
    out["source"] = "zero_token_fallback"
    out["text"] = fallback_text
    out["reason"] = reason
    out["llm_called"] = bool(llm_called)
    out["saved_llm_call"] = False
    return out


def explain(app_id: str, item_id: str, source_text: str, fallback_summary: str = "",
            style: str = DEFAULT_STYLE, prompt_hint: str = "", *,
            db_path=None, llm_fn=None, timeout: int = 30, max_tokens: int = 450,
            ticket_id: str | None = None, source_path=None,
            source_mtime_ns: int | None = None, max_age_min: float | None = None) -> dict:
    """자료 1건의 해설을 캐시 히트(0원) 또는 무료 LLM 1회로 돌려준다.

    반환 dict: ok, app_id, item_id, style, source_sha256,
               source (cache_hit|llm_generated|zero_token_fallback),
               text, llm_called, saved_llm_call, (reason)
    절대 예외를 밖으로 던지지 않는다.
    """
    app = str(app_id or "unknown").strip() or "unknown"
    itm = str(item_id if item_id is not None else "")
    src = "" if source_text is None else str(source_text)
    fb = "" if fallback_summary is None else str(fallback_summary)
    sty = str(style or DEFAULT_STYLE)
    hint = str(prompt_hint or "")
    digest = source_sha256(src, sty, hint)
    base = {
        "ok": True,
        "schema": SCHEMA_VERSION,
        "app_id": app,
        "item_id": itm,
        "style": sty,
        "source_sha256": digest,
        "source": "",
        "text": "",
        "llm_called": False,
        "saved_llm_call": False,
    }

    # 1) 캐시 조회 — 해시 일치 + 원본 SHA/mtime 변화 자동 무효화(delete=0) + age_min 표기
    _guard_on = ttl_guard_enabled()
    _live_mtime_ns = source_mtime_ns
    _src_sha_changed = False
    if _guard_on and source_path:
        try:
            _sp = pathlib.Path(str(source_path)).expanduser()
            if _sp.is_file():
                if _live_mtime_ns is None:
                    _live_mtime_ns = _sp.stat().st_mtime_ns
                _live_text = _sp.read_text(encoding="utf-8", errors="replace")
                if _live_text != src:
                    src = _live_text
                    digest = source_sha256(src, sty, hint)
                    base["source_sha256"] = digest
                    _src_sha_changed = True
        except Exception:
            pass

    conn = None
    row = None
    try:
        conn = _connect(db_path)
        row = conn.execute(
            "SELECT explain_text, hit_count, created_at FROM explain_cache WHERE source_sha256=?", (digest,)
        ).fetchone()
    except Exception:
        row = None

    _invalidated_reason = ""
    _age_min = None
    _freshness = "[미확인]"
    if row and str(row[0] or "").strip():
        cached_text = str(row[0])
        prev_hits = int(row[1] or 0)
        created_at = str(row[2] or "")
        if _guard_on:
            _age_min, _freshness = _compute_age_min(created_at)
            c_ep = _parse_iso_epoch(created_at)
            if _src_sha_changed:
                _invalidated_reason = "source_sha_changed"
            elif _live_mtime_ns is not None and c_ep is not None and (_live_mtime_ns / 1e9) > (c_ep + 1.0):
                _invalidated_reason = "source_mtime_changed"
            elif max_age_min is not None and _age_min is not None and _age_min > float(max_age_min):
                _invalidated_reason = "ttl_expired"
        if not _invalidated_reason:
            try:
                with conn:
                    conn.execute(
                        "UPDATE explain_cache SET hit_count=hit_count+1, last_hit_at=? WHERE source_sha256=?",
                        (_now_iso(), digest),
                    )
                    _insert_event(conn, _now_iso(), app, itm, digest, "cache_hit", 0, 1, "hash_match")
            except Exception:
                pass
            _close(conn)
            hit_out = {
                "source": "cache_hit",
                "text": cached_text,
                "llm_called": False,
                "saved_llm_call": True,
                "hit_count": prev_hits + 1,
            }
            if _guard_on:
                hit_out["age_min"] = _age_min
                hit_out["freshness"] = _freshness
                hit_out["created_at"] = created_at
            base.update(hit_out)
            return base
        _record_event(conn, app, itm, digest, "cache_invalidated", 0, 0, _invalidated_reason)

    # 2) 미스 — 스위치 OFF 면 즉시 무토큰 폴백
    if not llm_enabled():
        _record_event(conn, app, itm, digest, "zero_token_fallback", 0, 0, "switch_off")
        _close(conn)
        return _fallback(base, fb, "switch_off", llm_called=False)

    if not src.strip():
        _record_event(conn, app, itm, digest, "zero_token_fallback", 0, 0, "empty_source")
        _close(conn)
        return _fallback(base, fb, "empty_source", llm_called=False)

    if _d10_rules_on("CACHE") and fb.strip() and fb.strip() in src and not hint:
        _record_event(conn, app, itm, digest, "zero_token_fallback", 0, 0, "source_excerpt")
        _close(conn)
        return _fallback(base, fb, "source_excerpt", llm_called=False)

    # 261231-680 p04 실배선: 짧은 원문은 폴백, 긴 원문은 압축해 LLM 입력 절감.
    # PREFILTER_EXPLAIN_CACHE_V1=0 이면 passthrough -> 기존 경로.
    _p04_src = src
    try:
        _zt = str(pathlib.Path(__file__).resolve().parent / "neon_live_c")
        if _zt not in sys.path:
            sys.path.insert(0, _zt)
        from pre_filter_hooks.p04_explain_cache_prefilter import prefilter_explain_request
        _pre = prefilter_explain_request(src, fb, style=sty, prompt_hint=hint)
        if _pre.get("action") in ("zero_token", "cache_hit") and str(_pre.get("text") or "").strip():
            _record_event(conn, app, itm, digest, "zero_token_fallback", 0, 0, "p04_" + str(_pre.get("reason") or _pre.get("action")))
            _close(conn)
            return _fallback(base, str(_pre["text"]), "p04_" + str(_pre.get("reason") or "zero_token"), llm_called=False)
        if _pre.get("action") == "call_llm" and str(_pre.get("source_text") or "").strip():
            _p04_src = str(_pre["source_text"])
    except Exception:
        _p04_src = src

    # 3) 무료 LLM 딱 1회 호출
    prompt = build_prompt(_p04_src, sty, hint)
    try:
        if callable(llm_fn):
            raw = llm_fn(prompt)
        else:
            # 261231 SLOT2-GHOST: 호출자 티켓이 없으면 결정적 job ref(explain.<app>.<digest16>)로 귀속. 롤백 EXPLAIN_TICKET_ATTRIB_V1=0
            _tid = None
            if ticket_attrib_enabled():
                _app_key = "".join(ch for ch in app if ch.isascii() and (ch.isalnum() or ch in "._-")) or "app"
                _tid = ticket_id or ("explain.%s.%s" % (_app_key[:32], digest[:16]))
            raw = _default_llm_call(prompt, timeout=timeout, max_tokens=max_tokens, ticket_id=_tid)
        text = _clean_llm_text(raw)
    except Exception as exc:
        reason = "llm_exception:" + type(exc).__name__
        _record_event(conn, app, itm, digest, "zero_token_fallback", 1, 0, reason)
        _close(conn)
        return _fallback(base, fb, reason, llm_called=True)

    if len(text) < MIN_LLM_TEXT_CHARS:
        reason = "llm_empty_or_short"
        _record_event(conn, app, itm, digest, "zero_token_fallback", 1, 0, reason)
        _close(conn)
        return _fallback(base, fb, reason, llm_called=True)

    # 4) 성공 — 영구 캐시 저장 + 기록
    if conn is not None:
        try:
            now = _now_iso()
            with conn:
                conn.execute(
                    "INSERT INTO explain_cache (source_sha256, app_id, item_id, style, prompt_hint,"
                    " source_preview, explain_text, llm_attempts, created_at, last_hit_at, hit_count)"
                    " VALUES (?,?,?,?,?,?,?,1,?,NULL,0)"
                    " ON CONFLICT(source_sha256) DO UPDATE SET"
                    " app_id=excluded.app_id, item_id=excluded.item_id, style=excluded.style,"
                    " prompt_hint=excluded.prompt_hint, source_preview=excluded.source_preview,"
                    " explain_text=excluded.explain_text, created_at=excluded.created_at,"
                    " llm_attempts=explain_cache.llm_attempts+1",
                    (digest, app, itm, sty, hint[:MAX_HINT_CHARS], _preview(src), text, now),
                )
                _insert_event(conn, now, app, itm, digest, "llm_generated", 1, 1, "llm_ok")
        except Exception:
            pass
    _close(conn)
    gen_out = {
        "source": "llm_generated",
        "text": text,
        "llm_called": True,
        "saved_llm_call": False,
    }
    if _guard_on:
        gen_out["age_min"] = 0.0
        gen_out["freshness"] = "FRESH"
        if _invalidated_reason:
            gen_out["invalidated_reason"] = _invalidated_reason
    base.update(gen_out)
    return base


# ───────────────────────── 통계 ─────────────────────────
def _empty_app_stats() -> dict:
    return {
        "cache_hit": 0,
        "llm_generated": 0,
        "zero_token_fallback": 0,
        "saved_llm_calls": 0,
        "avoided_llm_calls": 0,
        "llm_calls_attempted": 0,
        "total_calls": 0,
        "entries": 0,
    }


def stats(app_id: str | None = None, *, db_path=None) -> dict:
    """앱별 cache_hit · llm_generated · zero_token_fallback · 절감 호출 수 반환."""
    p = resolve_db_path(db_path)
    out = {
        "ok": True,
        "schema": SCHEMA_VERSION,
        "db_path": str(p),
        "db_exists": p.exists(),
        "llm_switch_on": llm_enabled(),
        "entries": 0,
        "apps": {},
        "totals": _empty_app_stats(),
    }
    if not p.exists():
        return out
    conn = None
    try:
        conn = _connect(p)
        where = " WHERE app_id=?" if app_id else ""
        args = (str(app_id),) if app_id else ()
        rows = conn.execute(
            "SELECT app_id, source, COUNT(*), COALESCE(SUM(llm_called),0) FROM explain_events"
            + where + " GROUP BY app_id, source",
            args,
        ).fetchall()
        for app, source, cnt, llm_called in rows:
            a = out["apps"].setdefault(str(app), _empty_app_stats())
            if source in ("cache_hit", "llm_generated", "zero_token_fallback"):
                a[source] += int(cnt)
            a["llm_calls_attempted"] += int(llm_called or 0)
            a["total_calls"] += int(cnt)
        erows = conn.execute(
            "SELECT app_id, COUNT(*) FROM explain_cache" + where + " GROUP BY app_id", args
        ).fetchall()
        for app, cnt in erows:
            out["apps"].setdefault(str(app), _empty_app_stats())["entries"] = int(cnt)
            out["entries"] += int(cnt)
        tot = _empty_app_stats()
        for a in out["apps"].values():
            a["saved_llm_calls"] = a["cache_hit"]
            a["avoided_llm_calls"] = a["cache_hit"] + a["zero_token_fallback"]
            for k in tot:
                tot[k] += int(a.get(k) or 0)
        out["totals"] = tot
    except Exception as exc:
        out["ok"] = False
        out["error"] = type(exc).__name__
    finally:
        _close(conn)
    return out


# ───────────────────────── 자체시험 ─────────────────────────
def run_selftest() -> tuple[int, int, list[str]]:
    """임시 DB 로 6개 시나리오 검증(실제 LLM 호출 0 · 모의 함수 사용)."""
    lines: list[str] = []
    passed = 0
    total = 0

    def check(name: str, ok: bool, detail: str = "") -> None:
        nonlocal passed, total
        total += 1
        if ok:
            passed += 1
            lines.append("PASS %d. %s%s" % (total, name, (" — " + detail) if detail else ""))
        else:
            lines.append("FAIL %d. %s%s" % (total, name, (" — " + detail) if detail else ""))

    tmpdir = tempfile.mkdtemp(prefix="shared_explain_selftest_")
    db = os.path.join(tmpdir, "selftest.db")
    calls = {"n": 0}

    def fake_llm(prompt: str) -> str:
        calls["n"] += 1
        return "가짜 해설 %d번입니다. 핵심 결론부터 말하면 캐시가 일했습니다." % calls["n"]

    def fake_exc(prompt: str) -> str:
        raise RuntimeError("boom")

    def fake_empty(prompt: str) -> str:
        calls["n"] += 1
        return "   "

    old_flag = os.environ.get(LLM_FLAG)
    try:
        os.environ[LLM_FLAG] = "1"
        # ① 첫 호출 → llm_generated (LLM 1회)
        r1 = explain("selftest_a", "item-1", "본문 가", "폴백 가", style="easy_korean",
                     prompt_hint="t1", db_path=db, llm_fn=fake_llm)
        check("첫 호출 llm_generated · LLM 1회", r1["source"] == "llm_generated" and calls["n"] == 1
              and r1["llm_called"] is True, "source=%s calls=%d" % (r1["source"], calls["n"]))

        # ② 같은 입력 두 번째 → cache_hit (LLM 0회)
        r2 = explain("selftest_a", "item-1", "본문 가", "폴백 가", style="easy_korean",
                     prompt_hint="t1", db_path=db, llm_fn=fake_llm)
        check("두 번째 동일 입력 cache_hit · LLM 0회", r2["source"] == "cache_hit"
              and calls["n"] == 1 and r2["text"] == r1["text"] and r2["llm_called"] is False,
              "source=%s calls=%d" % (r2["source"], calls["n"]))

        # ③ source_text 1글자 변경 → 새 해시 · 재실행
        r3 = explain("selftest_a", "item-1", "본문 나", "폴백 나", style="easy_korean",
                     prompt_hint="t1", db_path=db, llm_fn=fake_llm)
        check("source_text 1글자 변경 시 새 해시·재실행", r3["source"] == "llm_generated"
              and calls["n"] == 2 and r3["source_sha256"] != r1["source_sha256"],
              "sha_diff=%s calls=%d" % (r3["source_sha256"] != r1["source_sha256"], calls["n"]))

        # ④ SHARED_EXPLAIN_LLM_V1=0 → 즉시 zero_token_fallback (LLM 0회)
        os.environ[LLM_FLAG] = "0"
        r4 = explain("selftest_a", "item-2", "본문 다", "무토큰 폴백 다", style="easy_korean",
                     prompt_hint="t2", db_path=db, llm_fn=fake_llm)
        check("SHARED_EXPLAIN_LLM_V1=0 → zero_token_fallback · LLM 0회",
              r4["source"] == "zero_token_fallback" and r4["text"] == "무토큰 폴백 다"
              and r4["llm_called"] is False and calls["n"] == 2,
              "source=%s text_ok=%s" % (r4["source"], r4["text"] == "무토큰 폴백 다"))
        os.environ[LLM_FLAG] = "1"

        # ⑤ LLM 예외에도 에러 없이 무토큰 폴백 (빈 응답 포함)
        r5 = explain("selftest_a", "item-3", "본문 라", "폴백 라", db_path=db, llm_fn=fake_exc)
        r5b = explain("selftest_a", "item-4", "본문 마", "폴백 마", db_path=db, llm_fn=fake_empty)
        check("LLM 예외·빈 응답에도 무토큰 폴백",
              r5["source"] == "zero_token_fallback" and r5["text"] == "폴백 라"
              and r5b["source"] == "zero_token_fallback" and r5b["text"] == "폴백 마"
              and r5["llm_called"] is True,
              "exc=%s empty=%s" % (r5["source"], r5b["source"]))

        # ⑥ 앱별 통계 (다른 앱은 따로 집계)
        r6 = explain("selftest_b", "b-1", "본문 비", "폴백 비", db_path=db, llm_fn=fake_llm)
        st = stats(db_path=db)
        a = st["apps"].get("selftest_a", {})
        b = st["apps"].get("selftest_b", {})
        check("앱별 stats() 집계",
              st["ok"] is True
              and a.get("cache_hit") == 1 and a.get("llm_generated") == 2
              and a.get("zero_token_fallback") == 3 and a.get("saved_llm_calls") == 1
              and b.get("llm_generated") == 1 and b.get("cache_hit") == 0
              and st["totals"].get("saved_llm_calls") == 1,
              "A=%s B=%s total_saved=%s" % (
                  {k: a.get(k) for k in ("cache_hit", "llm_generated", "zero_token_fallback", "saved_llm_calls")},
                  {k: b.get(k) for k in ("cache_hit", "llm_generated")},
                  st["totals"].get("saved_llm_calls")))

        # ⑦ 캐시 저장 건수 = 서로 다른 해시 2개(selftest_a) + 1개(selftest_b) − 실패분 0 = 3
        check("영구 캐시 저장 건수 3건(실패·폴백은 저장 안 함)",
              st.get("entries") == 3 and st.get("db_exists") is True,
              "entries=%s db=%s" % (st.get("entries"), st.get("db_exists")))

        # ⑧ 새 연결에서도 캐시 유지(재조회)
        _INIT_DONE.discard(str(pathlib.Path(db).resolve()))
        calls_before = calls["n"]
        r8 = explain("selftest_a", "item-1", "본문 가", "폴백 가", style="easy_korean",
                     prompt_hint="t1", db_path=db, llm_fn=fake_llm)
        check("재연결 후에도 cache_hit 유지", r8["source"] == "cache_hit"
              and calls["n"] == calls_before and r8["text"] == r1["text"],
              "source=%s calls=%d→%d" % (r8["source"], calls_before, calls["n"]))
    finally:
        if old_flag is None:
            os.environ.pop(LLM_FLAG, None)
        else:
            os.environ[LLM_FLAG] = old_flag
    return passed, total, lines


# ───────────────────────── CLI ─────────────────────────
def _print_stats(st: dict) -> None:
    state = "ON" if st.get("llm_switch_on") else "OFF(무토큰 폴백)"
    print("[shared_explain_cache] %s · LLM스위치=%s · 저장된 해설 %d건"
          % (st.get("db_path"), state, int(st.get("entries") or 0)))
    apps = st.get("apps") or {}
    if not apps:
        print("  (기록 없음)")
    for app in sorted(apps):
        a = apps[app]
        print("  %-16s cache_hit %d · llm_generated %d · zero_token_fallback %d · 절감 %d · LLM호출 %d"
              % (app, a.get("cache_hit", 0), a.get("llm_generated", 0), a.get("zero_token_fallback", 0),
                 a.get("saved_llm_calls", 0), a.get("llm_calls_attempted", 0)))
    t = st.get("totals") or {}
    print("  %-16s cache_hit %d · llm_generated %d · zero_token_fallback %d · 절감 %d · LLM호출 %d"
          % ("합계", t.get("cache_hit", 0), t.get("llm_generated", 0), t.get("zero_token_fallback", 0),
             t.get("saved_llm_calls", 0), t.get("llm_calls_attempted", 0)))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="90% 무토큰 + 10% 무료 LLM 해설 1회 캐시 공용 엔진")
    ap.add_argument("--selftest", action="store_true", help="자체시험(임시 DB · 실제 LLM 0회)")
    ap.add_argument("--stats", action="store_true", help="앱별 캐시·절감 통계")
    ap.add_argument("--json", action="store_true", help="JSON 출력")
    ap.add_argument("--db", default=None, help="캐시 DB 경로(기본 ~/.hermes/data/shared_explain_cache.db)")
    ap.add_argument("--app-id", default=None, help="--stats 앱 필터")
    sub = ap.add_subparsers(dest="cmd")
    pe = sub.add_parser("explain", help="자료 1건 해설(캐시 히트 0원 / 미스 시 무료 LLM 1회)")
    pe.add_argument("--app-id", required=True)
    pe.add_argument("--item-id", default="")
    pe.add_argument("--source-file", default="")
    pe.add_argument("--source-text", default="")
    pe.add_argument("--fallback", default="")
    pe.add_argument("--style", default=DEFAULT_STYLE)
    pe.add_argument("--prompt-hint", default="")
    pe.add_argument("--timeout", type=int, default=30)
    pe.add_argument("--max-tokens", type=int, default=450)
    pe.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    if a.selftest:
        passed, total, lines = run_selftest()
        for ln in lines:
            print(ln)
        print("SELFTEST %d/%d %s" % (passed, total, "PASS" if passed == total else "FAIL"))
        return 0 if passed == total else 1

    if a.stats:
        st = stats(a.app_id, db_path=a.db)
        if a.json:
            print(json.dumps(st, ensure_ascii=False, indent=1))
        else:
            _print_stats(st)
        return 0 if st.get("ok") else 1

    if a.cmd == "explain":
        src = a.source_text
        if a.source_file:
            if a.source_file == "-":
                src = sys.stdin.read()
            else:
                src = pathlib.Path(a.source_file).expanduser().read_text(encoding="utf-8", errors="replace")
        res = explain(a.app_id, a.item_id, src, a.fallback, style=a.style,
                      prompt_hint=a.prompt_hint, db_path=a.db,
                      timeout=a.timeout, max_tokens=a.max_tokens)
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=1))
        else:
            print("source: %s" % res["source"])
            print("source_sha256: %s" % res["source_sha256"])
            print("llm_called: %s" % res["llm_called"])
            print("text:\n%s" % res["text"])
        return 0

    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
