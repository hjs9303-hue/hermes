#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""recovery_drill_sim.py — 🧯 격리 복구 예행연습 + 최소 기능 생존 모드 (0원 · 100% 격리 실행)

기가팩토리 50선 흡수 2종(2026-12-28):
  #7  복구 예행연습       -> 장애 3종(D1 NAS 단절 · D2 SQLite 잠금 · D3 AI 429 한도)을
                             격리 임시폴더에서 재현해 실제 대체 경로가 살아 있는지 확인
  #43 최소 기능 생존 모드 -> 외부 AI·NAS가 끊겨도 로컬 미러(조사지도_INDEX_로컬.md) +
                             0원 진단(zero_token_diag_matcher) + 읽기 전용 큐 조회가
                             살아 있는지 읽기 전용으로 점검

원칙
  - 순수 Python stdlib. 네트워크 0 · 서브프로세스 0 · LLM 0.
  - 운영 무변경: 라이브 NAS/DB/서비스를 절대 중단·잠금·수정하지 않는다.
    재현은 전부 tempfile 격리 폴더 안에서만 하고, 라이브 파일은 읽기만 한다
    (읽는 대상: 로컬 미러 색인 1회 스냅샷, queue.db mode=ro, 기존 모듈 파일).
  - 쓰기는 오직 이 실행이 만든 격리 temp 폴더 안에서만 일어나고 끝나면 정리된다.
  - 실패를 숨기지 않는다: 어떤 검사든 실패하면 해당 상세 passed=false, failed 증가,
    종료코드 rc=1, survival_ready=false.

출력(JSON 1개)
  {drill_count, passed, failed, details, survival_ready, ...}
  rc=0 전부 통과 / rc=1 실패 있음

롤백
  RECOVERY_DRILL_V1=0 -> 아무 파일도 읽지 않고 비활성 JSON 1개 출력 후 rc=0.

사용
  python3 recovery_drill_sim.py [--root ~/.hermes] [--nas-index PATH] [--local-index PATH]
      [--queue-db PATH] [--queue-dir PATH] [--scripts-dir PATH]
      [--matcher PATH] [--qdb-query PATH] [--core-kit PATH]
      [--lock-hold-ms 250] [--lock-short-timeout-ms 120] [--lock-wait-timeout-ms 2000]
      [--keep-temp] [--compact]
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import types
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# 모듈을 동적으로 읽을 때 .pyc 를 쓰지 않는다(라이브 scripts 폴더 무변경).
sys.dont_write_bytecode = True

VERSION = "1.0.0"
SCHEMA = "recovery_drill_sim.v1"
ENV_FLAG = "RECOVERY_DRILL_V1"
ROLLBACK_SPEC = "RECOVERY_DRILL_V1=0"

DEFAULT_NAS_INDEX = Path(
    "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/헤르메스 프로젝트/05_시스템/공동수거함/02_지식_그물망_조사지도/조사지도_INDEX.md"
)

# 실제 N100 로그에 있던 429 문구(2026-12-28 12:16 gemini_quota_until_gemini_auto.json) 그대로.
QUOTA_429_SAMPLE = (
    "RESOURCE_EXHAUSTED (code 429): Individual quota reached. "
    "Please upgrade your subscription to increase your limits. Resets in 34h56m49s."
)
UNKNOWN_SAMPLE = "처음 보는 알 수 없는 안내 문구 qzxv_93"
HOLD_CAUSES = ("http_429_rate_limit", "quota_exhausted")

# 운영 queue.db 의 tickets 테이블과 같은 13열 스키마(격리 픽스처 전용).
TICKETS_DDL = """CREATE TABLE IF NOT EXISTS tickets(
    filename TEXT PRIMARY KEY, id TEXT, folder TEXT, status TEXT,
    owner TEXT, claimed_by TEXT, priority TEXT, title TEXT,
    stage TEXT, tier TEXT, lease_until TEXT, resume_after TEXT,
    updated_at REAL)"""

_LOAD_SEQ = [0]


# --------------------------------------------------------------------------
# 설정
# --------------------------------------------------------------------------
@dataclass
class DrillConfig:
    root: Path
    scripts_dir: Path
    state_dir: Path
    nas_index: Path
    local_index: Path
    queue_db: Path
    queue_dir: Path
    matcher: Path
    qdb_query: Path
    core_kit: Path
    lock_hold_ms: int = 250
    lock_short_timeout_ms: int = 120
    lock_wait_timeout_ms: int = 2000
    keep_temp: bool = False


def _build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="복구 예행연습 + 최소 기능 생존 모드 (0원 · 100% 격리 실행)"
    )
    ap.add_argument("--root", default=str(Path.home() / ".hermes"),
                    help="hermes 루트 (기본 ~/.hermes)")
    ap.add_argument("--scripts-dir", default=None,
                    help="스크립트 폴더 (기본 <root>/scripts)")
    ap.add_argument("--nas-index", default=str(DEFAULT_NAS_INDEX),
                    help="NAS 조사지도 색인 경로")
    ap.add_argument("--local-index", default=None,
                    help="로컬 미러 색인 (기본 <root>/local_rules/조사지도/조사지도_INDEX_로컬.md)")
    ap.add_argument("--queue-db", default=None,
                    help="queue.db 경로 (기본 <root>/state/queue.db)")
    ap.add_argument("--queue-dir", default=None,
                    help="백로그 큐 폴더 (기본 <root>/local_queue/백로그_큐)")
    ap.add_argument("--matcher", default=None,
                    help="zero_token_diag_matcher.py 경로")
    ap.add_argument("--qdb-query", default=None,
                    help="qdb_query.py 경로")
    ap.add_argument("--core-kit", default=None,
                    help="zr_modules/core_kit.py 경로")
    ap.add_argument("--lock-hold-ms", type=int, default=250,
                    help="D2 픽스처: 잠금 보유 시간(ms)")
    ap.add_argument("--lock-short-timeout-ms", type=int, default=120,
                    help="D2 픽스처: 짧은 busy_timeout(ms) — 잠김 오류 확인용")
    ap.add_argument("--lock-wait-timeout-ms", type=int, default=2000,
                    help="D2 픽스처: 대기 busy_timeout(ms) — 복구 확인용")
    ap.add_argument("--keep-temp", action="store_true",
                    help="격리 temp 폴더를 지우지 않는다(디버그)")
    ap.add_argument("--compact", action="store_true",
                    help="한 줄 JSON 출력")
    return ap


