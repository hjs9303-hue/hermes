#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lesson_reuse_0tok.py — 0토큰 교훈 자동 매칭·재사용 연결 도구 (kg.db hive_lessons).

증상/대상파일 키워드로 hive_lessons 의 적용 가능한 해결법(fix)을 매칭해 돌려주고,
`--apply-reuse --id <id> --event-key <unique>` 로 같은 사건(event_key)은 딱 한 번만
`reuse_count = COALESCE(reuse_count, 0) + 1` 안전 집계한다.

- 새 서버·새 DB 없음: 기존 ~/.hermes/data/kg.db 만 읽기(mode=ro) / 안전 업데이트.
- r80_meta·decision_cache 우선(scope 가점), archived=0·state 비(merged/retired)·실제 fix 만 후보.
- 중복 집계 방지: kg.db 내 `lesson_reuse_events(event_key PRIMARY KEY)` + BEGIN IMMEDIATE 트랜잭션.
- 운영 DB 첫 쓰기 전 ~/.hermes/backups/pickle_3/270102_lesson_reuse/ 에 백업 1개 자동 생성(idempotent).
- 롤백: LESSON_REUSE_0TOK=0 → 읽기·쓰기 없이 즉시 exit 0.

사용
  python3 lesson_reuse_0tok.py "r80:ui-bug-scan:rc_fail"
  python3 lesson_reuse_0tok.py --query "work_core.py 조용한 IO 실패" --files work_core.py --json
  python3 lesson_reuse_0tok.py --apply-reuse --id 315 --event-key 270102:ticket:abc:315
  python3 lesson_reuse_0tok.py --self-test
  python3 lesson_reuse_0tok.py --backup
  python3 lesson_reuse_0tok.py --stats
공통: --db PATH (격리용), --limit N, --scope r80_meta,decision_cache, --min-score F, --json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

FLAG = "LESSON_REUSE_0TOK"
PRIORITY_SCOPES = ("r80_meta", "decision_cache")
SCOPE_BOOST = {"r80_meta": 1.6, "decision_cache": 1.4}
SCOPE_ORDER = {"r80_meta": 0, "decision_cache": 1}
EXCLUDED_STATES = ("merged", "retired")
EVENTS_TABLE = "lesson_reuse_events"
BACKUP_REL = "backups/pickle_3/270102_lesson_reuse"
PLACEHOLDER_FIX_PREFIXES = ("[후보]", "[미해결]", "[자동감지]", "원인 점검 후", "원인 확인 후")
MIN_SCORE = 2.0
DEFAULT_LIMIT = 5

_WORD_RE = re.compile(r"[0-9a-zA-Z가-힣]+")
_FILE_RE = re.compile(
    r"[0-9A-Za-z_./-]+\.(?:py|js|mjs|html|htm|json|md|sh|yaml|yml|css|db|txt|ts)", re.I
)
_STOP_TOKENS = {
    "py", "js", "md", "sh", "db", "txt", "css", "html", "htm", "json", "yaml", "yml", "ts",
    "mjs", "the", "and", "for", "with", "from", "this", "that", "none", "null",
}


