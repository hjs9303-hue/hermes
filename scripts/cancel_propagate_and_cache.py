#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cancel_propagate_and_cache.py — 34번 작업 취소 전파 + 47번 중간 산출물 재사용 캐시.

34번) 취소된 부모 티켓(queue.db status/folder == '취소')을 기다리는 활성(대기·진행중)
      자식 티켓을 전이 포함 BFS(순환 안전)로 찾아내 "무의미해진 자식 티켓 목록 +
      알림 초안(JSON payload / 한국어 문구)"을 돌려준다.
47번) (path, mtime_ns, size[, sha256]) 키로 파싱·해시·AST 분석 같은 중간 결과를
      재사용하는 ArtifactCache (in-memory + 선택적 JSON 파일). hit/miss/hit_rate 실측과
      20개 스크립트 반복 파싱 벤치마크(캐시 전/후 ms)를 제공한다.

안전:
  · 순수 Python stdlib · 네트워크 0회 · LLM 0회 · delete=0 · 새 데몬/타이머/DB 0
  · queue.db 는 `file:...?mode=ro` URI + `PRAGMA query_only=ON` 으로만 연다(쓰기 0).
  · 1초 롤백: CANCEL_PROP_CACHE_V1=0 → 아무 파일/DB도 읽지 않고 skipped JSON, rc=0.
    (selftest 는 롤백 env 에서도 실행된다.)

사용:
  python3 cancel_propagate_and_cache.py cascade [--db PATH] [--queue-root DIR] [--mesh PATH] [--out FILE]
  python3 cancel_propagate_and_cache.py cache-bench [--scripts-dir DIR] [--sample 20] [--rounds 10]
  python3 cancel_propagate_and_cache.py cache-parse FILE [--cache-file FILE] [--extra TAG]
  python3 cancel_propagate_and_cache.py status
  python3 cancel_propagate_and_cache.py selftest
  python3 cancel_propagate_and_cache.py --meta
  CANCEL_PROP_CACHE_V1=0 python3 cancel_propagate_and_cache.py cascade   # 롤백: skipped JSON, rc=0