def build_config(args: argparse.Namespace) -> DrillConfig:
    root = Path(args.root).expanduser()
    scripts_dir = Path(args.scripts_dir).expanduser() if args.scripts_dir else root / "scripts"
    return DrillConfig(
        root=root,
        scripts_dir=scripts_dir,
        state_dir=root / "state",
        nas_index=Path(args.nas_index).expanduser(),
        local_index=(Path(args.local_index).expanduser() if args.local_index
                     else root / "local_rules" / "조사지도" / "조사지도_INDEX_로컬.md"),
        queue_db=(Path(args.queue_db).expanduser() if args.queue_db
                  else root / "state" / "queue.db"),
        queue_dir=(Path(args.queue_dir).expanduser() if args.queue_dir
                   else root / "local_queue" / "백로그_큐"),
        matcher=(Path(args.matcher).expanduser() if args.matcher
                 else scripts_dir / "zero_token_diag_matcher.py"),
        qdb_query=(Path(args.qdb_query).expanduser() if args.qdb_query
                   else scripts_dir / "qdb_query.py"),
        core_kit=(Path(args.core_kit).expanduser() if args.core_kit
                  else scripts_dir / "zr_modules" / "core_kit.py"),
        lock_hold_ms=max(1, int(args.lock_hold_ms)),
        lock_short_timeout_ms=max(1, int(args.lock_short_timeout_ms)),
        lock_wait_timeout_ms=max(1, int(args.lock_wait_timeout_ms)),
        keep_temp=bool(args.keep_temp),
    )


# --------------------------------------------------------------------------
# 공용 유틸
# --------------------------------------------------------------------------
def _now_iso() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _chk(checks: List[Dict[str, Any]], name: str, ok: bool,
         evidence: Any = None) -> None:
    checks.append({"name": name, "passed": bool(ok), "evidence": evidence})


def _make_detail(did: str, group: str, title: str, checks: List[Dict[str, Any]],
                 evidence: Optional[Dict[str, Any]] = None,
                 error: Optional[str] = None) -> Dict[str, Any]:
    passed = bool(checks) and all(c.get("passed") for c in checks) and error is None
    return {
        "id": did,
        "group": group,
        "title": title,
        "passed": passed,
        "checks": checks,
        "evidence": evidence or {},
        "error": error,
    }