# ── 기본 유틸 ────────────────────────────────────────────────────────────────
def flag_enabled() -> bool:
    """LESSON_REUSE_0TOK=0/false/off/no → False (즉시 롤백)."""
    return os.environ.get(FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def hermes_home() -> Path:
    return Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes"))


def default_db_path() -> Path:
    return hermes_home() / "data" / "kg.db"


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S+09:00", time.localtime())


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ── 키워드/파일 토큰화 ───────────────────────────────────────────────────────
def tokenize(text) -> set:
    out = set()
    for w in _WORD_RE.findall(str(text or "").lower()):
        if len(w) < 2 or w.isdigit() or w in _STOP_TOKENS:
            continue
        out.add(w)
    return out


def parse_target_files(raw) -> list:
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        return [str(x).strip() for x in raw if str(x).strip()]
    s = str(raw).strip()
    if not s:
        return []
    try:
        v = json.loads(s)
        if isinstance(v, list):
            return [str(x).strip() for x in v if str(x).strip()]
        if isinstance(v, str):
            return [v.strip()] if v.strip() else []
    except Exception:
        pass
    return [p.strip() for p in re.split(r"[,\s]+", s) if p.strip()]


def query_file_basenames(files, query) -> list:
    names = []
    raw_items = []
    if files:
        if isinstance(files, str):
            raw_items = [files]
        else:
            raw_items = list(files)
    for item in raw_items:
        for piece in re.split(r"[,\s]+", str(item or "").strip()):
            if piece:
                names.append(os.path.basename(piece.replace("\\", "/").rstrip("/")).lower())
    for m in _FILE_RE.findall(str(query or "")):
        names.append(os.path.basename(m).lower())
    seen = []
    for n in names:
        if n and n not in seen:
            seen.append(n)
    return seen


def _tok_hit(tok: str, toks: set, text_low: str) -> bool:
    if tok in toks:
        return True
    if len(tok) >= 3 and tok in text_low:
        return True
    return False


# ── 읽기 전용 로딩·매칭 ──────────────────────────────────────────────────────
def _ro_connect(db_path) -> sqlite3.Connection:
    con = sqlite3.connect("file:%s?mode=ro" % str(db_path), uri=True, timeout=5.0)
    con.row_factory = sqlite3.Row
    return con


def _load_rows(db_path, scopes=None) -> list:
    con = _ro_connect(db_path)
    try:
        cols = {c[1] for c in con.execute("PRAGMA table_info(hive_lessons)").fetchall()}
        ac_sel = "apply_condition" if "apply_condition" in cols else "'' AS apply_condition"
        dc_sel = "disproof_condition" if "disproof_condition" in cols else "'' AS disproof_condition"
        cur = con.execute(
            "SELECT id, scope, symptom, fix, target_files, hits, archived, state, "
            "confidence, pinned, reuse_count, decision_id, " + ac_sel + ", " + dc_sel + " "
            "FROM hive_lessons WHERE COALESCE(archived, 0) = 0"
        )
        rows = []
        for r in cur.fetchall():
            scope = str(r["scope"] or "")
            if scopes and scope not in scopes:
                continue
            state = str(r["state"] or "active").strip().lower()
            if state in EXCLUDED_STATES:
                continue
            fix = str(r["fix"] or "").strip()
            if not fix:
                continue
            if fix.startswith(PLACEHOLDER_FIX_PREFIXES):
                continue
            rows.append(
                {
                    "id": int(r["id"]),
                    "scope": scope,
                    "symptom": str(r["symptom"] or ""),
                    "fix": fix,
                    "target_files": parse_target_files(r["target_files"]),
                    "hits": int(r["hits"] or 0),
                    "state": state,
                    "confidence": float(r["confidence"] if r["confidence"] is not None else 0.6),
                    "pinned": int(r["pinned"] or 0),
                    "reuse_count": int(r["reuse_count"] or 0),
                    "decision_id": str(r["decision_id"] or ""),
                    "apply_condition": str(r["apply_condition"] or "").strip(),
                    "disproof_condition": str(r["disproof_condition"] or "").strip(),
                }
            )
        return rows
    finally:
        con.close()


def _score_row(row: dict, q_tokens: set, q_files: list, q_norm: str, q_low: str):
    symptom = row["symptom"]
    s_low = symptom.lower()
    s_norm = re.sub(r"\s+", " ", s_low).strip()
    fix_low = row["fix"].lower()[:4000]
    tfiles = row["target_files"]
    tf_low = [str(p).strip().lower() for p in tfiles if str(p).strip()]
    tf_base = {os.path.basename(p.replace("\\", "/").rstrip("/")) for p in tf_low}

    sym_toks = tokenize(symptom)
    sym_hits = [t for t in q_tokens if _tok_hit(t, sym_toks, s_low)]

    fix_toks = tokenize(row["fix"][:2000])
    fix_hits = [t for t in q_tokens if t not in sym_hits and _tok_hit(t, fix_toks, fix_low)]

    file_score = 0.0
    file_hits = 0
    for qf in q_files:
        if qf in tf_base:
            file_score += 6.0
            file_hits += 1
        elif any(qf in p for p in tf_low):
            file_score += 4.0
            file_hits += 1
        if qf and len(qf) >= 4 and qf in s_low:
            file_score += 2.5
            file_hits += 1

    exact_bonus = 0.0
    if q_norm:
        bare = s_norm.split(" ---")[0].strip()
        if q_norm == s_norm or q_norm == bare or s_norm.startswith(q_norm + " ---"):
            exact_bonus = 8.0
        elif len(q_norm) >= 8 and q_norm in s_low:
            exact_bonus = 2.5

    has_signal = bool(sym_hits) or file_hits > 0 or exact_bonus > 0
    if not has_signal:
        return None

    base = 2.5 * len(sym_hits) + 0.5 * sum(1 for t in sym_hits if len(t) >= 5)
    base += file_score + exact_bonus + min(1.0, 0.25 * len(fix_hits))

    score = base + SCOPE_BOOST.get(row["scope"], 0.0)
    score += 0.30 * max(0.0, min(1.0, row["confidence"]))
    score += 0.15 * min(math.log1p(max(row["hits"], 0)) / 5.0, 1.0)
    score += 0.10 * min(math.log1p(max(row["reuse_count"], 0)), 1.0)
    # LOOP_WIRE_270102: apply_condition / disproof_condition 실사용 반영 (LESSON_REUSE_COND_V1=0 롤백)
    if os.getenv("LESSON_REUSE_COND_V1", "1").strip() != "0":
        _dc = str(row.get("disproof_condition") or "").strip()
        if _dc:
            _dc_toks = tokenize(_dc[:400])
            if _dc_toks and len(_dc_toks & q_tokens) >= 2:
                return None  # 270102 아스트라 적발: 제외 조건 시 float 비교 TypeError 방지
        _ac = str(row.get("apply_condition") or "").strip()
        if _ac:
            _ac_toks = tokenize(_ac[:400])
            if _ac_toks and (_ac_toks & q_tokens):
                score += 0.60
            elif _ac_toks:
                score -= 0.40
    if row["pinned"]:
        score += 0.15
    return score


def match_lessons(
    db_path,
    query_text: str = "",
    files=None,
    scopes=None,
    limit: int = DEFAULT_LIMIT,
    min_score: float = MIN_SCORE,
) -> list:
    """증상/대상파일 키워드로 적용 가능한 교훈을 점수순 반환(읽기 전용)."""
    if not flag_enabled():
        return []
    db_path = Path(db_path)
    if not db_path.is_file():
        raise FileNotFoundError(str(db_path))
    q = str(query_text or "").strip()
    q_tokens = tokenize(q)
    q_files = query_file_basenames(files, q)
    q_low = q.lower()
    q_norm = re.sub(r"\s+", " ", q_low).strip()
    if not q_tokens and not q_files:
        return []

    scored = []
    for row in _load_rows(db_path, scopes=scopes):
        sc = _score_row(row, q_tokens, q_files, q_norm, q_low)
        if sc is None or sc < min_score:
            continue
        item = dict(row)
        item["score"] = round(sc, 3)
        scored.append(item)

    scored.sort(
        key=lambda r: (
            -r["score"],
            SCOPE_ORDER.get(r["scope"], 2),
            -r["hits"],
            r["id"],
        )
    )
    if limit and limit > 0:
        scored = scored[:limit]
    return scored


def stats(db_path) -> dict:
    if not flag_enabled():
        return {"ok": True, "skipped": "LESSON_REUSE_0TOK=0"}
    db_path = Path(db_path)
    if not db_path.is_file():
        raise FileNotFoundError(str(db_path))
    con = _ro_connect(db_path)
    try:
        total = con.execute("SELECT COUNT(*) FROM hive_lessons").fetchone()[0]
        reused = con.execute(
            "SELECT COUNT(*) FROM hive_lessons WHERE COALESCE(reuse_count, 0) > 0"
        ).fetchone()[0]
        reuse_sum = con.execute(
            "SELECT COALESCE(SUM(COALESCE(reuse_count, 0)), 0) FROM hive_lessons"
        ).fetchone()[0]
        tbls = {
            r[0]
            for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        events = 0
        if EVENTS_TABLE in tbls:
            events = con.execute("SELECT COUNT(*) FROM %s" % EVENTS_TABLE).fetchone()[0]
        by_scope = {}
        for r in con.execute(
            "SELECT scope, COUNT(*), COALESCE(SUM(COALESCE(reuse_count,0)),0) "
            "FROM hive_lessons WHERE COALESCE(archived,0)=0 GROUP BY scope ORDER BY COUNT(*) DESC"
        ).fetchall():
            by_scope[r[0]] = {"rows": int(r[1]), "reuse_sum": int(r[2])}
        return {
            "ok": True,
            "db": str(db_path),
            "total": int(total),
            "reused_rows": int(reused),
            "reuse_sum": int(reuse_sum),
            "events": int(events),
            "applicable": len(_load_rows(db_path)),
            "by_scope": by_scope,
        }
    finally:
        con.close()


# ── 백업 ─────────────────────────────────────────────────────────────────────
def backup_dir() -> Path:
    return hermes_home() / BACKUP_REL


def make_backup(db_path=None, force: bool = False) -> dict:
    """운영 kg.db 안전 백업 1개 생성(sqlite3 backup API, 읽기 전용 원본). 이미 있으면 재사용."""
    db = Path(db_path) if db_path else default_db_path()
    if not db.is_file():
        raise FileNotFoundError(str(db))
    bdir = backup_dir()
    bdir.mkdir(parents=True, exist_ok=True)
    existing = sorted(
        p for p in bdir.iterdir() if p.is_file() and p.name.startswith("kg.db.") and p.name.endswith(".bak")
    )
    if existing and not force:
        return {
            "ok": True,
            "created": False,
            "path": str(existing[0]),
            "sha256": sha256_file(existing[0]),
        }
    stamp = time.strftime("%Y%m%d_%H%M%S")
    dest = bdir / ("kg.db.lesson_reuse_%s.bak" % stamp)
    src = sqlite3.connect("file:%s?mode=ro" % str(db), uri=True, timeout=10.0)
    try:
        src_count = src.execute("SELECT COUNT(*) FROM hive_lessons").fetchone()[0]
        dst = sqlite3.connect(str(dest))
        try:
            src.backup(dst)
            # 백업 파일은 단일 파일 자립형으로(DELETE 저널) 만들어 -wal/-shm 사이드카를 남기지 않는다.
            dst.execute("PRAGMA journal_mode=DELETE")
            qc = dst.execute("PRAGMA quick_check").fetchone()[0]
        finally:
            dst.close()
    finally:
        src.close()
    chk = sqlite3.connect("file:%s?mode=ro&immutable=1" % str(dest), uri=True, timeout=5.0)
    try:
        bak_count = chk.execute("SELECT COUNT(*) FROM hive_lessons").fetchone()[0]
    finally:
        chk.close()
    if qc != "ok" or bak_count != src_count:
        raise RuntimeError("backup verification failed (quick_check=%s count=%s/%s)" % (qc, bak_count, src_count))
    try:
        os.chmod(dest, 0o640)
    except OSError:
        pass
    return {
        "ok": True,
        "created": True,
        "path": str(dest),
        "sha256": sha256_file(dest),
        "quick_check": qc,
        "hive_lessons_rows": int(bak_count),
    }


# ── 재사용 집계(안전 업데이트 + event_key 중복 방지) ────────────────────────
def apply_reuse(db_path, lesson_id: int, event_key: str, ts: str | None = None) -> dict:
    if not flag_enabled():
        return {"ok": True, "skipped": "LESSON_REUSE_0TOK=0"}
    db_path = Path(db_path)
    if not db_path.is_file():
        return {"ok": False, "error": "db_not_found", "db": str(db_path)}
    event_key = str(event_key or "").strip()
    if not event_key:
        return {"ok": False, "error": "event_key_required"}
    if len(event_key) > 200:
        return {"ok": False, "error": "event_key_too_long(<=200)"}
    try:
        lesson_id = int(lesson_id)
    except (TypeError, ValueError):
        return {"ok": False, "error": "invalid_id"}
    if lesson_id <= 0:
        return {"ok": False, "error": "invalid_id"}
    ts = ts or now_iso()

    con = sqlite3.connect(str(db_path), timeout=10.0, isolation_level=None)
    try:
        con.execute("PRAGMA busy_timeout=10000")
        con.execute("BEGIN IMMEDIATE")
        cols = {r[1] for r in con.execute("PRAGMA table_info(hive_lessons)").fetchall()}
        if "reuse_count" not in cols:
            con.execute("ROLLBACK")
            return {"ok": False, "error": "reuse_count_column_missing"}
        row = con.execute(
            "SELECT id, scope, COALESCE(state,'active'), COALESCE(archived,0), "
            "COALESCE(reuse_count,0) FROM hive_lessons WHERE id=?",
            (lesson_id,),
        ).fetchone()
        if not row:
            con.execute("ROLLBACK")
            return {"ok": False, "error": "lesson_not_found", "id": lesson_id}
        if int(row[3] or 0) != 0:
            con.execute("ROLLBACK")
            return {"ok": False, "error": "lesson_archived", "id": lesson_id}
        if str(row[2] or "active").lower() in EXCLUDED_STATES:
            con.execute("ROLLBACK")
            return {"ok": False, "error": "lesson_state_%s" % row[2], "id": lesson_id}

        con.execute(
            "CREATE TABLE IF NOT EXISTS %s ("
            "event_key TEXT PRIMARY KEY, lesson_id INTEGER NOT NULL, applied_ts TEXT NOT NULL)"
            % EVENTS_TABLE
        )
        cur = con.execute(
            "INSERT OR IGNORE INTO %s(event_key, lesson_id, applied_ts) VALUES (?, ?, ?)"
            % EVENTS_TABLE,
            (event_key, lesson_id, ts),
        )
        if cur.rowcount == 0:
            prev = con.execute(
                "SELECT lesson_id, applied_ts FROM %s WHERE event_key=?" % EVENTS_TABLE,
                (event_key,),
            ).fetchone()
            con.execute("COMMIT")
            return {
                "ok": True,
                "applied": False,
                "duplicate": True,
                "id": lesson_id,
                "event_key": event_key,
                "reuse_count": int(row[4] or 0),
                "first_lesson_id": int(prev[0]) if prev else None,
                "first_applied_ts": prev[1] if prev else None,
            }
        con.execute(
            "UPDATE hive_lessons SET reuse_count = COALESCE(reuse_count, 0) + 1 WHERE id = ?",
            (lesson_id,),
        )
        new_count = int(row[4] or 0) + 1
        con.execute("COMMIT")
        return {
            "ok": True,
            "applied": True,
            "duplicate": False,
            "id": lesson_id,
            "scope": row[1],
            "event_key": event_key,
            "reuse_count_before": int(row[4] or 0),
            "reuse_count": new_count,
        }
    except Exception as e:
        try:
            con.execute("ROLLBACK")
        except Exception:
            pass
        return {"ok": False, "error": "%s: %s" % (type(e).__name__, e), "id": lesson_id}
    finally:
        con.close()


# ── 격리 자체 테스트(/tmp 복제 DB) ───────────────────────────────────────────
def _clone_db(src: Path, dst: Path) -> None:
    src_con = sqlite3.connect("file:%s?mode=ro" % str(src), uri=True, timeout=10.0)
    try:
        dst_con = sqlite3.connect(str(dst))
        try:
            src_con.backup(dst_con)
        finally:
            dst_con.close()
    finally:
        src_con.close()


def _run_script(args, env_extra=None, timeout=30):
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [sys.executable, os.path.abspath(__file__)] + list(args),
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def self_test(source_db=None) -> int:
    """임시 복제 DB(/tmp)에서 매칭 정확도·중복 집계 0·롤백 스위치를 검증한다."""
    checks = []

    def add(name, ok, detail=""):
        checks.append((name, bool(ok), detail))
        print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, (": " + detail) if detail else ""))

    src = Path(source_db) if source_db else default_db_path()
    if not src.is_file():
        print("SELF-TEST FAIL: source db missing: %s" % src)
        return 1

    tmpdir = Path(tempfile.mkdtemp(prefix="lesson_reuse_selftest_", dir="/tmp"))
    clone = tmpdir / "kg_test.db"
    try:
        # 0) 임시 복제(원본은 읽기 전용으로만 열림)
        _clone_db(src, clone)
        ok_clone = clone.is_file() and clone.stat().st_size > 0
        add("clone_db_isolated_tmp", ok_clone, str(clone))

        con = sqlite3.connect(str(clone))
        try:
            # 합성 통제 행 3개(매칭 정확도·우선순위 전용, 복제본에만 존재)
            ts = str(int(time.time()))
            con.execute(
                "INSERT INTO hive_lessons(fingerprint, scope, symptom, fix, target_files, hits, "
                "archived, updated_ts, state, confidence, pinned, reuse_count) "
                "VALUES (?, ?, ?, ?, ?, ?, 0, ?, 'active', 0.6, 0, 0)",
                ("selftest_meta_270102", "r80_meta", "r80:selftest_alpha:rc_fail beta_daemon",
                 "FIX_META_APPLY", "", 1, ts),
            )
            meta_id = con.execute(
                "SELECT id FROM hive_lessons WHERE fingerprint='selftest_meta_270102'"
            ).fetchone()[0]
            con.execute(
                "INSERT INTO hive_lessons(fingerprint, scope, symptom, fix, target_files, hits, "
                "archived, updated_ts, state, confidence, pinned, reuse_count) "
                "VALUES (?, ?, ?, ?, ?, ?, 0, ?, 'active', 0.6, 0, 0)",
                ("selftest_other_270102", "queue_governance",
                 "r80:selftest_alpha:rc_fail beta_daemon", "FIX_OTHER_SCOPE", "", 1, ts),
            )
            other_id = con.execute(
                "SELECT id FROM hive_lessons WHERE fingerprint='selftest_other_270102'"
            ).fetchone()[0]
            con.execute(
                "INSERT INTO hive_lessons(fingerprint, scope, symptom, fix, target_files, hits, "
                "archived, updated_ts, state, confidence, pinned, reuse_count, decision_id) "
                "VALUES (?, 'decision_cache', ?, ?, ?, 1, 0, ?, 'active', 0.9, 0, 0, 'DEC-SELFTEST')",
                ("selftest_dc_270102", "[TEST-1] zq파일매칭전용증상 omega_kw",
                 "FIX_DC_WORKCORE", '["work_core.py"]', ts),
            )
            dc_id = con.execute(
                "SELECT id FROM hive_lessons WHERE fingerprint='selftest_dc_270102'"
            ).fetchone()[0]
            con.commit()
        finally:
            con.close()

        # 1) 우선순위: 같은 증상이면 r80_meta 가 일반 scope 보다 먼저
        res = match_lessons(clone, "selftest_alpha beta_daemon", limit=5)
        ok_prio = bool(res) and res[0]["id"] == meta_id and res[0]["scope"] == "r80_meta" \
            and "FIX_META_APPLY" in res[0]["fix"]
        other_in = any(r["id"] == other_id for r in res)
        add("match_priority_r80_meta_first_synthetic", ok_prio and other_in,
            "top=%s other_in=%s" % (res[0]["id"] if res else None, other_in))

        # 2) decision_cache 대상파일+증상 매칭
        res2 = match_lessons(clone, "zq파일매칭전용증상 omega_kw", files=["work_core.py"], limit=5)
        ok_dc = bool(res2) and res2[0]["id"] == dc_id and res2[0]["scope"] == "decision_cache" \
            and "FIX_DC_WORKCORE" in res2[0]["fix"]
        add("match_decision_cache_file_synthetic", ok_dc,
            "top=%s score=%s" % ((res2[0]["id"], res2[0]["score"]) if res2 else (None, None)))

        # 3) 실제 데이터: r80_meta 최다 hits 증상 그대로 → 그 행이 1위
        con = sqlite3.connect("file:%s?mode=ro" % str(clone), uri=True)
        row = con.execute(
            "SELECT id, symptom FROM hive_lessons WHERE scope='r80_meta' AND COALESCE(archived,0)=0 "
            "AND COALESCE(state,'active') NOT IN ('merged','retired') ORDER BY hits DESC, id LIMIT 1"
        ).fetchone()
        con.close()
        res3 = match_lessons(clone, row[1], limit=3)
        ok_r80 = bool(res3) and res3[0]["id"] == int(row[0]) and res3[0]["scope"] == "r80_meta"
        add("match_r80_exact_real", ok_r80,
            "expect=%s top=%s" % (row[0], res3[0]["id"] if res3 else None))

        # 4) 실제 데이터: decision_cache 대상파일(work_core.py) 매칭
        con = sqlite3.connect("file:%s?mode=ro" % str(clone), uri=True)
        has_wc = con.execute(
            "SELECT COUNT(*) FROM hive_lessons WHERE scope='decision_cache' AND COALESCE(archived,0)=0 "
            "AND target_files LIKE '%work_core.py%' AND COALESCE(reuse_count,0) >= 0"
        ).fetchone()[0]
        con.close()
        if has_wc:
            res4 = match_lessons(clone, "work_core.py 조용한 IO 실패", files=["work_core.py"], limit=5)
            ok_wc = bool(res4) and res4[0]["scope"] == "decision_cache" \
                and "work_core.py" in res4[0]["target_files"]
            add("match_decision_cache_file_real", ok_wc,
                "top_scope=%s" % (res4[0]["scope"] if res4 else None))
        else:
            add("match_decision_cache_file_real", True, "no work_core.py decision_cache rows (skipped)")

        # 5) 무관 질의 → 오매칭 0
        res5 = match_lessons(clone, "zzqxjv_없는키워드_9876", files=["nonexistent_xyz_file.py"], limit=5)
        add("match_negative_zero", len(res5) == 0, "hits=%d" % len(res5))

        # 6) apply-reuse: 첫 호출 +1
        con = sqlite3.connect("file:%s?mode=ro" % str(clone), uri=True)
        base_meta = con.execute("SELECT reuse_count FROM hive_lessons WHERE id=?", (meta_id,)).fetchone()[0]
        base_other = con.execute("SELECT reuse_count FROM hive_lessons WHERE id=?", (other_id,)).fetchone()[0]
        con.close()
        r1 = apply_reuse(clone, meta_id, "selftest:evt:1")
        add("apply_first_increments", r1.get("ok") and r1.get("applied") and not r1.get("duplicate")
            and r1.get("reuse_count") == int(base_meta) + 1, json.dumps(r1, ensure_ascii=False))

        # 7) 동일 event_key 중복 호출 → 중복 집계 0
        r2 = apply_reuse(clone, meta_id, "selftest:evt:1")
        con = sqlite3.connect("file:%s?mode=ro" % str(clone), uri=True)
        after_dup = con.execute("SELECT reuse_count FROM hive_lessons WHERE id=?", (meta_id,)).fetchone()[0]
        ev_rows = con.execute("SELECT COUNT(*) FROM %s WHERE event_key='selftest:evt:1'" % EVENTS_TABLE).fetchone()[0]
        con.close()
        dup_delta = int(after_dup) - (int(base_meta) + 1)
        add("apply_duplicate_same_event_zero", r2.get("ok") and r2.get("duplicate")
            and dup_delta == 0 and ev_rows == 1,
            "delta=%d events=%d" % (dup_delta, ev_rows))

        # 8) 같은 event_key 다른 id → 역시 중복 0(그 id 카운트 불변)
        r3 = apply_reuse(clone, other_id, "selftest:evt:1")
        con = sqlite3.connect("file:%s?mode=ro" % str(clone), uri=True)
        after_cross = con.execute("SELECT reuse_count FROM hive_lessons WHERE id=?", (other_id,)).fetchone()[0]
        con.close()
        add("apply_duplicate_cross_id_zero", r3.get("ok") and r3.get("duplicate")
            and int(after_cross) == int(base_other), "other_count=%s" % after_cross)

        # 9) 새 event_key → 다시 +1
        r4 = apply_reuse(clone, meta_id, "selftest:evt:2")
        con = sqlite3.connect("file:%s?mode=ro" % str(clone), uri=True)
        after_new = con.execute("SELECT reuse_count FROM hive_lessons WHERE id=?", (meta_id,)).fetchone()[0]
        con.close()
        add("apply_new_event_increments", r4.get("ok") and r4.get("applied")
            and int(after_new) == int(base_meta) + 2, "count=%s" % after_new)

        # 10) 동시 호출(2프로세스 같은 event_key) → 정확히 1회만 증가
        before_race = int(after_new)
        env_base = {FLAG: "1"}
        p1 = subprocess.Popen(
            [sys.executable, os.path.abspath(__file__), "--db", str(clone),
             "--apply-reuse", "--id", str(meta_id), "--event-key", "selftest:evt:race"],
            env={**os.environ, **env_base}, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        p2 = subprocess.Popen(
            [sys.executable, os.path.abspath(__file__), "--db", str(clone),
             "--apply-reuse", "--id", str(meta_id), "--event-key", "selftest:evt:race"],
            env={**os.environ, **env_base}, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        o1, e1 = p1.communicate(timeout=30)
        o2, e2 = p2.communicate(timeout=30)
        con = sqlite3.connect("file:%s?mode=ro" % str(clone), uri=True)
        after_race = con.execute("SELECT reuse_count FROM hive_lessons WHERE id=?", (meta_id,)).fetchone()[0]
        race_events = con.execute(
            "SELECT COUNT(*) FROM %s WHERE event_key='selftest:evt:race'" % EVENTS_TABLE
        ).fetchone()[0]
        con.close()
        race_delta = int(after_race) - before_race
        ok_race = p1.returncode == 0 and p2.returncode == 0 and race_delta == 1 and race_events == 1
        add("apply_concurrent_same_event_once", ok_race,
            "rc=%s/%s delta=%d events=%d" % (p1.returncode, p2.returncode, race_delta, race_events))

        # 11) 롤백: LESSON_REUSE_0TOK=0 → apply-reuse 무변경·exit 0
        con = sqlite3.connect("file:%s?mode=ro" % str(clone), uri=True)
        c_before_rb = con.execute("SELECT reuse_count FROM hive_lessons WHERE id=?", (meta_id,)).fetchone()[0]
        con.close()
        rb = _run_script(
            ["--db", str(clone), "--apply-reuse", "--id", str(meta_id), "--event-key", "rollback:evt:1"],
            env_extra={FLAG: "0"},
        )
        con = sqlite3.connect("file:%s?mode=ro" % str(clone), uri=True)
        c_after_rb = con.execute("SELECT reuse_count FROM hive_lessons WHERE id=?", (meta_id,)).fetchone()[0]
        rb_events = con.execute(
            "SELECT COUNT(*) FROM %s WHERE event_key='rollback:evt:1'" % EVENTS_TABLE
        ).fetchone()[0]
        con.close()
        add("rollback_flag_apply_no_change_exit0", rb.returncode == 0
            and int(c_after_rb) == int(c_before_rb) and rb_events == 0,
            "rc=%s count=%s->%s" % (rb.returncode, c_before_rb, c_after_rb))

        # 12) 롤백: 없는 DB 경로로 호출해도 파일 생성·IO 없음(즉시 중단)
        ghost_db = tmpdir / "should_not_exist.db"
        rb2 = _run_script(
            ["--db", str(ghost_db), "--apply-reuse", "--id", "1", "--event-key", "rollback:evt:2"],
            env_extra={FLAG: "0"},
        )
        add("rollback_flag_no_db_touch_exit0", rb2.returncode == 0 and not ghost_db.exists(),
            "rc=%s created=%s" % (rb2.returncode, ghost_db.exists()))

        # 13) 롤백: 매칭 호출도 exit 0(읽기 0)
        rb3 = _run_script(["selftest_alpha beta_daemon", "--db", str(clone)], env_extra={FLAG: "0"})
        add("rollback_flag_match_exit0", rb3.returncode == 0, "rc=%s" % rb3.returncode)

        passed = sum(1 for _, ok, _ in checks if ok)
        total = len(checks)
        print("SELF-TEST %s %d/%d" % ("PASS" if passed == total else "FAIL", passed, total))
        return 0 if passed == total else 1
    finally:
        try:
            shutil.rmtree(tmpdir, ignore_errors=True)
        except Exception:
            pass



# ── 반복 교훈 → 0토큰 자동 검사 (270102-LESSON-08) ────────────────────────────
AUTO_CHECK_SCHEMA = "lesson_auto_checks.v1"
DEFAULT_ALERTS_PATH = "state/scan_meta_alerts.json"
CHECK_SCOPES = ("r80_meta",)


def _norm_r80_symptom(sym) -> str:
    """r80:<scanner>:<kind> 의 숫자(pid·건수)를 # 로 접어 같은 신호를 하나로 묶는다."""
    s = str(sym or "").strip()
    if s.startswith("r80:"):
        return "r80:" + re.sub(r"\d+", "#", s[4:])
    return re.sub(r"\d+", "#", s)


def pattern_check_spec(pattern):
    """r80:<scanner>:<kind> 패턴 → 0토큰 검사 스펙(경보 있으면 rc 1). r80 밖이면 None."""
    s = str(pattern or "").strip()
    if not s.startswith("r80:"):
        return None
    parts = s.split(":", 2)
    if len(parts) != 3 or not parts[1] or not parts[2]:
        return None
    scanner, kind_norm = parts[1], parts[2]
    verify_cmd = (
        "python3 ~/.hermes/scripts/lesson_reuse_0tok.py --check-pattern %s --alerts ~/.hermes/%s"
        % (json.dumps(s, ensure_ascii=False), DEFAULT_ALERTS_PATH)
    )
    return {"scanner": scanner, "kind_norm": kind_norm, "verify_cmd": verify_cmd}


def extract_repeat_patterns(db_path, scopes=CHECK_SCOPES, min_rows=1, limit=10) -> list:
    """hive_lessons 에서 반복 감지된 r80 패턴을 숫자 정규화로 묶어 상위 패턴 목록(읽기 전용)."""
    if not flag_enabled():
        return []
    db_path = Path(db_path)
    if not db_path.is_file():
        raise FileNotFoundError(str(db_path))
    con = _ro_connect(db_path)
    try:
        cur = con.execute(
            "SELECT id, scope, symptom, hits, COALESCE(state,'active') AS state FROM hive_lessons "
            "WHERE COALESCE(archived,0)=0"
        )
        groups = {}
        for r in cur.fetchall():
            scope = str(r["scope"] or "")
            if scopes and scope not in scopes:
                continue
            if str(r["state"] or "active").strip().lower() == "retired":
                continue
            sym = str(r["symptom"] or "").strip()
            if not sym:
                continue
            pat = _norm_r80_symptom(sym)
            g = groups.setdefault(pat, {"pattern": pat, "rows": 0, "hits": 0,
                                        "ids": [], "scopes": set()})
            g["rows"] += 1
            g["hits"] += int(r["hits"] or 0)
            g["ids"].append(int(r["id"]))
            g["scopes"].add(scope)
        out = []
        for g in groups.values():
            if g["rows"] < min_rows:
                continue
            spec = pattern_check_spec(g["pattern"])
            out.append({
                "pattern": g["pattern"],
                "rows": g["rows"],
                "hits": g["hits"],
                "ids": sorted(g["ids"])[:10],
                "scopes": sorted(g["scopes"]),
                "checkable": bool(spec),
                "check": spec,
            })
        out.sort(key=lambda x: (-x["hits"], -x["rows"], x["pattern"]))
        return out[:limit] if limit and limit > 0 else out
    finally:
        con.close()


def check_pattern(pattern, alerts_path=None) -> dict:
    """0토큰 자동 검사: scan_meta_alerts.json 에 그 패턴 경보가 있으면 rc 1, 없으면 0.
    경보 파일이 없거나 깨졌으면 조용히 통과(0)로 두지 않고 rc 2(확인 불가)로 돌려준다."""
    if not flag_enabled():
        return {"ok": True, "skipped": "LESSON_REUSE_0TOK=0", "rc": 0}
    spec = pattern_check_spec(pattern)
    if not spec:
        return {"ok": False, "error": "not_a_checkable_pattern", "pattern": pattern, "rc": 2}
    ap = Path(alerts_path) if alerts_path else (hermes_home() / DEFAULT_ALERTS_PATH)
    if not ap.is_file():
        return {"ok": False, "error": "alerts_file_missing", "alerts": str(ap), "rc": 2}
    try:
        data = json.loads(ap.read_text(encoding="utf-8"))
    except Exception as e:
        return {"ok": False, "error": "alerts_file_invalid: %s" % e, "alerts": str(ap), "rc": 2}
    hits = []
    for a in (data.get("alerts") or []):
        if str(a.get("scanner") or "") != spec["scanner"]:
            continue
        k = re.sub(r"\d+", "#", str(a.get("kind") or ""))
        if k == spec["kind_norm"]:
            hits.append({"scanner": a.get("scanner"), "kind": a.get("kind"),
                         "detail": a.get("detail", "")})
    return {
        "ok": True, "pattern": pattern, "present": bool(hits), "matches": hits,
        "alerts_ts": data.get("ts"), "alerts_path": str(ap),
        "rc": 1 if hits else 0,
    }


def register_pattern_checks(db_path, out_path=None, limit=10, min_rows=1) -> dict:
    """상위 반복 패턴의 0토큰 검사 스펙을 state/lesson_auto_checks.json 에 등록한다."""
    pats = extract_repeat_patterns(db_path, min_rows=min_rows, limit=limit)
    out_p = Path(out_path) if out_path else (hermes_home() / "state" / "lesson_auto_checks.json")
    items = [p for p in pats if p["checkable"]]
    doc = {
        "schema": AUTO_CHECK_SCHEMA,
        "ts": now_iso(),
        "db": str(db_path),
        "alerts": str(hermes_home() / DEFAULT_ALERTS_PATH),
        "count": len(items),
        "patterns": items,
    }
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"ok": True, "out": str(out_p), "count": len(items),
            "patterns": [p["pattern"] for p in items]}


def selftest_patterns() -> int:
    """패턴별 정상·오류 사례로 오탐(0이어야 할 때 1)과 누락(1이어야 할 때 0)을 검증."""
    checks = []

    def add(name, ok, detail=""):
        checks.append((name, bool(ok)))
        print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, (": " + detail) if detail else ""))

    tmpdir = Path(tempfile.mkdtemp(prefix="lesson_auto_check_selftest_", dir="/tmp"))
    try:
        p_norm = tmpdir / "alerts_normal.json"
        p_norm.write_text(json.dumps({"ts": 1, "count": 0, "alerts": []}), encoding="utf-8")
        p_err = tmpdir / "alerts_error.json"
        p_err.write_text(json.dumps({"ts": 1, "count": 1, "alerts": [
            {"scanner": "ui-bug-scan", "kind": "rc_fail", "detail": "rc=1"}]}), encoding="utf-8")
        p_num = tmpdir / "alerts_ratchet.json"
        p_num.write_text(json.dumps({"ts": 1, "count": 1, "alerts": [
            {"scanner": "ratchet", "kind": "scripts_py_unapproved_raise_700_to_701", "count": 3}]}),
            encoding="utf-8")
        p_other = tmpdir / "alerts_other.json"
        p_other.write_text(json.dumps({"ts": 1, "count": 1, "alerts": [
            {"scanner": "data-bug-scan", "kind": "findings", "count": 2}]}), encoding="utf-8")

        # 1) 정상(경보 없음) → rc 0 (오탐 0)
        r = check_pattern("r80:ui-bug-scan:rc_fail", p_norm)
        add("normal_no_alert_rc0", r.get("rc") == 0 and r.get("present") is False)
        # 2) 오류(같은 경보 있음) → rc 1 (누락 0)
        r = check_pattern("r80:ui-bug-scan:rc_fail", p_err)
        add("error_alert_present_rc1", r.get("rc") == 1 and r.get("present") is True)
        # 3) 숫자만 다른 같은 신호(ratchet 700_to_701 ↔ #_to_#) → 정규화 매칭 rc 1
        r = check_pattern("r80:ratchet:scripts_py_unapproved_raise_#_to_#", p_num)
        add("digit_variant_same_signal_rc1", r.get("rc") == 1)
        # 4) 무관한 경보만 있으면 rc 0 (오탐 0)
        r = check_pattern("r80:ui-bug-scan:rc_fail", p_other)
        add("unrelated_alert_rc0", r.get("rc") == 0)
        # 5) 경보 파일 없음 → rc 2 (조용한 통과 금지)
        r = check_pattern("r80:ui-bug-scan:rc_fail", tmpdir / "missing.json")
        add("missing_file_rc2_not_silent_pass", r.get("rc") == 2)
        # 6) 검사 불가 패턴(r80 밖) → rc 2
        r = check_pattern("decision_cache:아무거나", p_norm)
        add("non_r80_pattern_rc2", r.get("rc") == 2)
        # 7) CLI 실전 경로(티켓 verify_cmd 가 부르는 모양) — 오류 rc1 / 정상 rc0
        c_err = _run_script(["--check-pattern", "r80:ui-bug-scan:rc_fail", "--alerts", str(p_err)])
        c_norm = _run_script(["--check-pattern", "r80:ui-bug-scan:rc_fail", "--alerts", str(p_norm)])
        add("cli_verify_error_rc1_normal_rc0",
            c_err.returncode == 1 and c_norm.returncode == 0,
            "err_rc=%s norm_rc=%s" % (c_err.returncode, c_norm.returncode))
        # 8) 롤백 스위치: LESSON_REUSE_0TOK=0 → rc 0(읽기·쓰기 없음)
        c_rb = _run_script(["--check-pattern", "r80:ui-bug-scan:rc_fail", "--alerts", str(p_err)],
                           env_extra={FLAG: "0"})
        add("rollback_flag_rc0", c_rb.returncode == 0)
        # 9) 실제 경보 파일 스모크(있으면 rc 0/1 중 하나, 예외 없음)
        live = hermes_home() / DEFAULT_ALERTS_PATH
        if live.is_file():
            r = check_pattern("r80:ui-bug-scan:rc_fail", live)
            add("live_alerts_smoke_rc01", r.get("rc") in (0, 1), "rc=%s" % r.get("rc"))
        else:
            add("live_alerts_smoke_rc01", True, "live alerts file absent (skipped)")
        passed = sum(1 for _, ok in checks if ok)
        total = len(checks)
        print("PATTERN SELF-TEST %s %d/%d" % ("PASS" if passed == total else "FAIL", passed, total))
        return 0 if passed == total else 1
    finally:
        try:
            shutil.rmtree(tmpdir, ignore_errors=True)
        except Exception:
            pass


