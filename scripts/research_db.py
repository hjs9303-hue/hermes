#!/usr/bin/env python3
"""조사 기록 저장소 — 사실 카드 결과를 모아 중복 조사를 막고 재사용한다.

표 3개: subject / observation / request (티켓 261215-46 본문 그대로).
- 비밀값·개인정보는 적재하지 않는다(경로·주소·사실만, 비밀 모양이면 버린다).
- 삭제 기능은 두지 않는다. 기록은 남긴다.
- 새 타이머 없음: hermes-reconcile.service 의 ExecStartPost 에서 backfill 을 돈다(멱등).

사용:
  research_db.py init|backfill|stats|report|unresolved
  research_db.py recent <대상 키> [--days 7]   # 같은 대상 최근 확인 기록(중복 조사 차단)
  research_db.py history <대상 키>             # 파일 이력(시점별 관측)
  research_db.py request <대상 키> --by <이름> # 조사 요청 남기기(미해결)
"""
import argparse
import copy
import datetime
import json
import os
import pathlib
import re
import sqlite3
import sys
import time

_DEFAULT_DB = pathlib.Path.home() / ".hermes/data/research.db"
_SHARED_DB = pathlib.Path("/home/fred9303/.hermes/data/research.db")
DB_PATH = pathlib.Path(os.environ.get(
    "RESEARCH_DB_PATH",
    str(_SHARED_DB if (not _DEFAULT_DB.exists() and _SHARED_DB.exists()) else _DEFAULT_DB)))
SHARE_ROOT = pathlib.Path(os.environ.get(
    "HERMES_SHARE_ROOT", "/mnt/nas_10tb/hermes/04_에이전트_협업/공유"))
Q = SHARE_ROOT / "백로그_큐"
# ---------- 261228 슬롯4: 5지도 01(조사지도) 얇은 연결 · 롤백 MAP5_PACK_V1=0 ----------
# 부품(zr_modules.five_maps_guard.map1_research_lookup)을 읽기 전용 조회 입구에만 얇게 건다.
#  - 금지경로(/mnt/nas_10tb/인우/)·DDL/쓰기 키워드 질의 → BLOCKED(조회 결과 0, usage/score 기록 0)
#  - 레코드 경로가 금지경로이거나 scope(health_local) 권한이 다르면 그 레코드만 뺀다.
#  - MAP5_PACK_V1=0 또는 부품 import 실패 → None → 종전 동작 그대로(fallback).
_MAP1_ENV = "MAP5_PACK_V1"


def _map1_guard():
    """five_maps_guard 부품 지연 import. 롤백/실패 → None(기존 동작 유지)."""
    if str(os.environ.get(_MAP1_ENV, "1")).strip() == "0":
        return None
    try:
        from zr_modules import five_maps_guard as _g
        return _g
    except Exception:
        try:
            _sd = str(pathlib.Path(__file__).resolve().parent)
            if _sd not in sys.path:
                sys.path.insert(0, _sd)
            from zr_modules import five_maps_guard as _g2
            return _g2
        except Exception:
            return None


def _map1_lookup_blocked(query_text):
    """읽기 전 조회 질의 가드. BLOCKED 면 map1 결과 dict, 통과면 None(부품 없음/롤백도 None)."""
    g = _map1_guard()
    if g is None:
        return None
    try:
        r = g.map1_research_lookup(query_text or "", [])
    except Exception:
        return None
    return r if str(r.get("status") or "") == "BLOCKED" else None


def _map1_record_allowed(rec, requester_scope="general"):
    """조회 레코드 1건의 경로·권한을 부품 map1_research_lookup 으로 판정. 부품 없음/롤백 → True."""
    g = _map1_guard()
    if g is None:
        return True
    try:
        q = str((rec or {}).get("path") or (rec or {}).get("id") or "")
        r = g.map1_research_lookup(q, [dict(rec or {})], requester_scope=requester_scope)
        if str(r.get("status") or "") == "BLOCKED":
            return False
        return bool(r.get("items"))
    except Exception:
        return True