def _safe_run(did: str, group: str, title: str, fn, *args) -> Dict[str, Any]:
    t0 = time.perf_counter()
    try:
        d = fn(*args)
    except Exception as e:  # 실패를 숨기지 않는다
        d = _make_detail(did, group, title, [],
                         error="%s: %s" % (type(e).__name__, e))
    d["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 2)
    return d


def _stat_sig(p: Path) -> Dict[str, Any]:
    out: Dict[str, Any] = {"exists": False, "size": None, "mtime_ns": None}
    try:
        st = Path(p).stat()
        out = {"exists": True, "size": int(st.st_size), "mtime_ns": int(st.st_mtime_ns)}
    except OSError as e:
        out["error"] = str(e)
    return out


def _safe_is_file(p: Path) -> bool:
    try:
        return Path(p).is_file()
    except OSError:
        return False


def _load_module_from_file(path: Path, tag: str) -> Tuple[Any, Optional[str], Optional[str], bytes]:
    """파일을 한 번 읽어(해시 포함) 모듈로 실행한다. 실패해도 예외를 올리지 않는다.

    반환: (module|None, error|None, sha256|None, raw_bytes)
    """
    try:
        raw = Path(path).read_bytes()
    except Exception as e:
        return None, "read_error: %s: %s" % (type(e).__name__, e), None, b""
    sha = _sha256_bytes(raw)
    _LOAD_SEQ[0] += 1
    name = "rd_iso_%s_%d_%d" % (tag, os.getpid(), _LOAD_SEQ[0])
    mod = types.ModuleType(name)
    mod.__file__ = str(path)
    sys.modules[name] = mod
    try:
        exec(compile(raw, str(path), "exec"), mod.__dict__)
    except Exception as e:
        sys.modules.pop(name, None)
        return None, "exec_error: %s: %s" % (type(e).__name__, e), sha, raw
    return mod, None, sha, raw


# --------------------------------------------------------------------------
# ① NAS 단절 → 로컬 미러 fallback
# --------------------------------------------------------------------------
def resolve_index_with_fallback(nas_path, local_path) -> Dict[str, Any]:
    """NAS 색인 우선 → 없거나 읽기 실패/빈 파일이면 로컬 미러 색인으로 대체."""
    nas_p, loc_p = Path(nas_path), Path(local_path)
    out: Dict[str, Any] = {
        "source": "none", "text": "", "nas_exists": False, "local_exists": False,
        "error": None,
    }
    try:
        out["nas_exists"] = nas_p.is_file()
    except OSError:
        out["nas_exists"] = False
    if out["nas_exists"]:
        try:
            txt = nas_p.read_text(encoding="utf-8", errors="ignore")
            if txt.strip():
                out["source"] = "nas"
                out["text"] = txt
                return out
        except OSError as e:
            out["error"] = "nas_read_error: %s" % e
    try:
        out["local_exists"] = loc_p.is_file()
    except OSError:
        out["local_exists"] = False
    if out["local_exists"]:
        try:
            txt = loc_p.read_text(encoding="utf-8", errors="ignore")
            if txt.strip():
                out["source"] = "local_mirror"
                out["text"] = txt
                return out
            out["error"] = out["error"] or "local_empty"
        except OSError as e:
            out["error"] = "local_read_error: %s" % e
    return out


def _probe_core_kit(core_kit_path: Path, nas_path: Path, local_path: Path) -> Dict[str, Any]:
    """실제 운영 부품 core_kit._reuse_map_index_text 를 격리 경로로 바꿔서
    NAS 부재 시 로컬 미러로 떨어지는지 그대로 불러 본다(모듈 속성만 이 인스턴스에서 교체)."""
    res: Dict[str, Any] = {
        "available": False, "has_fn": False, "nonempty": False, "chars": 0,
        "probe_source": "core_kit._reuse_map_index_text", "error": None,
    }
    mod, err, _sha, _raw = _load_module_from_file(Path(core_kit_path), "core_kit")
    if mod is None:
        res["error"] = err
        return res
    res["available"] = True
    fn = getattr(mod, "_reuse_map_index_text", None)
    if not callable(fn):
        res["error"] = "missing_fn"
        return res
    res["has_fn"] = True
    old_nas = getattr(mod, "_REUSE_MAP_INDEX_MD", None)
    old_loc = getattr(mod, "_REUSE_MAP_INDEX_LOCAL_MD", None)
    try:
        mod._REUSE_MAP_INDEX_MD = Path(str(nas_path))
        mod._REUSE_MAP_INDEX_LOCAL_MD = Path(str(local_path))
        t0 = time.perf_counter()
        txt = fn() or ""
        res["ms"] = round((time.perf_counter() - t0) * 1000, 2)
        res["chars"] = len(txt)
        res["nonempty"] = bool(txt.strip())
        res["head"] = txt[:80].replace("\n", " | ")
    except Exception as e:
        res["error"] = "%s: %s" % (type(e).__name__, e)
    finally:
        try:
            if old_nas is not None:
                mod._REUSE_MAP_INDEX_MD = old_nas
            if old_loc is not None:
                mod._REUSE_MAP_INDEX_LOCAL_MD = old_loc
        except Exception:
            pass
    return res


def drill_nas_cut(cfg: DrillConfig, ctx: Dict[str, Any], iso_root: Path) -> Dict[str, Any]:
    did = "D1_nas_cut_local_mirror_fallback"
    title = "NAS 경로 부재 → 로컬 미러 색인 fallback"
    checks: List[Dict[str, Any]] = []
    base = Path(iso_root) / "d1_nas_cut"
    nas_path = base / "nas_missing" / "조사지도_INDEX.md"   # 만들지 않는다 = NAS 단절 재현
    local_path = base / "local_rules" / "조사지도_INDEX_로컬.md"
    live_bytes = ctx.get("local_bytes") or b""
    if live_bytes:
        local_path.parent.mkdir(parents=True, exist_ok=True)
        local_path.write_bytes(live_bytes)   # 격리 temp 안에만 미러 사본을 둔다

    _chk(checks, "nas_path_absent", not nas_path.exists(), {"nas_path": str(nas_path)})

    res = resolve_index_with_fallback(nas_path, local_path)
    txt = res.get("text") or ""
    _chk(checks, "resolver_uses_local_mirror", res.get("source") == "local_mirror",
         {"source": res.get("source"), "error": res.get("error")})
    _chk(checks, "fallback_content_matches_mirror",
         bool(txt) and len(live_bytes) > 0 and txt.encode("utf-8") == live_bytes,
         {"chars": len(txt), "bytes": len(txt.encode("utf-8")), "mirror_bytes": len(live_bytes)})
    lines = txt.splitlines()
    first_line = lines[0] if lines else ""
    _chk(checks, "fallback_index_header_ok", "조사지도" in first_line,
         {"first_line": first_line[:120]})

    ck = _probe_core_kit(cfg.core_kit, nas_path, local_path)
    _chk(checks, "production_core_kit_fallback_ok",
         bool(ck.get("available") and ck.get("has_fn") and ck.get("nonempty")
              and ck.get("chars") == len(txt) and not ck.get("error")),
         ck)

    neg = resolve_index_with_fallback(base / "nope_nas" / "x.md",
                                      base / "nope_local" / "y.md")
    _chk(checks, "both_missing_returns_empty_safely",
         neg.get("source") == "none" and (neg.get("text") or "") == ""
         and not neg.get("nas_exists") and not neg.get("local_exists"),
         {"source": neg.get("source"), "error": neg.get("error")})

    ev = {
        "nas_path": str(nas_path),
        "local_fixture": str(local_path),
        "mirror_source_path": str(cfg.local_index),
        "mirror_bytes": len(live_bytes),
        "mirror_chars": len(txt),
        "mirror_lines": len(lines),
        "resolved_source": res.get("source"),
        "first_line": first_line[:120],
        "core_kit_probe": ck,
    }
    return _make_detail(did, "recovery_drill", title, checks, ev)


# --------------------------------------------------------------------------
# ② SQLite 임시 잠금 → busy_timeout / 오류 복구
# --------------------------------------------------------------------------
def drill_sqlite_lock(cfg: DrillConfig, ctx: Dict[str, Any], iso_root: Path) -> Dict[str, Any]:
    did = "D2_sqlite_lock_busy_timeout_recovery"
    title = "SQLite 임시 잠금 → busy_timeout 대기·오류 복구"
    checks: List[Dict[str, Any]] = []
    base = Path(iso_root) / "d2_sqlite_lock"
    base.mkdir(parents=True, exist_ok=True)
    db = base / "queue.db"

    con = sqlite3.connect(str(db))
    try:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute(TICKETS_DDL)
        now = time.time()
        rows = [
            ("대기/RD-T1.md", "RD-T1", "대기", "대기", "keyring", "", "2",
             "복구 훈련 임시 1", "", "", "", "", now),
            ("대기/RD-T2.md", "RD-T2", "대기", "대기", "keyring", "", "2",
             "복구 훈련 임시 2", "", "", "", "", now),
            ("완료/RD-T3.md", "RD-T3", "완료", "완료", "", "", "2",
             "복구 훈련 임시 3", "", "", "", "", now),
        ]
        con.executemany("INSERT INTO tickets VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        con.commit()
    finally:
        con.close()

    lock_con = sqlite3.connect(str(db), isolation_level=None, timeout=0.0)
    lock_con.execute("BEGIN IMMEDIATE")
    lock_con.execute("UPDATE tickets SET updated_at=? WHERE id=?", (time.time(), "RD-T1"))

    ev: Dict[str, Any] = {}

    # 1) 짧은 busy_timeout → 잠김 오류가 실제로 드러나는지
    short_con = sqlite3.connect(str(db), isolation_level=None, timeout=0.0)
    short_con.execute("PRAGMA busy_timeout=%d" % cfg.lock_short_timeout_ms)
    err: Optional[str] = None
    t0 = time.perf_counter()
    try:
        short_con.execute("BEGIN IMMEDIATE")
        try:
            short_con.execute("ROLLBACK")
        except Exception:
            pass
    except sqlite3.OperationalError as e:
        err = str(e)
    short_ms = round((time.perf_counter() - t0) * 1000, 1)
    short_con.close()
    locked_hit = bool(err) and (("locked" in err.lower()) or ("busy" in err.lower()))
    _chk(checks, "short_timeout_raises_locked",
         locked_hit and short_ms >= cfg.lock_short_timeout_ms * 0.5,
         {"error": err, "elapsed_ms": short_ms, "busy_timeout_ms": cfg.lock_short_timeout_ms})
    ev["short_timeout_error"] = err
    ev["short_timeout_elapsed_ms"] = short_ms

    # 2) 그 잠김 오류를 0원 진단기가 sqlite_locked 로 알아보는지
    diag_res: Dict[str, Any] = {}
    mod = ctx.get("matcher_mod")
    if mod is not None:
        st_iso = base / "empty_state"
        st_iso.mkdir(parents=True, exist_ok=True)
        try:
            dm = mod.DiagMatcher(state_dir=str(st_iso))
            diag_res = dm.diagnose(err or "sqlite3.OperationalError: database is locked")
        except Exception as e:
            diag_res = {"error": "%s: %s" % (type(e).__name__, e)}
    _chk(checks, "lock_error_diagnosed_sqlite_locked",
         bool(diag_res.get("matched")) and diag_res.get("cause") == "sqlite_locked",
         {"cause": diag_res.get("cause"), "source": diag_res.get("source"),
          "error": diag_res.get("error")})
    ev["diag_cause"] = diag_res.get("cause")

    # 3) 쓰기 잠금 중에도 읽기 전용 조회가 살아 있고, 읽기 전용 연결은 쓰기를 거부
    ro = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=0.0)
    ro.execute("PRAGMA busy_timeout=500")
    ro_count = None
    ro_err = None
    ro_write_refused = False
    ro_write_err = None
    try:
        ro_count = ro.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
    except Exception as e:
        ro_err = "%s: %s" % (type(e).__name__, e)
    try:
        ro.execute("INSERT INTO tickets VALUES ('x','x','x','x','x','x','x','x','x','x','x','x',0)")
    except sqlite3.OperationalError as e:
        ro_write_err = str(e)
        ro_write_refused = ("readonly" in str(e).lower()) or ("read-only" in str(e).lower())
    except Exception as e:
        ro_write_err = "%s: %s" % (type(e).__name__, e)
    ro.close()
    _chk(checks, "readonly_query_works_during_lock", ro_count == 3 and ro_err is None,
         {"count": ro_count, "error": ro_err})
    _chk(checks, "readonly_connection_refuses_write", ro_write_refused,
         {"error": ro_write_err})

    # 4) 잠금이 풀릴 때까지 busy_timeout 으로 기다렸다가 쓰기까지 복구
    waiter: Dict[str, Any] = {}
    started = threading.Event()

    def _wait_and_write():
        w = None
        t0w = time.perf_counter()
        try:
            w = sqlite3.connect(str(db), isolation_level=None, timeout=0.0)
            w.execute("PRAGMA busy_timeout=%d" % cfg.lock_wait_timeout_ms)
            started.set()
            w.execute("BEGIN IMMEDIATE")
            w.execute("UPDATE tickets SET title=? WHERE id=?",
                      ("recovered_after_lock", "RD-T2"))
            w.execute("COMMIT")
            waiter["ok"] = True
        except Exception as e:
            waiter["ok"] = False
            waiter["error"] = "%s: %s" % (type(e).__name__, e)
        finally:
            waiter["elapsed_ms"] = round((time.perf_counter() - t0w) * 1000, 1)
            if w is not None:
                try:
                    w.close()
                except Exception:
                    pass

    th = threading.Thread(target=_wait_and_write, daemon=True)
    th.start()
    started.wait(1.0)
    time.sleep(cfg.lock_hold_ms / 1000.0)
    lock_con.execute("COMMIT")
    lock_con.close()
    th.join(timeout=max(2.0, cfg.lock_wait_timeout_ms / 1000.0 + 2.0))
    wait_ok = bool(waiter.get("ok"))
    waited_ms = waiter.get("elapsed_ms", 0.0)
    _chk(checks, "busy_timeout_waits_and_recovers",
         wait_ok and waited_ms >= cfg.lock_hold_ms * 0.5,
         {"ok": waiter.get("ok"), "elapsed_ms": waited_ms, "error": waiter.get("error"),
          "hold_ms": cfg.lock_hold_ms, "busy_timeout_ms": cfg.lock_wait_timeout_ms})
    ev["waiter"] = waiter

    # 5) 복구 뒤 읽기 전용 조회로 확인
    fin = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=3.0)
    try:
        fin_count = fin.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
        title_row = fin.execute("SELECT title FROM tickets WHERE id='RD-T2'").fetchone()
        title_val = title_row[0] if title_row else None
    finally:
        fin.close()
    _chk(checks, "write_after_recovery_committed",
         title_val == "recovered_after_lock", {"title": title_val})
    _chk(checks, "final_readonly_query_ok", fin_count == 3, {"count": fin_count})

    ev.update({
        "db_fixture": str(db),
        "rows_expected": 3,
        "ro_count_during_lock": ro_count,
        "final_count": fin_count,
        "recovered_title": title_val,
    })
    return _make_detail(did, "recovery_drill", title, checks, ev)


