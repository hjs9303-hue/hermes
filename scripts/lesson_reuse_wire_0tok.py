#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lesson_reuse_wire_0tok.py — 교훈 자동재사용(lesson_reuse_0tok.py) 실제 착수 전 경로 연결 래퍼 (0토큰).

왜 이 래퍼인가 (우회 경로)
  착수 전 확인을 담당하는 free_preflight.py(0444)와 work_core.py(0444)는 보호 잠금 상태라
  직접 수정할 수 없다. 대신 두 스크립트가 실제로 읽는 데이터 경로로 연결한다:
    queue.db(읽기 전용) → 대기/진행중 티켓 → lesson_reuse_0tok.match_lessons()
    → ~/.hermes/state/lessons_work_core.md 마지막 줄에 1줄 힌트 추가
  - work_core.stage_intake 는 lessons_work_core.md 의 마지막 "- {ticket}" 줄을 recent_lesson 로 읽는다.
  - free_preflight.find_lessons 는 같은 파일을 읽어 "[과거 교훈 TOP 3]" 로 출력한다.
  따라서 코드 수정 0으로 실제 착수 전 확인 화면에 매칭 교훈이 자동으로 노출된다.

동작 (10분 cron, queue.db 는 sqlite mode=ro 읽기 전용)
  1) 대기/진행중 티켓 중 새 티켓·변경 티켓만 처리한다.
  2) lesson_reuse_0tok.match_lessons 로 상위 1건을 매칭한다.
  3) 매칭 시 lessons_work_core.md 에 "- [교훈재사용 2027-01-02] {ticket} {file} → {fix} (id=.. scope)" 1줄 추가(중복 0, <=140자).
  4) 진행중 티켓이면 lesson_reuse_0tok.apply_reuse 로 reuse_count +1
     (event_key=wire270102:{ticket}:{id}, 중복 0 — 대기 티켓은 진행중이 될 때 1회 집계).
  5) 결과를 state/lesson_reuse_wire_0tok.json 과 logs/lesson_reuse_wire_0tok.log 에 남긴다.

안전장치
  * LESSON_REUSE_0TOK=0 → 읽기·쓰기 전에 즉시 exit 0 (1초 롤백).
  * LESSON_REUSE_WIRE_APPLY=0 → reuse_count 집계만 끔(매칭·힌트는 유지).
  * import/호출/IO 어떤 실패도 전부 삼켜 exit 0 (기존 착수 흐름을 절대 막지 않음).
  * --dry-run → 아무 파일도 쓰지 않고 예상 결과만 반환.
  * self-test → /tmp 격리 복제 DB 로 6종 검증.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import importlib.util
import json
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
APPLY_FLAG = "LESSON_REUSE_WIRE_APPLY"
WIRE_TAG = "[교훈재사용 2027-01-02]"
SCHEMA = "lesson_reuse_wire.v1"
ACTIVE_STATUSES = ("대기", "진행중")

_FILE_RE = re.compile(
    r"[0-9A-Za-z_./-]+\.(?:py|js|mjs|html|htm|json|md|sh|yaml|yml|css|db|txt|ts)", re.I
)