_UNIFIED_INDEX_MARKER = "<!-- AUTO-UNIFIED-INDEX-START -->"
_KO_STOPWORDS = {
    "티켓", "완료", "확인", "작업", "선작업", "진행", "기록", "증거", "결과",
    "방법", "수정", "정리", "개선", "조사", "조사지도", "참조", "해당", "없음",
    "신규", "다시", "원인", "과정", "실패", "모양", "자리", "다섯", "하나라도",
    "파일", "폴더", "현재", "건수", "실제로", "감독관", "자동", "보강", "지원팀",
    "사전", "메모", "비서", "가이드", "참고", "유사", "적용", "통합", "실행",
    "상태", "내용", "항목", "문서", "경로", "남기세요", "합니다", "입니다",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS subject(
  id INTEGER PRIMARY KEY,
  kind TEXT NOT NULL CHECK(kind IN ('file','url','service','host')),
  key TEXT NOT NULL,
  first_seen TEXT NOT NULL,
  last_seen TEXT NOT NULL,
  UNIQUE(kind, key));
CREATE TABLE IF NOT EXISTS observation(
  id INTEGER PRIMARY KEY,
  subject_id INTEGER NOT NULL REFERENCES subject(id),
  ticket_id TEXT,
  agent TEXT,
  ts TEXT NOT NULL,
  claim TEXT NOT NULL,
  verdict TEXT NOT NULL CHECK(verdict IN ('confirmed','unconfirmed')),
  method TEXT,
  evidence_path TEXT,
  repeats INTEGER NOT NULL DEFAULT 0,
  UNIQUE(subject_id, ticket_id, ts, claim));
CREATE TABLE IF NOT EXISTS request(
  id INTEGER PRIMARY KEY,
  subject_key TEXT NOT NULL,
  asked_by TEXT,
  ts TEXT NOT NULL,
  ticket_id TEXT,
  answered INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_obs_subject_ts ON observation(subject_id, ts);
CREATE INDEX IF NOT EXISTS idx_obs_ticket ON observation(ticket_id);  -- 261227-365 T53: has_completion_record 풀스캔→SEARCH (롤백: DROP INDEX idx_obs_ticket)
CREATE INDEX IF NOT EXISTS idx_req_answered ON request(answered, ts);
CREATE TABLE IF NOT EXISTS usage(
  id INTEGER PRIMARY KEY,
  path TEXT NOT NULL,
  subject_key TEXT,
  outcome TEXT NOT NULL,
  ticket_id TEXT,
  ts TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_usage_ts ON usage(ts);
CREATE INDEX IF NOT EXISTS idx_usage_key_outcome ON usage(subject_key, outcome);
CREATE VIEW IF NOT EXISTS survey_records AS
SELECT
  o.id AS id,
  s.key AS topic,
  s.kind AS kind,
  COALESCE(NULLIF(o.evidence_path, ''), s.key) AS source_url,
  o.claim AS facts_3lines,
  COALESCE(o.agent, 'unknown') AS researcher,
  o.ts AS recorded_at,
  o.ticket_id AS ticket_id,
  CASE WHEN EXISTS (
    SELECT 1 FROM usage u
    WHERE u.subject_key = s.key AND u.outcome IN ('cited', 'dup_blocked')
  ) THEN 1 ELSE 0 END AS cited,
  (
    SELECT GROUP_CONCAT(DISTINCT u.ticket_id) FROM usage u
    WHERE u.subject_key = s.key
      AND u.outcome IN ('cited', 'dup_blocked')
      AND u.ticket_id IS NOT NULL
  ) AS cited_tickets,
  CASE WHEN o.verdict = 'unconfirmed'
    OR o.ts < datetime('now', '-7 days', 'localtime')
    THEN 1 ELSE 0 END AS is_stale,
  CASE WHEN NOT EXISTS (
    SELECT 1 FROM usage u
    WHERE u.subject_key = s.key AND u.outcome IN ('cited', 'dup_blocked')
  ) THEN 1 ELSE 0 END AS keyword_cleanup_target,
  CASE
    WHEN lower(s.key || ' ' || COALESCE(o.evidence_path, '') || ' ' || o.claim) LIKE '%운전직%'
      OR lower(s.key || ' ' || COALESCE(o.evidence_path, '') || ' ' || o.claim) LIKE '%공부%' THEN '공부방'
    WHEN lower(s.key || ' ' || COALESCE(o.evidence_path, '') || ' ' || o.claim) LIKE '%투자%'
      OR lower(s.key || ' ' || COALESCE(o.evidence_path, '') || ' ' || o.claim) LIKE '%라오어%' THEN '투자'
    WHEN lower(s.key || ' ' || COALESCE(o.evidence_path, '') || ' ' || o.claim) LIKE '%교번%'
      OR lower(s.key || ' ' || COALESCE(o.evidence_path, '') || ' ' || o.claim) LIKE '%shift%' THEN '교번앱'
    WHEN lower(s.key || ' ' || COALESCE(o.evidence_path, '') || ' ' || o.claim) LIKE '%생활%'
      OR lower(s.key || ' ' || COALESCE(o.evidence_path, '') || ' ' || o.claim) LIKE '%yuju%' THEN '생활앱'
    WHEN lower(s.key || ' ' || COALESCE(o.evidence_path, '') || ' ' || o.claim) LIKE '%뮤직%'
      OR lower(s.key || ' ' || COALESCE(o.evidence_path, '') || ' ' || o.claim) LIKE '%music%' THEN '뮤직앱'
    WHEN lower(s.key || ' ' || COALESCE(o.evidence_path, '') || ' ' || o.claim) LIKE '%뉴스%'
      OR lower(s.key || ' ' || COALESCE(o.evidence_path, '') || ' ' || o.claim) LIKE '%news%' THEN '뉴스앱'
    WHEN lower(s.key || ' ' || COALESCE(o.evidence_path, '') || ' ' || o.claim) LIKE '%조사지도%'
      OR lower(s.key || ' ' || COALESCE(o.evidence_path, '') || ' ' || o.claim) LIKE '%queue%'
      OR lower(s.key || ' ' || COALESCE(o.evidence_path, '') || ' ' || o.claim) LIKE '%hermes%' THEN '협업관제/인프라'
    ELSE '기타'
  END AS project
FROM observation o
JOIN subject s ON s.id = o.subject_id;
"""


# 비밀 모양이면 적재 거부 (값 자체를 저장하지 않기 위한 문지기)
SECRET_RE = re.compile(
    r"(api[_-]?key|access[_-]?token|secret|password|passwd|bearer\s|"
    r"private[_-]?key|-----BEGIN|sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{16,})", re.I)
# 열지 않기로 한 개인 폴더는 대상·증거 어디에도 넣지 않는다
PRIVATE_SEG = "인우/"


def _clean(text):
    """비밀 모양·개인 폴더가 섞인 문자열이면 None(적재 거부)."""
    if text is None:
        return None
    t = str(text).strip()
    if not t or SECRET_RE.search(t) or PRIVATE_SEG in t:
        return None
    return t[:500]


def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# 261227-365 (142 · 92 · T53) 동일 스냅샷 정본 조회 캐시 + EXPLAIN QUERY PLAN 경고
#   · 키 = 함수 이름 + 인자, 유효 조건 = 같은 DB 스냅샷(파일·WAL mtime/size +
#     PRAGMA data_version·schema_version + 이 연결의 total_changes) + TTL(기본 60초).
#   · 롤백: DATA_CORE_CACHE_V1=0 → 캐시를 쓰지 않고 예전과 100% 같게 돈다.
#   · 조정: DATA_CORE_CACHE_TTL(초, 기본 60) · DATA_CORE_CACHE_MAX(항목, 기본 512)
# ---------------------------------------------------------------------------
_QUERY_CACHE = {}
_CACHE_STATS = {"hit": 0, "miss": 0, "evict": 0, "expired": 0, "evicted_full": 0}
_MISS = object()


def _cache_enabled():
    return os.environ.get("DATA_CORE_CACHE_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _cache_ttl():
    try:
        return max(0.0, float(os.environ.get("DATA_CORE_CACHE_TTL", "60")))
    except (TypeError, ValueError):
        return 60.0


def _cache_max():
    try:
        return max(16, int(os.environ.get("DATA_CORE_CACHE_MAX", "512")))
    except (TypeError, ValueError):
        return 512


def _db_snapshot_token(con):
    """같은 스냅샷인지 가리는 지문 — DB 파일·WAL 통계 + data_version/schema_version + 이 연결의 변경 수."""
    try:
        main = ""
        try:
            for r in con.execute("PRAGMA database_list").fetchall():
                if str(r[1]) == "main":
                    main = str(r[2] or "")
                    break
        except sqlite3.Error:
            main = ""
        dv = con.execute("PRAGMA data_version").fetchone()[0]
        sv = con.execute("PRAGMA schema_version").fetchone()[0]
        tc = getattr(con, "total_changes", 0)
        sig = [main, int(dv), int(sv), int(tc)]
        if main and main != ":memory:":
            for p in (main, main + "-wal"):
                try:
                    st = os.stat(p)
                    sig += [st.st_mtime_ns, st.st_size]
                except OSError:
                    sig += [0, 0]
        return tuple(sig)
    except Exception:
        return None


def _fs_snapshot_token(share_root=None):
    """조사지도(파일) 스냅샷 지문 — 폴더 mtime + INDEX.md mtime/size."""
    sroot = pathlib.Path(share_root) if share_root else SHARE_ROOT
    survey_dir = sroot / "조사지도"
    try:
        st = os.stat(survey_dir)
    except OSError:
        return None
    sig = [str(survey_dir), st.st_mtime_ns]
    try:
        st2 = os.stat(survey_dir / "INDEX.md")
        sig += [st2.st_mtime_ns, st2.st_size]
    except OSError:
        sig += [0, 0]
    return tuple(sig)


def _cache_get(tag, args, token):
    if not _cache_enabled() or token is None:
        return _MISS
    key = (tag, args)
    ent = _QUERY_CACHE.get(key)
    if ent is None:
        _CACHE_STATS["miss"] += 1
        return _MISS
    e_token, e_ts, e_val = ent
    if e_token != token:
        _QUERY_CACHE.pop(key, None)
        _CACHE_STATS["evict"] += 1
        _CACHE_STATS["miss"] += 1
        return _MISS
    if (time.time() - e_ts) > _cache_ttl():
        _QUERY_CACHE.pop(key, None)
        _CACHE_STATS["expired"] += 1
        _CACHE_STATS["miss"] += 1
        return _MISS
    _CACHE_STATS["hit"] += 1
    return copy.deepcopy(e_val)


def _cache_put(tag, args, token, value):
    if not _cache_enabled() or token is None:
        return
    key = (tag, args)
    if key not in _QUERY_CACHE and len(_QUERY_CACHE) >= _cache_max():
        try:
            _QUERY_CACHE.pop(next(iter(_QUERY_CACHE)))
            _CACHE_STATS["evicted_full"] += 1
        except StopIteration:
            pass
    _QUERY_CACHE[key] = (token, time.time(), copy.deepcopy(value))


def clear_cache():
    """조회 캐시를 비운다(시험·수동 무효화용)."""
    _QUERY_CACHE.clear()


def cache_stats(reset=False):
    out = {"enabled": _cache_enabled(), "ttl": _cache_ttl(), "max": _cache_max(),
           "size": len(_QUERY_CACHE), "hit": _CACHE_STATS["hit"], "miss": _CACHE_STATS["miss"],
           "evict": _CACHE_STATS["evict"], "expired": _CACHE_STATS["expired"],
           "evicted_full": _CACHE_STATS["evicted_full"]}
    if reset:
        for k in _CACHE_STATS:
            _CACHE_STATS[k] = 0
    return out


# 92 · EXPLAIN QUERY PLAN — SCAN TABLE 경고 헬퍼 -----------------------------
def explain_query_plan(con, sql, params=()):
    """한 SQL 의 EXPLAIN QUERY PLAN. USING 없는 SCAN(풀 테이블 스캔)이면 warning 에 담는다."""
    try:
        rows = con.execute("EXPLAIN QUERY PLAN " + sql, tuple(params)).fetchall()
    except sqlite3.Error as e:
        return {"ok": False, "error": str(e), "details": [], "scan": False,
                "table_scan": False, "search": False, "temp_btree": False, "warning": ""}
    details = [str(r[-1]) for r in rows]
    scans = [d for d in details if d.startswith("SCAN")]
    # 'SCAN x USING COVERING INDEX …' 는 인덱스만 읽는 스캔. USING 없는 'SCAN x' 가 풀 테이블 스캔.
    table_scans = [d for d in scans if " USING " not in d and "VIRTUAL TABLE" not in d]
    return {"ok": True, "details": details, "scan": bool(scans), "table_scan": bool(table_scans),
            "search": any(d.startswith("SEARCH") for d in details),
            "temp_btree": any("TEMP B-TREE" in d for d in details),
            "warning": ("SCAN TABLE: " + "; ".join(table_scans)) if table_scans else ""}


def _core_plan_queries():
    """research_db 핵심 읽기 쿼리 목록(EXPLAIN QUERY PLAN 점검용)."""
    since = (datetime.datetime.now().astimezone()
             - datetime.timedelta(days=7)).isoformat(timespec="seconds")
    return [
        ("recent_confirmed",
         "SELECT s.kind,s.key,o.ticket_id,o.agent,o.ts,o.claim,o.method,o.evidence_path "
         "FROM observation o JOIN subject s ON s.id=o.subject_id "
         "WHERE s.key=? AND o.verdict='confirmed' AND o.ts>=? ORDER BY o.ts DESC LIMIT 1",
         ("/home/fred9303/.hermes/scripts/research_db.py", since)),
        ("search_research_fts",
         "SELECT f.src_table, f.row_id, f.title, substr(f.body, 1, 200) AS snippet, "
         "COALESCE(o.ts, '') AS ts, COALESCE(o.ticket_id, f.title) AS tid, "
         "COALESCE(o.evidence_path, '') AS ev FROM research_fts f "
         "LEFT JOIN observation o ON (f.src_table = 'observation' AND o.id = f.row_id) "
         "WHERE research_fts MATCH ? AND (o.ts IS NULL OR o.ts >= datetime('now', ?, 'localtime')) "
         "ORDER BY bm25(research_fts) LIMIT ?",
         ('"조사"', "-14 days", 3)),
        ("unresolved_requests",
         "SELECT subject_key,asked_by,ts,ticket_id FROM request WHERE answered=0 ORDER BY ts", ()),
        ("has_completion_record",
         "SELECT 1 FROM observation WHERE ticket_id=? LIMIT 1", ("261227-365",)),
        ("file_history",
         "SELECT o.ts,o.ticket_id,o.agent,o.claim,o.verdict,o.method "
         "FROM observation o JOIN subject s ON s.id=o.subject_id WHERE s.key=? ORDER BY o.ts",
         ("/home/fred9303/.hermes/scripts/research_db.py",)),
        ("stats_subjects", "SELECT COUNT(*) FROM subject", ()),
        ("stats_observations", "SELECT COUNT(*) FROM observation", ()),
        ("stats_tickets", "SELECT COUNT(DISTINCT ticket_id) FROM observation", ()),
        ("usage_looked", "SELECT COUNT(*) FROM usage WHERE ts>=?", (since,)),
        ("usage_by_ticket",
         "SELECT ticket_id, SUM(outcome='looked') l, SUM(outcome IN ('cited','new_record','dup_blocked')) r "
         "FROM usage WHERE ts>=? AND ticket_id IS NOT NULL GROUP BY ticket_id", (since,)),
        ("survey_records_summary",
         "SELECT COUNT(*) total, SUM(cited) cited, SUM(keyword_cleanup_target) cleanup, "
         "SUM(is_stale) stale FROM survey_records", ()),
    ]


def scan_table_warnings(con, queries=None):
    """핵심 읽기 쿼리의 EXPLAIN QUERY PLAN 을 돌려 SCAN TABLE(풀스캔) 경고 목록을 돌려준다."""
    out = {"checked": 0, "scan_count": 0, "table_scan_count": 0, "warnings": [], "queries": []}
    for name, sql, params in (queries or _core_plan_queries()):
        r = explain_query_plan(con, sql, params)
        out["checked"] += 1
        if r.get("scan"):
            out["scan_count"] += 1
        if r.get("table_scan"):
            out["table_scan_count"] += 1
            out["warnings"].append({"name": name, "warning": r["warning"], "details": r["details"]})
        out["queries"].append({"name": name, "scan": r.get("scan"), "table_scan": r.get("table_scan"),
                               "details": r.get("details")})
    return out


def index_freshness(con=None, share_root=None, now=None):
    """S64 색인 신선도 + S65·S73 Drive 왕복 확인 요약(읽기 전용)."""
    now_dt = now or datetime.datetime.now().astimezone()
    now_ts = now_dt.timestamp()
    own = con is None
    if own:
        con = connect()
    out = {"ts": now_dt.isoformat(timespec="seconds"), "ok": True}
    try:
        obs_total = con.execute("SELECT COUNT(*) FROM observation").fetchone()[0]
        try:
            fts_total = con.execute("SELECT COUNT(*) FROM research_fts").fetchone()[0]
            fts_obs = con.execute(
                "SELECT COUNT(*) FROM research_fts WHERE src_table='observation'").fetchone()[0]
            # FTS5 가상테이블에는 (src_table,row_id) 색인이 없어 상관 서브질의는 전체 재스캔이 된다.
            # id 집합으로 한 번에 비교한다(7.5천 관측×5.2천 FTS 행 → 집합 차이 O(n)).
            obs_ids = {str(r[0]) for r in con.execute("SELECT id FROM observation").fetchall()}
            fts_ids = {str(r[0]) for r in con.execute(
                "SELECT row_id FROM research_fts WHERE src_table='observation'").fetchall()}
            missing = len(obs_ids - fts_ids)
        except sqlite3.Error:
            fts_total = fts_obs = 0
            missing = None
        latest_obs = con.execute("SELECT MAX(ts) FROM observation").fetchone()[0]
        out["research_fts"] = {
            "rows": fts_total, "observation_rows": fts_obs, "observations": obs_total,
            "missing_observations": missing,
            "coverage_pct": (round(100.0 * (obs_total - missing) / obs_total, 1)
                             if obs_total and missing is not None else None),
            "latest_observation_ts": latest_obs or "",
            "stale": bool(missing),
        }
    except sqlite3.Error as e:
        out["research_fts"] = {"error": str(e)[:160], "stale": True}
        out["ok"] = False
    finally:
        if own:
            try:
                con.close()
            except Exception:
                pass
    sroot = pathlib.Path(share_root) if share_root else SHARE_ROOT
    idx = sroot / "조사지도" / "INDEX.md"
    try:
        st = os.stat(idx)
        age_h = round((now_ts - st.st_mtime) / 3600.0, 1)
        head = ""
        try:
            with idx.open("r", encoding="utf-8", errors="ignore") as fh:
                head = fh.readline().strip()
        except OSError:
            pass
        out["survey_index"] = {
            "path": str(idx), "age_hours": age_h, "head": head[:120],
            "stale": age_h > float(os.environ.get("SURVEY_INDEX_STALE_HOURS", "24")),
        }
    except OSError as e:
        out["survey_index"] = {"path": str(idx), "error": str(e)[:80], "stale": True}
    state_dir = pathlib.Path(os.environ.get("HERMES_STATE_DIR")
                             or str(pathlib.Path.home() / ".hermes/state"))
    drive = {}
    try:
        rc_path = state_dir / "gdrive_sync_receipt.json"
        if rc_path.exists():
            rc = json.loads(rc_path.read_text(encoding="utf-8", errors="ignore"))
            drive["receipt_ts"] = rc.get("ts") or ""
            drive["apply"] = rc.get("apply")
            drive["ng"] = rc.get("ng")
            drive["jobs"] = rc.get("jobs") or []
            try:
                drive["receipt_age_hours"] = round(
                    (now_ts - datetime.datetime.fromisoformat(str(rc.get("ts"))).timestamp()) / 3600.0, 1)
            except Exception:
                drive["receipt_age_hours"] = None
        gs_path = state_dir / "gdrive_sync.json"
        if gs_path.exists():
            gs = json.loads(gs_path.read_text(encoding="utf-8", errors="ignore"))
            for k in ("advisory_ts", "report_ts", "backup_ts"):
                v = gs.get(k)
                if isinstance(v, (int, float)) and v > 0:
                    drive[k + "_iso"] = datetime.datetime.fromtimestamp(v).astimezone().isoformat(timespec="seconds")
                    drive[k + "_age_hours"] = round((now_ts - v) / 3600.0, 1)
            drive["replyask_processed"] = len(gs.get("replyask_processed") or {})
        drive["ok"] = bool(drive) and not (isinstance(drive.get("ng"), int) and drive.get("ng") > 0)
    except Exception as e:
        drive["error"] = str(e)[:120]
        drive["ok"] = False
    out["drive_roundtrip"] = drive
    return out


def connect(db_path=None):
    p = pathlib.Path(db_path) if db_path else DB_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(p), timeout=15)
    con.row_factory = sqlite3.Row
    if os.environ.get("HERMES_SQLITE_TUNE", "1") != "0":  # 261226 133탄 심화2탄 (HERMES_SQLITE_TUNE=0 롤백)
        # 261228 RESEARCH_DB_BUSY_TIMEOUT_V1: PRAGMA 5000이 connect(timeout=15)를 5초로 깎던 것을 15초로 정렬.
        # 1초 롤백: RESEARCH_DB_BUSY_TIMEOUT_V1=0 → 종전 5000ms.
        _bt_ms = 5000 if os.environ.get("RESEARCH_DB_BUSY_TIMEOUT_V1", "1").strip() == "0" else 15000
        con.execute("PRAGMA busy_timeout=%d" % _bt_ms)
        con.execute("PRAGMA synchronous=NORMAL")
        con.execute("PRAGMA cache_size=-4096")
    con.executescript(SCHEMA)
    try:
        cols = [r[1] for r in con.execute("PRAGMA table_info(observation)")]
        if "repeats" not in cols:
            con.execute("ALTER TABLE observation ADD COLUMN repeats INTEGER NOT NULL DEFAULT 0")
            con.commit()
    except Exception:
        pass
    return con


def upsert_subject(con, kind, key, ts=None):
    key = _clean(key)
    if not key or kind not in ("file", "url", "service", "host"):
        return None
    ts = ts or now_iso()
    con.execute(
        "INSERT INTO subject(kind,key,first_seen,last_seen) VALUES(?,?,?,?) "
        "ON CONFLICT(kind,key) DO UPDATE SET last_seen=excluded.last_seen "
        "WHERE excluded.last_seen > subject.last_seen",
        (kind, key, ts, ts))
    row = con.execute("SELECT id FROM subject WHERE kind=? AND key=?",
                      (kind, key)).fetchone()
    return row["id"] if row else None


def record_observation(con, kind, key, claim, verdict, ticket_id=None,
                       agent=None, ts=None, method=None, evidence_path=None):
    claim = _clean(claim)
    evidence_path = _clean(evidence_path) if evidence_path else None
    if not claim or verdict not in ("confirmed", "unconfirmed"):
        return 0
    ts = ts or now_iso()
    sid = upsert_subject(con, kind, key, ts)
    if sid is None:
        return 0
    # 261215-188 2단계: 전역 중복 차단. 같은 대상·같은 주장은 티켓이 달라도
    # 다시 쌓지 않고 마지막 확인 시각만 갱신한다. (261215-183 은 같은 티켓
    # 안에서만 막아, 티켓이 바뀌면 같은 주장이 또 쌓였다.)
    dup = con.execute(
        "SELECT id FROM observation WHERE subject_id=? AND claim=? "
        "ORDER BY ts DESC LIMIT 1", (sid, claim)).fetchone()
    if dup:
        con.execute("UPDATE observation SET ts=? WHERE id=? AND ts<?",
                    (ts, dup["id"], ts))
        # 261215-194 4단계: 같은 대상·같은 '없음/못 함'이 반복되면 승격 후보 —
        # 중복 차단으로 한 줄로 합쳐지므로 repeats 를 따로 센다.
        if verdict == "unconfirmed":
            try:
                con.execute("UPDATE observation SET repeats=COALESCE(repeats,0)+1 "
                            "WHERE id=?", (dup["id"],))
            except Exception:
                pass
        return 0
    cur = con.execute(
        "INSERT OR IGNORE INTO observation"
        "(subject_id,ticket_id,agent,ts,claim,verdict,method,evidence_path) "
        "VALUES(?,?,?,?,?,?,?,?)",
        (sid, ticket_id, agent, ts, claim, verdict, method, evidence_path))
    return cur.rowcount


def record_request(con, subject_key, asked_by=None, ticket_id=None,
                   answered=0, ts=None):
    subject_key = _clean(subject_key)
    if not subject_key:
        return 0
    if ticket_id:
        dup = con.execute(
            "SELECT 1 FROM request WHERE subject_key=? AND ticket_id=? LIMIT 1",
            (subject_key, ticket_id)).fetchone()
        if dup:
            return 0
    cur = con.execute(
        "INSERT INTO request(subject_key,asked_by,ts,ticket_id,answered) "
        "VALUES(?,?,?,?,?)",
        (subject_key, asked_by, ts or now_iso(), ticket_id, int(bool(answered))))
    return cur.rowcount


def recent_confirmed(con, key, days=7):
    """중복 조사 차단: 같은 대상의 최근 confirmed 기록(없으면 None)."""
    key = _clean(key)
    if not key:
        return None
    _tok = _db_snapshot_token(con) if _cache_enabled() else None
    _hit = _cache_get("recent_confirmed", (key, int(days)), _tok)
    if _hit is not _MISS:
        return _hit
    since = (datetime.datetime.now().astimezone()
             - datetime.timedelta(days=days)).isoformat(timespec="seconds")
    _row = con.execute(
        "SELECT s.kind,s.key,o.ticket_id,o.agent,o.ts,o.claim,o.method,"
        "o.evidence_path FROM observation o JOIN subject s ON s.id=o.subject_id "
        "WHERE s.key=? AND o.verdict='confirmed' AND o.ts>=? "
        "ORDER BY o.ts DESC LIMIT 1", (key, since)).fetchone()
    _val = dict(_row) if _row is not None else None
    _cache_put("recent_confirmed", (key, int(days)), _tok, _val)
    return _val


# 관측 주장에 박힌 수정 시각: '있음 · 12줄 · 2026-12-15 09:08에 수정 · 8929바이트'
_CLAIM_MTIME_RE = re.compile(r"([\d]{4}-[\d]{2}-[\d]{2} [\d]{2}:[\d]{2})에 수정")


def claim_mtime(claim):
    m = _CLAIM_MTIME_RE.search(claim or "")
    return m.group(1) if m else None


def fresh_record_for_file(con, key, mtime_str, days=7):
    """261215-188 1단계: 저장소를 먼저 본다.

    7일 안 confirmed 기록이 있고 그 기록의 수정 시각이 지금 파일 수정 시각과
    같으면, 파일 내용을 다시 재지 않고 그 기록을 그대로 쓴다. 수정 시각이
    달라졌거나 기록이 없으면 None — 그때만 다시 확인하고 새 기록을 남긴다.
    """
    row = recent_confirmed(con, key, days)
    if not row:
        return None
    if mtime_str and claim_mtime(row["claim"]) == mtime_str:
        return row
    return None


def file_history(con, key):
    _key = _clean(key) or ""
    _tok = _db_snapshot_token(con) if _cache_enabled() else None
    _hit = _cache_get("file_history", (_key,), _tok)
    if _hit is not _MISS:
        return _hit
    _val = [dict(r) for r in con.execute(
        "SELECT o.ts,o.ticket_id,o.agent,o.claim,o.verdict,o.method "
        "FROM observation o JOIN subject s ON s.id=o.subject_id "
        "WHERE s.key=? ORDER BY o.ts", (_key,)).fetchall()]
    _cache_put("file_history", (_key,), _tok, _val)
    return _val


def unresolved_requests(con):
    _tok = _db_snapshot_token(con) if _cache_enabled() else None
    _hit = _cache_get("unresolved_requests", (), _tok)
    if _hit is not _MISS:
        return _hit
    _val = [dict(r) for r in con.execute(
        "SELECT subject_key,asked_by,ts,ticket_id FROM request "
        "WHERE answered=0 ORDER BY ts").fetchall()]
    _cache_put("unresolved_requests", (), _tok, _val)
    return _val


def failure_candidates(con, threshold=3):
    """같은 대상에서 unconfirmed 가 반복되면 규칙 승격 후보."""
    _tok = _db_snapshot_token(con) if _cache_enabled() else None
    _hit = _cache_get("failure_candidates", (int(threshold),), _tok)
    if _hit is not _MISS:
        return _hit
    _val = [dict(r) for r in con.execute(
        "SELECT s.kind,s.key,SUM(1+COALESCE(o.repeats,0)) n FROM observation o "
        "JOIN subject s ON s.id=o.subject_id WHERE o.verdict='unconfirmed' "
        "GROUP BY s.id HAVING n>=? ORDER BY n DESC", (threshold,)).fetchall()]
    _cache_put("failure_candidates", (int(threshold),), _tok, _val)
    return _val


USAGE_OUTCOMES = ("looked", "cited", "skipped", "dup_blocked", "new_record",
                 "no_record")
# 조사하는 네 길: claim(티켓 집기) · prework(선작업) · factcard(사실 카드) · proposal(제안 검토)
USAGE_PATHS = ("claim", "prework", "factcard", "proposal", "recipe")  # 261227-SLOT1: recipe(레시피 실소비)


_TID_RE = re.compile(r"(\d{6}-\d+)")


def _norm_ticket_id(tid):
    """ticket_id 자리에 파일 경로가 들어와도 티켓 번호만 남긴다(261215-194)."""
    if not tid:
        return None
    t = str(tid).strip()
    if "/" in t or t.endswith(".md"):
        m = _TID_RE.search(os.path.basename(t))
        return m.group(1) if m else os.path.basename(t)[:40]
    return t


def record_usage(con, path, subject_key, outcome, ticket_id=None, ts=None):
    """조회가 먼저 일어났는지·인용·건너뜀·중복 차단을 센다(261215-194)."""
    try:
        path = path if path in USAGE_PATHS else "claim"
        outcome = outcome if outcome in USAGE_OUTCOMES else "looked"
        con.execute(
            "INSERT INTO usage(path,subject_key,outcome,ticket_id,ts) "
            "VALUES(?,?,?,?,?)",
            (path, _clean(subject_key) or None, outcome,
             _clean(_norm_ticket_id(ticket_id)) if ticket_id else None, ts or now_iso()))
        return 1
    except Exception:
        return 0


_TEXT_PATH_RE = re.compile(
    r"(?:/(?:home|mnt|opt|var)/[^\s`'\")]+|~/[^\s`'\")]+|[A-Za-z0-9_./-]+\.(?:py|js|html|json))")


def file_paths_in_text(text, limit=5):
    out = []
    for m in _TEXT_PATH_RE.finditer(text or ""):
        v = m.group(0).rstrip(".,)")
        if v not in out:
            out.append(v)
        if len(out) >= limit:
            break
    return out


def lookup_for_text(con, path, text, ticket_id=None, days=7):
    """조사 길에서 쓰는 한 번의 조회: 대상마다 저장소를 먼저 보고, 인용 가능한 것을
    돌려준다. 조회한 사실 자체를 usage 에 남긴다('기록 없이 조사한 건수'를 세려고)."""
    # 261228 슬롯4: map1 조사지도 가드 — 금지경로·DDL/쓰기 질의는 조회도 usage(score) 기록도 하지 않는다.
    if _map1_lookup_blocked(text) is not None:
        return []
    cites = []
    keys = file_paths_in_text(text)
    for raw in keys:
        if not _map1_record_allowed({"id": "", "title": "", "path": raw, "scope": "general"}):
            continue  # 금지경로 등 — 조회·기록하지 않는다
        try:
            q = pathlib.Path(os.path.expanduser(raw))
            if not q.is_absolute():
                for base in (pathlib.Path.home() / ".hermes/scripts",
                             pathlib.Path("/home/fred9303/.hermes/services/runtime/dashboard")):
                    if (base / raw).exists():
                        q = base / raw
                        break
            key = str(q.resolve()) if q.exists() else raw
        except Exception:
            key = raw
        row = None
        try:
            if q.exists():
                mt = time.strftime("%Y-%m-%d %H:%M", time.localtime(q.stat().st_mtime))
                row = fresh_record_for_file(con, key, mt, days)
            else:
                row = recent_confirmed(con, key, days)
        except Exception:
            row = None
        record_usage(con, path, key, "looked", ticket_id)
        if row:
            record_usage(con, path, key, "cited", ticket_id)
            record_usage(con, path, key, "skipped", ticket_id)
            if _map1_record_allowed({"id": str(row["ticket_id"] or ""), "title": str(row["claim"] or "")[:200],
                                     "path": key, "scope": "general"}):
                cites.append({"key": key, "claim": row["claim"], "ts": row["ts"],
                              "ticket_id": row["ticket_id"]})
    # 261216-189: 조사지도 단일 저장소(INDEX.md·개별 문서)까지 함께 조회하여 중복 탐색 차단
    try:
        _seen_keys = {c["key"] for c in cites}
        for _h in search_survey_map(text or "", limit=3):
            _skey = f"조사지도/{_h['file']}"
            if _skey in _seen_keys:
                continue
            if not _map1_record_allowed({"id": str(_h.get("file") or ""), "title": str(_h.get("summary") or "")[:200],
                                         "path": _skey, "scope": "general"}):
                continue
            _seen_keys.add(_skey)
            record_usage(con, path, f"survey_map:{_h['file']}", "looked", ticket_id)
            record_usage(con, path, f"survey_map:{_h['file']}", "cited", ticket_id)
            record_usage(con, path, f"survey_map:{_h['file']}", "dup_blocked", ticket_id)
            cites.append({
                "key": _skey,
                "claim": f"[재조사 차단 · 기확인] {_h['summary']}",
                "ts": "조사지도",
                "ticket_id": _h["file"],
            })
    except Exception:
        pass
    try:
        con.commit()
    except Exception:
        pass
    return cites


def usage_stats(con, days=1):
    """활용 숫자 — 조회·인용·건너뜀·중복 차단·기록 없이 조사한 건수(최근 N일)."""
    _tok = _db_snapshot_token(con) if _cache_enabled() else None
    _hit = _cache_get("usage_stats", (int(days),), _tok)
    if _hit is not _MISS:
        return _hit
    since = (datetime.datetime.now().astimezone()
             - datetime.timedelta(days=days)).isoformat(timespec="seconds")
    q = lambda sql, a=(since,): con.execute(sql, a).fetchone()[0]
    looked = q("SELECT COUNT(*) FROM usage WHERE ts>=?")
    cited = q("SELECT COUNT(*) FROM usage WHERE ts>=? AND outcome='cited'")
    skipped = q("SELECT COUNT(*) FROM usage WHERE ts>=? AND outcome='skipped'")
    dup = q("SELECT COUNT(*) FROM usage WHERE ts>=? AND outcome='dup_blocked'")
    newrec = q("SELECT COUNT(*) FROM usage WHERE ts>=? AND outcome='new_record'")
    # '기록 없이 조사' = 조회는 했는데 인용·새 기록·중복 차단 어느 것도 없는 티켓.
    # 중복 차단(dup_blocked)은 저장소에 이미 있던 기록을 다시 쓴 것이므로 기록 활용이다.
    per_ticket = con.execute(
        "SELECT ticket_id, SUM(outcome='looked') l, "
        "SUM(outcome IN ('cited','new_record','dup_blocked')) r FROM usage "
        "WHERE ts>=? AND ticket_id IS NOT NULL GROUP BY ticket_id", (since,)).fetchall()
    no_record = sum(1 for t in per_ticket if t["l"] and not t["r"])
    _val = {"looked": looked, "cited": cited, "skipped": skipped,
            "dup_blocked": dup, "new_record": newrec,
            "no_record_tickets": no_record,
            "by_path": {r["path"]: r["n"] for r in con.execute(
                "SELECT path, COUNT(*) n FROM usage WHERE ts>=? GROUP BY path", (since,))}}
    _cache_put("usage_stats", (int(days),), _tok, _val)
    return _val


def record_survey_ingest(con, tool, ticket_id, title, facts, source="",
                         evidence_path=None, ts=None):
    """외부 보조도구·무료팀 결과를 조사 기록 한 표(subject/observation/usage)에 적재."""
    clean_title = _clean(title)
    clean_source = _clean(source) if source else None
    if not clean_title:
        return {"status": "rejected", "reason": "invalid_title"}
    key = clean_source if (clean_source and clean_source.startswith(("http://", "https://"))) else clean_title
    if recent_confirmed(con, key, days=7):
        record_usage(con, "prework", key, "dup_blocked", ticket_id, ts)
        con.commit()
        return {"status": "dup", "key": key}
    if isinstance(facts, (list, tuple)):
        clean_facts = [_clean(f) for f in facts if _clean(f)][:3]
        facts_text = " / ".join(clean_facts) if clean_facts else "결과 없음"
    else:
        facts_text = _clean(facts) or "결과 없음"
    kind = "url" if key.startswith(("http://", "https://")) else "service"
    ev = _clean(evidence_path) if evidence_path else clean_source
    added = record_observation(
        con, kind, key, f"{clean_title} — {facts_text}"[:500],
        "confirmed", ticket_id=ticket_id, agent=_clean(tool) or "tool",
        ts=ts, method="tool_ingest", evidence_path=ev)
    path_tag = "prework" if tool in ("엔비디아팀", "오픈라우터팀") else "factcard"
    record_usage(con, path_tag, key, "new_record" if added else "dup_blocked",
                 ticket_id=ticket_id, ts=ts)
    con.commit()
    return {"status": "saved" if added else "dup", "key": key, "added": added}


def survey_records_summary(con, days=1):
    """조사 기록 한 표(survey_records) 통계 + research_cite_rate_1d 계산."""
    _tok = _db_snapshot_token(con) if _cache_enabled() else None
    _hit = _cache_get("survey_records_summary", (int(days),), _tok)
    if _hit is not _MISS:
        return _hit
    row = con.execute(
        "SELECT COUNT(*) total, SUM(cited) cited, "
        "SUM(keyword_cleanup_target) cleanup, SUM(is_stale) stale "
        "FROM survey_records").fetchone()
    u1 = con.execute(
        "SELECT COUNT(*) tot, SUM(outcome='cited') cited, "
        "SUM(outcome='dup_blocked') dup FROM usage "
        "WHERE ts>=datetime('now', ?)", (f"-{int(days)} day",)).fetchone()
    tot1 = u1["tot"] or 0
    cited1 = u1["cited"] or 0
    _val = {
        "total_records": row["total"] or 0,
        "cited_records": row["cited"] or 0,
        "keyword_cleanup_targets": row["cleanup"] or 0,
        "stale_records": row["stale"] or 0,
        "cite_rate": round(cited1 / tot1, 3) if tot1 else None,
        "usage_total": tot1,
        "usage_cited": cited1,
        "dup_blocked": u1["dup"] or 0,
    }
    _cache_put("survey_records_summary", (int(days),), _tok, _val)
    return _val


def _extract_doc_title_and_summary(path, *, prefix=None):
    """마크다운 문서에서 제목과 1줄 핵심 요약을 추출한다."""
    try:
        lines = (path.read_text(encoding="utf-8", errors="ignore") if prefix is None else prefix).splitlines()
    except OSError:
        return path.stem, ""
    title = path.stem
    summary = ""
    for ln in lines:
        s = ln.strip()
        if not s or s == "---":
            continue
        if s.startswith("#") and title == path.stem:
            title = s.lstrip("#").strip()
            continue
        if s.startswith(("- ", "* ")) and not summary:
            cand = s[2:].strip()
            if len(cand) >= 6:
                summary = cand
                break
        elif not s.startswith("#") and not summary and len(s) >= 8:
            summary = s
            break
    title = _clean(title) or path.stem
    summary = _clean(summary) or ""
    return title[:90], summary[:140]


def sync_survey_index(share_root=None):
    """261216-189 1단계: 조사지도/·조사기록/·증거 핵심 요약을 공유/조사지도/INDEX.md 1곳으로 통합 색인화."""
    sroot = pathlib.Path(share_root) if share_root else SHARE_ROOT
    survey_dir = sroot / "조사지도"
    records_dir = sroot / "조사기록"
    evidence_dir = sroot / "증거"
    q_ev_dir = sroot / "백로그_큐" / "증거"
    survey_dir.mkdir(parents=True, exist_ok=True)
    idx_path = survey_dir / "INDEX.md"

    existing = idx_path.read_text(encoding="utf-8", errors="ignore") if idx_path.exists() else ""
    if _UNIFIED_INDEX_MARKER in existing:
        head_part = existing.split(_UNIFIED_INDEX_MARKER, 1)[0].rstrip()
    else:
        head_part = existing.rstrip()
    if not head_part:
        head_part = "# 조사지도 (한 번 조사한 것은 다시 조사하지 않는다)\n\n갱신 2026-12-17 · 항목 0"

    survey_files = sorted(
        p for p in survey_dir.glob("*.md")
        if p.name != "INDEX.md" and ".bak" not in p.name
    )
    record_files = sorted(
        p for p in records_dir.glob("*.md")
        if ".bak" not in p.name
    ) if records_dir.is_dir() else []
    evidence_files = sorted(
        p for p in evidence_dir.glob("*.md")
        if ".bak" not in p.name
    ) if evidence_dir.is_dir() else []
    q_ev_count = sum(1 for p in q_ev_dir.iterdir() if ".bak" not in p.name) if q_ev_dir.is_dir() else 0

    today = datetime.datetime.now().astimezone().strftime("%Y-%m-%d")
    header_line = (
        f"갱신 {today} · 조사지도 {len(survey_files)} · 조사기록 {len(record_files)} "
        f"· 핵심증거 {len(evidence_files)} · 큐증거 {q_ev_count}"
    )
    if re.search(r"^갱신\s+\d{4}-\d{2}-\d{2}.*$", head_part, re.M):
        head_part = re.sub(r"^갱신\s+\d{4}-\d{2}-\d{2}.*$", header_line, head_part, count=1, flags=re.M)
    else:
        head_part = head_part + "\n\n" + header_line

    missing_survey = [p for p in survey_files if p.name not in head_part]
    sec = ["", _UNIFIED_INDEX_MARKER]
    if missing_survey:
        sec.append("## 자동 색인 — 조사지도 추가 문서")
        for p in missing_survey:
            t, s = _extract_doc_title_and_summary(p)
            sec.append(f"- [{t}]({p.name})" + (f" — {s}" if s else ""))
        sec.append("")

    sec.append("## 통합 색인 — 조사기록 (공유/조사기록/)")
    if record_files:
        for p in record_files:
            t, s = _extract_doc_title_and_summary(p)
            sec.append(f"- [{t}](../조사기록/{p.name})" + (f" — {s}" if s else ""))
    else:
        sec.append("- 없음")
    sec.append("")

    sec.append("## 통합 색인 — 핵심 증거 (공유/증거/)")
    if evidence_files:
        for p in evidence_files:
            t, s = _extract_doc_title_and_summary(p)
            sec.append(f"- [{t}](../증거/{p.name})" + (f" — {s}" if s else ""))
    else:
        sec.append("- 없음")
    sec.append("")

    sec.append("## 통합 색인 — 티켓 증거 저장소 (공유/백로그_큐/증거/)")
    sec.append(f"- 개별 티켓 실측 증거 {q_ev_count}건 보관 (조회: `ls 공유/백로그_큐/증거/ | grep <티켓ID>`)")
    sec.append("")

    final_txt = head_part + "\n" + "\n".join(sec)
    tmp_path = survey_dir / ".INDEX.md.tmp"
    try:
        tmp_path.write_text(final_txt, encoding="utf-8")
        os.replace(str(tmp_path), str(idx_path))
    except OSError:
        idx_path.write_text(final_txt, encoding="utf-8")
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
    return {
        "index_path": str(idx_path),
        "survey_count": len(survey_files),
        "record_count": len(record_files),
        "evidence_count": len(evidence_files),
        "queue_evidence_count": q_ev_count,
        "added_survey": len(missing_survey),
    }


_RDB_AUTOFILL_MARKERS = ("〔자동 채움〕", "[자동 채움]", "(자동 기록", "(자동추출)", "가짜 완료")
_RDB_STATE_DB_NAMES = {"queue.db", "research.db", "lessons.db"}


def _is_quarantined_fact(summary="", files=None, evidence_path=None):
    """261224-5YR-WHY2: 자동 채움·증거 없는 완료는 조사기록·자동적재에서 제외하고 격리한다."""
    if os.environ.get("RESEARCH_QUARANTINE_V1", "1") == "0":
        return False, ""
    raw_sum = str(summary or "").strip()
    if any(m in raw_sum for m in _RDB_AUTOFILL_MARKERS):
        return True, "요약에 자동 채움·가짜 완료 표식 포함"
    real_files = []
    for raw in (files or []):
        s = str(raw or "").strip()
        if not s or ".bak" in s:
            continue
        p = pathlib.Path(os.path.expanduser(s))
        if p.name in _RDB_STATE_DB_NAMES or p.suffix.lower() in (".db", ".sqlite", ".sqlite3"):
            continue
        if p.exists():
            real_files.append(str(p))
    has_ev_path = False
    if evidence_path:
        ep = pathlib.Path(os.path.expanduser(str(evidence_path).strip()))
        if ep.exists() and ep.name not in _RDB_STATE_DB_NAMES:
            has_ev_path = True
    if not real_files and not has_ev_path:
        clean_sum = _clean(raw_sum)
        if not clean_sum or clean_sum in ("완료 기록(요약 미기재)", "없음", "미확인", "-"):
            return True, "실증거 파일·요약 모두 없음"
        if not re.search(r"(\d+|/|\\.py|\\.md|\\.html|\\.js|\\.json|통과|PASS|OK)", clean_sum, re.I):
            return True, "실증거 파일과 결과 숫자·경로가 모두 없음"
    return False, ""


def append_quarantine_fact_3lines(ticket_id, reason, summary="", files=None,
                                  evidence_path=None, agent=None, share_root=None):
    """261224-5YR-WHY2: 격리된 완료를 자동적재 정본이 아닌 격리 문서에 별도 기록한다(삭제 0건)."""
    tid = _clean(str(ticket_id or "").strip())
    if not tid:
        return None
    sroot = pathlib.Path(share_root) if share_root else SHARE_ROOT
    survey_dir = sroot / "조사지도"
    survey_dir.mkdir(parents=True, exist_ok=True)
    now_dt = datetime.datetime.now().astimezone()
    today = now_dt.strftime("%Y-%m-%d")
    ts_str = now_dt.strftime("%Y-%m-%d %H:%M")
    out_path = survey_dir / f"격리_완료추출_{today}.md"
    existing = out_path.read_text(encoding="utf-8", errors="ignore") if out_path.exists() else ""
    marker = f"### [격리: {tid}]"
    if marker in existing:
        return str(out_path)
    clean_sum = _clean((summary or "").replace("\n", " ").strip()) or "요약 없음"
    clean_agent = _clean(str(agent or "unknown").strip()) or "unknown"
    block = (
        f"{marker}\n"
        f"- 격리 사유: {_clean(reason)}\n"
        f"- 원 요약: {clean_sum[:200]}\n"
        f"- 확인: {ts_str} · 담당 {clean_agent} · 자동적재 제외\n\n"
    )
    if not existing:
        header = f"# 격리된 완료 기록 (자동 적재 제외, {today})\n\n"
        out_path.write_text(header + block, encoding="utf-8")
    else:
        with out_path.open("a", encoding="utf-8") as f:
            if not existing.endswith("\n"):
                f.write("\n")
            f.write(block)
    return str(out_path)


def append_survey_fact_3lines(ticket_id, summary="", files=None,
                              evidence_path=None, agent=None, share_root=None):
    """261216-189 2단계: 티켓 완료 시 핵심 사실 3줄을 공유/조사지도/자동적재_YYYY-MM-DD.md에 저장."""
    tid = _clean(str(ticket_id or "").strip())
    if not tid:
        return None
    q_flag, q_reason = _is_quarantined_fact(summary=summary, files=files, evidence_path=evidence_path)
    if q_flag:
        append_quarantine_fact_3lines(
            tid, q_reason, summary=summary, files=files,
            evidence_path=evidence_path, agent=agent, share_root=share_root)
        return None
    sroot = pathlib.Path(share_root) if share_root else SHARE_ROOT
    survey_dir = sroot / "조사지도"
    survey_dir.mkdir(parents=True, exist_ok=True)
    now_dt = datetime.datetime.now().astimezone()
    today = now_dt.strftime("%Y-%m-%d")
    ts_str = now_dt.strftime("%Y-%m-%d %H:%M")
    out_path = survey_dir / f"자동적재_{today}.md"

    existing = out_path.read_text(encoding="utf-8", errors="ignore") if out_path.exists() else ""
    marker = f"### [{tid}]"
    if marker in existing:
        sync_survey_index(share_root=sroot)
        return str(out_path)

    clean_sum = _clean((summary or "").replace("\n", " ").strip()) or "완료 기록(요약 미기재)"
    file_items = []
    for raw in (files or []):
        c = _clean(str(raw).strip())
        if c and ".bak" not in c:
            file_items.append(c)
    if evidence_path:
        ce = _clean(str(evidence_path).strip())
        if ce and ce not in file_items:
            file_items.append(ce)
    target_str = ", ".join(file_items[:5]) if file_items else "미지정"
    clean_agent = _clean(str(agent or "unknown").strip()) or "unknown"

    block = (
        f"{marker}\n"
        f"- 결론: {clean_sum[:200]}\n"
        f"- 대상·증거: {target_str[:200]}\n"
        f"- 확인: {ts_str} · 담당 {clean_agent} · 티켓 {tid}\n\n"
    )
    if not existing:
        header = f"# 완료 티켓 핵심 사실 자동 적재 ({today})\n\n"
        out_path.write_text(header + block, encoding="utf-8")
    else:
        with out_path.open("a", encoding="utf-8") as f:
            if not existing.endswith("\n"):
                f.write("\n")
            f.write(block)
    sync_survey_index(share_root=sroot)
    return str(out_path)


# ── 261228 RESEARCH_INDEX_FAST_V1: 로컬 조사지도 토큰 증분 색인 1순위 ──
# 문제: search_survey_map 이 부하 시 fast_grep(rg -F)으로 NAS 조사지도 1,013개 .md 를 훑어
#       4~9초 실측(혼잡 시 30~120초) 멈춤. NAS listdir 1회 실측 9.7~11.6초, stat 1,013개 0.13~3.6초.
# 해법: 조사지도 문서의 앞 4000자 토큰(ko/en)·제목·요약을 scan_memo _Memo 증분 캐시 부품
#       (/dev/shm/hermes_research_survey_index.pkl, (mtime_ns,size) 서명)에 적재하고,
#       이후 호출은 로컬 색인만으로 기존과 같은 점수식·정렬로 답한다.
#       (공유 light/heavy 메모에 섞으면 L9 감사 등 다른 도구가 3MB JSON 을 매번 읽어 느려지므로
#        scan_memo 부품을 전용 저장소로 하나 더 쓴다.)
#       NAS 접근은 폴더 mtime stat 1회(0.5ms)로 추가·삭제만 감지하고, TTL(기본 600초) 만료 시에만
#       파일별 stat 으로 바뀐 문서만 다시 읽는다(TTL 안에는 NAS 파일 0회).
# 동치: fast_grep 후보(내용 부분문자열 포함 또는 파일명 포함)는 점수>0 문서를 항상 포함하므로
#       전체 문서에 같은 점수식을 적용하면 이전 경로와 결과가 100% 같다.
# 롤백(1초): RESEARCH_INDEX_FAST_V1=0 → 예전 fast_grep 경로 그대로.
# 조정: RESEARCH_INDEX_TTL(초) · RESEARCH_INDEX_META_PATH · RESEARCH_INDEX_STORE_PATH
_RDB_IDX_SCHEMA = "rdb_survey_index_v1"
_RDB_IDX_META_PATH = pathlib.Path(os.environ.get("RESEARCH_INDEX_META_PATH", "/dev/shm/hermes_research_survey_meta.json"))
_RDB_IDX_STORE_PATH = pathlib.Path(os.environ.get("RESEARCH_INDEX_STORE_PATH", "/dev/shm/hermes_research_survey_index.pkl"))
_RDB_IDX_KIND = "rdb_survey|"
_RDB_IDX_MEMO = None


def _rdb_idx_fast_on():
    return os.environ.get("RESEARCH_INDEX_FAST_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _rdb_idx_ttl():
    try:
        return max(0.0, float(os.environ.get("RESEARCH_INDEX_TTL", "600")))
    except (TypeError, ValueError):
        return 600.0


def _rdb_idx_memo():
    """전용 scan_memo._Memo(pickle) 증분 캐시 — 파일별 (mtime_ns,size) 서명.
    SCAN_MEMO_V1=0 이면 None(→ legacy 경로)."""
    global _RDB_IDX_MEMO
    if _RDB_IDX_MEMO is not None:
        return _RDB_IDX_MEMO
    try:
        from zr_modules import scan_memo as _sm
    except Exception:
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            from zr_modules import scan_memo as _sm
        except Exception:
            return None
    try:
        if not _sm.enabled():
            return None
        _cap = int(os.environ.get("RESEARCH_INDEX_CAP", "4000") or 4000)
        _RDB_IDX_MEMO = _sm._Memo(_RDB_IDX_STORE_PATH, _RDB_IDX_SCHEMA, _cap, True)
        return _RDB_IDX_MEMO
    except Exception:
        return None


def _rdb_idx_entry(p):
    """문서 1건의 점수용 파생값(ko/en 토큰·제목·요약). search_survey_map 과 같은 읽기 규칙."""
    try:
        with p.open("r", encoding="utf-8", errors="ignore") as fp:
            if os.environ.get("RESEARCH_MAP_BOUNDED_READ_V1", "1") != "0":
                raw = fp.read(4001)
            else:
                raw = fp.read()
    except OSError:
        return None
    body = raw[:4000]
    if os.environ.get("RESEARCH_MAP_SINGLE_READ_V1", "1") != "0":
        pref = body if len(raw) <= 4000 or body.endswith("\n") else body.rpartition("\n")[0]
        title, summary = _extract_doc_title_and_summary(p, prefix=pref)
    else:
        title, summary = _extract_doc_title_and_summary(p)
    doc_ko = sorted(set(re.findall(r"[가-힣]{2,}", p.name + " " + body)) - _KO_STOPWORDS)
    doc_en = sorted({w.lower() for w in re.findall(r"[A-Za-z0-9_.-]{4,}", p.name + " " + body)})
    return {"ko": doc_ko, "en": doc_en, "ti": title, "su": summary}


def _search_survey_map_indexed(survey_dir, ko_words, en_words, limit):
    """로컬 증분 색인으로 조사지도 검색. 색인을 쓸 수 없으면 None(→ legacy fast_grep 경로)."""
    memo = _rdb_idx_memo()
    if memo is None:
        return None
    now = time.time()
    try:
        dir_mt = os.stat(survey_dir).st_mtime_ns
    except OSError:
        return None
    meta = None
    try:
        meta = json.loads(_RDB_IDX_META_PATH.read_text(encoding="utf-8"))
    except Exception:
        meta = None
    if not isinstance(meta, dict) or meta.get("schema") != _RDB_IDX_SCHEMA or meta.get("dir") != str(survey_dir):
        meta = None
    names = list(meta.get("names") or []) if meta else []
    sigs = dict(meta.get("sigs") or {}) if meta else {}
    need_list = bool(meta is None or meta.get("dir_mtime_ns") != dir_mt)
    fresh = bool(meta is not None and not need_list
                 and (now - float(meta.get("ts") or 0)) < _rdb_idx_ttl())
    if not fresh:
        if need_list:
            try:
                names = sorted(
                    n for n in os.listdir(survey_dir)
                    if n.endswith(".md") and not n.startswith(".")
                    and n != "INDEX.md" and ".bak" not in n
                )
            except OSError:
                return None
        _names2 = []
        _sigs2 = {}
        for n in names:
            p = survey_dir / n
            sig = memo.file_sig(p)
            if sig is None:
                continue  # 그새 사라진 파일
            _sigs2[n] = sig
            _names2.append(n)
            ent = memo.get(_RDB_IDX_KIND + str(p), sig)
            if not (isinstance(ent, dict) and isinstance(ent.get("ko"), list)):
                ent = _rdb_idx_entry(p)
                if ent is None:
                    continue
                memo.put(_RDB_IDX_KIND + str(p), sig, ent)
        names = _names2
        sigs = _sigs2
        try:
            memo.save()
        except Exception:
            pass
        try:
            _tmp_meta = _RDB_IDX_META_PATH.with_name(_RDB_IDX_META_PATH.name + ".%d.tmp" % os.getpid())
            _tmp_meta.write_text(json.dumps({
                "schema": _RDB_IDX_SCHEMA, "dir": str(survey_dir), "dir_mtime_ns": dir_mt,
                "ts": now, "names": names, "sigs": sigs}, ensure_ascii=False), encoding="utf-8")
            os.replace(str(_tmp_meta), str(_RDB_IDX_META_PATH))
        except Exception:
            pass
    # 점수: 기존 search_survey_map 과 같은 식·같은 정렬
    scored = []
    for n in names:
        p = survey_dir / n
        sig = sigs.get(n)
        if sig is None:
            continue
        ent = memo.get(_RDB_IDX_KIND + str(p), sig)
        if not isinstance(ent, dict) or not isinstance(ent.get("ko"), list):
            ent = _rdb_idx_entry(p)
            if ent is None:
                continue
            memo.put(_RDB_IDX_KIND + str(p), sig, ent)
        doc_ko = set(ent.get("ko") or [])
        doc_en = set(ent.get("en") or [])
        ko_hit = len(ko_words & doc_ko)
        en_hit = len(en_words & doc_en)
        if en_hit >= 1 and any(w in n.lower() for w in en_words):
            score = 10 + ko_hit + en_hit
        elif ko_hit >= 2 or (ko_hit >= 1 and en_hit >= 1):
            score = ko_hit * 2 + en_hit * 2
        else:
            continue
        title = ent.get("ti") or p.stem
        summary = ent.get("su") or ""
        scored.append((score, {
            "file": n,
            "title": title,
            "summary": f"{title}" + (f" — {summary}" if summary else ""),
            "score": score,
        }))
    scored.sort(key=lambda x: (-x[0], x[1]["file"]))
    return [item for _, item in scored[:limit]]


def search_survey_map(text, share_root=None, limit=4):
    """261216-189 3단계: 텍스트(티켓 제목·본문·질문)로 공유/조사지도/ 기확인 문서를 검색한다."""
    if _map1_lookup_blocked(text) is not None:
        return []  # 261228 슬롯4: map1 조사지도 가드(금지경로·DDL/쓰기 질의 차단)
    sroot = pathlib.Path(share_root) if share_root else SHARE_ROOT
    survey_dir = sroot / "조사지도"
    if not survey_dir.is_dir() or not text:
        return []
    _fs_tok = _fs_snapshot_token(str(sroot)) if _cache_enabled() else None
    _fs_args = (str(survey_dir), text, int(limit))
    _hit = _cache_get("search_survey_map", _fs_args, _fs_tok)
    if _hit is not _MISS:
        return _hit
    ko_words = {
        w for w in re.findall(r"[가-힣]{2,}", text)
        if w not in _KO_STOPWORDS
    }
    en_words = {
        w.lower() for w in re.findall(r"[A-Za-z0-9_.-]{4,}", text)
        if not w.isdigit() and w.lower() not in {"http", "https", "true", "false", "none", "file", "path", "auto"}
    }
    if not ko_words and not en_words:
        return []

    # 261228 RESEARCH_INDEX_FAST_V1: 로컬 증분 색인 1순위(위 설명). 실패하면 아래 legacy 경로로.
    if _rdb_idx_fast_on():
        try:
            _fast = _search_survey_map_indexed(survey_dir, ko_words, en_words, int(limit))
        except Exception:
            _fast = None
        if _fast is not None:
            _cache_put("search_survey_map", _fs_args, _fs_tok, _fast)
            return _fast

    # 261227-TOOLS-81-100-TOP6-WIRE #91: 조사지도(NAS) 후보 파일을 rg -F 로 먼저 좁힌다.
    #   NAS 1,011개 파일을 Python read_text 로 하나씩 열던 7~27초 → rg -F 1회 + 후보 파일만 읽기.
    #   롤백: FAST_GREP_WIRE_V1=0 → 예전처럼 모든 *.md 를 읽는다(기존과 100% 동일).
    _cand_names = None
    if os.environ.get("FAST_GREP_WIRE_V1", "1").strip().lower() not in ("0", "false", "off", "no"):
        try:
            try:
                import fast_grep as _fast_grep
            except Exception:
                sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
                import fast_grep as _fast_grep
            _terms = sorted(ko_words | en_words)
            _rg = _fast_grep.fixed_files(_terms, [str(survey_dir)], timeout=12, glob="*.md")
            if _rg.get("ok"):
                _cand_names = {os.path.basename(_x) for _x in (_rg.get("files") or [])}
                try:
                    for _n in os.listdir(survey_dir):
                        _nl = _n.lower()
                        if _nl.endswith(".md") and any(w in _nl for w in _terms):
                            _cand_names.add(_n)
                except OSError:
                    pass
        except Exception:
            _cand_names = None
    if _cand_names is not None and not _cand_names:
        return []

    scored = []
    for p in sorted(survey_dir.glob("*.md")):
        if p.name == "INDEX.md" or ".bak" in p.name:
            continue
        if _cand_names is not None and p.name not in _cand_names:
            continue
        try:
            if os.environ.get("RESEARCH_MAP_BOUNDED_READ_V1", "1") != "0":
                with p.open("r", encoding="utf-8", errors="ignore") as fp:
                    raw = fp.read(4001)
            else:
                raw = p.read_text(encoding="utf-8", errors="ignore")
            body = raw[:4000]
        except OSError:
            continue
        doc_ko = set(re.findall(r"[가-힣]{2,}", p.name + " " + body)) - _KO_STOPWORDS
        doc_en = {w.lower() for w in re.findall(r"[A-Za-z0-9_.-]{4,}", p.name + " " + body)}
        ko_hit = len(ko_words & doc_ko)
        en_hit = len(en_words & doc_en)
        # 파일명/핵심식별자 직접 일치 또는 한국어 핵심어 2개 이상 일치 시 매칭
        if en_hit >= 1 and any(w in p.name.lower() for w in en_words):
            score = 10 + ko_hit + en_hit
        elif ko_hit >= 2 or (ko_hit >= 1 and en_hit >= 1):
            score = ko_hit * 2 + en_hit * 2
        else:
            continue
        if os.environ.get("RESEARCH_MAP_SINGLE_READ_V1", "1") != "0":
            prefix = body if len(raw) <= 4000 or body.endswith("\n") else body.rpartition("\n")[0]
            title, summary = _extract_doc_title_and_summary(p, prefix=prefix)
        else:
            title, summary = _extract_doc_title_and_summary(p)
        scored.append((score, {
            "file": p.name,
            "title": title,
            "summary": f"{title}" + (f" — {summary}" if summary else ""),
            "score": score,
        }))
    scored.sort(key=lambda x: (-x[0], x[1]["file"]))
    _val = [item for _, item in scored[:limit]]
    _cache_put("search_survey_map", _fs_args, _fs_tok, _val)
    return _val


class LookupResult(list):
    """List-compatible result. Inspect .status before interpreting an empty list."""

    def __init__(self, rows=(), *, status=None):
        super().__init__(rows)
        self.status = status or ("FOUND" if self else "NOT_FOUND")


def search_research_fts(con, query_text, days=14, limit=3):
    """261223-CORE-024: research_fts FTS5 BM25 상위 N건 0토큰 캐시 조회."""
    result = LookupResult if os.getenv("RESEARCH_FTS_STATUS_V1", "1") != "0" else list
    qstr = (query_text or "").strip()
    if not qstr:
        return result()
    if _map1_lookup_blocked(qstr) is not None:
        return LookupResult(status="ERROR") if result is LookupResult else []  # 261228 슬롯4: map1 조사지도 가드(금지경로·DDL/쓰기 질의 차단)
    _tok = _db_snapshot_token(con) if _cache_enabled() else None
    _fts_args = (qstr, int(days), int(limit))
    _hit = _cache_get("search_research_fts", _fts_args, _tok)
    if _hit is not _MISS:
        return result(_hit)
    ko = [w for w in re.findall(r"[가-힣]{2,}", qstr) if w not in _KO_STOPWORDS]
    en = [w for w in re.findall(r"[A-Za-z0-9_.-]{4,}", qstr) if not w.isdigit()]
    terms = (ko + en)[:3]
    if not terms:
        return result()
    fts_expr = " OR ".join('"' + t.replace('"', "") + '"' for t in terms)
    cutoff_arg = f"-{int(days)} days"
    try:
        rows = con.execute(
            "SELECT f.src_table, f.row_id, f.title, substr(f.body, 1, 200) AS snippet, "
            "COALESCE(o.ts, '') AS ts, COALESCE(o.ticket_id, f.title) AS tid, "
            "COALESCE(o.evidence_path, '') AS ev "
            "FROM research_fts f "
            "LEFT JOIN observation o ON (f.src_table = 'observation' AND o.id = f.row_id) "
            "WHERE research_fts MATCH ? "
            "AND (o.ts IS NULL OR o.ts >= datetime('now', ?, 'localtime')) "
            "ORDER BY bm25(research_fts) LIMIT ?",
            (fts_expr, cutoff_arg, int(limit)),
        ).fetchall()
        if not rows and result is LookupResult and int(limit) > 0:
            expired = con.execute(
                "SELECT 1 FROM research_fts f JOIN observation o "
                "ON f.src_table = 'observation' AND o.id = f.row_id "
                "WHERE research_fts MATCH ? AND o.ts < datetime('now', ?, 'localtime') LIMIT 1",
                (fts_expr, cutoff_arg),
            ).fetchone()
            if expired:
                return LookupResult(status="STALE")
    except sqlite3.Error:
        return LookupResult(status="ERROR") if result is LookupResult else []
    out = []
    for r in rows:
        src_t, row_id, title, snippet, ts, tid, ev = r
        out.append({
            "source": "research_fts",
            "key": ev or f"{src_t}:{row_id}",
            "summary": f"{title} — {snippet}".strip(" —"),
            "ts": ts or "fts",
            "ticket_id": tid,
        })
    if out:
        _cache_put("search_research_fts", _fts_args, _tok, out)
    return result(out)


def check_reinvestigation_gate(con, query_or_path, days=7, share_root=None):
    """261216-189 3단계: 실행 전 재조사 차단 게이트. 기확인 대상이면 blocked=True."""
    hits = []
    qstr = (query_or_path or "").strip()
    if not qstr:
        return {"blocked": False, "hits": []}
    _m1b = _map1_lookup_blocked(qstr)
    if _m1b is not None:
        # 261228 슬롯4: map1 조사지도 가드 — 금지경로·DDL/쓰기 질의는 조회도 usage/score 기록도 않는다.
        return {"blocked": False, "hits": [], "status": "BLOCKED",
                "reason": _m1b.get("reason") or "map1_blocked",
                "read_only": True, "score_written": False}
    p = pathlib.Path(os.path.expanduser(qstr))
    if p.exists() and p.is_file():
        mt = time.strftime("%Y-%m-%d %H:%M", time.localtime(p.stat().st_mtime))
        row = fresh_record_for_file(con, str(p.resolve()), mt, days)
        if row:
            hits.append({
                "source": "research_db",
                "key": str(p.resolve()),
                "summary": row["claim"],
                "ts": row["ts"],
                "ticket_id": row["ticket_id"],
            })
    else:
        row = recent_confirmed(con, qstr, days)
        if row:
            hits.append({
                "source": "research_db",
                "key": row["key"],
                "summary": row["claim"],
                "ts": row["ts"],
                "ticket_id": row["ticket_id"],
            })
    for h in search_survey_map(qstr, share_root=share_root, limit=3):
        hits.append({
            "source": "survey_map",
            "key": f"공유/조사지도/{h['file']}",
            "summary": h["summary"],
            "ts": "조사지도",
            "ticket_id": h["file"],
        })
    if not hits:
        fts = search_research_fts(con, qstr, days=max(14, int(days)), limit=3)
        if getattr(fts, "status", None) in ("ERROR", "STALE"):
            return {"blocked": False, "hits": [], "status": fts.status}
        hits.extend(fts)
    if hits and _map1_guard() is not None:
        hits = [h for h in hits if _map1_record_allowed(
            {"id": str(h.get("ticket_id") or ""), "title": str(h.get("summary") or "")[:200],
             "path": str(h.get("key") or ""), "scope": "general"})]
    if hits:
        try:
            record_usage(con, "gate", qstr[:200], "dup_blocked", None)
            con.commit()
        except Exception:
            pass
    return {"blocked": bool(hits), "hits": hits}


def record_completion_fact(con, ticket_id, summary="", files=None,
                           evidence_path=None, agent=None, share_root=None):
    """완료된 티켓에서 확인된 사실을 저장소(DB + 공유/조사지도 3줄 자동적재)에 남긴다."""
    added = 0
    ts = now_iso()
    try:
        q_flag, q_reason = _is_quarantined_fact(
            summary=summary, files=files, evidence_path=evidence_path)
        if q_flag:
            if ticket_id:
                record_observation(
                    con, "file", f"quarantine:{ticket_id}",
                    f"격리 제외: {q_reason}", "unconfirmed", ticket_id,
                    agent or "keyring", ts, "completion_quarantined", evidence_path)
                append_quarantine_fact_3lines(
                    ticket_id, q_reason, summary=summary, files=files,
                    evidence_path=evidence_path, agent=agent, share_root=share_root)
                con.commit()
            return 0
        for raw in (files or []):
            if not raw or ".bak" in str(raw):
                continue
            q = pathlib.Path(os.path.expanduser(str(raw).strip()))
            if not q.exists():
                key = str(raw)
                added += record_observation(
                    con, "file", key, "없음 — 지목된 경로가 저장소에 없음",
                    "unconfirmed", ticket_id, agent or "keyring", ts,
                    "completion", evidence_path)
                record_usage(con, "claim", key, "no_record", ticket_id)
                continue
            key = str(q.resolve())
            mt = time.strftime("%Y-%m-%d %H:%M", time.localtime(q.stat().st_mtime))
            claim = (f"있음 · {sum(1 for _ in q.open('rb'))}줄 · {mt}에 수정 "
                     f"· {q.stat().st_size}바이트")
            added += record_observation(
                con, "file", key, claim, "confirmed", ticket_id,
                agent or "keyring", ts, "completion", evidence_path)
            record_usage(con, "claim", key, "new_record", ticket_id)
            con.execute("UPDATE request SET answered=1 WHERE subject_key=?",
                        (key,))
        # 261216-189: files가 비어 있어도 완료 티켓 핵심 사실 3줄을 공유/조사지도/에 100% 자동 적재
        if ticket_id:
            _saved = append_survey_fact_3lines(
                ticket_id, summary=summary, files=files,
                evidence_path=evidence_path, agent=agent, share_root=share_root)
            if _saved:
                record_usage(con, "done", f"survey_map:{ticket_id}", "new_record", ticket_id)
                if not files:
                    added += 1
        con.commit()
    except Exception:
        pass
    return added


def has_completion_record(con, ticket_id):
    if not ticket_id:
        return False
    _tok = _db_snapshot_token(con) if _cache_enabled() else None
    _hit = _cache_get("has_completion_record", (str(ticket_id),), _tok)
    if _hit is not _MISS:
        return _hit
    try:
        _val = bool(con.execute(
            "SELECT 1 FROM observation WHERE ticket_id=? LIMIT 1",
            (ticket_id,)).fetchone())
    except Exception:
        return False
    _cache_put("has_completion_record", (str(ticket_id),), _tok, _val)
    return _val


def rule_candidates(con, threshold=3, out_path=None):
    """같은 대상에서 없음·못 함이 3번 반복되면 규칙 후보로 자동 승격한다.
    새 타이머 없이 report/backfill 이 불릴 때만 돈다(멱등)."""
    rows = failure_candidates(con, threshold)
    if not rows:
        return []
    out = pathlib.Path(out_path) if out_path else (
        pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/지표") /
        "규칙후보_조사기록.md")
    existing = out.read_text(encoding="utf-8", errors="ignore") if out.exists() else ""
    added = []
    lines = []
    for r in rows:
        tag = r["key"]
        if tag in existing:
            continue
        lines.append(f"- [조사기록 승격] `{tag}` — 못 한 기록 {r['n']}회 반복 "
                     f"· 다시 조사하지 말고 선행 조건부터 확인 "
                     f"(지문: 조사기록승격-{abs(hash(tag)) % 10**10})")
        added.append(tag)
    if lines:
        try:
            out.parent.mkdir(parents=True, exist_ok=True)
            head = "" if out.exists() else "# 규칙 후보 — 조사기록 실패 반복 승격\n\n"
            with out.open("a", encoding="utf-8") as f:
                f.write(head + "\n".join(lines) + "\n")
        except Exception:
            return []
    return added


def stats(con):
    _tok = _db_snapshot_token(con) if _cache_enabled() else None
    _hit = _cache_get("stats", (), _tok)
    if _hit is not _MISS:
        return _hit
    q = lambda sql: con.execute(sql).fetchone()[0]
    _val = {
        "subjects": q("SELECT COUNT(*) FROM subject"),
        "observations": q("SELECT COUNT(*) FROM observation"),
        "confirmed": q("SELECT COUNT(*) FROM observation WHERE verdict='confirmed'"),
        "unconfirmed": q("SELECT COUNT(*) FROM observation WHERE verdict='unconfirmed'"),
        "requests": q("SELECT COUNT(*) FROM request"),
        "unresolved": q("SELECT COUNT(*) FROM request WHERE answered=0"),
        "tickets": q("SELECT COUNT(DISTINCT ticket_id) FROM observation"),
    }
    _cache_put("stats", (), _tok, _val)
    return _val


# ---- 과거분 적재: 티켓 본문의 사실 카드 절을 읽기만 해서 옮긴다 ----
CARD_HEAD = re.compile(r"## 🧾 지원팀 사실 카드 \(기계 확인 · (\d{4}-\d{2}-\d{2}) (\d{2}:\d{2})\)")
EXISTS_RE = re.compile(r"^- `([^`]+)` 있음 · (\d+)줄 · ([\d-]+ [\d:]+)에 수정 · (\d+)바이트")
MISSING_RE = re.compile(r"^- `([^`]+)` 없음")
PLACEHOLDER_RE = re.compile(r"^- `([^`]+)` 날짜 자리표시자")
HTTP_RE = re.compile(r"^- `([^`]+)` → HTTP (\S+)")
ID_RE = re.compile(r"^id:\s*\"?([^\"\n]+)\"?", re.M)


def backfill(con, queue=Q):
    added = scanned = cards = 0
    for sub in ("대기", "진행중", "보류", "완료"):
        base = queue / sub
        if not base.exists():
            continue
        for p in sorted(base.rglob("*.md")):
            if ".bak" in p.name:
                continue
            scanned += 1
            try:
                text = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if "지원팀 사실 카드" not in text:
                continue
            m = ID_RE.search(text[:2000])
            ticket_id = m.group(1).strip() if m else p.stem
            # 카드 절만 본다(다음 ## 절 전까지). 카드가 여럿이면 각각.
            for sec in re.split(r"(?=## 🧾 지원팀 사실 카드)", text)[1:]:
                head = CARD_HEAD.search(sec)
                if not head:
                    continue
                cards += 1
                ts = f"{head.group(1)}T{head.group(2)}:00+09:00"
                body = re.split(r"\n## ", sec)[0]
                for line in body.splitlines():
                    line = line.strip()
                    em = EXISTS_RE.match(line)
                    if em:
                        added += record_observation(
                            con, "file", em.group(1),
                            f"있음 · {em.group(2)}줄 · {em.group(3)}에 수정 · {em.group(4)}바이트",
                            "confirmed", ticket_id, "scout", ts,
                            "fact_card_backfill", str(p))
                        continue
                    mm = MISSING_RE.match(line)
                    if mm:
                        added += record_observation(
                            con, "file", mm.group(1), "없음 — 지목된 경로가 저장소에 없음",
                            "unconfirmed", ticket_id, "scout", ts,
                            "fact_card_backfill", str(p))
                        continue
                    pm = PLACEHOLDER_RE.match(line)
                    if pm:
                        added += record_observation(
                            con, "file", pm.group(1), "날짜 자리표시자 — 실제 날짜 미확정",
                            "unconfirmed", ticket_id, "scout", ts,
                            "fact_card_backfill", str(p))
                        continue
                    hm = HTTP_RE.match(line)
                    if hm:
                        ok = hm.group(2) == "200"
                        added += record_observation(
                            con, "url", hm.group(1), f"HTTP {hm.group(2)}",
                            "confirmed" if ok else "unconfirmed",
                            ticket_id, "scout", ts, "fact_card_backfill", str(p))
    con.commit()
    return {"scanned_tickets": scanned, "cards": cards, "added": added}


def record_from_card(result, agent="scout"):
    """scout_fact_card.py 실행 끝에서 부른다. 실패해도 본 작업을 막지 않는다."""
    try:
        con = connect()
        ts = now_iso()
        added = 0
        for f in result.get("files", []):
            key = f.get("resolved") or f.get("target")
            record_request(con, key, asked_by=agent,
                           ticket_id=result.get("id"), answered=1, ts=ts)
            if f.get("exists"):
                if f.get("cited") and f.get("cited_claim"):
                    # 261215-188: 저장소 인용분은 주장을 새로 만들지 않는다.
                    # 같은 주장으로 들어가므로 전역 중복 차단이 마지막 확인 시각만 갱신한다.
                    claim = f["cited_claim"]
                else:
                    claim = (f"있음 · {f.get('lines')}줄 · {f.get('mtime')}에 수정 "
                             f"· {f.get('size')}바이트")
                verdict = "confirmed"
            elif f.get("unresolved"):
                claim, verdict = "날짜 자리표시자 — 실제 날짜 미확정", "unconfirmed"
            else:
                claim, verdict = "없음 — 지목된 경로가 저장소에 없음", "unconfirmed"
            _add = record_observation(
                con, "file", key, claim, verdict, result.get("id"), agent, ts,
                "scout_fact_card", result.get("file"))
            added += _add
            # 261215-194: 네 길 중 사실 카드 길의 조회·인용·중복차단 숫자
            record_usage(con, "factcard", key, "looked", result.get("id"), ts)
            if f.get("cited"):
                record_usage(con, "factcard", key, "cited", result.get("id"), ts)
                record_usage(con, "factcard", key, "skipped", result.get("id"), ts)
            elif _add:
                record_usage(con, "factcard", key, "new_record", result.get("id"), ts)
            else:
                record_usage(con, "factcard", key, "dup_blocked", result.get("id"), ts)
        for u in result.get("pages", []):
            record_request(con, u.get("target"), asked_by=agent,
                           ticket_id=result.get("id"), answered=1, ts=ts)
            added += record_observation(
                con, "url", u.get("target"), f"HTTP {u.get('status')}",
                "confirmed" if u.get("status") == 200 else "unconfirmed",
                result.get("id"), agent, ts, "scout_fact_card", result.get("file"))
            record_usage(con, "factcard", u.get("target"), "looked", result.get("id"), ts)
        con.commit()
        con.close()
        return added
    except Exception:
        return -1


def dedupe(con, db_path=None, dry_run=False):
    """261215-188 3단계: 부풀려진 중복 관측을 정리한다.

    같은 대상·같은 주장은 가장 최근 기록 하나만 남긴다(그 기록의 ts 는
    마지막 확인 시각이라 정보 손실이 없다). 서로 다른 주장·대상은 그대로 둔다.
    정리 전에 DB 파일 사본을 남기고, 정리 전후 건수를 돌려준다.
    """
    before = con.execute("SELECT COUNT(*) FROM observation").fetchone()[0]
    distinct = con.execute(
        "SELECT COUNT(*) FROM (SELECT subject_id, claim FROM observation "
        "GROUP BY subject_id, claim)").fetchone()[0]
    dbp = pathlib.Path(db_path) if db_path else DB_PATH
    backup = None
    if not dry_run and dbp.exists() and before > distinct:
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        backup = dbp.with_name(dbp.name + f".bak_kr5_dedupe_{stamp}")
        src = sqlite3.connect(str(dbp), timeout=15)
        dst = sqlite3.connect(str(backup), timeout=15)
        with dst:
            src.backup(dst)
        dst.close()
        src.close()
        con.execute(
            "DELETE FROM observation WHERE id NOT IN ("
            "SELECT id FROM observation o1 WHERE o1.id = ("
            "SELECT o2.id FROM observation o2 "
            "WHERE o2.subject_id=o1.subject_id AND o2.claim=o1.claim "
            "ORDER BY o2.ts DESC, o2.id DESC LIMIT 1))")
        con.commit()
    after = con.execute("SELECT COUNT(*) FROM observation").fetchone()[0]
    return {"before": before, "distinct": distinct, "after": after,
            "removed": before - after,
            "backup": str(backup) if backup else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["init", "backfill", "stats", "report",
                                    "unresolved", "recent", "history", "request",
                                    "dedupe", "filecheck", "usage", "promote",
                                    "sync-index", "gate", "records",
                                    "plan", "freshness", "cache"])
    ap.add_argument("key", nargs="?")
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--by", default="muse_2")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    con = connect()
    if a.cmd == "init":
        print(f"초기화 완료: {DB_PATH}")
    elif a.cmd == "backfill":
        r = backfill(con)
        print(f"과거 적재: 티켓 {r['scanned_tickets']}건 훑음 · 사실 카드 {r['cards']}장 "
              f"· 새 기록 {r['added']}건")
        try:
            _got = rule_candidates(con)
            print(f"규칙 후보 승격: {len(_got)}건")
        except Exception:
            pass
        print(stats(con))
    elif a.cmd == "stats":
        print(stats(con))
    elif a.cmd == "records":
        sr = survey_records_summary(con, days=a.days)
        print(f"조사 기록 한 표: 총 {sr['total_records']}건 · 인용 {sr['cited_records']}건 "
              f"· 키워드 정리 대상 {sr['keyword_cleanup_targets']}건 · 낡음 {sr['stale_records']}건 "
              f"· 최근 {a.days}일 인용비율 {sr['cite_rate']} (중복차단 {sr['dup_blocked']}건)")
    elif a.cmd == "usage":
        u = usage_stats(con, days=a.days)
        print(f"조사기록 활용(최근 {a.days}일): 조회 {u['looked']} · 인용 {u['cited']} "
              f"· 건너뜀 {u['skipped']} · 중복 차단 {u['dup_blocked']} "
              f"· 새 기록 {u['new_record']} · 기록 없이 조사한 티켓 {u['no_record_tickets']}건")
        print("  길별: " + (" · ".join(f"{k} {v}" for k, v in u["by_path"].items()) or "없음"))
    elif a.cmd == "promote":
        got = rule_candidates(con)
        print(f"규칙 후보로 승격: {len(got)}건" + (" — " + ", ".join(got) if got else ""))
    elif a.cmd == "report":
        s = stats(con)
        total = s["observations"] or 1
        print(f"조사 기록 {s['observations']}건 (대상 {s['subjects']}개 · "
              f"티켓 {s['tickets']}건) · 확인 {s['confirmed']}건"
              f"({s['confirmed'] * 100 // total}%) · 못 한 것 {s['unconfirmed']}건 "
              f"· 미해결 요청 {s['unresolved']}건")
        for r in failure_candidates(con):
            print(f"규칙 승격 후보: {r['key']} — 못 한 기록 {r['n']}회")
        try:
            _got = rule_candidates(con)
            if _got:
                print(f"규칙 후보 승격: {len(_got)}건")
        except Exception:
            pass
    elif a.cmd == "unresolved":
        rows = unresolved_requests(con)
        print(f"미해결 요청 {len(rows)}건")
        for r in rows:
            print(f"- {r['ts']} {r['asked_by']} → {r['subject_key']} (티켓 {r['ticket_id']})")
    elif a.cmd == "recent":
        row = recent_confirmed(con, a.key, a.days)
        if row:
            print(f"최근 기록 있음({a.days}일 안) — 다시 조사하지 말고 인용: "
                  f"{row['key']} · {row['claim']} · {row['ts']} · 티켓 {row['ticket_id']}")
        else:
            print(f"최근 {a.days}일 안 확인 기록 없음: {a.key}")
    elif a.cmd == "history":
        rows = file_history(con, a.key)
        print(f"이력 {len(rows)}건: {a.key}")
        for r in rows:
            print(f"- {r['ts']} [{r['verdict']}] {r['claim']} (티켓 {r['ticket_id']})")
    elif a.cmd == "dedupe":
        r = dedupe(con, dry_run=a.dry_run)
        print(f"중복 정리: 전 {r['before']}건 → 후 {r['after']}건 "
              f"· 서로 다른 기록 {r['distinct']}건 · 지운 줄 {r['removed']}건"
              + (" (미리보기라 쓰지 않음)" if a.dry_run else ""))
        if r["backup"]:
            print(f"정리 전 백업: {r['backup']}")
    elif a.cmd == "filecheck":
        # 261215-188 1단계 확인용: 저장소를 먼저 보고, 수정 시각이 같으면 인용만.
        p = pathlib.Path(os.path.expanduser(a.key or ""))
        if not p.exists():
            print(f"파일 없음: {a.key}")
        else:
            mt = time.strftime("%Y-%m-%d %H:%M", time.localtime(p.stat().st_mtime))
            row = fresh_record_for_file(con, str(p.resolve()), mt, a.days)
            if row:
                print(f"건너뜀(저장소 인용): {p} · 수정 시각 {mt} 그대로 · "
                      f"{row['claim']} · 기록 {row['ts']} · 티켓 {row['ticket_id']}")
            else:
                print(f"다시 확인 필요: {p} · 수정 시각 {mt} — 7일 안 같은 시각 기록 없음")
    elif a.cmd == "request":
        record_request(con, a.key, asked_by=a.by)
        con.commit()
        print(f"요청 남김: {a.key}")
    elif a.cmd == "sync-index":
        r = sync_survey_index()
        print(f"조사지도 단일 색인 동기화 완료: 조사지도 {r['survey_count']} · "
              f"조사기록 {r['record_count']} · 핵심증거 {r['evidence_count']} · "
              f"큐증거 {r['queue_evidence_count']} (신규 보강 {r['added_survey']}건)")
    elif a.cmd == "gate":
        g = check_reinvestigation_gate(con, a.key or "", days=a.days)
        if os.getenv("SOL2_STATUS_V1", "1") != "0" and g.get("status") in ("ERROR", "STALE"):
            print("[조사기록 %s] 최신 근거를 확인할 수 없습니다." % g["status"])
            con.close()
            return 5
        if g.get("status") == "BLOCKED":
            print(f"[조사지도 차단] 금지경로·DDL/쓰기 조회는 막힙니다(map1): {a.key} ({g.get('reason')})")
            con.close()
            return 4
        if g["blocked"] and not a.force:
            print(f"[재조사 차단] 이미 조사지도/기록에 확인된 대상입니다: {a.key}")
            for h in g["hits"]:
                print(f"  - [{h['source']}] {h['key']} — {h['summary']} ({h['ts']})")
            print("  -> 중복 탐색을 중단하고 위 기록을 인용하세요(정말 다시 확인해야 하면 --force).")
            con.close()
            return 3
        print(f"[신규 조사 허용] 기확인 기록 없음: {a.key}")
    elif a.cmd == "plan":
        # 261227-365 (92·T53): 핵심 읽기 쿼리 EXPLAIN QUERY PLAN · SCAN TABLE 경고
        r = scan_table_warnings(con)
        print(f"EXPLAIN QUERY PLAN: 쿼리 {r['checked']}개 · SCAN {r['scan_count']} · "
              f"SCAN TABLE {r['table_scan_count']}")
        for w in r["warnings"]:
            print(f"  ⚠ SCAN TABLE — {w['name']}: {w['warning']}")
        if not r["warnings"]:
            print("  ✓ 풀 테이블 스캔(SCAN TABLE) 0건")
    elif a.cmd == "freshness":
        # 261227-365 (S64·S65·S73): research_fts 색인·조사지도 INDEX.md·Drive 왕복 확인 요약
        print(json.dumps(index_freshness(con), ensure_ascii=False, indent=1))
    elif a.cmd == "cache":
        # 261227-365 (142): 정본 조회 캐시 적중/미스 통계
        print(json.dumps(cache_stats(), ensure_ascii=False))
    con.close()
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    raise SystemExit(main())