# --------------------------------------------------------------------------
# ③ AI 429 한도 → 0원 진단 + 안전한 HOLD 전환
# --------------------------------------------------------------------------
def parse_frontmatter(text: str) -> Tuple[Dict[str, str], str]:
    meta: Dict[str, str] = {}
    if not text.startswith("---"):
        return meta, text
    end = text.find("\n---", 3)
    if end < 0:
        return meta, text
    head = text[3:end].strip("\n")
    body = text[end + 4:]
    if body.startswith("\n"):
        body = body[1:]
    for line in head.splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        k, v = k.strip(), v.strip()
        if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
            v = v[1:-1].replace('\\"', '"')
        meta[k] = v
    return meta, body


def render_frontmatter(meta: Dict[str, str], body: str) -> str:
    lines = ["---"]
    for k, v in meta.items():
        s = str(v).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
        lines.append('%s: "%s"' % (k, s))
    lines.append("---")
    out = "\n".join(lines) + "\n"
    if body:
        out += body if body.startswith("\n") else "\n" + body
    return out


def should_hold_for_diag(diag: Any) -> bool:
    """429/한도 신호일 때만 보류 전환. 모르면(UNKNOWN) 가짜 보류를 만들지 않는다."""
    if not isinstance(diag, dict) or not diag.get("matched"):
        return False
    cause = str(diag.get("cause") or "").strip()
    if cause in HOLD_CAUSES:
        return True
    low = cause.lower()
    return ("429" in low) or ("quota" in low) or ("rate_limit" in low)