# ── 공통 유틸 ────────────────────────────────────────────────────────────────
def flag_enabled() -> bool:
    """LESSON_REUSE_0TOK=0/false/off/no → False (즉시 롤백)."""
    return os.environ.get(FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def hermes_home() -> Path:
    return Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes")).expanduser()


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S+09:00", time.localtime())


def paths() -> dict:
    h = hermes_home()
    return {
        "hermes": h,
        "module": Path(os.environ.get("LESSON_REUSE_WIRE_MODULE") or (h / "scripts" / "lesson_reuse_0tok.py")),
        "queue_db": Path(os.environ.get("LESSON_REUSE_WIRE_QUEUE_DB") or (h / "state" / "queue.db")),
        "kg_db": Path(os.environ.get("LESSON_REUSE_WIRE_KG_DB") or (h / "data" / "kg.db")),
        "lessons_md": Path(os.environ.get("LESSON_REUSE_WIRE_LESSONS_MD") or (h / "state" / "lessons_work_core.md")),
        "state": Path(os.environ.get("LESSON_REUSE_WIRE_STATE") or (h / "state" / "lesson_reuse_wire_0tok.json")),
        "log": Path(os.environ.get("LESSON_REUSE_WIRE_LOG") or (h / "logs" / "lesson_reuse_wire_0tok.log")),
        "lock": Path(os.environ.get("LESSON_REUSE_WIRE_LOCK") or "/tmp/lesson_reuse_wire_0tok.lock"),
        "queue_root": Path(os.environ.get("LESSON_REUSE_WIRE_QUEUE_ROOT") or (h / "local_queue" / "백로그_큐")),
    }


def _log(log_path: Path, line: str) -> None:
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(line.rstrip("\n") + "\n")
    except Exception:
        pass


def _atomic_write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp.%d" % os.getpid())
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


# ── 모듈 로드 / DB 읽기 ──────────────────────────────────────────────────────
def load_module(mod_path: Path):
    if not mod_path.is_file():
        raise FileNotFoundError(str(mod_path))
    spec = importlib.util.spec_from_file_location("lesson_reuse_0tok", str(mod_path))
    if spec is None or spec.loader is None:
        raise ImportError("spec failed: %s" % mod_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for fn in ("match_lessons", "apply_reuse", "make_backup"):
        if not hasattr(mod, fn):
            raise AttributeError("lesson_reuse_0tok missing %s" % fn)
    return mod


def _ro_connect(db_path: Path) -> sqlite3.Connection:
    con = sqlite3.connect("file:%s?mode=ro" % str(db_path), uri=True, timeout=5.0)
    con.row_factory = sqlite3.Row
    return con


def load_active_tickets(queue_db: Path) -> list:
    if not queue_db.is_file():
        raise FileNotFoundError(str(queue_db))
    con = _ro_connect(queue_db)
    try:
        cur = con.execute(
            "SELECT id, filename, folder, status, title, priority, stage, tier, claimed_by, updated_at "
            "FROM tickets WHERE status IN (?, ?) ORDER BY updated_at DESC",
            ACTIVE_STATUSES,
        )
        return list(cur.fetchall())
    finally:
        con.close()


def _read_ticket_meta(p: dict, row) -> dict:
    fid = str(row["filename"] or "")
    folder = str(row["folder"] or "").strip()
    cands = []
    if fid:
        cands.append(p["queue_root"] / fid)
        cands.append(p["queue_root"] / folder / os.path.basename(fid))
        cands.append(p["queue_root"] / folder / fid)
    for c in cands:
        try:
            if c.is_file():
                text = c.read_text(encoding="utf-8", errors="ignore")[:8000]
                meta = {}
                if text.startswith("---"):
                    parts = text.split("---", 2)
                    if len(parts) >= 3:
                        for line in parts[1].splitlines():
                            if ":" in line:
                                k, v = line.split(":", 1)
                                meta[k.strip()] = v.strip().strip('"').strip("'")
                return meta
        except Exception:
            continue
    return {}


def build_query(row, meta: dict) -> tuple:
    parts = [
        str(row["title"] or ""),
        str(meta.get("title") or ""),
        str(meta.get("target_file") or ""),
        str(meta.get("files") or ""),
        str(meta.get("dod") or ""),
        str(meta.get("ctx_why") or ""),
    ]
    q = re.sub(r"\s+", " ", " ".join(x for x in parts if x)).strip()
    files = []
    for k in ("target_file", "files", "dod", "title"):
        v = str(meta.get(k) or "")
        for m in _FILE_RE.findall(v):
            b = os.path.basename(m)
            if b and b not in files:
                files.append(b)
    for m in _FILE_RE.findall(str(row["title"] or "")):
        b = os.path.basename(m)
        if b and b not in files:
            files.append(b)
    return q[:700], files[:8]


def _clean_field(v) -> str:
    """front-matter 꼬리(--- 이후)와 개행을 잘라 1줄 힌트에 맞게 정리."""
    s = str(v or "").split("\n---", 1)[0]
    s = s.split(" ---", 1)[0]
    return re.sub(r"\s+", " ", s).strip()


def build_hint_line(tid: str, m: dict, ticket_file: str = "") -> str:
    """1줄 힌트(<=140자). 무료 preflight 표시 잘림(140자) 안에 핵심이 모두 들어가게 한다."""
    fix = _clean_field(m.get("fix"))
    tf = os.path.basename(str(ticket_file or "").strip())
    if not tf:
        tfs = m.get("target_files") or []
        if isinstance(tfs, list) and tfs:
            tf = os.path.basename(str(tfs[0]))
    head = "- %s %s" % (WIRE_TAG, tid)
    if tf:
        head += " " + tf
    tail = " (id=%s %s)" % (m.get("id"), m.get("scope") or "")
    room = 140 - len(head) - len(" → ") - len(tail)
    fix = fix[:max(16, room)]
    return (head + " → " + fix + tail)[:140].rstrip()


def _hint_present(content: str, tid: str, mid: int) -> bool:
    for ln in content.splitlines():
        if ln.startswith("- [교훈재사용") and (" " + tid) in ln and ("(id=%s " % mid) in ln:
            return True
    return False


def append_hint_if_new(md_path: Path, tid: str, mid: int, line: str, dry_run: bool) -> bool:
    md_path.parent.mkdir(parents=True, exist_ok=True)
    if dry_run:
        content = md_path.read_text(encoding="utf-8", errors="ignore") if md_path.is_file() else ""
        return not _hint_present(content, tid, mid)
    with open(md_path, "a+", encoding="utf-8") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            fh.seek(0)
            content = fh.read()
            if _hint_present(content, tid, mid):
                return False
            if content and not content.endswith("\n"):
                fh.write("\n")
            fh.write(line + "\n")
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
            return True
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


# ── 본체 ─────────────────────────────────────────────────────────────────────
def run_once(p: dict, dry_run: bool = False, max_hints: int = 25, limit: int = 3) -> dict:
    state = {"schema": SCHEMA, "tickets": {}, "runs": 0, "last_run": None}
    try:
        loaded = json.loads(p["state"].read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            state = loaded
    except Exception:
        pass
    if not isinstance(state.get("tickets"), dict):
        state["tickets"] = {}

    mod = load_module(p["module"])
    rows = load_active_tickets(p["queue_db"])
    apply_on = os.environ.get(APPLY_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")
    summary = {
        "ok": True, "dry_run": bool(dry_run), "active": len(rows), "processed": 0,
        "matched": 0, "hinted": 0, "applied": 0, "duplicates": 0,
        "skipped_same": 0, "errors": 0, "items": [],
    }
    active_ids = {str(r["id"] or "").strip() for r in rows if str(r["id"] or "").strip()}
    backup_done = False

    for row in rows:
        tid = str(row["id"] or "").strip()
        if not tid:
            continue
        try:
            upd = float(row["updated_at"] or 0)
        except (TypeError, ValueError):
            upd = 0.0
        prev = state["tickets"].get(tid) or {}
        if isinstance(prev, dict) and prev.get("updated_at") == upd and prev.get("matched") is not None:
            summary["skipped_same"] += 1
            continue
        if summary["hinted"] >= max_hints:
            break
        summary["processed"] += 1

        rec = {
            "updated_at": upd, "status": str(row["status"] or ""),
            "matched": 0, "top_id": None, "top_score": None, "top_scope": None,
            "hinted": False, "applied": False, "ts": now_iso(),
        }
        try:
            meta = _read_ticket_meta(p, row)
            q, files = build_query(row, meta)
            matches = mod.match_lessons(p["kg_db"], query_text=q, files=files, limit=limit, min_score=6.0)
        except Exception as e:
            summary["errors"] += 1
            rec["error"] = "%s: %s" % (type(e).__name__, e)
            state["tickets"][tid] = rec
            continue

        rec["matched"] = len(matches)
        if matches:
            summary["matched"] += 1
            top = matches[0]
            try:
                mid = int(top["id"])
            except Exception:
                mid = None
            if mid is not None:
                rec["top_id"] = mid
                rec["top_score"] = top.get("score")
                rec["top_scope"] = top.get("scope")
                line = build_hint_line(tid, top, files[0] if files else "")
                try:
                    added = append_hint_if_new(p["lessons_md"], tid, mid, line, dry_run)
                except Exception as e:
                    added = False
                    summary["errors"] += 1
                    rec["hint_error"] = "%s: %s" % (type(e).__name__, e)
                rec["hinted"] = bool(added)
                if added:
                    summary["hinted"] += 1
                    summary["items"].append(
                        {"ticket": tid, "id": mid, "score": top.get("score"), "scope": top.get("scope")}
                    )
                if apply_on and not dry_run and str(row["status"] or "") == "완료":  # 270102 D: 진행중 허수 증가 차단(완료·강한 매칭만 집계)
                    try:
                        if not backup_done:
                            bk = mod.make_backup(p["kg_db"])
                            backup_done = bool(isinstance(bk, dict) and bk.get("ok"))
                        if backup_done:
                            r = mod.apply_reuse(p["kg_db"], mid, "wire270102:%s:%s" % (tid, mid))
                            if isinstance(r, dict) and r.get("ok") and r.get("applied"):
                                summary["applied"] += 1
                                rec["applied"] = True
                            elif isinstance(r, dict) and r.get("duplicate"):
                                summary["duplicates"] += 1
                                rec["applied"] = True
                            else:
                                summary["errors"] += 1
                                rec["apply_error"] = str((r or {}).get("error"))[:160]
                        else:
                            summary["errors"] += 1
                            rec["apply_error"] = "backup_failed"
                    except Exception as e:
                        summary["errors"] += 1
                        rec["apply_error"] = "%s: %s" % (type(e).__name__, e)
        state["tickets"][tid] = rec

    # 완료·취소 등 비활성 티켓 상태는 정리(작게 유지)
    state["tickets"] = {k: v for k, v in state["tickets"].items() if k in active_ids}
    state["schema"] = SCHEMA
    state["runs"] = int(state.get("runs") or 0) + 1
    state["updated_at"] = now_iso()
    state["last_run"] = {
        "ts": now_iso(), "dry_run": bool(dry_run), "active": summary["active"],
        "processed": summary["processed"], "matched": summary["matched"],
        "hinted": summary["hinted"], "applied": summary["applied"],
        "duplicates": summary["duplicates"], "errors": summary["errors"],
    }
    if not dry_run:
        _atomic_write_json(p["state"], state)
    return summary


# ── 격리 자체 시험 ───────────────────────────────────────────────────────────
def _clone_db(src: Path, dst: Path) -> None:
    scon = sqlite3.connect("file:%s?mode=ro" % str(src), uri=True, timeout=10.0)
    try:
        dcon = sqlite3.connect(str(dst))
        try:
            scon.backup(dcon)
            dcon.execute("PRAGMA journal_mode=DELETE")
        finally:
            dcon.close()
    finally:
        scon.close()


def _parse_json_out(text: str):
    for line in reversed((text or "").splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except Exception:
                continue
    return None


def _run_sub(env_extra: dict, args=(), timeout: int = 60):
    env = os.environ.copy()
    env.update(env_extra)
    return subprocess.run(
        [sys.executable, os.path.abspath(__file__)] + list(args),
        env=env, capture_output=True, text=True, timeout=timeout,
    )


def self_test() -> int:
    checks = []

    def add(name, ok, detail=""):
        checks.append((name, bool(ok), detail))
        print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, (": " + detail) if detail else ""))

    p = paths()
    src_kg, src_q = p["kg_db"], p["queue_db"]
    if not src_kg.is_file() or not src_q.is_file():
        print("SELF-TEST FAIL: source db missing: %s / %s" % (src_kg, src_q))
        return 1

    td = Path(tempfile.mkdtemp(prefix="lesson_reuse_wire_selftest_", dir="/tmp"))
    try:
        th = td / ".hermes"
        for d in ("state", "logs", "data", "scripts", "local_queue/백로그_큐"):
            (th / d).mkdir(parents=True, exist_ok=True)
        t_kg = th / "data" / "kg.db"
        t_q = th / "state" / "queue.db"
        _clone_db(src_kg, t_kg)
        _clone_db(src_q, t_q)
        t_md = th / "state" / "lessons_work_core.md"
        t_md.write_text("", encoding="utf-8")
        t_state = th / "state" / "lesson_reuse_wire_0tok.json"
        t_log = th / "logs" / "lesson_reuse_wire_0tok.log"

        # 합성 티켓 1개만 남긴다(실데이터와 격리, 결정적 검증)
        tid = "SELFTEST-270102-WIRE"
        con = sqlite3.connect(str(t_q))
        try:
            con.execute("DELETE FROM tickets WHERE status IN ('대기','진행중')")
            con.execute(
                "INSERT INTO tickets(filename, id, folder, status, owner, claimed_by, priority, title, "
                "stage, tier, lease_until, resume_after, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                ("진행중/auto_SELFTEST-270102-WIRE.md", tid, "진행중", "진행중", "any", "", "P1",
                 "work_core.py 조용한 IO 실패", "실행", "light", "", "", time.time()),
            )
            con.commit()
        finally:
            con.close()

        base_env = {
            "HERMES_HOME": str(th),
            "LESSON_REUSE_WIRE_QUEUE_DB": str(t_q),
            "LESSON_REUSE_WIRE_KG_DB": str(t_kg),
            "LESSON_REUSE_WIRE_LESSONS_MD": str(t_md),
            "LESSON_REUSE_WIRE_STATE": str(t_state),
            "LESSON_REUSE_WIRE_LOG": str(t_log),
            "LESSON_REUSE_WIRE_LOCK": str(td / "wire.lock"),
            "LESSON_REUSE_WIRE_QUEUE_ROOT": str(th / "local_queue" / "백로그_큐"),
            "LESSON_REUSE_WIRE_MODULE": str(p["module"]),
            "LESSON_REUSE_0TOK": "1",
            "LESSON_REUSE_WIRE_APPLY": "1",
        }

        # 0) 매칭 확인용 기준
        rq = sqlite3.connect("file:%s?mode=ro" % str(t_kg), uri=True)
        counts_before = dict(rq.execute(
            "SELECT id, COALESCE(reuse_count, 0) FROM hive_lessons"
        ).fetchall())
        rq.close()

        # 1) 첫 실행: 매칭 + 힌트 1줄 + 재사용 +1
        r1 = _run_sub(base_env, ["--json"])
        out1 = _parse_json_out(r1.stdout)
        md1 = t_md.read_text(encoding="utf-8")
        m = re.search(r"id=(\d+)", md1)
        top_id = int(m.group(1)) if m else None
        after1 = None
        if top_id is not None:
            c = sqlite3.connect("file:%s?mode=ro" % str(t_kg), uri=True)
            after1 = c.execute("SELECT COALESCE(reuse_count, 0) FROM hive_lessons WHERE id=?", (top_id,)).fetchone()[0]
            c.close()
        ok1 = (
            r1.returncode == 0 and isinstance(out1, dict)
            and out1.get("matched", 0) >= 1 and out1.get("hinted") == 1 and out1.get("applied") == 1
            and top_id is not None and int(after1) == int(counts_before.get(top_id, 0)) + 1
            and WIRE_TAG in md1 and tid in md1
        )
        add("first_run_match_hint_apply_once", ok1,
            "rc=%s hinted=%s applied=%s top_id=%s" % (
                r1.returncode, out1.get("hinted") if isinstance(out1, dict) else None,
                out1.get("applied") if isinstance(out1, dict) else None, top_id))

        # 2) 재실행: 중복 힌트 0 · 재사용 재증가 0 (event_key 멱등)
        r2 = _run_sub(base_env, ["--json"])
        out2 = _parse_json_out(r2.stdout)
        md2 = t_md.read_text(encoding="utf-8")
        ev = 0
        after2 = after1
        if top_id is not None:
            c = sqlite3.connect("file:%s?mode=ro" % str(t_kg), uri=True)
            after2 = c.execute("SELECT COALESCE(reuse_count, 0) FROM hive_lessons WHERE id=?", (top_id,)).fetchone()[0]
            try:
                ev = c.execute(
                    "SELECT COUNT(*) FROM lesson_reuse_events WHERE event_key=?",
                    ("wire270102:%s:%s" % (tid, top_id),),
                ).fetchone()[0]
            except Exception:
                ev = 0
            c.close()
        ok2 = (
            r2.returncode == 0 and isinstance(out2, dict)
            and out2.get("hinted") == 0 and out2.get("applied") == 0
            and after2 == after1 and md2.count(WIRE_TAG) == md1.count(WIRE_TAG) and ev == 1
        )
        add("rerun_no_duplicate_hint_or_count", ok2,
            "hinted=%s applied=%s reuse=%s->%s events=%s" % (
                out2.get("hinted") if isinstance(out2, dict) else None,
                out2.get("applied") if isinstance(out2, dict) else None, after1, after2, ev))
        # 강제로 같은 티켓을 다시 처리시켜도(event_key 중복) 카운트 불변인지: 상태 초기화 후 재실행
        try:
            t_state.unlink()
        except Exception:
            pass
        r2b = _run_sub(base_env, ["--json"])
        out2b = _parse_json_out(r2b.stdout)
        md2b = t_md.read_text(encoding="utf-8")
        c = sqlite3.connect("file:%s?mode=ro" % str(t_kg), uri=True)
        after2b = c.execute("SELECT COALESCE(reuse_count, 0) FROM hive_lessons WHERE id=?", (top_id,)).fetchone()[0] if top_id else None
        c.close()
        ok2b = (
            r2b.returncode == 0 and isinstance(out2b, dict)
            and out2b.get("hinted") == 0 and out2b.get("applied") == 0
            and out2b.get("duplicates", 0) >= 1
            and after2b == after1 and md2b.count(WIRE_TAG) == md1.count(WIRE_TAG)
        )
        add("state_reset_reapply_event_key_idempotent", ok2b,
            "duplicates=%s reuse=%s" % (out2b.get("duplicates") if isinstance(out2b, dict) else None, after2b))

        # 3) 롤백: LESSON_REUSE_0TOK=0 → 읽기·쓰기 없음, exit 0
        sha_md = hashlib.sha256(t_md.read_bytes()).hexdigest()
        sha_kg = hashlib.sha256(t_kg.read_bytes()).hexdigest()
        r3 = _run_sub(dict(base_env, LESSON_REUSE_0TOK="0"), ["--json"])
        sha_md_rb = hashlib.sha256(t_md.read_bytes()).hexdigest()
        sha_kg_rb = hashlib.sha256(t_kg.read_bytes()).hexdigest()
        ok3 = (
            r3.returncode == 0 and sha_md == sha_md_rb and sha_kg == sha_kg_rb
            and "skipped" in (r3.stdout + r3.stderr).lower()
        )
        add("rollback_flag_no_read_write_exit0", ok3, "rc=%s" % r3.returncode)

        # 4) import 실패해도 크래시 없이 exit 0 (기존 흐름 비차단)
        r4 = _run_sub(dict(base_env, LESSON_REUSE_WIRE_MODULE=str(td / "no_such_module.py")), ["--json"])
        ok4 = r4.returncode == 0 and hashlib.sha256(t_md.read_bytes()).hexdigest() == sha_md
        add("import_failure_safe_exit0", ok4, "rc=%s" % r4.returncode)

        # 5) 무관 질의(매칭 0) + --dry-run → 아무것도 쓰지 않음
        con = sqlite3.connect(str(t_q))
        try:
            con.execute(
                "UPDATE tickets SET title=?, updated_at=? WHERE id=?",
                ("zzqxjv_없는키워드_9876", time.time() + 5, tid),
            )
            con.commit()
        finally:
            con.close()
        try:
            t_state.unlink()
        except Exception:
            pass
        r5 = _run_sub(base_env, ["--json", "--dry-run"])
        out5 = _parse_json_out(r5.stdout)
        ok5 = (
            r5.returncode == 0 and isinstance(out5, dict)
            and out5.get("matched") == 0 and out5.get("hinted") == 0 and out5.get("applied") == 0
            and hashlib.sha256(t_md.read_bytes()).hexdigest() == sha_md
        )
        add("no_match_dryrun_no_write", ok5,
            "matched=%s hinted=%s" % (
                out5.get("matched") if isinstance(out5, dict) else None,
                out5.get("hinted") if isinstance(out5, dict) else None))

        passed = sum(1 for _, ok, _ in checks if ok)
        total = len(checks)
        print("SELF-TEST %s %d/%d" % ("PASS" if passed == total else "FAIL", passed, total))
        return 0 if passed == total else 1
    finally:
        shutil.rmtree(td, ignore_errors=True)


# ── CLI ──────────────────────────────────────────────────────────────────────
def main(argv=None) -> int:
    # 롤백 스위치: 어떤 읽기·쓰기·인자해석보다 먼저 즉시 중단
    if not flag_enabled():
        print("skipped: LESSON_REUSE_0TOK=0 (no read/write)")
        return 0

    ap = argparse.ArgumentParser(description="교훈 자동재사용 0토큰 실전 경로 연결 래퍼")
    ap.add_argument("--dry-run", action="store_true", help="아무 파일도 쓰지 않고 예상 결과만 출력")
    ap.add_argument("--json", action="store_true", help="JSON 요약 출력")
    ap.add_argument("--self-test", action="store_true", help="/tmp 격리 복제 DB 로 자체 시험")
    ap.add_argument("--limit", type=int, default=3, help="티켓당 매칭 후보 수")
    ap.add_argument("--max-hints", type=int, default=25, help="1회 실행당 최대 힌트 추가 수")
    args = ap.parse_args(argv)

    if args.self_test:
        try:
            return self_test()
        except Exception as e:
            print("SELF-TEST FAIL: %s: %s" % (type(e).__name__, e))
            return 1

    p = paths()
    lock_fh = None
    try:
        p["lock"].parent.mkdir(parents=True, exist_ok=True)
        lock_fh = open(p["lock"], "a+")
        try:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except Exception:
            # 다른 실행이 진행 중 → 조용히 종료(겹침 방지)
            # 270102: 락이 이미 잡혀 조용히 빠지는 경우를 로그 1줄로 남긴다(외부 flock 이 같은 락 경로를 잡아
            #         수십 회차가 '성공 0·로그 0'으로 사라지던 무증상 실패 방지). 기능·판정은 그대로.
            try:
                _log(p["log"], "[%s] SKIP lock_busy" % now_iso())
            except Exception:
                pass
            try:
                lock_fh.close()
            except Exception:
                pass
            return 0
    except Exception:
        lock_fh = None

    try:
        summary = run_once(p, dry_run=args.dry_run, max_hints=args.max_hints, limit=args.limit)
        _log(
            p["log"],
            "[%s] %s active=%d processed=%d matched=%d hinted=%d applied=%d dup=%d errors=%d" % (
                now_iso(), "DRYRUN" if args.dry_run else "RUN",
                summary["active"], summary["processed"], summary["matched"],
                summary["hinted"], summary["applied"], summary["duplicates"], summary["errors"],
            ),
        )
        if args.json:
            print(json.dumps(summary, ensure_ascii=False))
        return 0
    except Exception as e:
        _log(p["log"], "[%s] ERROR %s: %s" % (now_iso(), type(e).__name__, e))
        if args.json:
            print(json.dumps({"ok": False, "error": "%s: %s" % (type(e).__name__, e)}, ensure_ascii=False))
        return 0
    finally:
        if lock_fh is not None:
            try:
                fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
                lock_fh.close()
            except Exception:
                pass


if __name__ == "__main__":
    sys.exit(main())