"""
from __future__ import annotations

import argparse
import ast
import collections
import contextlib
import datetime
import hashlib
import io
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

VERSION = "1.0.0"
SCHEMA_CASCADE = "cancel_cascade.v1"
SCHEMA_NOTICE = "cancel_cascade_notice_v1"
SCHEMA_CACHE = "artifact_cache_v1"
SCHEMA_BENCH = "artifact_cache_bench.v1"
ROLLBACK_ENV = "CANCEL_PROP_CACHE_V1"
ROLLBACK_VALUE = "CANCEL_PROP_CACHE_V1=0"
CACHE_EXTRA_DEFAULT = "parse_python_summary.v1"

ACTIVE_STATUSES = ("대기", "진행중")
SCAN_STATUSES = ("대기", "진행중", "보류", "제안함", "취소")
CANCELLED_STATUS = "취소"
TID_RE = re.compile(r"\d{6}-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*")
TOKEN_RE = re.compile(r"[0-9A-Za-z가-힣_]+(?:[-_][0-9A-Za-z가-힣_]+)*")
MAX_HEAD_CHARS = 30000
MAX_WARNINGS = 50
MAX_EVICT_SCAN = 5000

KST = datetime.timezone(datetime.timedelta(hours=9))


# ───────────────────────────── 공통 도우미 ─────────────────────────────

def is_rolled_back() -> bool:
    return os.environ.get(ROLLBACK_ENV, "1").strip().lower() in ("0", "false", "off", "no")


def now_iso() -> str:
    return datetime.datetime.now(KST).replace(microsecond=0).isoformat()


def rollback_payload(command: str = "", extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "ok": True,
        "skipped": True,
        "enabled": False,
        "status": "ROLLBACK_SAFE_STOP",
        "verdict": "SKIPPED",
        "bypassed": ROLLBACK_VALUE,
        "command": command,
        "read_files": 0,
        "queue_db_touched": False,
        "generated_at": now_iso(),
    }
    if extra:
        payload.update(extra)
    return payload


def default_state_dir() -> Path:
    env = os.environ.get("CANCEL_PROP_STATE_DIR") or os.environ.get("HERMES_STATE_DIR")
    if env:
        return Path(os.path.expanduser(env))
    return Path.home() / ".hermes" / "state"


def default_queue_root() -> Path:
    env = os.environ.get("HERMES_QUEUE_ROOT")
    if env:
        return Path(os.path.expanduser(env))
    return Path.home() / ".hermes" / "local_queue" / "백로그_큐"


def default_scripts_dir() -> Path:
    env = os.environ.get("CANCEL_PROP_SCRIPTS_DIR")
    if env:
        return Path(os.path.expanduser(env))
    return Path.home() / ".hermes" / "scripts"


def default_db_path() -> Path:
    env = os.environ.get("CANCEL_PROP_QUEUE_DB")
    if env:
        return Path(os.path.expanduser(env))
    return default_state_dir() / "queue.db"


def default_mesh_path() -> Path:
    env = os.environ.get("CANCEL_PROP_MESH_PATH")
    if env:
        return Path(os.path.expanduser(env))
    return default_state_dir() / "dependency_mesh.json"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Any, chunk_size: int = 1024 * 1024) -> Optional[str]:
    try:
        p = Path(os.path.expanduser(str(path)))
        if not p.is_file():
            return None
        h = hashlib.sha256()
        with open(p, "rb") as fh:
            for chunk in iter(lambda: fh.read(chunk_size), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def parse_frontmatter(text: str) -> Dict[str, str]:
    """티켓 머리말(--- ... ---)의 단순 `키: 값` 만 읽는다."""
    if not isinstance(text, str):
        return {}
    if text.startswith("\ufeff"):
        text = text[1:]
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    block = text[3:end] if end != -1 else text[3:]
    fm: Dict[str, str] = {}
    for line in block.splitlines():
        if not line or line[0] in " \t#":
            continue
        m = re.match(r"^([A-Za-z_][\w\-]*)\s*:\s*(.*)$", line)
        if not m:
            continue
        key, val = m.group(1), m.group(2).strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        fm.setdefault(key, val)
    return fm


def parse_dep_tokens(raw: Any) -> List[str]:
    raw = str(raw or "").strip()
    if not raw or raw.lower() in ("none", "null", "[]"):
        return []
    if raw.startswith("["):
        try:
            v = json.loads(raw)
            if isinstance(v, list):
                return [str(x).strip() for x in v if isinstance(x, (str, int)) and str(x).strip()]
        except Exception:  # noqa: BLE001
            pass
    out: List[str] = []
    for tok in re.split(r"[,\s;]+", raw):
        tok = tok.strip().strip("[]\"'")
        if tok and tok.lower() not in ("none", "null"):
            out.append(tok)
    return out


def _connect_ro(db_path: Any) -> sqlite3.Connection:
    """queue.db 를 읽기 전용으로만 연다(mode=ro + query_only)."""
    p = Path(os.path.expanduser(str(db_path)))
    if not p.is_file():
        raise FileNotFoundError(f"queue.db 없음: {p}")
    uri = "file:" + urllib.parse.quote(str(p.resolve()), safe="/") + "?mode=ro"
    con = sqlite3.connect(uri, uri=True, timeout=5.0)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA query_only=ON")
    return con


def _rows_as_dicts(con: sqlite3.Connection, sql: str) -> List[Dict[str, Any]]:
    cur = con.execute(sql)
    cols = [d[0] for d in (cur.description or [])]
    out: List[Dict[str, Any]] = []
    for r in cur.fetchall():
        if isinstance(r, sqlite3.Row):
            out.append({c: r[c] for c in cols})
        else:
            out.append(dict(zip(cols, r)))
    return out


def _read_json_optional(path: Any, warnings: Optional[List[Dict[str, str]]] = None,
                        label: str = "") -> Any:
    try:
        p = Path(os.path.expanduser(str(path)))
        if not p.is_file():
            return None
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        if warnings is not None:
            warnings.append({"code": f"{label or 'json'}_unreadable", "message": f"읽기 실패: {exc}"})
        return None


# ───────────────────────────── 34번: 작업 취소 전파 ─────────────────────────────

def _resolve_ticket_path(queue_root: Path, filename: str, tid: str) -> Optional[Path]:
    if filename:
        cand = queue_root / filename
        if cand.is_file():
            return cand
    for folder in ("진행중", "대기", "취소", "보류", "제안함"):
        base = queue_root / folder
        if base.is_dir():
            hits = sorted(base.glob(f"**/*{tid}*.md"))
            if hits:
                return hits[0]
    return None


def _read_ticket_head(path: Path, limit: int = MAX_HEAD_CHARS) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as fh:
            return fh.read(limit)
    except OSError:
        return ""


def _dep_ids_from_depends_on(raw: Any, known_ids: Set[str]) -> Set[str]:
    out: Set[str] = set()
    for tok in parse_dep_tokens(raw):
        cands = [tok] + TID_RE.findall(tok) + TOKEN_RE.findall(tok)
        for c in cands:
            c = c.strip("[]\"',;:()")
            if c in known_ids:
                out.add(c)
    return out


def _dep_ids_from_blocked_reason(br: Any, known_ids: Set[str]) -> Set[str]:
    if not isinstance(br, str) or "선행" not in br:
        return set()
    cands = TID_RE.findall(br) + TOKEN_RE.findall(br)
    return {c.strip("[]\"',;:()") for c in cands if c.strip("[]\"',;:()") in known_ids}


def _load_mesh(mesh_arg: Any, warnings: List[Dict[str, str]]) -> Dict[str, Any]:
    """mesh_arg: None → 기본 경로, ''/False → 건너뜀, 그 외 경로."""
    if mesh_arg is False or mesh_arg == "":
        return {}
    path = default_mesh_path() if mesh_arg is None else Path(os.path.expanduser(str(mesh_arg)))
    data = _read_json_optional(path, warnings, "dependency_mesh")
    if isinstance(data, dict):
        return data
    return {}


def _build_notification(cancelled_roots: List[Dict[str, Any]],
                        impacted: List[Dict[str, Any]],
                        other_dependents: List[Dict[str, Any]],
                        generated_at: str) -> Dict[str, Any]:
    root_ids = [r["id"] for r in cancelled_roots]
    targets: List[Dict[str, Any]] = []
    lines: List[str] = []
    if impacted:
        title = f"[취소 전파] 취소된 부모 때문에 무의미해진 활성 티켓 {len(impacted)}건"
        summary = (f"취소된 부모 티켓 {len(cancelled_roots)}건을 기준으로, 이를 기다리던 "
                   f"활성(대기·진행중) 티켓 {len(impacted)}건이 무의미해졌습니다.")
        lines.append(f"⛔ 취소 전파 알림 초안 ({generated_at})")
        lines.append(summary)
        lines.append("")
        for item in impacted:
            chain_txt = " → ".join(item["chain"])
            msg = (
                f"[취소 전파] {item['ticket_id']} — 선행 부모 {item['cancelled_root']} 이(가) 취소되어 "
                f"이 티켓의 선행 조건이 사라졌습니다. 경로: {chain_txt} (깊이 {item['depth']}). "
                f"현재 {item['status']} 상태이므로 취소 또는 선행 조건 재작성 검토가 필요합니다."
            )
            targets.append({
                "ticket_id": item["ticket_id"],
                "title": item["title"],
                "status": item["status"],
                "folder": item["folder"],
                "priority": item["priority"],
                "owner": item["owner"],
                "claimed_by": item["claimed_by"],
                "recipient": item["claimed_by"] or item["owner"] or "",
                "cancelled_root": item["cancelled_root"],
                "all_roots": item["all_roots"],
                "chain": item["chain"],
                "depth": item["depth"],
                "direct": item["direct"],
                "action": "cancel_or_rewrite",
                "draft_message": msg,
            })
            lines.append(f"- [{item['ticket_id']}] {item['title']}")
            lines.append(f"  경로: {chain_txt} (깊이 {item['depth']})")
            lines.append(f"  상태: {item['status']} · 담당: {item['claimed_by'] or item['owner'] or '미지정'}")
            lines.append("  조치: 취소 또는 선행 조건 재작성 검토")
    else:
        title = "[취소 전파] 취소된 부모를 기다리는 활성 티켓 없음"
        summary = (f"취소된 부모 티켓 {len(cancelled_roots)}건을 확인했지만, 이를 기다리는 "
                   f"활성(대기·진행중) 자식 티켓은 0건입니다. 조치 불필요.")
        lines.append(f"✅ 취소 전파 알림 초안 ({generated_at})")
        lines.append(summary)
        if root_ids:
            lines.append("취소 부모: " + ", ".join(root_ids))
    return {
        "schema": SCHEMA_NOTICE,
        "generated_at": generated_at,
        "draft_only": True,
        "sent": False,
        "title": title,
        "summary": summary,
        "count": len(impacted),
        "targets": targets,
        "payload": {
            "kind": "cancel_cascade_notice",
            "count": len(impacted),
            "cancelled_root_count": len(cancelled_roots),
            "ticket_ids": [t["ticket_id"] for t in targets],
            "cancelled_root_ids": root_ids,
            "other_status_dependent_count": len(other_dependents),
            "generated_at": generated_at,
            "rollback_env": ROLLBACK_VALUE,
        },
        "text": "\n".join(lines),
    }


def find_cancel_cascade(
    queue_ro: Any,
    queue_root: Any = None,
    mesh_path: Any = None,
    max_depth: int = 64,
    ignore_rollback: bool = False,
) -> Dict[str, Any]:
    """34번: 취소된 부모 티켓을 기다리는 활성(대기·진행중) 자식 티켓을 전이 포함 BFS 로 찾는다.

    queue_ro: queue.db 경로(str/Path) 또는 이미 읽기 전용으로 연 sqlite3.Connection.
    queue_root: 백로그_큐 폴더(티켓 파일 루트). None 이면 기본 경로.
    mesh_path: dependency_mesh.json 경로. None 이면 기본 경로, ''/False 면 건너뜀.
    """
    if is_rolled_back() and not ignore_rollback:
        return rollback_payload("find_cancel_cascade")

    started = time.perf_counter()
    qroot = Path(os.path.expanduser(str(queue_root))) if queue_root else default_queue_root()
    warnings: List[Dict[str, str]] = []

    own_con = False
    db_path_str = ""
    snapshot: Dict[str, Any] = {"readonly": True, "query_only": True}
    if isinstance(queue_ro, sqlite3.Connection):
        con = queue_ro
        try:
            dl = con.execute("PRAGMA database_list").fetchall()
            if dl:
                db_path_str = str(dl[0][2] or "")
        except sqlite3.Error:
            db_path_str = ""
    else:
        p = Path(os.path.expanduser(str(queue_ro)))
        db_path_str = str(p.resolve())
        try:
            st = p.stat()
            snapshot.update({"db_path": db_path_str, "db_bytes": int(st.st_size),
                             "db_mtime_ns": int(st.st_mtime_ns)})
        except OSError:
            pass
        con = _connect_ro(p)
        own_con = True

    try:
        rows = _rows_as_dicts(
            con,
            "SELECT id, filename, folder, status, priority, title, owner, claimed_by, updated_at "
            "FROM tickets",
        )
    finally:
        if own_con:
            con.close()

    diag: Dict[str, Any] = {
        "total_ticket_rows": len(rows),
        "scanned_tickets": 0,
        "missing_ticket_files": 0,
        "cancelled_root_count": 0,
        "active_ticket_count": 0,
        "other_status_ticket_count": 0,
        "edges_built": 0,
        "edges_from_frontmatter": 0,
        "edges_from_blocked_reason": 0,
        "edges_from_mesh": 0,
        "self_edges_ignored": 0,
        "cycle_edges_detected": 0,
        "mesh_loaded": False,
        "mesh_tickets": 0,
    }
    warnings_seen: Set[str] = set()

    def add_warning(code: str, message: str) -> None:
        if code in warnings_seen and len(warnings) >= MAX_WARNINGS:
            return
        if len(warnings) >= MAX_WARNINGS:
            return
        warnings_seen.add(code)
        warnings.append({"code": code, "message": message})

    all_ids: Set[str] = set()
    row_by_id: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        tid = str(r.get("id") or "").strip()
        if not tid:
            continue
        all_ids.add(tid)
        row_by_id.setdefault(tid, r)

    cancelled_rows: List[Dict[str, Any]] = []
    scan_rows: List[Dict[str, Any]] = []
    for tid, r in row_by_id.items():
        status = str(r.get("status") or "").strip()
        folder = str(r.get("folder") or "").strip()
        if status == CANCELLED_STATUS or folder == CANCELLED_STATUS:
            cancelled_rows.append(r)
        if status in ACTIVE_STATUSES:
            diag["active_ticket_count"] += 1
        elif status in SCAN_STATUSES:
            diag["other_status_ticket_count"] += 1
        if status in SCAN_STATUSES or folder == CANCELLED_STATUS:
            scan_rows.append(r)

    cancelled_ids: Set[str] = {str(r["id"]).strip() for r in cancelled_rows}
    diag["cancelled_root_count"] = len(cancelled_ids)

    mesh = _load_mesh(mesh_path, warnings)
    mesh_tickets: Dict[str, Any] = {}
    if isinstance(mesh, dict) and isinstance(mesh.get("tickets"), dict):
        mesh_tickets = mesh["tickets"]
        diag["mesh_loaded"] = True
        diag["mesh_tickets"] = len(mesh_tickets)

    nodes: Dict[str, Dict[str, Any]] = {}
    children_of: Dict[str, Set[str]] = collections.defaultdict(set)
    edge_sources: Dict[Tuple[str, str], Set[str]] = collections.defaultdict(set)
    edge_count = 0

    for r in scan_rows:
        tid = str(r.get("id") or "").strip()
        if not tid:
            continue
        status = str(r.get("status") or "").strip()
        folder = str(r.get("folder") or "").strip()
        filename = str(r.get("filename") or "").strip()
        diag["scanned_tickets"] += 1
        p = _resolve_ticket_path(qroot, filename, tid)
        fm: Dict[str, str] = {}
        if p is not None:
            fm = parse_frontmatter(_read_ticket_head(p))
        else:
            diag["missing_ticket_files"] += 1
            if len(warnings) < MAX_WARNINGS:
                add_warning("ticket_file_missing", f"티켓 파일 없음: {tid} ({filename})")

        deps: Set[str] = set()
        for cand in _dep_ids_from_depends_on(fm.get("depends_on", ""), all_ids):
            if cand == tid:
                diag["self_edges_ignored"] += 1
                continue
            deps.add(cand)
            edge_sources[(cand, tid)].add("frontmatter")
        for cand in _dep_ids_from_blocked_reason(fm.get("blocked_reason", ""), all_ids):
            if cand == tid:
                diag["self_edges_ignored"] += 1
                continue
            deps.add(cand)
            edge_sources[(cand, tid)].add("blocked_reason")
        md = mesh_tickets.get(tid) if isinstance(mesh_tickets, dict) else None
        if isinstance(md, dict):
            mesh_deps: List[Any] = []
            for key in ("depends_on_resolved", "depends_on"):
                v = md.get(key)
                if isinstance(v, list):
                    mesh_deps.extend(v)
                elif isinstance(v, str) and v.strip():
                    mesh_deps.extend(parse_dep_tokens(v))
            for cand in mesh_deps:
                if not isinstance(cand, str):
                    continue
                cand = cand.strip()
                if cand == tid:
                    diag["self_edges_ignored"] += 1
                    continue
                if cand in all_ids:
                    deps.add(cand)
                    edge_sources[(cand, tid)].add("mesh")

        nodes[tid] = {
            "id": tid,
            "folder": folder,
            "status": status,
            "priority": str(r.get("priority") if r.get("priority") is not None else ""),
            "title": str(r.get("title") or ""),
            "filename": filename,
            "owner": str(r.get("owner") or ""),
            "claimed_by": str(r.get("claimed_by") or ""),
            "ticket_path": str(p) if p is not None else "",
            "depends_on": sorted(deps),
            "is_cancelled_root": tid in cancelled_ids,
        }
        for dep in deps:
            children_of[dep].add(tid)

    # edge 진단 (중복 엣지 제거 후)
    for (parent, child), sources in edge_sources.items():
        edge_count += 1
        if "frontmatter" in sources:
            diag["edges_from_frontmatter"] += 1
        if "blocked_reason" in sources:
            diag["edges_from_blocked_reason"] += 1
        if "mesh" in sources:
            diag["edges_from_mesh"] += 1
    diag["edges_built"] = edge_count

    # BFS: 취소된 부모 → 자식들 (전이 포함, 순환 안전)
    impacted: Dict[str, Dict[str, Any]] = {}
    other_dependents: Dict[str, Dict[str, Any]] = {}
    transit_cancelled: Set[str] = set()
    cycles: List[Dict[str, Any]] = []
    seen_cycle_keys: Set[Tuple[str, str, str]] = set()
    max_depth_hit = False

    for root in sorted(cancelled_ids):
        root_node = nodes.get(root)
        root_info = root_node or row_by_id.get(root, {})
        queue: collections.deque = collections.deque([(root, [root], 0)])
        visited: Set[str] = {root}
        while queue:
            cur, path, depth = queue.popleft()
            if depth >= max_depth:
                max_depth_hit = True
                continue
            for child in sorted(children_of.get(cur, set())):
                if child in visited:
                    key = (root, cur, child)
                    if key not in seen_cycle_keys:
                        seen_cycle_keys.add(key)
                        cycles.append({"root": root, "from": cur, "to": child,
                                       "path": path + [child]})
                        diag["cycle_edges_detected"] += 1
                    continue
                visited.add(child)
                new_path = path + [child]
                node = nodes.get(child)
                if node is None:
                    # 취소 root 만 있고 파일이 없는 경우 등 — 알 수 없으면 전파 중단
                    continue
                st = node["status"]
                if st in ACTIVE_STATUSES:
                    rec = {
                        "ticket_id": child,
                        "title": node["title"],
                        "status": st,
                        "folder": node["folder"],
                        "priority": node["priority"],
                        "owner": node["owner"],
                        "claimed_by": node["claimed_by"],
                        "cancelled_root": root,
                        "all_roots": [root],
                        "chains": {root: new_path},
                        "chain": new_path,
                        "depth": depth + 1,
                        "direct": depth == 0,
                    }
                    old = impacted.get(child)
                    if old is None:
                        impacted[child] = rec
                    else:
                        if root not in old["all_roots"]:
                            old["all_roots"].append(root)
                        old["chains"][root] = new_path
                        if rec["depth"] < old["depth"]:
                            old.update({k: rec[k] for k in (
                                "cancelled_root", "chain", "depth", "direct")})
                        old["all_roots"] = sorted(old["all_roots"])
                    queue.append((child, new_path, depth + 1))
                elif st == CANCELLED_STATUS or node.get("is_cancelled_root"):
                    transit_cancelled.add(child)
                    queue.append((child, new_path, depth + 1))
                else:
                    # 보류·제안함 등 비활성 비취소: 활성 자손이 있을 수 있어 계속 전이 탐색
                    if child not in other_dependents:
                        other_dependents[child] = {
                            "ticket_id": child,
                            "title": node["title"],
                            "status": st,
                            "folder": node["folder"],
                            "cancelled_root": root,
                            "all_roots": [root],
                            "chain": new_path,
                            "depth": depth + 1,
                        }
                    else:
                        od = other_dependents[child]
                        if root not in od["all_roots"]:
                            od["all_roots"].append(root)
                    queue.append((child, new_path, depth + 1))

    if max_depth_hit:
        add_warning("max_depth_reached", f"BFS 최대 깊이({max_depth})에 도달해 일부 전이를 끊었습니다.")

    impacted_list = sorted(impacted.values(), key=lambda x: (x["depth"], x["ticket_id"]))
    other_list = sorted(other_dependents.values(), key=lambda x: (x["depth"], x["ticket_id"]))
    transit_list = sorted(transit_cancelled)

    cancelled_roots_out: List[Dict[str, Any]] = []
    for r in sorted(cancelled_rows, key=lambda x: str(x.get("id") or "")):
        rid = str(r.get("id") or "").strip()
        rel = [x for x in impacted_list if rid in x["all_roots"]]
        direct = [x for x in rel if x["direct"] and x["cancelled_root"] == rid]
        node = nodes.get(rid)
        cancelled_roots_out.append({
            "id": rid,
            "title": str((node or {}).get("title") or r.get("title") or ""),
            "folder": str((node or {}).get("folder") or r.get("folder") or ""),
            "status": str((node or {}).get("status") or r.get("status") or ""),
            "filename": str((node or {}).get("filename") or r.get("filename") or ""),
            "active_dependents_count": len(rel),
            "direct_active_dependents_count": len(direct),
        })

    generated_at = now_iso()
    notification = _build_notification(cancelled_roots_out, impacted_list,
                                       other_list, generated_at)
    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)

    return {
        "ok": True,
        "schema": SCHEMA_CASCADE,
        "version": VERSION,
        "generated_at": generated_at,
        "queue_db_path": db_path_str,
        "queue_root": str(qroot),
        "snapshot": snapshot,
        "readonly": True,
        "query_only": True,
        "scan_statuses": list(SCAN_STATUSES),
        "active_statuses": list(ACTIVE_STATUSES),
        "cancelled_roots": cancelled_roots_out,
        "cancelled_root_count": len(cancelled_roots_out),
        "impacted_tickets": impacted_list,
        "impacted_count": len(impacted_list),
        "transit_cancelled_tickets": transit_list,
        "transit_cancelled_count": len(transit_list),
        "other_status_dependents": other_list,
        "other_status_dependents_count": len(other_list),
        "cycles_detected": len(cycles),
        "cycles": cycles[:20],
        "notification": notification,
        "diag": diag,
        "warnings": warnings,
        "elapsed_ms": elapsed_ms,
        "rollback_env": ROLLBACK_VALUE,
    }


# ───────────────────────────── 47번: 중간 산출물 재사용 캐시 ─────────────────────────────

class ArtifactCache:
    """(path, mtime_ns, size[, extra]) 키 기반 in-memory + 선택적 JSON 파일 캐시.

    - lookup(path) 은 hit 여부와 값을 돌려주고, miss 면 put(path, value[, sha256]) 으로 저장.
    - sha256 을 저장해 두면 verify_sha=True 일 때 내용 변조(같은 mtime/size 포함)를 잡아
      무효화한다. 기본 lookup 은 stat 3필드만 비교하는 고속 경로.
    - CANCEL_PROP_CACHE_V1=0 이면 enabled=False: 파일 stat/읽기 없이 항상 miss.
    """

    schema = SCHEMA_CACHE

    def __init__(self, path: Any = None, max_entries: int = 5000,
                 enabled: Optional[bool] = None, verify_sha: bool = False):
        self.path = (Path(os.path.expanduser(str(path))).resolve()
                     if path not in (None, "", False) else None)
        self.max_entries = max(1, int(max_entries))
        self.enabled = (not is_rolled_back()) if enabled is None else bool(enabled)
        self.verify_sha = bool(verify_sha)
        self._entries: Dict[str, Dict[str, Any]] = {}
        self._stats: Dict[str, int] = {
            "hits": 0, "misses": 0, "stores": 0, "invalidations": 0,
            "evictions": 0, "errors": 0, "loaded_entries": 0, "stale_replaced": 0,
        }
        self._seq = 0
        self.load_error: Optional[str] = None
        if self.enabled and self.path is not None and self.path.is_file():
            self.load()

    @staticmethod
    def stat_fields(path: Any) -> Tuple[str, int, int]:
        p = Path(os.path.expanduser(str(path)))
        st = p.stat()
        return str(p.resolve()), int(st.st_mtime_ns), int(st.st_size)

    def _make_key(self, path: Any, extra: Any = "") -> Tuple[str, str, int, int]:
        resolved, mtime_ns, size = self.stat_fields(path)
        key = json.dumps([resolved, mtime_ns, size, str(extra or "")],
                         ensure_ascii=False, separators=(",", ":"))
        return key, resolved, mtime_ns, size

    def _next_seq(self) -> int:
        self._seq += 1
        return self._seq

    def lookup(self, path: Any, extra: Any = "", verify_sha: Optional[bool] = None) -> Tuple[bool, Any]:
        if not self.enabled:
            self._stats["misses"] += 1
            return False, None
        try:
            key, resolved, mtime_ns, size = self._make_key(path, extra)
        except OSError:
            self._stats["misses"] += 1
            self._stats["errors"] += 1
            return False, None
        ent = self._entries.get(key)
        if ent is None:
            self._stats["misses"] += 1
            return False, None
        use_verify = self.verify_sha if verify_sha is None else bool(verify_sha)
        if use_verify and ent.get("sha256"):
            cur_sha = sha256_file(path)
            if cur_sha != ent.get("sha256"):
                self._entries.pop(key, None)
                self._stats["invalidations"] += 1
                self._stats["misses"] += 1
                return False, None
        ent["hits"] = int(ent.get("hits", 0)) + 1
        ent["last_used"] = self._next_seq()
        self._stats["hits"] += 1
        return True, ent.get("value")

    def put(self, path: Any, value: Any, extra: Any = "",
            sha256: Optional[str] = None) -> bool:
        if not self.enabled:
            return False
        try:
            key, resolved, mtime_ns, size = self._make_key(path, extra)
        except OSError:
            self._stats["errors"] += 1
            return False
        if sha256 is None and self.verify_sha:
            sha256 = sha256_file(path)
        # 같은 path+extra 의 옛 키(mtime/size 변경 전)는 새 키로 교체(찌꺼기 누적 방지)
        for old_key in list(self._entries):
            old_ent = self._entries[old_key]
            if (old_key != key and old_ent.get("path") == resolved
                    and old_ent.get("extra") == str(extra or "")):
                self._entries.pop(old_key, None)
                self._stats["stale_replaced"] += 1
        self._entries[key] = {
            "path": resolved,
            "mtime_ns": mtime_ns,
            "size": size,
            "extra": str(extra or ""),
            "sha256": sha256,
            "value": value,
            "stored_at": now_iso(),
            "last_used": self._next_seq(),
            "hits": 0,
        }
        self._stats["stores"] += 1
        while len(self._entries) > self.max_entries:
            oldest = min(self._entries.items(),
                         key=lambda kv: int(kv[1].get("last_used", 0)))[0]
            self._entries.pop(oldest, None)
            self._stats["evictions"] += 1
        return True

    def get_or_compute(self, path: Any, compute: Callable[[Any], Any],
                       extra: Any = "") -> Tuple[Any, bool]:
        if self.enabled:
            hit, val = self.lookup(path, extra)
            if hit:
                return val, True
        val = compute(path)
        if self.enabled:
            self.put(path, val, extra)
        return val, False

    def invalidate(self, path: Any, extra: Any = None) -> int:
        try:
            resolved = str(Path(os.path.expanduser(str(path))).resolve())
        except OSError:
            return 0
        removed = 0
        for key in list(self._entries):
            ent = self._entries[key]
            if ent.get("path") != resolved:
                continue
            if extra is not None and ent.get("extra") != str(extra):
                continue
            self._entries.pop(key, None)
            removed += 1
        self._stats["invalidations"] += removed
        return removed

    def purge_missing(self) -> int:
        removed = 0
        for key in list(self._entries):
            ent = self._entries[key]
            if not Path(str(ent.get("path") or "")).is_file():
                self._entries.pop(key, None)
                removed += 1
        self._stats["invalidations"] += removed
        return removed

    def load(self) -> bool:
        if self.path is None:
            return False
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or data.get("schema") != self.schema:
                raise ValueError("schema mismatch")
            entries = data.get("entries")
            if not isinstance(entries, dict):
                raise ValueError("entries missing")
            clean: Dict[str, Dict[str, Any]] = {}
            for k, v in entries.items():
                if isinstance(k, str) and isinstance(v, dict) and "value" in v:
                    clean[k] = v
            self._entries = clean
            self._stats["loaded_entries"] = len(clean)
            self._seq = max([int(v.get("last_used", 0)) for v in clean.values()] + [0])
            return True
        except Exception as exc:  # noqa: BLE001
            self.load_error = str(exc)
            self._stats["errors"] += 1
            self._entries = {}
            return False

    def save(self) -> bool:
        if not self.enabled or self.path is None:
            return False
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "schema": self.schema,
                "saved_at": now_iso(),
                "entries": self._entries,
                "entry_count": len(self._entries),
            }
            raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
            fd, tmp_name = tempfile.mkstemp(prefix=f".{self.path.name}.tmp.",
                                            dir=str(self.path.parent))
            try:
                with os.fdopen(fd, "wb") as fh:
                    fh.write(raw)
                    fh.flush()
                    os.fsync(fh.fileno())
                os.replace(tmp_name, str(self.path))
                tmp_name = None
            finally:
                if tmp_name is not None and os.path.exists(tmp_name):
                    try:
                        os.unlink(tmp_name)
                    except OSError:
                        pass
            return True
        except Exception:  # noqa: BLE001
            self._stats["errors"] += 1
            return False

    def stats(self) -> Dict[str, Any]:
        lookups = self._stats["hits"] + self._stats["misses"]
        hit_rate = round(self._stats["hits"] / lookups, 4) if lookups else 0.0
        out = dict(self._stats)
        out.update({
            "entries": len(self._entries),
            "lookups": lookups,
            "hit_rate": hit_rate,
            "hit_rate_pct": round(hit_rate * 100.0, 2),
            "enabled": self.enabled,
            "verify_sha": self.verify_sha,
            "max_entries": self.max_entries,
            "path": str(self.path) if self.path else None,
            "schema": self.schema,
            "load_error": self.load_error,
        })
        return out


def parse_python_summary(path: Any) -> Dict[str, Any]:
    """대표 중간 산출물: 파이썬 파일 1개를 읽어 sha256 + AST 요약을 만든다."""
    p = Path(path)
    raw = p.read_bytes()
    sha = sha256_bytes(raw)
    text = raw.decode("utf-8", errors="ignore")
    tree = ast.parse(text)
    functions = classes = imports = 0
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions += 1
        elif isinstance(n, ast.ClassDef):
            classes += 1
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            imports += 1
    return {
        "sha256": sha,
        "bytes": len(raw),
        "lines": len(text.splitlines()),
        "functions": functions,
        "classes": classes,
        "imports": imports,
        "top_level_nodes": len(tree.body),
    }


def select_sample_scripts(scripts_dir: Any, sample: int = 20,
                          min_size: int = 2000, max_size: int = 60000) -> List[str]:
    d = Path(os.path.expanduser(str(scripts_dir)))
    if not d.is_dir():
        return []
    cands: List[Tuple[str, int]] = []
    for f in sorted(os.listdir(d)):
        if not f.endswith(".py"):
            continue
        p = d / f
        try:
            if not p.is_file():
                continue
            sz = p.stat().st_size
        except OSError:
            continue
        if min_size <= sz <= max_size:
            cands.append((f, sz))
    return [str(d / name) for name, _ in cands[:max(0, int(sample))]]


def benchmark_artifact_cache(
    scripts_dir: Any = None,
    sample: int = 20,
    rounds: int = 10,
    cache_path: Any = None,
    min_size: int = 2000,
    max_size: int = 60000,
    ignore_rollback: bool = False,
) -> Dict[str, Any]:
    """20개 스크립트 반복 AST 파싱: 캐시 없음(cold) vs ArtifactCache(warm) 시간·hit율 실측."""
    if is_rolled_back() and not ignore_rollback:
        return rollback_payload("benchmark_artifact_cache")

    sdir = Path(os.path.expanduser(str(scripts_dir))) if scripts_dir else default_scripts_dir()
    rounds = max(1, int(rounds))
    files = select_sample_scripts(sdir, sample=sample, min_size=min_size, max_size=max_size)
    if not files:
        return {
            "ok": False, "schema": SCHEMA_BENCH, "error": "sample_scripts_empty",
            "scripts_dir": str(sdir), "generated_at": now_iso(),
            "rollback_env": ROLLBACK_VALUE,
        }

    extra = CACHE_EXTRA_DEFAULT

    # ① 캐시 없음: 매번 읽기+sha256+AST 파싱
    t0 = time.perf_counter()
    cold_first: Dict[str, Any] = {}
    cold_parses = 0
    for r in range(rounds):
        for f in files:
            val = parse_python_summary(f)
            if r == 0:
                cold_first[f] = val
            cold_parses += 1
    cold_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    # ② ArtifactCache 사용: 첫 회 miss 만 파싱, 이후 hit
    cache = ArtifactCache(path=cache_path, enabled=True)
    t0 = time.perf_counter()
    warm_last: Dict[str, Any] = {}
    warm_parses = 0
    last_pass_ms = 0.0
    for r in range(rounds):
        pass_t0 = time.perf_counter()
        for f in files:
            hit, val = cache.lookup(f, extra=extra)
            if not hit:
                val = parse_python_summary(f)
                warm_parses += 1
                cache.put(f, val, extra=extra, sha256=val["sha256"])
            if r == rounds - 1:
                warm_last[f] = val
        if r == rounds - 1:
            last_pass_ms = round((time.perf_counter() - pass_t0) * 1000.0, 2)
    warm_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    saved = bool(cache_path) and cache.save()
    stats = cache.stats()
    consistent = all(cold_first.get(f) == warm_last.get(f) for f in files)
    total_parses = len(files) * rounds
    speedup = round(cold_ms / warm_ms, 2) if warm_ms > 0 else None
    saved_pct = round((1.0 - warm_ms / cold_ms) * 100.0, 1) if cold_ms > 0 else None
    file_meta = []
    for f in files:
        try:
            file_meta.append({"name": os.path.basename(f), "bytes": os.path.getsize(f)})
        except OSError:
            file_meta.append({"name": os.path.basename(f), "bytes": None})

    return {
        "ok": True,
        "schema": SCHEMA_BENCH,
        "version": VERSION,
        "generated_at": now_iso(),
        "scripts_dir": str(sdir),
        "sample_requested": int(sample),
        "sample_count": len(files),
        "rounds": rounds,
        "extra": extra,
        "files": file_meta,
        "total_parses": total_parses,
        "cold": {
            "cache": False,
            "parses": cold_parses,
            "total_ms": cold_ms,
            "avg_ms_per_parse": round(cold_ms / cold_parses, 3) if cold_parses else 0.0,
        },
        "warm": {
            "cache": True,
            "parses_needed": warm_parses,
            "total_ms": warm_ms,
            "avg_ms_per_op": round(warm_ms / total_parses, 3) if total_parses else 0.0,
            "last_pass_hit_only_ms": last_pass_ms,
        },
        "hits": stats["hits"],
        "misses": stats["misses"],
        "hit_rate": stats["hit_rate"],
        "hit_rate_pct": stats["hit_rate_pct"],
        "speedup_x": speedup,
        "time_saved_pct": saved_pct,
        "consistent": consistent,
        "cache_stats": stats,
        "cache_file": str(Path(os.path.expanduser(str(cache_path))).resolve()) if cache_path else None,
        "cache_saved": saved,
        "rollback_env": ROLLBACK_VALUE,
    }


def cache_parse_single(path: Any, cache_path: Any = None, extra: str = CACHE_EXTRA_DEFAULT) -> Dict[str, Any]:
    if is_rolled_back():
        return rollback_payload("cache_parse_single")
    cache = ArtifactCache(path=cache_path, enabled=True)
    hit, val = cache.lookup(path, extra=extra)
    if not hit:
        val = parse_python_summary(path)
        cache.put(path, val, extra=extra, sha256=val["sha256"])
    saved = bool(cache_path) and cache.save()
    return {
        "ok": True,
        "schema": "artifact_cache_parse.v1",
        "generated_at": now_iso(),
        "path": str(Path(os.path.expanduser(str(path))).resolve()),
        "hit": hit,
        "result": val,
        "cache_saved": saved,
        "stats": cache.stats(),
        "rollback_env": ROLLBACK_VALUE,
    }


# ───────────────────────────── CLI / 메타 / 상태 ─────────────────────────────

def meta_payload() -> Dict[str, Any]:
    self_path = Path(__file__).resolve()
    raw = b""
    try:
        raw = self_path.read_bytes()
    except OSError:
        pass
    return {
        "ok": True,
        "module": "cancel_propagate_and_cache.py",
        "version": VERSION,
        "schemas": [SCHEMA_CASCADE, SCHEMA_NOTICE, SCHEMA_CACHE, SCHEMA_BENCH],
        "features": {
            "34_cancel_propagate": "find_cancel_cascade(queue_ro) — 취소 부모 → 활성 자식 전이 BFS(순환 안전) + 알림 초안",
            "47_artifact_cache": "ArtifactCache — (path, mtime_ns, size[, extra]) 키 + 선택적 sha256 검증 + JSON 저장",
        },
        "rollback_env": ROLLBACK_VALUE,
        "cli": ["cascade", "cache-bench", "cache-parse", "status", "selftest", "--meta"],
        "safety": "pure stdlib · delete=0 · network=0 · queue.db mode=ro query_only",
        "self_sha256": sha256_bytes(raw) if raw else None,
        "self_bytes": len(raw),
        "generated_at": now_iso(),
    }


def status_payload() -> Dict[str, Any]:
    db = default_db_path()
    qroot = default_queue_root()
    mesh = default_mesh_path()
    scripts = default_scripts_dir()
    return {
        "ok": True,
        "schema": "cancel_prop_cache_status.v1",
        "version": VERSION,
        "generated_at": now_iso(),
        "rolled_back": is_rolled_back(),
        "rollback_env": ROLLBACK_VALUE,
        "queue_db": {"path": str(db), "exists": db.is_file(),
                     "bytes": db.stat().st_size if db.is_file() else None},
        "queue_root": {"path": str(qroot), "exists": qroot.is_dir()},
        "dependency_mesh": {"path": str(mesh), "exists": mesh.is_file()},
        "scripts_dir": {"path": str(scripts), "exists": scripts.is_dir(),
                        "py_files": len(list(scripts.glob("*.py"))) if scripts.is_dir() else 0},
        "cache_default": "in-memory (JSON 파일은 --cache-file 경로를 줄 때만 사용)",
    }


def _emit(obj: Any, out_path: Optional[str] = None) -> None:
    text = json.dumps(obj, ensure_ascii=False, indent=2)
    if out_path:
        p = Path(os.path.expanduser(out_path))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text + "\n", encoding="utf-8")
    print(text)


# ───────────────────────────── 격리 자체시험 ─────────────────────────────

def run_selftest() -> Dict[str, Any]:
    results: List[Dict[str, Any]] = []
    errors: List[str] = []

    def check(name: str, cond: Any, detail: Any = "") -> None:
        ok = bool(cond)
        results.append({"name": name, "ok": ok, "detail": str(detail)[:240]})
        if not ok:
            errors.append(name)

    old_env = os.environ.get(ROLLBACK_ENV)
    os.environ[ROLLBACK_ENV] = "1"
    try:
        with tempfile.TemporaryDirectory(prefix="cancel_prop_selftest_") as td_str:
            td = Path(td_str)
            qroot = td / "백로그_큐"
            for sub in ("대기", "진행중", "보류", "제안함", "취소"):
                (qroot / sub).mkdir(parents=True, exist_ok=True)
            db = td / "state" / "queue.db"
            db.parent.mkdir(parents=True, exist_ok=True)

            con = sqlite3.connect(str(db))
            con.execute(
                "CREATE TABLE tickets(filename TEXT PRIMARY KEY, id TEXT, folder TEXT, status TEXT,"
                " owner TEXT, claimed_by TEXT, priority TEXT, title TEXT, stage TEXT, tier TEXT,"
                " lease_until TEXT, resume_after TEXT, updated_at REAL)"
            )
            rows: List[Tuple[Any, ...]] = []

            def add_ticket(tid: str, folder: str, status: str, fm: str = "",
                           title: str = "", owner: str = "any", claimed_by: str = "",
                           priority: str = "P1", missing_file: bool = False) -> str:
                rel = f"{folder}/{tid}.md"
                if not missing_file:
                    (qroot / rel).write_text(
                        "---\n" + fm + f"id: \"{tid}\"\nstatus: \"{status}\"\ntitle: \"{title or tid}\"\n"
                        "---\n# " + tid + "\n본문입니다.\n",
                        encoding="utf-8",
                    )
                rows.append((rel, tid, folder, status, owner, claimed_by, priority,
                             title or tid, "선작업", "light", "", "", 1798420000.0 + len(rows)))
                return rel

            # 취소 루트 4개
            add_ticket("C1", "취소", "취소", "status: \"취소\"\n", "취소 부모 1")
            add_ticket("C2", "취소", "취소", "status: \"취소\"\n", "취소 부모 2")
            add_ticket("C3", "취소", "취소", "status: \"취소\"\n", "취소 부모 3 (순환)")
            add_ticket("C4", "취소", "취소", "status: \"취소\"\n", "취소 부모 4 (중간 취소)")
            # 기본 전이: C1 -> A1 -> A2
            add_ticket("A1", "대기", "대기", "depends_on: \"C1\"\n", "활성 자식 1")
            add_ticket("A2", "대기", "대기", "depends_on: '[\"A1\"]'\n", "활성 손자 2")
            # 보류 자식 (활성 아님)
            add_ticket("H1", "보류", "보류",
                       "depends_on: \"C1\"\nblocked_reason: \"선행 미완료: C1\"\n", "보류 자식")
            # C2 -> A3 -> B1
            add_ticket("A3", "진행중", "진행중", "depends_on: \"C2\"\n", "진행중 자식 3")
            add_ticket("B1", "대기", "대기", "depends_on: \"A3\"\n", "전이 손자 B1")
            # mesh 로만 연결
            add_ticket("M1", "대기", "대기", "depends_on: \"\"\n", "메시 연결 M1")
            # blocked_reason 으로만 연결
            add_ticket("A4", "대기", "대기",
                       "blocked_reason: \"선행 미완료: C1 (다른 작업 대기)\"\n", "blocked 연결 A4")
            # 자기 참조 + 취소 부모
            add_ticket("X1", "대기", "대기", "depends_on: \"X1, C1\"\n", "자기참조 X1")
            # 두 부모에 동시 의존
            add_ticket("MR1", "대기", "대기", "depends_on: \"C1, C2\"\n", "다중 루트 MR1")
            # 순환: C3 -> Y1 <-> Y2
            add_ticket("Y1", "대기", "대기", "depends_on: \"C3, Y2\"\n", "순환 Y1")
            add_ticket("Y2", "대기", "대기", "depends_on: \"Y1\"\n", "순환 Y2")
            # 취소 중간 경유: C4 -> C5(취소) -> Z1
            add_ticket("C5", "취소", "취소", "depends_on: \"C4\"\n", "중간 취소 C5")
            add_ticket("Z1", "대기", "대기", "depends_on: \"C5\"\n", "손자 Z1")
            # 제안함 자식 + 그 밑의 활성 자식
            add_ticket("P1", "제안함", "제안함", "depends_on: \"C1\"\n", "제안함 P1")
            add_ticket("P1C", "대기", "대기", "depends_on: \"P1\"\n", "제안함 밑 활성 P1C")
            # 무관 티켓
            add_ticket("U1", "대기", "대기", "depends_on: \"\"\n", "무관 U1")
            # 파일 누락
            add_ticket("MISS1", "대기", "대기", "", "파일 누락", missing_file=True)

            con.executemany("INSERT INTO tickets VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
            con.commit()
            con.close()

            mesh = td / "state" / "dependency_mesh.json"
            mesh.write_text(json.dumps({
                "schema": "hermes.knowledge-mesh.v1",
                "tickets": {"M1": {"depends_on_resolved": ["C1"], "depends_on": []}},
            }, ensure_ascii=False), encoding="utf-8")

            db_sha_before = sha256_file(db)
            res = find_cancel_cascade(db, queue_root=qroot, mesh_path=mesh)

            expected_ids = {"A1", "A2", "M1", "A4", "X1", "MR1", "A3", "B1",
                            "Y1", "Y2", "Z1", "P1C"}
            got_ids = {x["ticket_id"] for x in res.get("impacted_tickets", [])}
            by_id = {x["ticket_id"]: x for x in res.get("impacted_tickets", [])}
            other_ids = {x["ticket_id"] for x in res.get("other_status_dependents", [])}

            check("cascade.ok_true", res.get("ok") is True, res.get("ok"))
            check("cascade.schema", res.get("schema") == SCHEMA_CASCADE)
            check("cascade.readonly_flags",
                  res.get("readonly") is True and res.get("query_only") is True)
            check("cascade.cancelled_root_count_5", res.get("cancelled_root_count") == 5,
                  res.get("cancelled_root_count"))
            check("cascade.impacted_ids_exact", got_ids == expected_ids,
                  f"missing={sorted(expected_ids - got_ids)} extra={sorted(got_ids - expected_ids)}")
            check("cascade.impacted_count_12", res.get("impacted_count") == len(expected_ids),
                  res.get("impacted_count"))
            check("cascade.direct_child_A1",
                  by_id.get("A1", {}).get("chain") == ["C1", "A1"]
                  and by_id.get("A1", {}).get("depth") == 1
                  and by_id.get("A1", {}).get("direct") is True,
                  by_id.get("A1"))
            check("cascade.transitive_A2",
                  by_id.get("A2", {}).get("chain") == ["C1", "A1", "A2"]
                  and by_id.get("A2", {}).get("depth") == 2
                  and by_id.get("A2", {}).get("direct") is False,
                  by_id.get("A2"))
            check("cascade.mesh_edge_M1", "M1" in got_ids and by_id["M1"]["cancelled_root"] == "C1")
            check("cascade.blocked_reason_A4", "A4" in got_ids)
            check("cascade.multi_root_MR1",
                  set(by_id.get("MR1", {}).get("all_roots", [])) == {"C1", "C2"},
                  by_id.get("MR1"))
            check("cascade.self_edge_ignored",
                  any(x["ticket_id"] == "X1" for x in res["impacted_tickets"])
                  and res["diag"].get("self_edges_ignored", 0) >= 1,
                  res["diag"].get("self_edges_ignored"))
            check("cascade.cycle_safe",
                  "Y1" in got_ids and "Y2" in got_ids and res.get("cycles_detected", 0) >= 1,
                  res.get("cycles_detected"))
            check("cascade.transit_cancelled_C5",
                  "C5" in res.get("transit_cancelled_tickets", [])
                  and by_id.get("Z1", {}).get("chains", {}).get("C4") == ["C4", "C5", "Z1"]
                  and set(by_id.get("Z1", {}).get("all_roots", [])) == {"C4", "C5"},
                  by_id.get("Z1"))
            check("cascade.other_status_H1_P1",
                  other_ids == {"H1", "P1"}, sorted(other_ids))
            check("cascade.unrelated_U1_absent", "U1" not in got_ids and "MISS1" not in got_ids)
            check("cascade.missing_file_warning",
                  res["diag"].get("missing_ticket_files") == 1
                  and any(w["code"] == "ticket_file_missing" for w in res.get("warnings", [])),
                  res.get("warnings"))
            check("cascade.source_counts",
                  res["diag"].get("edges_from_frontmatter", 0) >= 10
                  and res["diag"].get("edges_from_blocked_reason", 0) >= 2
                  and res["diag"].get("edges_from_mesh", 0) >= 1,
                  res["diag"])
            notif = res.get("notification", {})
            check("notice.draft_only",
                  notif.get("draft_only") is True and notif.get("sent") is False
                  and notif.get("count") == len(expected_ids),
                  notif.get("count"))
            check("notice.title_and_text",
                  "12" in notif.get("title", "") and "C1" in notif.get("text", "")
                  and "A1" in notif.get("text", "") and "→" in notif.get("text", ""))
            check("notice.targets_have_payload",
                  len(notif.get("targets", [])) == len(expected_ids)
                  and all(t.get("action") == "cancel_or_rewrite"
                          and t.get("draft_message") and t.get("recipient")
                          for t in notif.get("targets", [])))
            check("notice.payload_json_serializable",
                  isinstance(json.loads(json.dumps(res, ensure_ascii=False)), dict))
            check("cascade.readonly_db_sha_unchanged", sha256_file(db) == db_sha_before)
            try:
                ro = _connect_ro(db)
                blocked = False
                try:
                    ro.execute("INSERT INTO tickets(id) VALUES ('SHOULD_FAIL')")
                except sqlite3.OperationalError:
                    blocked = True
                ro.close()
                check("cascade.readonly_insert_blocked", blocked)
            except Exception as exc:  # noqa: BLE001
                check("cascade.readonly_insert_blocked", False, exc)

            # connection 입력도 동일 결과
            ro2 = _connect_ro(db)
            res_conn = find_cancel_cascade(ro2, queue_root=qroot, mesh_path=mesh)
            ro2.close()
            check("cascade.connection_input_same",
                  res_conn.get("impacted_count") == len(expected_ids)
                  and {x["ticket_id"] for x in res_conn["impacted_tickets"]} == expected_ids)

            # max_depth=1 이면 손자(A2, B1, Z1, P1C)는 끊김
            res_d1 = find_cancel_cascade(db, queue_root=qroot, mesh_path=mesh, max_depth=1)
            d1_ids = {x["ticket_id"] for x in res_d1.get("impacted_tickets", [])}
            check("cascade.max_depth_limit",
                  "A1" in d1_ids and "A2" not in d1_ids and "B1" not in d1_ids
                  and "P1C" not in d1_ids
                  and any(w["code"] == "max_depth_reached" for w in res_d1.get("warnings", [])),
                  sorted(d1_ids))

            # 취소 부모가 없는 DB
            db2 = td / "state" / "queue2.db"
            con2 = sqlite3.connect(str(db2))
            con2.execute(
                "CREATE TABLE tickets(filename TEXT PRIMARY KEY, id TEXT, folder TEXT, status TEXT,"
                " owner TEXT, claimed_by TEXT, priority TEXT, title TEXT, stage TEXT, tier TEXT,"
                " lease_until TEXT, resume_after TEXT, updated_at REAL)"
            )
            con2.execute("INSERT INTO tickets VALUES ('대기/N1.md','N1','대기','대기','any','','P1','무관','',"
                         "'','','',1.0)")
            con2.commit()
            con2.close()
            res_none = find_cancel_cascade(db2, queue_root=qroot, mesh_path="")
            check("cascade.no_cancelled_roots",
                  res_none.get("ok") is True and res_none.get("cancelled_root_count") == 0
                  and res_none.get("impacted_count") == 0
                  and res_none["notification"]["count"] == 0
                  and "0건" in res_none["notification"]["text"])

            # ── ArtifactCache ──
            f1 = td / "sample_a.py"
            f1.write_text("import os\n\ndef one():\n    return 1\n", encoding="utf-8")
            f2 = td / "sample_b.py"
            f2.write_text("class K:\n    pass\n", encoding="utf-8")

            cache = ArtifactCache(enabled=True)
            hit0, _ = cache.lookup(f1, extra="op")
            check("cache.miss_first", hit0 is False and cache.stats()["misses"] == 1)
            val = parse_python_summary(f1)
            cache.put(f1, val, extra="op", sha256=val["sha256"])
            hit1, val1 = cache.lookup(f1, extra="op")
            check("cache.hit_after_put", hit1 is True and val1 == val)
            check("cache.hit_rate_half",
                  abs(cache.stats()["hit_rate"] - 0.5) < 1e-9,
                  cache.stats()["hit_rate"])
            hit_ex, _ = cache.lookup(f1, extra="other_op")
            check("cache.extra_isolated", hit_ex is False)

            # 내용 변경 → mtime_ns/size 키 변경 → miss + 새 값
            old_fields = ArtifactCache.stat_fields(f1)
            f1.write_text("import os\n\ndef one():\n    return 2  # changed\n", encoding="utf-8")
            new_fields = ArtifactCache.stat_fields(f1)
            hit_mod, _ = cache.lookup(f1, extra="op")
            check("cache.invalidate_on_change",
                  new_fields != old_fields and hit_mod is False)
            val_new = parse_python_summary(f1)
            cache.put(f1, val_new, extra="op", sha256=val_new["sha256"])
            hit_new, val_new2 = cache.lookup(f1, extra="op")
            check("cache.new_value_after_change", hit_new is True and val_new2 == val_new)

            # 같은 size·같은 mtime 으로 내용만 바꾼 경우: verify_sha=True 만 잡는다
            f3 = td / "sample_c.py"
            f3.write_text("x = 111\n", encoding="utf-8")
            st3 = f3.stat()
            v3 = parse_python_summary(f3)
            cache.put(f3, v3, extra="sha", sha256=v3["sha256"])
            f3.write_text("x = 222\n", encoding="utf-8")  # 같은 길이
            os.utime(f3, ns=(st3.st_atime_ns, st3.st_mtime_ns))  # 같은 mtime_ns 복원
            hit_fast, _ = cache.lookup(f3, extra="sha", verify_sha=False)
            inv_before = cache.stats()["invalidations"]
            hit_verify, _ = cache.lookup(f3, extra="sha", verify_sha=True)
            check("cache.sha_verify_detects_tamper",
                  hit_fast is True and hit_verify is False
                  and cache.stats()["invalidations"] == inv_before + 1)

            # get_or_compute
            calls = {"n": 0}

            def comp(p: Any) -> Any:
                calls["n"] += 1
                return parse_python_summary(p)

            c2 = ArtifactCache(enabled=True)
            v_a, hit_a = c2.get_or_compute(f2, comp, extra="parse")
            v_b, hit_b = c2.get_or_compute(f2, comp, extra="parse")
            check("cache.get_or_compute_once",
                  hit_a is False and hit_b is True and calls["n"] == 1 and v_a == v_b)

            # invalidate / purge_missing
            removed = cache.invalidate(f1, extra="op")
            hit_after_inv, _ = cache.lookup(f1, extra="op")
            check("cache.invalidate_method", removed == 1 and hit_after_inv is False)
            f_del = td / "to_remove.py"
            f_del.write_text("y = 1\n", encoding="utf-8")
            cache.put(f_del, {"x": 1}, extra="p")
            f_del.unlink()
            purged = cache.purge_missing()
            check("cache.purge_missing", purged >= 1 and cache.stats()["invalidations"] >= 1)

            # JSON 저장/로드 + 손상 JSON 내성
            cpath = td / "cache" / "artifact_cache.json"
            c3 = ArtifactCache(path=cpath, enabled=True)
            c3.put(f1, parse_python_summary(f1), extra="op")
            saved_ok = c3.save()
            check("cache.json_save", saved_ok is True and cpath.is_file())
            c4 = ArtifactCache(path=cpath, enabled=True)
            hit_loaded, _ = c4.lookup(f1, extra="op")
            check("cache.json_load_hit",
                  c4.stats()["loaded_entries"] >= 1 and hit_loaded is True,
                  c4.stats())
            bad = td / "cache" / "bad.json"
            bad.write_text("{not valid json", encoding="utf-8")
            c5 = ArtifactCache(path=bad, enabled=True)
            check("cache.corrupt_json_safe",
                  len(c5._entries) == 0 and c5.load_error is not None)

            # max_entries eviction
            c6 = ArtifactCache(enabled=True, max_entries=2)
            for i in range(3):
                fp = td / f"ev_{i}.py"
                fp.write_text(f"z = {i}\n", encoding="utf-8")
                c6.put(fp, {"i": i})
            check("cache.max_entries_evict",
                  c6.stats()["entries"] <= 2 and c6.stats()["evictions"] >= 1)

            # 비활성(롤백) 캐시: stat/읽기 없이 miss
            os.environ[ROLLBACK_ENV] = "0"
            c_off = ArtifactCache(enabled=None)
            hit_off, _ = c_off.lookup("/no/such/file/zzz.py")
            check("cache.disabled_miss_no_read",
                  c_off.enabled is False and hit_off is False)
            # 롤백 함수: 존재하지 않는 DB 경로여도 읽지 않고 skipped
            rb_res = find_cancel_cascade("/no/such/queue.db")
            check("rollback.find_cancel_cascade_skipped",
                  rb_res.get("skipped") is True and rb_res.get("read_files") == 0
                  and rb_res.get("bypassed") == ROLLBACK_VALUE)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_rb = main(["cascade", "--db", "/no/such/queue.db"])
            rb_json = json.loads(buf.getvalue())
            check("rollback.cli_cascade_skipped_rc0",
                  rc_rb == 0 and rb_json.get("skipped") is True)
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc_rb2 = main(["cache-bench", "--scripts-dir", str(td)])
            rb_json2 = json.loads(buf2.getvalue())
            check("rollback.cli_bench_skipped_rc0",
                  rc_rb2 == 0 and rb_json2.get("skipped") is True)
            os.environ[ROLLBACK_ENV] = "1"

            # parse_python_summary
            f4 = td / "counts.py"
            f4.write_text("import os\nimport sys\nfrom pathlib import Path\n\n"
                          "class A:\n    pass\n\ndef f(a, b):\n    return a + b\n\n"
                          "async def g():\n    pass\n", encoding="utf-8")
            summ = parse_python_summary(f4)
            check("parse.summary_counts",
                  summ["imports"] == 3 and summ["classes"] == 1
                  and summ["functions"] == 2 and len(summ["sha256"]) == 64,
                  summ)

            # benchmark (작은 합성 3파일, 3회전)
            bdir = td / "bench_scripts"
            bdir.mkdir()
            for i in range(3):
                (bdir / f"s{i}.py").write_text(
                    f"import os\n\ndef fn_{i}(x):\n    return x + {i}\n", encoding="utf-8")
            bench = benchmark_artifact_cache(scripts_dir=bdir, sample=3, rounds=3,
                                             min_size=1, max_size=100000)
            check("bench.counts",
                  bench.get("ok") is True and bench["total_parses"] == 9
                  and bench["cold"]["parses"] == 9 and bench["warm"]["parses_needed"] == 3
                  and bench["hits"] == 6 and bench["misses"] == 3
                  and abs(bench["hit_rate"] - 0.6667) < 1e-3
                  and bench["consistent"] is True,
                  {k: bench.get(k) for k in ("total_parses", "hits", "misses", "hit_rate",
                                             "consistent")})

            # CLI: --meta, status, cascade JSON
            buf3 = io.StringIO()
            with contextlib.redirect_stdout(buf3):
                rc_meta = main(["--meta"])
            meta = json.loads(buf3.getvalue())
            check("cli.meta", rc_meta == 0 and meta.get("ok") is True
                  and ROLLBACK_VALUE == meta.get("rollback_env"))
            buf4 = io.StringIO()
            with contextlib.redirect_stdout(buf4):
                rc_st = main(["status"])
            st = json.loads(buf4.getvalue())
            check("cli.status", rc_st == 0 and st.get("ok") is True)
            buf5 = io.StringIO()
            with contextlib.redirect_stdout(buf5):
                rc_cas = main(["cascade", "--db", str(db), "--queue-root", str(qroot),
                               "--mesh", str(mesh)])
            cas_cli = json.loads(buf5.getvalue())
            check("cli.cascade_json",
                  rc_cas == 0 and cas_cli.get("impacted_count") == len(expected_ids),
                  cas_cli.get("impacted_count"))
            buf6 = io.StringIO()
            with contextlib.redirect_stdout(buf6):
                rc_b = main(["cache-bench", "--scripts-dir", str(bdir), "--sample", "3",
                             "--rounds", "2", "--min-size", "1", "--max-size", "100000"])
            b_cli = json.loads(buf6.getvalue())
            check("cli.cache_bench_json",
                  rc_b == 0 and b_cli.get("ok") is True and b_cli["hits"] == 3
                  and b_cli["misses"] == 3)
            # cache-parse + JSON 파일
            cp = td / "cache" / "single.json"
            cp_res1 = cache_parse_single(f4, cache_path=cp)
            cp_res2 = cache_parse_single(f4, cache_path=cp)
            check("cache.single_persist_roundtrip",
                  cp_res1.get("hit") is False and cp_res2.get("hit") is True
                  and cp_res2.get("result") == cp_res1.get("result"))

            # stdlib only / 네트워크 문자열 0 (자기 자신 소스 검사)
            src = Path(__file__).read_text(encoding="utf-8")
            tree = ast.parse(src)
            mods: Set[str] = set()
            for n in ast.walk(tree):
                if isinstance(n, ast.Import):
                    mods.update(a.name.split(".")[0] for a in n.names)
                elif isinstance(n, ast.ImportFrom) and n.module:
                    mods.add(n.module.split(".")[0])
            allowed = {"__future__", "argparse", "ast", "collections", "contextlib",
                       "datetime", "hashlib", "io", "json", "os", "re", "sqlite3",
                       "sys", "tempfile", "time", "urllib", "pathlib", "typing"}
            check("safety.stdlib_only", mods <= allowed, sorted(mods - allowed))
            check("safety.no_network_urls",
                  ("ht" + "tp://") not in src and ("ht" + "tps://") not in src)
    except Exception as exc:  # noqa: BLE001
        check("selftest.no_exception", False, repr(exc))
    finally:
        if old_env is None:
            os.environ.pop(ROLLBACK_ENV, None)
        else:
            os.environ[ROLLBACK_ENV] = old_env

    passed = sum(1 for r in results if r["ok"])
    total = len(results)
    return {
        "ok": passed == total,
        "schema": "cancel_prop_cache_selftest.v1",
        "version": VERSION,
        "passed": passed,
        "total": total,
        "failed": total - passed,
        "errors": errors,
        "cases": results,
        "generated_at": now_iso(),
    }


# ───────────────────────────── main ─────────────────────────────

USAGE = __doc__

KNOWN_COMMANDS = {
    "cascade", "cancel-cascade", "cache-bench", "bench", "cache-parse",
    "status", "selftest", "--selftest", "meta", "--meta",
}


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(USAGE)
        return 0
    cmd = argv[0]
    if cmd in ("--meta", "meta"):
        _emit(meta_payload())
        return 0
    if cmd in ("--selftest", "selftest"):
        rep = run_selftest()
        _emit(rep)
        return 0 if rep["ok"] else 1
    if cmd not in KNOWN_COMMANDS:
        sys.stderr.write(f"알 수 없는 명령: {cmd}\n\n{USAGE}\n")
        return 2

    if is_rolled_back():
        out_path = None
        rest = argv[1:]
        for i, a in enumerate(rest):
            if a == "--out" and i + 1 < len(rest):
                out_path = rest[i + 1]
        _emit(rollback_payload(cmd), out_path)
        return 0

    try:
        if cmd in ("cascade", "cancel-cascade"):
            ap = argparse.ArgumentParser(prog="cancel_propagate_and_cache.py cascade")
            ap.add_argument("--db", default=None)
            ap.add_argument("--queue-root", default=None)
            ap.add_argument("--mesh", default=None)
            ap.add_argument("--max-depth", type=int, default=64)
            ap.add_argument("--out", default=None)
            args = ap.parse_args(argv[1:])
            db = Path(os.path.expanduser(args.db)) if args.db else default_db_path()
            mesh_arg: Any = args.mesh if args.mesh is not None else None
            res = find_cancel_cascade(db, queue_root=args.queue_root, mesh_path=mesh_arg,
                                      max_depth=args.max_depth)
            _emit(res, args.out)
            return 0 if res.get("ok") else 1

        if cmd in ("cache-bench", "bench"):
            ap = argparse.ArgumentParser(prog="cancel_propagate_and_cache.py cache-bench")
            ap.add_argument("--scripts-dir", default=None)
            ap.add_argument("--sample", type=int, default=20)
            ap.add_argument("--rounds", type=int, default=10)
            ap.add_argument("--min-size", type=int, default=2000)
            ap.add_argument("--max-size", type=int, default=60000)
            ap.add_argument("--cache-file", default=None)
            ap.add_argument("--out", default=None)
            args = ap.parse_args(argv[1:])
            res = benchmark_artifact_cache(
                scripts_dir=args.scripts_dir, sample=args.sample, rounds=args.rounds,
                cache_path=args.cache_file, min_size=args.min_size, max_size=args.max_size)
            _emit(res, args.out)
            return 0 if res.get("ok") else 1

        if cmd == "cache-parse":
            ap = argparse.ArgumentParser(prog="cancel_propagate_and_cache.py cache-parse")
            ap.add_argument("file")
            ap.add_argument("--cache-file", default=None)
            ap.add_argument("--extra", default=CACHE_EXTRA_DEFAULT)
            ap.add_argument("--out", default=None)
            args = ap.parse_args(argv[1:])
            res = cache_parse_single(args.file, cache_path=args.cache_file, extra=args.extra)
            _emit(res, args.out)
            return 0

        if cmd == "status":
            _emit(status_payload())
            return 0

        sys.stderr.write(f"처리할 수 없는 명령: {cmd}\n")
        return 2
    except Exception as exc:  # noqa: BLE001
        _emit({"ok": False, "command": cmd, "error": str(exc), "generated_at": now_iso()})
        return 1


if __name__ == "__main__":
    sys.exit(main())