def _validate_hold_meta(meta: Dict[str, str]) -> bool:
    return (str(meta.get("status") or "").strip() == "보류"
            and bool(str(meta.get("hold_reason") or "").strip())
            and str(meta.get("ready") or "").strip().lower() == "false")


def apply_safe_hold(ticket_path, queue_root, diag: Any,
                    now_iso: Optional[str] = None) -> Dict[str, Any]:
    """한도 신호일 때만 티켓을 보류로 안전 전환한다. 신호가 아니면 손대지 않는다.
    반환: {held, already_held, reason, dest}"""
    tp, qroot = Path(ticket_path), Path(queue_root)
    dest_dir = qroot / "보류"
    dest = dest_dir / tp.name
    if dest.is_file() and not tp.is_file():
        return {"held": True, "already_held": True, "reason": "already_in_hold",
                "dest": str(dest)}
    if not should_hold_for_diag(diag):
        return {"held": False, "already_held": False, "reason": "not_quota_signal",
                "dest": None}
    text = tp.read_text(encoding="utf-8")
    meta, body = parse_frontmatter(text)
    cause = str(diag.get("cause") or "").strip()
    reason = "ai_quota_429:%s" % cause
    meta["status"] = "보류"
    meta["ready"] = "false"
    meta["blocked_reason"] = reason
    meta["hold_reason"] = reason
    meta["decision_owner"] = "AI한도대기"
    meta["hold_cause"] = cause
    meta["hold_source"] = str(diag.get("source") or "")
    meta["updated_at"] = now_iso or _now_iso()
    dest_dir.mkdir(parents=True, exist_ok=True)
    tmp = dest_dir / ("." + tp.name + ".rdtmp")
    tmp.write_text(render_frontmatter(meta, body), encoding="utf-8")
    os.replace(tmp, dest)
    try:
        tp.unlink()
    except FileNotFoundError:
        pass
    return {"held": True, "already_held": False, "reason": reason, "dest": str(dest)}