# ── CLI ──────────────────────────────────────────────────────────────────────
def _print_matches(matches, query, as_json):
    if as_json:
        print(json.dumps(
            {"ok": True, "query": query, "count": len(matches), "matches": matches},
            ensure_ascii=False, indent=2,
        ))
        return
    if not matches:
        print("매칭 0건 (query=%s)" % query)
        return
    print("매칭 %d건 (query=%s)" % (len(matches), query))
    for i, m in enumerate(matches, 1):
        fix_disp = " ".join(str(m.get("fix", "")).split())
        if len(fix_disp) > 500:
            fix_disp = fix_disp[:500] + "…"
        tf = ", ".join(m.get("target_files") or [])
        print("%d. [id=%s | %s | 점수 %.2f | 재사용 %d회]" % (
            i, m["id"], m["scope"], float(m["score"]), int(m.get("reuse_count") or 0)))
        print("   증상: %s" % " ".join(str(m.get("symptom", "")).split())[:300])
        print("   해결법: %s" % fix_disp)
        if tf:
            print("   대상파일: %s" % tf)
        if m.get("decision_id"):
            print("   결정ID: %s" % m["decision_id"])


def main(argv=None) -> int:
    # 롤백 스위치: 어떤 읽기·쓰기·인자해석보다 먼저 즉시 중단
    if not flag_enabled():
        print("skipped: LESSON_REUSE_0TOK=0 (no read/write)")
        return 0

    p = argparse.ArgumentParser(description="0토큰 교훈 자동 매칭·재사용 연결 도구 (kg.db hive_lessons)")
    p.add_argument("query", nargs="?", default=None, help="증상/키워드 질의")
    p.add_argument("--query", dest="query_opt", default=None)
    p.add_argument("--files", action="append", default=[], help="대상파일(콤마 또는 반복)")
    p.add_argument("--scope", default=None, help="scope 콤마 필터(기본: 전체, r80_meta·decision_cache 우선)")
    p.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
    p.add_argument("--min-score", type=float, default=MIN_SCORE)
    p.add_argument("--json", action="store_true")
    p.add_argument("--db", default=None, help="kg.db 경로(기본 ~/.hermes/data/kg.db)")
    p.add_argument("--self-test", action="store_true")
    p.add_argument("--apply-reuse", action="store_true")
    p.add_argument("--id", type=int, default=None, help="--apply-reuse 대상 lesson id")
    p.add_argument("--event-key", default=None, help="동일 사건 중복 집계 방지 키(필수)")
    p.add_argument("--backup", action="store_true", help="운영 DB 백업 1개 생성(이미 있으면 재사용)")
    p.add_argument("--stats", action="store_true")
    p.add_argument("--patterns", action="store_true", help="반복 교훈 패턴 목록(읽기 전용)")
    p.add_argument("--check-pattern", default=None, help="패턴 0토큰 검사(경보 있으면 rc 1)")
    p.add_argument("--alerts", default=None, help="scan_meta_alerts.json 경로(기본 ~/.hermes/state/)")
    p.add_argument("--register-checks", action="store_true", help="상위 패턴 검사 스펙 등록")
    p.add_argument("--selftest-patterns", action="store_true", help="패턴 검사 정상·오류 자가시험")
    p.add_argument("--min-rows", type=int, default=1)
    p.add_argument("--out", default=None, help="--register-checks 출력 경로")
    args = p.parse_args(argv)

    db_path = Path(args.db) if args.db else default_db_path()

    if args.self_test:
        return self_test(source_db=args.db or None)

    if args.backup:
        try:
            out = make_backup(db_path)
        except Exception as e:
            print(json.dumps({"ok": False, "error": "%s: %s" % (type(e).__name__, e)}, ensure_ascii=False))
            return 2
        print(json.dumps(out, ensure_ascii=False))
        return 0

    if args.apply_reuse:
        if args.id is None or not args.event_key:
            print(json.dumps({"ok": False, "error": "id_and_event_key_required"}, ensure_ascii=False))
            return 2
        # 운영 DB 첫 쓰기 전 백업 1개 보장(실패 시 쓰기 거부)
        if db_path.resolve() == default_db_path().resolve():
            try:
                bk = make_backup(db_path)
            except Exception as e:
                print(json.dumps({"ok": False, "error": "backup_failed: %s: %s" % (type(e).__name__, e)},
                                 ensure_ascii=False))
                return 2
            if not bk.get("ok"):
                print(json.dumps({"ok": False, "error": "backup_failed"}, ensure_ascii=False))
                return 2
        out = apply_reuse(db_path, args.id, args.event_key)
        print(json.dumps(out, ensure_ascii=False))
        return 0 if out.get("ok") else 2

    if args.stats:
        try:
            out = stats(db_path)
        except Exception as e:
            print(json.dumps({"ok": False, "error": "%s: %s" % (type(e).__name__, e)}, ensure_ascii=False))
            return 2
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    if args.selftest_patterns:
        return selftest_patterns()

    if args.check_pattern:
        out = check_pattern(args.check_pattern, args.alerts)
        print(json.dumps(out, ensure_ascii=False))
        return int(out.get("rc", 2))

    if args.register_checks:
        try:
            out = register_pattern_checks(db_path, args.out, limit=args.limit, min_rows=args.min_rows)
        except Exception as e:
            print(json.dumps({"ok": False, "error": "%s: %s" % (type(e).__name__, e)}, ensure_ascii=False))
            return 2
        print(json.dumps(out, ensure_ascii=False))
        return 0

    if args.patterns:
        try:
            pats = extract_repeat_patterns(db_path, min_rows=args.min_rows, limit=args.limit)
        except Exception as e:
            print(json.dumps({"ok": False, "error": "%s: %s" % (type(e).__name__, e)}, ensure_ascii=False))
            return 2
        if args.json:
            print(json.dumps({"ok": True, "count": len(pats), "patterns": pats}, ensure_ascii=False, indent=2))
        else:
            print("반복 패턴 %d개 (rows>=%d)" % (len(pats), args.min_rows))
            for p in pats:
                print("- %s · rows=%d · hits=%d · checkable=%s" % (
                    p["pattern"], p["rows"], p["hits"], p["checkable"]))
        return 0

    query = args.query_opt if args.query_opt is not None else (args.query or "")
    if query is None:
        query = ""
    scopes = None
    if args.scope:
        scopes = {s.strip() for s in args.scope.split(",") if s.strip()}
    try:
        matches = match_lessons(
            db_path, query_text=query, files=args.files, scopes=scopes,
            limit=args.limit, min_score=args.min_score,
        )
    except Exception as e:
        print(json.dumps({"ok": False, "error": "%s: %s" % (type(e).__name__, e)}, ensure_ascii=False))
        return 2
    _print_matches(matches, query, args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