def drill_ai_quota_hold(cfg: DrillConfig, ctx: Dict[str, Any], iso_root: Path) -> Dict[str, Any]:
    did = "D3_ai_429_diag_safe_hold"
    title = "AI 429 한도 소진 → 0원 진단 + 안전한 HOLD 전환"
    checks: List[Dict[str, Any]] = []
    base = Path(iso_root) / "d3_quota"
    qroot = base / "queue"
    wait_dir, hold_dir = qroot / "대기", qroot / "보류"
    wait_dir.mkdir(parents=True, exist_ok=True)
    hold_dir.mkdir(parents=True, exist_ok=True)

    ticket = wait_dir / "261228-RDFIX-429.md"
    ticket.write_text(
        "---\n"
        'id: "261228-RDFIX-429"\n'
        'status: "대기"\n'
        'ready: "true"\n'
        'owner: "keyring"\n'
        'priority: "2"\n'
        'title: "복구 예행연습 임시 티켓"\n'
        "---\n\n"
        "격리 픽스처 본문 — 실제 큐 티켓 아님\n",
        encoding="utf-8",
    )
    ticket2 = wait_dir / "261228-RDFIX-UNK.md"
    ticket2.write_text(
        "---\n"
        'id: "261228-RDFIX-UNK"\n'
        'status: "대기"\n'
        'ready: "true"\n'
        "---\n\n"
        "알 수 없는 문구용 임시 티켓\n",
        encoding="utf-8",
    )

    mod = ctx.get("matcher_mod")
    _chk(checks, "diag_matcher_loaded", mod is not None,
         {"matcher": str(cfg.matcher), "error": ctx.get("matcher_error")})
    ev: Dict[str, Any] = {"ticket": str(ticket), "queue_root": str(qroot)}

    if mod is not None:
        st_iso = base / "empty_state"
        st_iso.mkdir(parents=True, exist_ok=True)
        dm = mod.DiagMatcher(state_dir=str(st_iso))
        d429 = dm.diagnose(QUOTA_429_SAMPLE)
        ev["diag_429"] = {k: d429.get(k) for k in
                          ("matched", "cause", "source", "confidence", "rollback_env")}
        _chk(checks, "diag_429_matched", d429.get("matched") is True, ev["diag_429"])
        _chk(checks, "diag_429_cause", d429.get("cause") == "http_429_rate_limit",
             {"cause": d429.get("cause"), "expected": "http_429_rate_limit"})
        _chk(checks, "diag_429_rollback_env",
             d429.get("rollback_env") == "FREE_LLM_CIRCUIT_V1=0",
             {"rollback_env": d429.get("rollback_env")})
        _chk(checks, "diag_429_fix_hint_present",
             bool(str(d429.get("fix_hint") or "").strip()),
             {"fix_hint_chars": len(str(d429.get("fix_hint") or ""))})
        _chk(checks, "should_hold_true_for_429", should_hold_for_diag(d429) is True, None)

        held = apply_safe_hold(ticket, qroot, d429)
        ev["hold_result"] = held
        dest = hold_dir / ticket.name
        _chk(checks, "ticket_moved_to_hold", dest.is_file() and not ticket.exists(),
             {"dest_exists": dest.is_file(), "source_exists": ticket.exists()})
        meta, body = (parse_frontmatter(dest.read_text(encoding="utf-8"))
                      if dest.is_file() else ({}, ""))
        _chk(checks, "hold_status_is_hold", str(meta.get("status") or "") == "보류",
             {"status": meta.get("status")})
        hr = str(meta.get("hold_reason") or "")
        _chk(checks, "hold_reason_records_429", ("429" in hr) and ("http_429_rate_limit" in hr),
             {"hold_reason": hr})
        _chk(checks, "hold_ready_false", str(meta.get("ready") or "").lower() == "false",
             {"ready": meta.get("ready")})
        _chk(checks, "hold_validation_ok", _validate_hold_meta(meta),
             {"valid": _validate_hold_meta(meta)})
        _chk(checks, "hold_body_preserved", "격리 픽스처 본문" in body,
             {"body_chars": len(body)})
        held2 = apply_safe_hold(ticket, qroot, d429)
        _chk(checks, "hold_idempotent_repeat_call",
             bool(held2.get("held")) and bool(held2.get("already_held")), held2)

        d_unknown = dm.diagnose(UNKNOWN_SAMPLE)
        ev["diag_unknown"] = {k: d_unknown.get(k) for k in
                              ("matched", "cause", "source", "confidence")}
        _chk(checks, "unknown_text_not_matched",
             d_unknown.get("matched") is False and d_unknown.get("cause") == "UNKNOWN",
             ev["diag_unknown"])
        _chk(checks, "should_hold_false_for_unknown", should_hold_for_diag(d_unknown) is False,
             None)
        held3 = apply_safe_hold(ticket2, qroot, d_unknown)
        ev["hold_unknown_result"] = held3
        _chk(checks, "unknown_ticket_untouched",
             ticket2.is_file() and not (hold_dir / ticket2.name).exists()
             and held3.get("held") is False,
             {"ticket_exists": ticket2.is_file(), "held": held3.get("held")})

    return _make_detail(did, "recovery_drill", title, checks, ev)


# --------------------------------------------------------------------------
# 43번 — 최소 기능 생존 모드 (읽기 전용 라이브 점검)
# --------------------------------------------------------------------------
def survival_local_mirror(cfg: DrillConfig, ctx: Dict[str, Any],
                          iso_root: Path) -> Dict[str, Any]:
    did = "S1_survival_local_mirror"
    title = "최소 생존 모드 ① 로컬 미러 색인 읽기"
    checks: List[Dict[str, Any]] = []
    path = Path(cfg.local_index)
    raw = ctx.get("local_bytes") or b""
    err = ctx.get("local_read_error")
    text = raw.decode("utf-8", errors="replace") if raw else ""
    lines = text.splitlines()
    entries = sum(1 for ln in lines if ln.startswith("- "))
    m = re.search(r"총\s*(\d+)\s*개", text[:300])
    header_total = int(m.group(1)) if m else None
    exists = bool(ctx.get("local_exists"))

    _chk(checks, "local_index_exists", exists and len(raw) > 0,
         {"path": str(path), "bytes": len(raw), "error": err})
    _chk(checks, "local_index_readable_nonempty", bool(text.strip()), {"chars": len(text)})
    _chk(checks, "local_index_line_count_ok", len(lines) >= 5, {"lines": len(lines)})
    _chk(checks, "local_index_entry_count_ok", entries >= 1,
         {"entries": entries, "header_total": header_total})
    _chk(checks, "local_index_is_local_path", not str(path).startswith("/mnt/"),
         {"path": str(path)})

    # 라이브 NAS 경로(/mnt/...)는 건드리지 않는다 — NAS 가 끊겨 있을 때 stat 자체가
    # 멈출 수 있으므로 격리 temp 경로 재현(D1)만으로 확인한다.
    nas_probe_skipped = str(cfg.nas_index).startswith("/mnt/")
    nas_exists_probe = None if nas_probe_skipped else _safe_is_file(cfg.nas_index)
    ev = {
        "path": str(path),
        "exists": exists,
        "bytes": len(raw),
        "chars": len(text),
        "lines": len(lines),
        "entries": entries,
        "header_total": header_total,
        "first_line": lines[0][:120] if lines else "",
        "sha256": ctx.get("local_sha256"),
        "read_ms": ctx.get("local_read_ms"),
        "nas_index_path": str(cfg.nas_index),
        "nas_probe_skipped": nas_probe_skipped,
        "nas_index_exists": nas_exists_probe,
    }
    return _make_detail(did, "survival_mode", title, checks, ev)


def survival_zero_token_diag(cfg: DrillConfig, ctx: Dict[str, Any],
                             iso_root: Path) -> Dict[str, Any]:
    did = "S2_survival_zero_token_diag"
    title = "최소 생존 모드 ② 0원 진단(zero_token_diag_matcher) 오프라인 동작"
    checks: List[Dict[str, Any]] = []
    mod = ctx.get("matcher_mod")
    mpath = cfg.matcher
    _chk(checks, "matcher_module_available", mod is not None,
         {"path": str(mpath), "error": ctx.get("matcher_error"),
          "sha256": ctx.get("matcher_sha256")})
    ev: Dict[str, Any] = {
        "matcher_path": str(mpath),
        "matcher_sha256": ctx.get("matcher_sha256"),
        "error": ctx.get("matcher_error"),
    }
    if mod is None:
        return _make_detail(did, "survival_mode", title, checks, ev)

    pats = getattr(mod, "PATTERNS", []) or []
    _chk(checks, "builtin_pattern_count_ge_15", len(pats) >= 15,
         {"pattern_count": len(pats)})
    st_iso = Path(iso_root) / "s2_diag_empty_state"
    st_iso.mkdir(parents=True, exist_ok=True)
    try:
        dm_iso = mod.DiagMatcher(state_dir=str(st_iso))
        d_iso = dm_iso.diagnose(QUOTA_429_SAMPLE)
        d_iso_unknown = dm_iso.diagnose(UNKNOWN_SAMPLE)
        _chk(checks, "isolated_429_diagnosis_ok",
             bool(d_iso.get("matched")) and d_iso.get("cause") == "http_429_rate_limit",
             {"cause": d_iso.get("cause"), "source": d_iso.get("source")})
        _chk(checks, "isolated_unknown_honest",
             d_iso_unknown.get("matched") is False
             and d_iso_unknown.get("cause") == "UNKNOWN",
             {"cause": d_iso_unknown.get("cause")})
    except Exception as e:
        _chk(checks, "isolated_429_diagnosis_ok", False,
             {"error": "%s: %s" % (type(e).__name__, e)})
    try:
        dm_live = mod.DiagMatcher(state_dir=str(cfg.state_dir))
        st = dm_live.status()
        d_live = dm_live.diagnose(QUOTA_429_SAMPLE)
        _chk(checks, "live_state_snapshot_ok",
             (st.get("pattern_count") or 0) >= 15 and st.get("enabled") is True,
             {"schema": st.get("schema"), "pattern_count": st.get("pattern_count"),
              "enabled": st.get("enabled"), "learned": st.get("learned")})
        _chk(checks, "live_state_429_diagnosis_ok",
             bool(d_live.get("matched"))
             and ("429" in str(d_live.get("cause")) or d_live.get("cause") in HOLD_CAUSES),
             {"cause": d_live.get("cause"), "source": d_live.get("source"),
              "confidence": d_live.get("confidence")})
        ev["live_status"] = {
            "schema": st.get("schema"),
            "pattern_count": st.get("pattern_count"),
            "learned": st.get("learned"),
        }
        ev["live_429_cause"] = d_live.get("cause")
    except Exception as e:
        _chk(checks, "live_state_snapshot_ok", False,
             {"error": "%s: %s" % (type(e).__name__, e)})
    ev["pattern_count"] = len(pats)
    return _make_detail(did, "survival_mode", title, checks, ev)


def survival_readonly_queue(cfg: DrillConfig, ctx: Dict[str, Any],
                            iso_root: Path) -> Dict[str, Any]:
    did = "S3_survival_readonly_queue"
    title = "최소 생존 모드 ③ 읽기 전용 큐 조회(qdb_query · mode=ro)"
    checks: List[Dict[str, Any]] = []
    qdb, qdir = Path(cfg.queue_db), Path(cfg.queue_dir)
    qmod = ctx.get("qdb_mod")
    qsrc = ctx.get("qdb_source") or ""
    before = _stat_sig(qdb)
    db_exists = bool(before.get("exists"))
    ev: Dict[str, Any] = {
        "queue_db": str(qdb),
        "queue_dir": str(qdir),
        "qdb_query": str(cfg.qdb_query),
        "qdb_query_error": ctx.get("qdb_error"),
        "qdb_query_sha256": ctx.get("qdb_sha256"),
    }

    _chk(checks, "queue_db_exists", db_exists and (before.get("size") or 0) > 0, before)
    _chk(checks, "qdb_query_module_loaded", qmod is not None,
         {"error": ctx.get("qdb_error")})
    _chk(checks, "qdb_query_uses_readonly_mode", "mode=ro" in qsrc,
         {"contains_mode_ro": "mode=ro" in qsrc})

    counts = None
    counts_err = None
    t0 = time.perf_counter()
    if qmod is not None and db_exists:
        try:
            counts = qmod.counts_all(qdb)
        except Exception as e:
            counts_err = "%s: %s" % (type(e).__name__, e)
    q_ms = round((time.perf_counter() - t0) * 1000, 2)
    total = sum(int(v) for v in counts.values()) if isinstance(counts, dict) else 0
    _chk(checks, "counts_all_readonly_ok",
         isinstance(counts, dict) and total > 0 and "대기" in counts,
         {"counts": counts, "total": total, "error": counts_err, "elapsed_ms": q_ms})

    paths = None
    paths_err = None
    if qmod is not None and db_exists and hasattr(qmod, "list_paths"):
        try:
            paths = qmod.list_paths(root=qdir, status="대기", db_path=qdb)
        except Exception as e:
            paths_err = "%s: %s" % (type(e).__name__, e)
    _chk(checks, "list_paths_readonly_ok", isinstance(paths, list) and len(paths) >= 1,
         {"count": len(paths) if isinstance(paths, list) else None, "error": paths_err})

    dir_ok = qdir.is_dir() and (qdir / "대기").is_dir()
    _chk(checks, "local_queue_dir_present", dir_ok,
         {"queue_dir_is_dir": qdir.is_dir(), "waiting_dir_is_dir": (qdir / "대기").is_dir()})

    after = _stat_sig(qdb)
    _chk(checks, "queue_db_stat_unchanged", before == after,
         {"before": before, "after": after})

    ev.update({
        "size": before.get("size"),
        "mtime_ns": before.get("mtime_ns"),
        "counts": counts,
        "total": total,
        "waiting_paths": len(paths) if isinstance(paths, list) else None,
        "counts_ms": q_ms,
        "stat_unchanged": before == after,
    })
    return _make_detail(did, "survival_mode", title, checks, ev)


# --------------------------------------------------------------------------
# 실행
# --------------------------------------------------------------------------
def _snapshot_local_index(cfg: DrillConfig) -> Dict[str, Any]:
    p = cfg.local_index
    out: Dict[str, Any] = {
        "local_exists": False, "local_bytes": b"", "local_sha256": None,
        "local_read_error": None, "local_read_ms": None,
    }
    try:
        out["local_exists"] = p.is_file()
        if out["local_exists"]:
            t0 = time.perf_counter()
            raw = p.read_bytes()
            out["local_read_ms"] = round((time.perf_counter() - t0) * 1000, 2)
            out["local_bytes"] = raw
            out["local_sha256"] = _sha256_bytes(raw)
    except Exception as e:
        out["local_read_error"] = "%s: %s" % (type(e).__name__, e)
    return out


def _prepare_context(cfg: DrillConfig) -> Dict[str, Any]:
    ctx: Dict[str, Any] = {}
    ctx.update(_snapshot_local_index(cfg))
    mod, err, sha, _raw = _load_module_from_file(cfg.matcher, "zero_token_diag_matcher")
    ctx["matcher_mod"], ctx["matcher_error"], ctx["matcher_sha256"] = mod, err, sha
    qmod, qerr, qsha, qraw = _load_module_from_file(cfg.qdb_query, "qdb_query")
    ctx["qdb_mod"], ctx["qdb_error"], ctx["qdb_sha256"] = qmod, qerr, qsha
    ctx["qdb_source"] = qraw.decode("utf-8", errors="ignore") if qraw else ""
    return ctx


def run_drill(cfg: DrillConfig) -> Dict[str, Any]:
    t_all = time.perf_counter()
    iso_root = Path(tempfile.mkdtemp(prefix="recovery_drill_iso_"))
    details: List[Dict[str, Any]] = []
    warnings: List[str] = []
    try:
        try:
            ctx = _prepare_context(cfg)
        except Exception as e:
            ctx = {}
            warnings.append("context_prepare_error: %s: %s" % (type(e).__name__, e))
        details.append(_safe_run("D1_nas_cut_local_mirror_fallback", "recovery_drill",
                                 "NAS 경로 부재 → 로컬 미러 색인 fallback",
                                 drill_nas_cut, cfg, ctx, iso_root))
        details.append(_safe_run("D2_sqlite_lock_busy_timeout_recovery", "recovery_drill",
                                 "SQLite 임시 잠금 → busy_timeout 대기·오류 복구",
                                 drill_sqlite_lock, cfg, ctx, iso_root))
        details.append(_safe_run("D3_ai_429_diag_safe_hold", "recovery_drill",
                                 "AI 429 한도 소진 → 0원 진단 + 안전한 HOLD 전환",
                                 drill_ai_quota_hold, cfg, ctx, iso_root))
        details.append(_safe_run("S1_survival_local_mirror", "survival_mode",
                                 "최소 생존 모드 ① 로컬 미러 색인 읽기",
                                 survival_local_mirror, cfg, ctx, iso_root))
        details.append(_safe_run("S2_survival_zero_token_diag", "survival_mode",
                                 "최소 생존 모드 ② 0원 진단(zero_token_diag_matcher) 오프라인 동작",
                                 survival_zero_token_diag, cfg, ctx, iso_root))
        details.append(_safe_run("S3_survival_readonly_queue", "survival_mode",
                                 "최소 생존 모드 ③ 읽기 전용 큐 조회(qdb_query · mode=ro)",
                                 survival_readonly_queue, cfg, ctx, iso_root))
    finally:
        if not cfg.keep_temp:
            shutil.rmtree(str(iso_root), ignore_errors=True)

    passed = sum(1 for d in details if d.get("passed"))
    failed = len(details) - passed
    by_id = {d["id"]: d for d in details}
    minimal = {
        "local_mirror": bool(by_id.get("S1_survival_local_mirror", {}).get("passed")),
        "zero_token_diag": bool(by_id.get("S2_survival_zero_token_diag", {}).get("passed")),
        "readonly_queue": bool(by_id.get("S3_survival_readonly_queue", {}).get("passed")),
    }
    survival_ready = bool(failed == 0 and len(details) == 6 and all(minimal.values()))
    result: Dict[str, Any] = {
        "ok": failed == 0,
        "schema": SCHEMA,
        "tool": "recovery_drill_sim.py",
        "version": VERSION,
        "rollback_env": ROLLBACK_SPEC,
        "generated_at": _now_iso(),
        "isolated": True,
        "mode": "isolated_temp_only",
        "live_write_count": 0,
        "root": str(cfg.root),
        "drill_count": len(details),
        "passed": passed,
        "failed": failed,
        "survival_ready": survival_ready,
        "recovery_drill_count": sum(1 for d in details if d.get("group") == "recovery_drill"),
        "survival_check_count": sum(1 for d in details if d.get("group") == "survival_mode"),
        "minimal_survival": minimal,
        "details": details,
        "warnings": warnings,
        "elapsed_ms": round((time.perf_counter() - t_all) * 1000, 2),
    }
    if cfg.keep_temp:
        result["temp_dir"] = str(iso_root)
    return result


def main(argv: Optional[List[str]] = None) -> int:
    if os.environ.get(ENV_FLAG, "1").strip() == "0":
        print(json.dumps({
            "ok": True,
            "disabled": True,
            "env": ROLLBACK_SPEC,
            "rollback_applied": True,
            "rc": 0,
            "schema": SCHEMA,
            "tool": "recovery_drill_sim.py",
            "version": VERSION,
            "drill_count": 0,
            "passed": 0,
            "failed": 0,
            "details": [],
            "survival_ready": False,
            "note": "RECOVERY_DRILL_V1=0 — 아무 파일도 읽지 않고 비활성 종료",
        }, ensure_ascii=False))
        return 0
    args = _build_parser().parse_args(argv)
    cfg = build_config(args)
    try:
        result = run_drill(cfg)
    except Exception as e:  # 최후 방어 — 실패를 rc=1 로 알린다
        print(json.dumps({
            "ok": False,
            "error": "drill_failed: %s: %s" % (type(e).__name__, e),
            "drill_count": 0, "passed": 0, "failed": 1,
            "details": [], "survival_ready": False,
        }, ensure_ascii=False))
        return 1
    if args.compact:
        print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0 if result.get("failed") == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
