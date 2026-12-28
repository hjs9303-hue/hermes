#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
bottleneck_relay_kit.py — 0원 3종 묶음: 병목 해제 우선권 · 작업 이어달리기 · 준비물 꾸러미.

  11번 병목 해제 우선권 : queue.db(읽기 전용)의 활성 티켓(대기·진행중)과
                           depends_on(티켓 머리말 + dependency_mesh)로 후속 의존 수
                           (unblocks_count) 를 세어 우선순위 점수를 돌려준다.
  12번 작업 이어달리기   : 체크포인트 JSON(진행 지점·건드린 파일·검증 상태·input_sha)을
                           저장/검증한다. 한도 소진 뒤 다음 AI가 마지막 지점부터 이어받고,
                           입력·건드린 파일의 SHA가 달라졌으면 경고와 함께 재확인을 요구한다.
  29번 준비물 꾸러미     : 티켓 ID/대상 파일 기준으로 기존
                           library_catalog_v1.json + regression_cases.json + dependency_mesh.json
                           에서 필요한 코드·시험·롤백 env·관련 지도를 한 번에 묶는다.

안전 규칙
  · 순수 Python 3 stdlib · 네트워크 0 · delete=0 · 새 데몬/타이머/DB 0
  · queue.db 는 `mode=ro` URI + PRAGMA query_only=ON 으로만 열고 절대 쓰지 않는다.
  · 결과 파일은 --out 을 준 경우에만 atomic_write_json(os.replace) 으로 새로 쓴다.

4 Mandatory Patch Fields:
  target_path:      ~/.hermes/scripts/bottleneck_relay_kit.py (신규)
  base_sha256:      [미확인 — 신규 파일]
  rollback_env:     BOTTLENECK_RELAY_KIT_V1=0
  verification_cmd: python3 -m py_compile ~/.hermes/scripts/bottleneck_relay_kit.py && python3 ~/.hermes/scripts/bottleneck_relay_kit.py --selftest

CLI
  python3 bottleneck_relay_kit.py score [--top 5] [--unblock-weight 10] [--out x.json]
  python3 bottleneck_relay_kit.py prep --ticket-id <ID> [--target-file <이름>] [--out x.json]
  python3 bottleneck_relay_kit.py checkpoint --action save --path cp.json --task-id <ID> \
        --resume-step "3/7 검증" --touched-files '["a.py"]' --verify-status pass --input <티켓.md>
  python3 bottleneck_relay_kit.py checkpoint --action load --path cp.json
  python3 bottleneck_relay_kit.py status
  python3 bottleneck_relay_kit.py --selftest
  python3 bottleneck_relay_kit.py --meta
  BOTTLENECK_RELAY_KIT_V1=0 python3 bottleneck_relay_kit.py score   # 롤백(스킵 JSON, rc=0)
  RELAY_STRICT_SHA_LEASE_V1=0 python3 bottleneck_relay_kit.py ...   # 261228 보강 1초 롤백(64자 SHA·lease·target-sha 대조 해제)
"""

from __future__ import annotations

import argparse
import collections
import datetime
import fcntl
import hashlib
import json
import os
import re
import sqlite3
import sys
import tempfile
import urllib.parse
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

VERSION = "1.0.0"
SCHEMA = "bottleneck_relay_kit.v1"
ROLLBACK_ENV = "BOTTLENECK_RELAY_KIT_V1"
ROLLBACK_VALUE = f"{ROLLBACK_ENV}=0"
ROLLBACK_PATTERN = re.compile(r"^[A-Z0-9_]+=0$")
STRICT_SHA_LEASE_ENV = "RELAY_STRICT_SHA_LEASE_V1"
HEX_SHA_RE_LEGACY = re.compile(r"^[0-9a-fA-F]{8,128}$")
HEX_SHA_RE = re.compile(r"^[0-9a-fA-F]{64}$")  # 261228: 전체 SHA-256만 허용(8자 짧은 SHA 차단)
TID_RE = re.compile(r"\d{6}-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*")
MAX_HASH_BYTES = 50 * 1024 * 1024  # 50MB 초과 파일은 해시하지 않고 None
VERIFY_STATUSES = ("pass", "fail", "pending", "partial", "blocked")
PLACEHOLDER_FILES = ("auto", "placeholder", "tbd", "none", "null", "-", "?", "미정", "없음")

PATCH_META: Dict[str, str] = {
    "module": "bottleneck_relay_kit.py",
    "version": VERSION,
    "target_path": "~/.hermes/scripts/bottleneck_relay_kit.py (신규)",
    "base_sha256": "[미확인 — 신규 파일]",
    "rollback_env": ROLLBACK_VALUE,
    "verification_cmd": (
        "python3 -m py_compile ~/.hermes/scripts/bottleneck_relay_kit.py && "
        "python3 ~/.hermes/scripts/bottleneck_relay_kit.py --selftest"
    ),
    "safety": "pure stdlib · delete=0 · network=0 · queue.db mode=ro query_only",
}

KST = datetime.timezone(datetime.timedelta(hours=9))


# ────────────────────────────── 공통 도우미 ──────────────────────────────

def is_rolled_back() -> bool:
    return os.environ.get(ROLLBACK_ENV, "1").strip().lower() in ("0", "false", "off", "no")


def is_strict_sha_lease_enabled() -> bool:
    """261228 보강(64자 SHA·임대 lease·target-sha 실해시 대조). 기본 켜짐, =0이면 1초 롤백."""
    return os.environ.get(STRICT_SHA_LEASE_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


def hex_sha_pattern() -> "re.Pattern[str]":
    return HEX_SHA_RE if is_strict_sha_lease_enabled() else HEX_SHA_RE_LEGACY


def parse_lease_until(raw: Any) -> Optional[datetime.datetime]:
    """lease_until(ISO-8601·'YYYY-MM-DD HH:MM'·'YYYY-MM-DD'·epoch 초) → aware datetime. 빈값/0/해석불가 → None."""
    if raw is None:
        return None
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        f = float(raw)
        if f <= 0:
            return None
        return datetime.datetime.fromtimestamp(f / 1000.0 if f > 1e12 else f, datetime.timezone.utc)
    s = str(raw).strip().strip('"').strip("'")
    if not s or s.lower() in ("0", "none", "null"):
        return None
    try:
        f = float(s)
    except ValueError:
        f = None
    if f is not None:
        if f <= 0:
            return None
        return datetime.datetime.fromtimestamp(f / 1000.0 if f > 1e12 else f, datetime.timezone.utc)
    s2 = s.replace("Z", "+00:00")
    if len(s2) == 10:
        s2 = s2 + "T00:00:00"
    elif len(s2) >= 16 and s2[10] == " ":
        s2 = s2[:10] + "T" + s2[11:]
    try:
        d = datetime.datetime.fromisoformat(s2)
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=KST)
    return d


def lease_is_active(raw: Any, now: Optional[datetime.datetime] = None) -> bool:
    """임대 만료 시각이 지금보다 미래일 때만 True. 빈 임대/만료 임대는 False."""
    d = parse_lease_until(raw)
    if d is None:
        return False
    return d > (now or datetime.datetime.now(datetime.timezone.utc))


def utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def kst_now_iso() -> str:
    return datetime.datetime.now(KST).replace(microsecond=0).isoformat()


def default_state_dir() -> Path:
    env = os.environ.get("BOTTLENECK_RELAY_STATE_DIR") or os.environ.get("HERMES_STATE_DIR")
    if env:
        return Path(os.path.expanduser(env))
    return Path.home() / ".hermes" / "state"


def default_queue_root() -> Path:
    env = os.environ.get("HERMES_QUEUE_ROOT")
    if env:
        return Path(os.path.expanduser(env))
    return Path.home() / ".hermes" / "local_queue" / "백로그_큐"


def sha256_canonical(obj: Any) -> str:
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Any) -> Optional[str]:
    """파일 SHA-256. 없음/디렉터리/50MB 초과/읽기 실패면 None (예외 삼키지 않고 None 반환)."""
    try:
        p = Path(os.path.expanduser(str(path)))
        if not p.is_file():
            return None
        if p.stat().st_size > MAX_HASH_BYTES:
            return None
        h = hashlib.sha256()
        with open(p, "rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def atomic_write_json(path: Any, payload: Any) -> None:
    """flock + 임시파일 fsync + os.replace. 부모 폴더가 없으면 만든다."""
    path = Path(path)
    parent = path.parent
    parent.mkdir(parents=True, exist_ok=True)
    lock_path = parent / f".{path.name}.lock"
    data = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    with open(lock_path, "a+", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        tmp_path: Optional[Path] = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb", dir=str(parent), prefix=f".{path.name}.tmp.", delete=False
            ) as tmp_fh:
                tmp_path = Path(tmp_fh.name)
                tmp_fh.write(data)
                tmp_fh.flush()
                os.fsync(tmp_fh.fileno())
            os.replace(str(tmp_path), str(path))
            tmp_path = None
        finally:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
            if tmp_path is not None and tmp_path.exists():
                os.replace(str(tmp_path), str(parent / f".{path.name}.aborted"))


def _read_json_file(path: Any, warnings: Optional[List[Dict[str, str]]] = None, label: str = "") -> Any:
    p = Path(os.path.expanduser(str(path)))
    if not p.is_file():
        if warnings is not None:
            warnings.append({"code": f"{label or p.name}_missing", "message": f"파일 없음: {p}"})
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        if warnings is not None:
            warnings.append({"code": f"{label or p.name}_unreadable", "message": f"읽기 실패: {exc}"})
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


def parse_listish(raw: Any) -> List[str]:
    """JSON 리스트 문자열 또는 쉼표·줄바꿈 목록을 리스트로."""
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        return [str(x).strip() for x in raw if str(x).strip()]
    s = str(raw).strip()
    if not s:
        return []
    if s.startswith("["):
        try:
            v = json.loads(s)
            if isinstance(v, list):
                return [str(x).strip().strip("\"'") for x in v if str(x).strip()]
        except Exception:  # noqa: BLE001
            pass
    out: List[str] = []
    for tok in re.split(r"[,\n;]+", s):
        tok = tok.strip().strip("[]\"'")
        if tok:
            out.append(tok)
    return out


def parse_file_targets(raw: Any) -> List[str]:
    out: List[str] = []
    for tok in re.split(r"[,\n]+", str(raw or "")):
        t = tok.strip().strip("\"'").strip("[]")
        if not t:
            continue
        if t.lower() in PLACEHOLDER_FILES:
            continue
        if t not in out:
            out.append(t)
    return out


# ────────────────────────── 11번: 병목 해제 우선권 ──────────────────────────

_PRIORITY_BASE = {"P0": 5, "0": 5, "P1": 4, "1": 4, "P2": 3, "2": 3, "P3": 2, "3": 2}


def priority_base(value: Any) -> int:
    """queue.db priority 칸(P0/P1/0/1/2/3…)을 작은 정수 기본점으로. 0 이 가장 급함."""
    s = str(value if value is not None else "").strip().upper()
    if s in _PRIORITY_BASE:
        return _PRIORITY_BASE[s]
    if s.isdigit():
        return 1
    return 1


def score_bottlenecks(
    tickets: List[Dict[str, Any]],
    block_edges: Dict[str, List[str]],
    unblock_weight: int = 10,
) -> Dict[str, Any]:
    """티켓별 '이 1건이 끝나면 풀리는 후속 수'(전이 포함·순환 안전)를 세어 점수를 낸다.

    block_edges: {막는 티켓 id: [그 티켓 때문에 막힌 하위 티켓 id, ...]}
    priority_score = base_priority + unblock_count * unblock_weight
    """
    if not isinstance(tickets, list) or not isinstance(block_edges, dict):
        raise ValueError("tickets must be list and block_edges must be dict")
    if isinstance(unblock_weight, bool) or not isinstance(unblock_weight, int):
        raise ValueError("unblock_weight must be int")

    def transitive_unblock(start: str) -> Tuple[int, List[str]]:
        visited: Set[str] = {start}
        downstream: List[str] = []
        queue: collections.deque[str] = collections.deque([start])
        while queue:
            cur = queue.popleft()
            for nxt in sorted(block_edges.get(cur, []) or []):
                if not isinstance(nxt, str):
                    raise ValueError(f"invalid downstream id under {cur!r}")
                if nxt not in visited:
                    visited.add(nxt)
                    downstream.append(nxt)
                    queue.append(nxt)
        return len(downstream), downstream

    known_ids: Set[str] = set()
    for t in tickets:
        if not isinstance(t, dict) or not t.get("id"):
            raise ValueError("each ticket must be a dict with non-empty 'id'")
        known_ids.add(str(t["id"]))

    ranked: List[Dict[str, Any]] = []
    for t in tickets:
        tid = str(t["id"])
        if "base_priority" in t and t.get("base_priority") is not None:
            if isinstance(t["base_priority"], bool):
                raise ValueError(f"bool base_priority rejected for {tid}")
            base = int(t["base_priority"])
        else:
            base = priority_base(t.get("priority"))
        unblock_count, downstream = transitive_unblock(tid)
        direct = sorted(x for x in (block_edges.get(tid, []) or []) if isinstance(x, str) and x in known_ids)
        score = base + unblock_count * unblock_weight
        rec: Dict[str, Any] = {
            "id": tid,
            "title": t.get("title", ""),
            "base_priority": base,
            "unblock_count": unblock_count,
            "direct_unblocks_count": len(direct),
            "direct_dependents": direct,
            "downstream_tickets": downstream,
            "priority_score": score,
        }
        for extra in ("folder", "status", "priority", "ready", "claimed", "claim_state", "lease_active", "lease_until"):
            if extra in t:
                rec[extra] = t[extra]
        rec["_folder_rank"] = {"대기": 0, "진행중": 1}.get(str(t.get("folder", "")), 0)
        ranked.append(rec)

    ranked.sort(key=lambda x: (-x["priority_score"], -x["unblock_count"], x["_folder_rank"], x["id"]))
    for rec in ranked:
        rec.pop("_folder_rank", None)
    return {
        "ok": True,
        "ranked_tickets": ranked,
        "top_ticket_id": ranked[0]["id"] if ranked else None,
    }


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


def load_active_tickets(db_path: Any) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """queue.db 에서 활성 티켓(대기·진행중)만 읽는다. 쓰기 0."""
    p = Path(os.path.expanduser(str(db_path)))
    st = p.stat()
    strict_lease = is_strict_sha_lease_enabled()
    con = _connect_ro(p)
    try:
        if strict_lease:
            try:
                rows = con.execute(
                    "SELECT id, folder, status, priority, title, filename, owner, claimed_by, lease_until "
                    "FROM tickets WHERE folder IN ('대기','진행중') ORDER BY id"
                ).fetchall()
            except sqlite3.OperationalError:
                rows = con.execute(
                    "SELECT id, folder, status, priority, title, filename, owner, claimed_by "
                    "FROM tickets WHERE folder IN ('대기','진행중') ORDER BY id"
                ).fetchall()
        else:
            rows = con.execute(
                "SELECT id, folder, status, priority, title, filename, owner, claimed_by "
                "FROM tickets WHERE folder IN ('대기','진행중') ORDER BY id"
            ).fetchall()
    finally:
        con.close()
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    tickets: List[Dict[str, Any]] = []
    for r in rows:
        rec: Dict[str, Any] = {
            "id": str(r["id"]),
            "folder": r["folder"] or "",
            "status": r["status"] or "",
            "priority": r["priority"] if r["priority"] is not None else "",
            "title": r["title"] or "",
            "filename": r["filename"] or "",
            "owner": r["owner"] or "",
            "claimed_by": r["claimed_by"] or "",
        }
        if strict_lease:
            row_keys = set(r.keys())
            lease_raw = r["lease_until"] if ("lease_until" in row_keys and r["lease_until"] is not None) else ""
            lease_raw = str(lease_raw)
            lease_dt = parse_lease_until(lease_raw)
            lease_active = bool(lease_dt is not None and lease_dt > now_utc)
            has_claim = bool(str(rec["claimed_by"]).strip())
            rec["lease_until"] = lease_raw
            rec["lease_active"] = lease_active
            rec["claimed"] = bool(has_claim and lease_active)
            if has_claim and lease_active:
                rec["claim_state"] = "claimed"
            elif has_claim and lease_dt is not None:
                rec["claim_state"] = "lease_expired"
            elif has_claim:
                rec["claim_state"] = "lease_missing"
            else:
                rec["claim_state"] = "unclaimed"
        tickets.append(rec)
    snapshot = {
        "db_path": str(p.resolve()),
        "db_bytes": int(st.st_size),
        "db_mtime": int(st.st_mtime),
        "active_tickets": len(tickets),
        "readonly": True,
    }
    return tickets, snapshot


def _find_ticket_file_by_row(queue_root: Path, tid: str, filename: str) -> Optional[Path]:
    if filename:
        cand = queue_root / filename
        if cand.is_file():
            return cand
    # fallback: 활성 폴더만 얇게 탐색
    for folder in ("진행중", "대기"):
        base = queue_root / folder
        if base.is_dir():
            hits = sorted(base.glob(f"**/*{tid}*.md"))
            if hits:
                return hits[0]
    return None


def collect_dependencies(
    tickets: List[Dict[str, Any]],
    queue_root: Path,
    mesh: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, List[str]], Dict[str, Any]]:
    """활성 티켓 머리말의 depends_on(+ blocked_reason 선행)과 dependency_mesh 를 합쳐
    block_edges {막는 쪽: [막힌 쪽]} 를 만든다. 활성 티켓끼리의 엣지만 센다."""
    active_ids: Set[str] = {t["id"] for t in tickets}
    mesh_tickets: Dict[str, Any] = {}
    if isinstance(mesh, dict) and isinstance(mesh.get("tickets"), dict):
        mesh_tickets = mesh["tickets"]
    edges: Dict[str, Set[str]] = collections.defaultdict(set)
    diag: Dict[str, Any] = {
        "edge_count": 0,
        "from_frontmatter": 0,
        "from_blocked_reason": 0,
        "from_mesh": 0,
        "inactive_dep_ignored": 0,
        "missing_ticket_files": 0,
        "tickets_with_depends_on": 0,
    }
    for t in tickets:
        tid = t["id"]
        deps: Set[str] = set()
        path = _find_ticket_file_by_row(queue_root, tid, t.get("filename", ""))
        fm: Dict[str, str] = {}
        if path is not None:
            try:
                fm = parse_frontmatter(path.read_text(encoding="utf-8", errors="ignore")[:30000])
            except OSError:
                fm = {}
        else:
            diag["missing_ticket_files"] += 1
        t["ticket_path"] = str(path) if path else ""
        t["depends_on"] = []

        fm_deps: Set[str] = set()
        for tok in parse_dep_tokens(fm.get("depends_on", "")):
            for cand in [tok] + TID_RE.findall(tok):
                if cand == tid:
                    continue
                if cand in active_ids:
                    fm_deps.add(cand)
                elif TID_RE.fullmatch(cand):
                    diag["inactive_dep_ignored"] += 1
        for cand in fm_deps:
            deps.add(cand)
            diag["from_frontmatter"] += 1

        br = fm.get("blocked_reason", "")
        if "선행" in br:
            for cand in TID_RE.findall(br):
                if cand != tid and cand in active_ids:
                    deps.add(cand)
                    diag["from_blocked_reason"] += 1

        md = mesh_tickets.get(tid, {}) if isinstance(mesh_tickets, dict) else {}
        if isinstance(md, dict):
            for cand in list(md.get("depends_on_resolved") or []) + list(md.get("depends_on") or []):
                if isinstance(cand, str) and cand != tid and cand in active_ids:
                    if cand not in deps:
                        deps.add(cand)
                        diag["from_mesh"] += 1

        t["depends_on"] = sorted(deps)
        if deps:
            diag["tickets_with_depends_on"] += 1
        for d in deps:
            edges[d].add(tid)

    block_edges = {k: sorted(v) for k, v in sorted(edges.items()) if v}
    diag["edge_count"] = sum(len(v) for v in block_edges.values())
    return block_edges, diag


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
    out = []
    for tok in re.split(r"[,\s;]+", raw):
        tok = tok.strip().strip("[]\"'")
        if tok and tok.lower() not in ("none", "null"):
            out.append(tok)
    return out


def score_from_n100(
    db_path: Any = None,
    queue_root: Any = None,
    mesh_path: Any = None,
    top_n: int = 5,
    unblock_weight: int = 10,
) -> Dict[str, Any]:
    """N100 정본(queue.db 읽기 전용 + dependency_mesh.json)에서 실제 병목 순위를 계산한다."""
    state_dir = default_state_dir()
    db_path = Path(os.path.expanduser(str(db_path))) if db_path else state_dir / "queue.db"
    queue_root = Path(os.path.expanduser(str(queue_root))) if queue_root else default_queue_root()
    mesh_path = Path(os.path.expanduser(str(mesh_path))) if mesh_path else state_dir / "dependency_mesh.json"
    if isinstance(top_n, bool) or not isinstance(top_n, int) or top_n < 1:
        raise ValueError("top_n must be a positive int")
    if isinstance(unblock_weight, bool) or not isinstance(unblock_weight, int):
        raise ValueError("unblock_weight must be int")

    warnings: List[Dict[str, str]] = []
    tickets, snapshot = load_active_tickets(db_path)
    mesh = _read_json_file(mesh_path, warnings, "dependency_mesh")
    block_edges, diag = collect_dependencies(tickets, queue_root, mesh if isinstance(mesh, dict) else None)

    scored = score_bottlenecks(tickets, block_edges, unblock_weight)
    ranked = scored["ranked_tickets"]
    # 활성 티켓 정보(폴더·우선순위·의존 목록)를 결과에 붙인다
    by_id = {t["id"]: t for t in tickets}
    for rec in ranked:
        t = by_id.get(rec["id"], {})
        rec["depends_on"] = t.get("depends_on", [])
        rec["ticket_path"] = t.get("ticket_path", "")

    top_tickets = ranked[:top_n]
    top_waiting = [r for r in ranked if r.get("folder") == "대기"][:top_n]
    return {
        "ok": True,
        "schema": SCHEMA,
        "module": "bottleneck_relay_kit.py",
        "version": VERSION,
        "generated_at": utc_now_iso(),
        "generated_at_kst": kst_now_iso(),
        "sources": {
            "queue_db": str(db_path),
            "dependency_mesh": str(mesh_path),
            "queue_root": str(queue_root),
            "queue_db_readonly": True,
        },
        "snapshot": snapshot,
        "diag": diag,
        "unblock_weight": unblock_weight,
        "top_n": top_n,
        "formula": "priority_score = base_priority(P0=5·P1=4·P2=3·P3=2·기타=1) + unblock_count × unblock_weight",
        "top_ticket_id": scored["top_ticket_id"],
        "top_tickets": top_tickets,
        "top_waiting_tickets": top_waiting,
        "tickets_with_unblocks": sum(1 for r in ranked if r["unblock_count"] > 0),
        "ranked_tickets": ranked,
        "warnings": warnings,
        "rollback_env": ROLLBACK_VALUE,
    }


# ────────────────────────── 12번: 작업 이어달리기 ──────────────────────────

def compute_input_sha(input_paths: Iterable[Any]) -> Tuple[Optional[str], List[Dict[str, Any]]]:
    """입력 파일 목록의 SHA. 1개면 파일 SHA 그대로, 여러 개면 [{path,sha256}]의 canonical SHA."""
    entries: List[Dict[str, Any]] = []
    for p in input_paths or []:
        pp = os.path.abspath(os.path.expanduser(str(p)))
        entries.append({"path": pp, "sha256": sha256_file(pp)})
    if not entries:
        return None, entries
    if len(entries) == 1:
        return entries[0]["sha256"], entries
    if any(e["sha256"] is None for e in entries):
        return None, entries
    return sha256_canonical(entries), entries


def _normalize_touched_files(items: Iterable[Any]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    for item in items or []:
        if isinstance(item, dict):
            raw = str(item.get("path", "")).strip()
        else:
            raw = str(item).strip()
        if not raw:
            continue
        p = Path(os.path.abspath(os.path.expanduser(raw)))
        key = str(p)
        if key in seen:
            continue
        seen.add(key)
        exists = p.is_file()
        out.append({
            "path": key,
            "exists": bool(exists),
            "sha256": sha256_file(p) if exists else None,
            "bytes": int(p.stat().st_size) if exists else None,
        })
    return out


def save_checkpoint(
    path: Any,
    task_id: str,
    resume_step: str,
    touched_files: Optional[Iterable[Any]] = None,
    verify_status: str = "pending",
    input_sha: Optional[str] = None,
    input_paths: Optional[Iterable[Any]] = None,
    owner_ai: str = "unknown",
    rollback_env: str = ROLLBACK_VALUE,
    verify_cmd: str = "",
    notes: str = "",
    next_step: str = "",
) -> Dict[str, Any]:
    """이어달리기 체크포인트 저장. 진행 지점·건드린 파일·검증 상태·input_sha 를 봉투로 묶는다."""
    if not isinstance(task_id, str) or not task_id.strip():
        raise ValueError("task_id must be a non-empty string")
    if not isinstance(resume_step, str) or not resume_step.strip():
        raise ValueError("resume_step must be a non-empty string")
    vs = str(verify_status or "").strip().lower()
    if vs not in VERIFY_STATUSES:
        raise ValueError(f"verify_status must be one of {VERIFY_STATUSES}: {verify_status!r}")
    if not isinstance(rollback_env, str) or not ROLLBACK_PATTERN.match(rollback_env.strip()):
        raise ValueError(f"invalid rollback_env: {rollback_env!r}")

    input_list = [str(os.path.abspath(os.path.expanduser(str(p)))) for p in (input_paths or []) if str(p).strip()]
    computed_sha = None
    if input_list:
        computed_sha, input_entries = compute_input_sha(input_list)
    else:
        input_entries = []
    if input_sha is not None and str(input_sha).strip():
        cand = str(input_sha).strip().lower()
        if not hex_sha_pattern().match(cand):
            raise ValueError(f"invalid input_sha: {input_sha!r} (RELAY_STRICT_SHA_LEASE_V1=1 → 64자 SHA-256 필요)")
        if computed_sha is not None and cand != computed_sha:
            raise ValueError("input_sha does not match the SHA of input_paths")
        final_sha = cand
    else:
        if computed_sha is None:
            raise ValueError("input_sha required (provide input_paths (existing files) or input_sha)")
        final_sha = computed_sha

    body: Dict[str, Any] = {
        "schema_version": "1.0",
        "kit": "bottleneck_relay_kit",
        "task_id": task_id.strip(),
        "resume_step": resume_step.strip(),
        "next_step": str(next_step or "").strip(),
        "touched_files": _normalize_touched_files(touched_files or []),
        "verification": {
            "status": vs,
            "verify_cmd": str(verify_cmd or "").strip(),
            "notes": str(notes or "").strip(),
            "recorded_at": utc_now_iso(),
        },
        "input_sha": final_sha,
        "input_paths": [e["path"] for e in input_entries],
        "owner_ai": (owner_ai.strip() if isinstance(owner_ai, str) and owner_ai.strip() else "unknown"),
        "rollback_env": rollback_env.strip(),
        "saved_at": utc_now_iso(),
    }
    envelope = dict(body)
    envelope["envelope_sha256"] = sha256_canonical(body)
    atomic_write_json(Path(path), envelope)
    return envelope


def load_checkpoint(
    path: Any,
    recheck: bool = True,
    input_paths_override: Optional[Iterable[Any]] = None,
) -> Dict[str, Any]:
    """체크포인트 봉투 검증 + 현재 입력/건드린 파일 SHA 재대조.

    봉투 자체가 깨졌으면 ValueError. 입력·건드린 파일이 달라졌으면
    _verify.warnings 에 input_sha_mismatch / touched_file_changed 등을 담고
    safe_to_relay=False 로 돌려준다(경고 — 예외로 막지 않음).
    """
    p = Path(os.path.expanduser(str(path)))
    envelope = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(envelope, dict):
        raise ValueError("checkpoint envelope must be a dict")
    recorded_sha = envelope.get("envelope_sha256")
    if not recorded_sha:
        raise ValueError("checkpoint missing envelope_sha256")
    body = {k: v for k, v in envelope.items() if k != "envelope_sha256"}
    actual_sha = sha256_canonical(body)
    if recorded_sha != actual_sha:
        raise ValueError("checkpoint integrity mismatch (envelope_sha256)")

    out = dict(envelope)
    if not recheck:
        return out

    warnings: List[Dict[str, Any]] = []
    stored_sha = str(envelope.get("input_sha") or "")
    override = list(input_paths_override or [])
    check_paths = override if override else list(envelope.get("input_paths") or [])
    input_match: Optional[bool] = None
    current_input_sha: Optional[str] = None
    if check_paths:
        current_input_sha, entries = compute_input_sha(check_paths)
        if current_input_sha is None:
            missing = [e["path"] for e in entries if e["sha256"] is None]
            warnings.append({
                "code": "input_missing",
                "message": "입력 파일을 찾을 수 없거나 해시할 수 없음 — 이어받기 전 원본을 확인하세요.",
                "paths": missing,
            })
            input_match = False
        else:
            input_match = (current_input_sha == stored_sha)
            if not input_match:
                warnings.append({
                    "code": "input_sha_mismatch",
                    "message": "입력 SHA가 저장 시점과 다름 — 티켓·명세가 바뀌었으니 이어받기 전에 재확인하세요.",
                    "stored_input_sha": stored_sha,
                    "current_input_sha": current_input_sha,
                })
    # explicit input_sha only (no paths): can't recheck
    touched_report: List[Dict[str, Any]] = []
    for tf in envelope.get("touched_files") or []:
        if not isinstance(tf, dict):
            continue
        tp = str(tf.get("path", ""))
        rec_sha = tf.get("sha256")
        cur_sha = sha256_file(tp)
        if rec_sha is None:
            match = cur_sha is None
        else:
            match = (cur_sha == rec_sha)
        touched_report.append({"path": tp, "match": bool(match), "recorded_sha256": rec_sha, "current_sha256": cur_sha})
        if not match:
            if cur_sha is None:
                warnings.append({
                    "code": "touched_file_missing",
                    "message": "건드린 파일이 사라졌음 — 이어받기 전 상태를 확인하세요.",
                    "path": tp,
                })
            else:
                warnings.append({
                    "code": "touched_file_changed",
                    "message": "건드린 파일이 체크포인트 이후 바뀜 — 덮어쓰지 말고 변경분을 확인하세요.",
                    "path": tp,
                    "recorded_sha256": rec_sha,
                    "current_sha256": cur_sha,
                })

    blocking_codes = {"input_sha_mismatch", "input_missing", "touched_file_changed", "touched_file_missing"}
    out["_verify"] = {
        "envelope_ok": True,
        "input_sha_match": input_match,
        "stored_input_sha": stored_sha,
        "current_input_sha": current_input_sha,
        "touched_files": touched_report,
        "warnings": warnings,
        "warning_codes": [w["code"] for w in warnings],
        "safe_to_relay": not any(w["code"] in blocking_codes for w in warnings),
        "checked_at": utc_now_iso(),
    }
    return out


# ────────────────────────── 29번: 준비물 꾸러미 ──────────────────────────

def _find_ticket_path(queue_root: Path, ticket_id: str, db_path: Optional[Path] = None) -> Optional[Path]:
    if db_path and Path(db_path).is_file():
        try:
            con = _connect_ro(db_path)
            try:
                row = con.execute("SELECT filename FROM tickets WHERE id = ? LIMIT 1", (ticket_id,)).fetchone()
            finally:
                con.close()
            if row and row["filename"]:
                cand = queue_root / str(row["filename"])
                if cand.is_file():
                    return cand
        except Exception:  # noqa: BLE001
            pass
    for folder in ("진행중", "대기", "보류", "제안함", "완료"):
        base = queue_root / folder
        if not base.is_dir():
            continue
        hits = sorted(base.glob(f"**/*{ticket_id}*.md"))
        if hits:
            return hits[0]
    return None


def _catalog_index(entries: Dict[str, Any]) -> Dict[str, List[Tuple[str, Dict[str, Any]]]]:
    by_name: Dict[str, List[Tuple[str, Dict[str, Any]]]] = collections.defaultdict(list)
    for key, meta in entries.items():
        if not isinstance(meta, dict):
            continue
        name = str(meta.get("name") or os.path.basename(key))
        by_name[name].append((key, meta))
    return by_name


def _lookup_code_file(
    name: str,
    by_name: Dict[str, List[Tuple[str, Dict[str, Any]]]],
    mesh_files: Dict[str, Any],
    hermes_home: Path,
    absolute_hint: Optional[str] = None,
    raw_name: Optional[str] = None,
) -> Dict[str, Any]:
    base = os.path.basename(name.rstrip("/"))
    hits = by_name.get(base, [])
    if hits:
        non_test = [h for h in hits if str(h[1].get("role", "")) != "test"]
        key, meta = (non_test or hits)[0]
        path = Path(hermes_home) / key
        return {
            "name": meta.get("name", base),
            "catalog_key": key,
            "path": str(path),
            "exists": path.is_file(),
            "sha256": sha256_file(path) if path.is_file() else None,
            "domain": meta.get("domain"),
            "map_shelf": meta.get("map_shelf"),
            "role": meta.get("role"),
            "status": meta.get("status"),
            "lines": meta.get("lines"),
            "size_kb": meta.get("size_kb"),
            "in_catalog": True,
            "resolved": True,
        }
    mf = None
    if isinstance(mesh_files, dict):
        if raw_name and isinstance(mesh_files.get(raw_name), dict):
            mf = mesh_files.get(raw_name)
        elif isinstance(mesh_files.get(base), dict):
            mf = mesh_files.get(base)
    if isinstance(mf, dict):
        path_str = str(mf.get("path") or "")
        if not path_str:
            cand = Path(hermes_home) / "scripts" / base
            path_str = str(cand) if cand.is_file() else ""
        pth = Path(path_str) if path_str else None
        exists = bool(pth and pth.is_file())
        return {
            "name": base,
            "catalog_key": None,
            "path": str(pth) if pth else (absolute_hint or ""),
            "exists": exists,
            "sha256": sha256_file(pth) if exists else None,
            "kind": mf.get("kind"),
            "in_catalog": False,
            "active_tickets": list(mf.get("active_tickets") or [])[:8],
            "resolved": bool(mf.get("path") or exists),
        }
    if absolute_hint:
        pth = Path(absolute_hint)
        exists = pth.is_file()
        return {
            "name": base,
            "catalog_key": None,
            "path": str(pth),
            "exists": exists,
            "sha256": sha256_file(pth) if exists else None,
            "in_catalog": False,
            "resolved": bool(exists),
        }
    return {
        "name": base,
        "catalog_key": None,
        "path": "",
        "exists": False,
        "sha256": None,
        "in_catalog": False,
        "resolved": False,
    }


def build_prep_kit(
    ticket_id: Optional[str] = None,
    target_file: Optional[str] = None,
    state_dir: Any = None,
    queue_root: Any = None,
    hermes_home: Any = None,
    target_sha256: Optional[str] = None,
    out_path: Any = None,
    db_path: Any = None,
) -> Dict[str, Any]:
    """티켓 ID/대상 파일 기준 준비물 꾸러미(코드·시험·롤백 env·지도) 조립."""
    tid = str(ticket_id or "").strip()
    if not tid and not str(target_file or "").strip():
        raise ValueError("ticket_id or target_file is required")
    if target_sha256 is not None:
        cand = str(target_sha256).strip()
        if not hex_sha_pattern().match(cand):
            if is_strict_sha_lease_enabled():
                raise ValueError("target_sha256 must be a full 64-char SHA-256 hex string (RELAY_STRICT_SHA_LEASE_V1=1)")
            raise ValueError("target_sha256 must be a hex hash string (len >= 8)")
        target_sha256 = cand.lower()

    state_dir = Path(os.path.expanduser(str(state_dir))) if state_dir else default_state_dir()
    queue_root = Path(os.path.expanduser(str(queue_root))) if queue_root else default_queue_root()
    hermes_home = Path(os.path.expanduser(str(hermes_home))) if hermes_home else state_dir.parent
    db_path = Path(os.path.expanduser(str(db_path))) if db_path else state_dir / "queue.db"

    warnings: List[Dict[str, Any]] = []
    lib = _read_json_file(state_dir / "library_catalog_v1.json", warnings, "library_catalog")
    mesh = _read_json_file(state_dir / "dependency_mesh.json", warnings, "dependency_mesh")
    reg = _read_json_file(state_dir / "regression_cases.json", warnings, "regression_cases")
    lib_entries = lib.get("entries") if isinstance(lib, dict) and isinstance(lib.get("entries"), dict) else {}
    mesh_tickets = mesh.get("tickets") if isinstance(mesh, dict) and isinstance(mesh.get("tickets"), dict) else {}
    mesh_files = mesh.get("files") if isinstance(mesh, dict) and isinstance(mesh.get("files"), dict) else {}
    mesh_maps = mesh.get("maps") if isinstance(mesh, dict) and isinstance(mesh.get("maps"), dict) else {}
    reg_cases = reg.get("cases") if isinstance(reg, dict) and isinstance(reg.get("cases"), list) else []

    # 1) 티켓 머리말/메시 찾기
    ticket_meta: Dict[str, Any] = {}
    ticket_path: Optional[Path] = None
    if tid:
        ticket_path = _find_ticket_path(queue_root, tid, db_path)
        fm: Dict[str, str] = {}
        if ticket_path is not None:
            try:
                fm = parse_frontmatter(ticket_path.read_text(encoding="utf-8", errors="ignore")[:30000])
            except OSError:
                fm = {}
        mt = mesh_tickets.get(tid, {}) if isinstance(mesh_tickets, dict) else {}
        ticket_meta = {
            "id": tid,
            "found": ticket_path is not None,
            "ticket_path": str(ticket_path) if ticket_path else "",
            "title": fm.get("title") or (mt.get("title") if isinstance(mt, dict) else "") or "",
            "folder": fm.get("status") or (mt.get("lane") if isinstance(mt, dict) else "") or "",
            "priority": fm.get("priority", ""),
            "prio": fm.get("prio", ""),
            "project": fm.get("project") or (mt.get("project") if isinstance(mt, dict) else "") or "",
            "verify_cmd": fm.get("verify_cmd", ""),
            "rollback_env": fm.get("rollback_env", ""),
            "target_file": fm.get("target_file", ""),
            "files": fm.get("files", ""),
            "depends_on": fm.get("depends_on", ""),
        }
        if ticket_path is None:
            warnings.append({"code": "ticket_file_missing", "message": f"티켓 파일을 찾지 못함: {tid}"})

    # 2) 대상 파일 목록
    target_paths: List[str] = []
    for src in (
        (target_file or ""),
        ticket_meta.get("target_file", ""),
        ticket_meta.get("files", ""),
    ):
        for tok in parse_file_targets(src):
            if tok not in target_paths:
                target_paths.append(tok)
    if isinstance(mesh_tickets.get(tid), dict):
        mt_files: List[str] = []
        for key in ("files", "body_files"):
            for tok in mesh_tickets[tid].get(key) or []:
                if isinstance(tok, str):
                    mt_files.append(tok)
        for tok in mt_files:
            for piece in parse_file_targets(tok):
                if piece not in target_paths:
                    target_paths.append(piece)

    # 3) 코드 파일 (library_catalog_v1.json + dependency_mesh.json)
    by_name = _catalog_index(lib_entries)
    code_files: List[Dict[str, Any]] = []
    unresolved_targets: List[str] = []
    seen_names: Set[str] = set()
    for raw in target_paths:
        base = os.path.basename(raw.rstrip("/"))
        if not base or base in seen_names:
            continue
        seen_names.add(base)
        item = _lookup_code_file(base, by_name, mesh_files, hermes_home,
                                 absolute_hint=raw if raw.startswith("/") else None, raw_name=raw)
        if item.get("resolved"):
            code_files.append(item)
        else:
            unresolved_targets.append(raw)
        if len(code_files) >= 15:
            break

    # 4) 시험 (regression_cases.json + dependency_mesh test 파일)
    matched_cases: List[Dict[str, Any]] = []
    target_basenames = {os.path.basename(t.rstrip("/")) for t in target_paths if t}
    for c in reg_cases:
        if not isinstance(c, dict):
            continue
        matched_by = ""
        if tid and str(c.get("ticket_id", "")) == tid:
            matched_by = "ticket_id"
        else:
            hay = " ".join(str(c.get(k, "")) for k in ("artifact", "replay", "detail", "guard", "reason"))
            vac = c.get("vaccine") if isinstance(c.get("vaccine"), dict) else {}
            hay += " " + " ".join(str(vac.get(k, "")) for k in ("file", "cause", "cause_key", "hint"))
            if any(b and b in hay for b in target_basenames):
                matched_by = "target_file"
        if not matched_by:
            continue
        vac = c.get("vaccine") if isinstance(c.get("vaccine"), dict) else {}
        matched_cases.append({
            "id": c.get("id"),
            "ticket_id": c.get("ticket_id"),
            "source": c.get("source"),
            "guard": c.get("guard"),
            "layer": c.get("layer"),
            "reason": c.get("reason"),
            "detail": c.get("detail"),
            "verdict": c.get("verdict"),
            "status": c.get("status"),
            "hits": c.get("hits"),
            "replay": c.get("replay") or "",
            "check_cmd": vac.get("check_cmd") or "",
            "rollback": vac.get("rollback") or "",
            "rollback_scope": "regression_vaccine_factory" if vac.get("rollback") else "",
            "matched_by": matched_by,
        })

    test_files: List[Dict[str, Any]] = []
    seen_test: Set[str] = set()
    for fname, mf in mesh_files.items():
        if not isinstance(mf, dict):
            continue
        low = str(fname).lower()
        if not (low.endswith(".py") or low.endswith(".sh")):
            continue
        if not ("test" in low or "selftest" in low or "qa" in low):
            continue
        related = False
        if tid and tid in (mf.get("tickets") or []):
            related = True
        aff = mf.get("affected") or []
        if any(b in aff for b in target_basenames):
            related = True
        if not related or fname in seen_test:
            continue
        seen_test.add(fname)
        pth_str = str(mf.get("path") or "")
        if not pth_str:
            cand = hermes_home / "scripts" / fname
            if cand.is_file():
                pth_str = str(cand)
        pth = Path(pth_str) if pth_str else None
        test_files.append({
            "name": fname,
            "path": str(pth) if pth else "",
            "exists": bool(pth and pth.is_file()),
            "kind": mf.get("kind"),
            "source": "dependency_mesh.files",
        })
        if len(test_files) >= 10:
            break
    # catalog role=test 파일 중 이름이 대상과 겹치면 추가
    for key, meta in lib_entries.items():
        if not isinstance(meta, dict) or str(meta.get("role", "")) != "test":
            continue
        nm = str(meta.get("name") or os.path.basename(key))
        if nm in seen_test:
            continue
        stem = re.sub(r"(?:test|selftest|_qa|qa_)", "", nm.lower()).strip("_. ")
        if any(stem and stem.split(".")[0] in b.lower() for b in target_basenames):
            seen_test.add(nm)
            pth = hermes_home / key
            test_files.append({
                "name": nm, "path": str(pth), "exists": pth.is_file(),
                "kind": meta.get("status"), "source": "library_catalog.role=test",
            })

    # 5) 롤백 env (꾸러미 자체 + 회귀예방주사 + 티켓 머리말)
    rollback_envs: List[Dict[str, Any]] = [{
        "env": ROLLBACK_VALUE,
        "scope": "kit",
        "source": "bottleneck_relay_kit.py",
        "note": "이 꾸러미 도구 자체를 끄는 스위치",
    }]
    seen_env: Set[str] = {ROLLBACK_VALUE}

    def _add_env(env: str, scope: str, source: str, note: str = "") -> None:
        e = str(env or "").strip()
        if not e or e in seen_env:
            return
        seen_env.add(e)
        rollback_envs.append({"env": e, "scope": scope, "source": source, "note": note})

    for c in matched_cases:
        if c.get("rollback"):
            _add_env(c["rollback"], "regression_vaccine_factory", str(c.get("id")),
                     "예방주사 공장 스위치(대상 코드 롤백 아님 — zero_diag_matcher 규칙)")
    if ticket_meta.get("rollback_env"):
        _add_env(ticket_meta["rollback_env"], "ticket_frontmatter", tid, "티켓에 적힌 롤백 스위치")
    if ticket_path is not None:
        try:
            head = ticket_path.read_text(encoding="utf-8", errors="ignore")[:30000]
            fm_block = head[: head.find("\n---", 3)] if head.startswith("---") else ""
            for m in re.findall(r"\b([A-Z][A-Z0-9_]{3,})=0\b", fm_block):
                _add_env(f"{m}=0", "ticket_frontmatter_symbol", tid, "티켓 머리말에 적힌 스위치 표기")
        except OSError:
            pass
        if len(rollback_envs) > 8:
            del rollback_envs[8:]

    # 6) 관련 지도·티켓 (dependency_mesh)
    map_names: List[str] = []
    mt = mesh_tickets.get(tid, {}) if isinstance(mesh_tickets, dict) and tid else {}
    if isinstance(mt, dict):
        for m in mt.get("maps") or []:
            if isinstance(m, str) and m not in map_names:
                map_names.append(m)
    for base in target_basenames:
        mf = mesh_files.get(base)
        if isinstance(mf, dict):
            for m in (mf.get("maps") or [])[:8]:
                if isinstance(m, str) and m not in map_names:
                    map_names.append(m)
    related_maps: List[Dict[str, Any]] = []
    for m in map_names[:10]:
        mm = mesh_maps.get(m) if isinstance(mesh_maps, dict) else None
        if isinstance(mm, dict):
            related_maps.append({
                "name": m,
                "title": mm.get("title", ""),
                "files_count": len(mm.get("files") or []),
                "tickets_count": len(mm.get("tickets") or []),
            })
        else:
            related_maps.append({"name": m, "title": "", "files_count": None, "tickets_count": None})

    depends_on = []
    if isinstance(mt, dict):
        depends_on = list(mt.get("depends_on_resolved") or mt.get("depends_on") or [])
    if not depends_on and ticket_meta.get("depends_on"):
        depends_on = [t for tok in parse_dep_tokens(ticket_meta["depends_on"]) for t in ([tok] + TID_RE.findall(tok)) if t]

    active_on_files: List[str] = []
    for base in target_basenames:
        mf = mesh_files.get(base)
        if isinstance(mf, dict):
            for t2 in (mf.get("active_tickets") or []):
                if isinstance(t2, str) and t2 not in active_on_files and t2 != tid:
                    active_on_files.append(t2)
    active_on_files = active_on_files[:10]

    # 7) 대상 SHA
    computed_target_sha = None
    target_sha_source = None
    if target_sha256 is not None:
        if is_strict_sha_lease_enabled():
            actual_shas = [cf.get("sha256") for cf in code_files if cf.get("sha256")]
            if not actual_shas:
                raise ValueError("target_sha256 mismatch: 대상 파일의 실제 SHA-256을 확인할 수 없어 거부")
            if target_sha256 not in actual_shas:
                raise ValueError(
                    "target_sha256 mismatch: 지정 SHA가 실제 대상 파일 해시와 다름 "
                    f"(given={target_sha256[:12]}…, actual={[str(s)[:12] + '…' for s in actual_shas]})"
                )
        computed_target_sha = target_sha256
        target_sha_source = "explicit"
    else:
        for cf in code_files:
            if cf.get("sha256"):
                computed_target_sha = cf["sha256"]
                target_sha_source = f"computed:{cf.get('name')}"
                break
        if computed_target_sha is None:
            warnings.append({"code": "target_sha_unavailable", "message": "대상 파일이 없거나 해시할 수 없어 target_sha256 없이 꾸밈"})

    ticket_verify_cmd = ticket_meta.get("verify_cmd", "")
    body: Dict[str, Any] = {
        "ok": True,
        "schema_version": "1.0",
        "kit_type": "prep_kit",
        "job_id": tid if tid else (os.path.basename(str(target_file or "").split(",")[0].strip()) or "prep"),
        "ticket_id": tid or None,
        "target_paths": target_paths,
        "target_sha256": computed_target_sha,
        "target_sha_source": target_sha_source,
        "assembled_at": utc_now_iso(),
        "sources": {
            "state_dir": str(state_dir),
            "queue_root": str(queue_root),
            "hermes_home": str(hermes_home),
            "library_catalog_v1.json": str(state_dir / "library_catalog_v1.json"),
            "dependency_mesh.json": str(state_dir / "dependency_mesh.json"),
            "regression_cases.json": str(state_dir / "regression_cases.json"),
        },
        "ticket": ticket_meta,
        "code_files": code_files,
        "unresolved_targets": unresolved_targets,
        "tests": {
            "regression_cases": matched_cases,
            "test_files": test_files,
            "ticket_verify_cmd": ticket_verify_cmd,
        },
        "rollback_envs": rollback_envs,
        "related_maps": related_maps,
        "depends_on": depends_on,
        "active_tickets_on_files": active_on_files,
        "warnings": warnings,
    }
    body["kit_sha256"] = sha256_canonical(body)
    if out_path is not None:
        atomic_write_json(Path(out_path), body)
    return body


# ────────────────────────────── 상태 조회 ──────────────────────────────

def status_report() -> Dict[str, Any]:
    state_dir = default_state_dir()
    queue_root = default_queue_root()
    files = {
        "queue_db": state_dir / "queue.db",
        "library_catalog_v1.json": state_dir / "library_catalog_v1.json",
        "dependency_mesh.json": state_dir / "dependency_mesh.json",
        "regression_cases.json": state_dir / "regression_cases.json",
    }
    return {
        "ok": True,
        "module": "bottleneck_relay_kit.py",
        "version": VERSION,
        "schema": SCHEMA,
        "rollback_env": ROLLBACK_VALUE,
        "rolled_back": is_rolled_back(),
        "state_dir": str(state_dir),
        "queue_root": str(queue_root),
        "files": {
            k: {"path": str(v), "exists": v.is_file(),
                "bytes": int(v.stat().st_size) if v.is_file() else None,
                "mtime": int(v.stat().st_mtime) if v.is_file() else None}
            for k, v in files.items()
        },
        "checked_at": kst_now_iso(),
    }


# ────────────────────────────── 내장 셀프테스트 ──────────────────────────────

def run_selftest() -> Tuple[bool, Dict[str, Any]]:
    cases: List[Dict[str, Any]] = []

    def check(name: str, fn: Any) -> None:
        try:
            ok, detail = fn()
            cases.append({"case": name, "passed": bool(ok), "detail": str(detail)[:300]})
        except Exception as exc:  # noqa: BLE001
            cases.append({"case": name, "passed": False, "detail": f"exception: {exc}"})

    def t_bottleneck_boost() -> Tuple[bool, str]:
        tickets = [
            {"id": "T-LEAF", "base_priority": 9, "title": "Leaf tweak"},
            {"id": "T-CORE", "base_priority": 2, "title": "Core blocker"},
            {"id": "T-MID", "base_priority": 3, "title": "Middle step"},
            {"id": "T-END", "base_priority": 1, "title": "End step"},
        ]
        edges = {"T-CORE": ["T-MID"], "T-MID": ["T-END"]}
        res = score_bottlenecks(tickets, edges)
        ok = res["top_ticket_id"] == "T-CORE" and res["ranked_tickets"][0]["unblock_count"] == 2
        return ok, f"top={res['top_ticket_id']}, unblock={res['ranked_tickets'][0]['unblock_count']}"

    def t_cycle_safe() -> Tuple[bool, str]:
        tickets = [{"id": "A", "base_priority": 1}, {"id": "B", "base_priority": 1}, {"id": "C", "base_priority": 1}]
        edges = {"A": ["B"], "B": ["A", "C"]}
        res = score_bottlenecks(tickets, edges)
        by_id = {x["id"]: x for x in res["ranked_tickets"]}
        ok = by_id["A"]["unblock_count"] == 2 and by_id["B"]["unblock_count"] == 2
        return ok, f"counts=A:{by_id['A']['unblock_count']},B:{by_id['B']['unblock_count']}"

    def _write_fixture(td: Path) -> Dict[str, Path]:
        state = td / "state"
        qroot = td / "queue"
        (qroot / "대기").mkdir(parents=True)
        (qroot / "진행중").mkdir(parents=True)
        state.mkdir(parents=True)
        ticket_a = qroot / "대기" / "261231-T-CORE.md"
        ticket_a.write_text(
            "---\nid: \"261231-T-CORE\"\nstatus: \"대기\"\npriority: P1\n"
            "title: \"핵심 병목\"\ntarget_file: \"core_kit.py\"\nfiles: \"core_kit.py\"\n---\n본문\n",
            encoding="utf-8",
        )
        (qroot / "대기" / "261231-T-LEAF.md").write_text(
            "---\nid: \"261231-T-LEAF\"\nstatus: \"대기\"\npriority: P2\ntitle: \"잎 티켓\"\n---\n본문\n",
            encoding="utf-8",
        )
        (qroot / "진행중" / "261231-T-MID.md").write_text(
            "---\nid: \"261231-T-MID\"\nstatus: \"진행중\"\npriority: P2\ntitle: \"중간\"\n"
            "depends_on: \"261231-T-CORE\"\n---\n본문\n",
            encoding="utf-8",
        )
        (qroot / "대기" / "261231-T-END.md").write_text(
            "---\nid: \"261231-T-END\"\nstatus: \"대기\"\npriority: P2\ntitle: \"끝\"\n"
            "depends_on: \"261231-T-MID\"\nblocked_reason: \"선행 미완료: 261231-T-MID\"\n---\n본문\n",
            encoding="utf-8",
        )
        # 261228: 격리 셀프테스트 픽스처도 정본 스키마 부품(queue_db.connect)을 쓴다 — 직접 connect(FW-003) 금지.
        import queue_db as _queue_db
        con = _queue_db.connect(str(state / "queue.db"))
        con.executemany(
            "INSERT INTO tickets (filename,id,folder,status,owner,claimed_by,priority,title,stage,tier,lease_until,resume_after,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                ("대기/261231-T-CORE.md", "261231-T-CORE", "대기", "대기", "any", "", "P1", "핵심 병목", "", "light", "", "", 1.0),
                ("대기/261231-T-LEAF.md", "261231-T-LEAF", "대기", "대기", "any", "", "P2", "잎 티켓", "", "light", "", "", 1.0),
                ("진행중/261231-T-MID.md", "261231-T-MID", "진행중", "진행중", "w1", "w1", "P2", "중간", "", "light", "", "", 1.0),
                ("대기/261231-T-END.md", "261231-T-END", "대기", "대기", "any", "", "P2", "끝", "", "light", "", "", 1.0),
            ],
        )
        con.commit()
        con.close()
        (state / "library_catalog_v1.json").write_text(json.dumps({
            "entries": {
                "scripts/core_kit.py": {"name": "core_kit.py", "domain": "work", "map_shelf": "02_code",
                                         "role": "monolith", "size_kb": 12.3, "lines": 320, "status": "live"},
                "scripts/quick_test.py": {"name": "quick_test.py", "domain": "inspection", "map_shelf": "03_counterexample",
                                           "role": "test", "size_kb": 1.4, "lines": 36, "status": "live"},
            }
        }, ensure_ascii=False), encoding="utf-8")
        (state / "dependency_mesh.json").write_text(json.dumps({
            "tickets": {
                "261231-T-CORE": {"id": "261231-T-CORE", "lane": "대기", "title": "핵심 병목",
                                  "target_file": "core_kit.py", "files": ["core_kit.py"],
                                  "depends_on": [], "depends_on_resolved": [], "maps": ["core_map.md"]},
            },
            "files": {
                "core_kit.py": {"name": "core_kit.py", "path": str(state.parent / "scripts" / "core_kit.py"),
                                "kind": "스크립트", "tickets": ["261231-T-CORE"], "active_tickets": ["261231-T-CORE"],
                                "maps": ["core_map.md"], "affected": ["quick_test.py"]},
                "quick_test.py": {"name": "quick_test.py", "path": str(state.parent / "scripts" / "quick_test.py"),
                                  "kind": "스크립트", "tickets": ["261231-T-CORE"], "active_tickets": [],
                                  "maps": [], "affected": ["core_kit.py"]},
            },
            "maps": {"core_map.md": {"name": "core_map.md", "title": "코어 지도", "files": ["core_kit.py"], "tickets": ["261231-T-CORE"]}},
        }, ensure_ascii=False), encoding="utf-8")
        (state / "regression_cases.json").write_text(json.dumps({
            "schema": "qa_regression_cases_v1",
            "cases": [{
                "id": "rc_test1", "ticket_id": "261231-T-CORE", "source": "unit", "guard": "core_kit",
                "layer": "post", "reason": "verify_fail", "detail": "core_kit 회귀",
                "verdict": "hold", "status": "open", "hits": 3, "replay": "python3 quick_test.py",
                "vaccine": {"rollback": "REGRESSION_AUTO_VACCINE_V1=0", "check_cmd": "python3 quick_test.py"},
            }],
        }, ensure_ascii=False), encoding="utf-8")
        return {"state": state, "queue": qroot, "ticket": ticket_a}

    def t_score_from_fixture() -> Tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            fx = _write_fixture(Path(td))
            db = fx["state"] / "queue.db"
            before = sha256_file(db)
            res = score_from_n100(db, fx["queue"], fx["state"] / "dependency_mesh.json", top_n=2)
            after = sha256_file(db)
            # T-CORE -> T-MID -> T-END (2건), T-MID -> T-END (1건)
            top = res["top_tickets"][0]
            ok = (
                before == after and top["id"] == "261231-T-CORE" and top["unblock_count"] == 2
                and len(res["top_tickets"]) == 2 and res["snapshot"]["readonly"] is True
                and res["sources"]["queue_db_readonly"] is True and top["priority_score"] == 4 + 20
            )
            return ok, f"top={top['id']} unblock={top['unblock_count']} score={top['priority_score']} db_same={before == after}"

    def t_checkpoint_roundtrip() -> Tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            inp = td / "ticket.md"
            inp.write_text("---\nid: JOB-1\n---\n", encoding="utf-8")
            touched = td / "work.py"
            touched.write_text("print('done')\n", encoding="utf-8")
            cp = td / "relay.json"
            env = save_checkpoint(
                cp, "JOB-1", "3/7 검증 단계", [str(touched)], "pass",
                input_paths=[str(inp)], owner_ai="codex",
                verify_cmd="python3 -m py_compile work.py", notes="1·2단계 완료",
            )
            loaded = load_checkpoint(cp)
            v = loaded.get("_verify", {})
            ok = (
                loaded["resume_step"] == "3/7 검증 단계"
                and loaded["touched_files"][0]["path"] == str(touched.resolve())
                and loaded["verification"]["status"] == "pass"
                and loaded["input_sha"] == env["input_sha"] == sha256_file(inp)
                and v.get("input_sha_match") is True
                and v.get("safe_to_relay") is True
                and v.get("warnings") == []
            )
            return ok, f"resume={loaded['resume_step']} input_sha_match={v.get('input_sha_match')} warnings={len(v.get('warnings', []))}"

    def t_checkpoint_sha_mismatch_warning() -> Tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            inp = td / "ticket.md"
            inp.write_text("원래 티켓\n", encoding="utf-8")
            cp = td / "relay.json"
            save_checkpoint(cp, "JOB-2", "2/5", [], "partial", input_paths=[str(inp)], owner_ai="gemini")
            inp.write_text("다른 AI가 고친 티켓\n", encoding="utf-8")
            loaded = load_checkpoint(cp)
            v = loaded["_verify"]
            ok = (
                v["input_sha_match"] is False
                and "input_sha_mismatch" in v["warning_codes"]
                and v["safe_to_relay"] is False
            )
            return ok, f"match={v['input_sha_match']} codes={v['warning_codes']}"

    def t_checkpoint_touched_changed() -> Tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            inp = td / "ticket.md"
            inp.write_text("티켓\n", encoding="utf-8")
            touched = td / "work.py"
            touched.write_text("v1\n", encoding="utf-8")
            cp = td / "relay.json"
            save_checkpoint(cp, "JOB-3", "4/4", [str(touched)], "fail", input_paths=[str(inp)])
            touched.write_text("v2\n", encoding="utf-8")
            loaded = load_checkpoint(cp)
            v = loaded["_verify"]
            ok = "touched_file_changed" in v["warning_codes"] and v["safe_to_relay"] is False
            return ok, f"codes={v['warning_codes']}"

    def t_prep_kit() -> Tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            fx = _write_fixture(Path(td))
            out = Path(td) / "prep_kit.json"
            kit = build_prep_kit(
                ticket_id="261231-T-CORE",
                target_file="core_kit.py",
                state_dir=fx["state"],
                queue_root=fx["queue"],
                hermes_home=Path(td),
                out_path=out,
            )
            loaded = json.loads(out.read_text(encoding="utf-8"))
            cf = [c["name"] for c in kit["code_files"]]
            rc_ids = [c["id"] for c in kit["tests"]["regression_cases"]]
            envs = [e["env"] for e in kit["rollback_envs"]]
            tfiles = [t["name"] for t in kit["tests"]["test_files"]]
            ok = (
                "core_kit.py" in cf
                and "core_kit.py" in cf and kit["code_files"][0]["in_catalog"] is True
                and "rc_test1" in rc_ids
                and ROLLBACK_VALUE in envs and "REGRESSION_AUTO_VACCINE_V1=0" in envs
                and "quick_test.py" in tfiles
                and any(m["name"] == "core_map.md" for m in kit["related_maps"])
                and loaded["kit_sha256"] == kit["kit_sha256"]
            )
            return ok, f"code_files={cf} cases={rc_ids} envs={envs} tests={tfiles}"

    def t_neg_empty_resume_step() -> Tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            try:
                save_checkpoint(Path(td) / "bad.json", "JOB-4", "   ", [], "pending", input_sha="a" * 64)
                return False, "expected ValueError"
            except ValueError as exc:
                return "resume_step" in str(exc), str(exc)

    def t_neg_corrupt_checkpoint() -> Tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            cp = Path(td) / "relay.json"
            save_checkpoint(cp, "JOB-5", "step_2", [], "pending", input_sha="b" * 64)
            data = json.loads(cp.read_text(encoding="utf-8"))
            data["resume_step"] = "step_99_tampered"
            cp.write_text(json.dumps(data), encoding="utf-8")
            try:
                load_checkpoint(cp)
                return False, "expected integrity ValueError"
            except ValueError as exc:
                return "integrity mismatch" in str(exc), str(exc)

    def t_neg_prep_bad_sha() -> Tuple[bool, str]:
        try:
            build_prep_kit(ticket_id="X", target_sha256="short")
            return False, "expected ValueError"
        except ValueError as exc:
            return "target_sha256" in str(exc), str(exc)

    def t_rollback_env() -> Tuple[bool, str]:
        prev = os.environ.get(ROLLBACK_ENV)
        os.environ[ROLLBACK_ENV] = "0"
        try:
            skipped = is_rolled_back()
        finally:
            if prev is None:
                os.environ.pop(ROLLBACK_ENV, None)
            else:
                os.environ[ROLLBACK_ENV] = prev
        return skipped, f"{ROLLBACK_ENV}=0 -> rolled_back={skipped}"

    def t_strict_sha64_and_short_rejected() -> Tuple[bool, str]:
        prev = os.environ.get(STRICT_SHA_LEASE_ENV)
        os.environ.pop(STRICT_SHA_LEASE_ENV, None)
        try:
            with tempfile.TemporaryDirectory() as td:
                env = save_checkpoint(Path(td) / "s64.json", "JOB-S64", "1/2", [], "pending", input_sha="a" * 64)
                ok64 = env["input_sha"] == "a" * 64
                short_rejected = False
                try:
                    save_checkpoint(Path(td) / "s8.json", "JOB-S8", "1/2", [], "pending", input_sha="deadbeef")
                except ValueError:
                    short_rejected = True
            return (ok64 and short_rejected), f"64ok={ok64} short_rejected={short_rejected}"
        finally:
            if prev is None:
                os.environ.pop(STRICT_SHA_LEASE_ENV, None)
            else:
                os.environ[STRICT_SHA_LEASE_ENV] = prev

    def t_strict_flag_off_short_sha_allowed() -> Tuple[bool, str]:
        prev = os.environ.get(STRICT_SHA_LEASE_ENV)
        os.environ[STRICT_SHA_LEASE_ENV] = "0"
        try:
            with tempfile.TemporaryDirectory() as td:
                env = save_checkpoint(Path(td) / "s8.json", "JOB-S8", "1/2", [], "pending", input_sha="deadbeef")
            return env["input_sha"] == "deadbeef", f"sha={env['input_sha']}"
        finally:
            if prev is None:
                os.environ.pop(STRICT_SHA_LEASE_ENV, None)
            else:
                os.environ[STRICT_SHA_LEASE_ENV] = prev

    def t_strict_target_sha_compare() -> Tuple[bool, str]:
        prev = os.environ.get(STRICT_SHA_LEASE_ENV)
        os.environ.pop(STRICT_SHA_LEASE_ENV, None)
        try:
            with tempfile.TemporaryDirectory() as td:
                fx = _write_fixture(Path(td))
                real = Path(td) / "scripts" / "core_kit.py"
                real.parent.mkdir(parents=True, exist_ok=True)
                real.write_text("print('core')\n", encoding="utf-8")
                good = sha256_file(real)
                kit = build_prep_kit(ticket_id="261231-T-CORE", target_file="core_kit.py",
                                     state_dir=fx["state"], queue_root=fx["queue"], hermes_home=Path(td),
                                     target_sha256=good)
                ok_match = (kit.get("target_sha256") == good and kit.get("target_sha_source") == "explicit")
                mismatch_rejected = False
                try:
                    build_prep_kit(ticket_id="261231-T-CORE", target_file="core_kit.py",
                                   state_dir=fx["state"], queue_root=fx["queue"], hermes_home=Path(td),
                                   target_sha256="0" * 64)
                except ValueError:
                    mismatch_rejected = True
                short_rejected = False
                try:
                    build_prep_kit(ticket_id="261231-T-CORE", target_file="core_kit.py",
                                   state_dir=fx["state"], queue_root=fx["queue"], hermes_home=Path(td),
                                   target_sha256="f4925a40")
                except ValueError:
                    short_rejected = True
            return (ok_match and mismatch_rejected and short_rejected), (
                f"match_ok={ok_match} mismatch_rejected={mismatch_rejected} short_rejected={short_rejected}")
        finally:
            if prev is None:
                os.environ.pop(STRICT_SHA_LEASE_ENV, None)
            else:
                os.environ[STRICT_SHA_LEASE_ENV] = prev

    def t_strict_lease_claim_state() -> Tuple[bool, str]:
        prev = os.environ.get(STRICT_SHA_LEASE_ENV)
        os.environ.pop(STRICT_SHA_LEASE_ENV, None)
        try:
            past = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=60)).astimezone(KST).replace(microsecond=0).isoformat()
            future = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=600)).astimezone(KST).replace(microsecond=0).isoformat()
            helper_ok = (lease_is_active(future) is True and lease_is_active(past) is False
                         and lease_is_active("") is False and lease_is_active("0") is False)
            with tempfile.TemporaryDirectory() as td:
                fx = _write_fixture(Path(td))
                tickets, _snap = load_active_tickets(fx["state"] / "queue.db")
                by_id = {t["id"]: t for t in tickets}
                mid = by_id["261231-T-MID"]
                ok = (helper_ok and mid["claimed"] is False and mid["claim_state"] == "lease_missing"
                      and by_id["261231-T-CORE"]["claim_state"] == "unclaimed"
                      and "lease_until" in by_id["261231-T-CORE"])
            return ok, f"helper={helper_ok} mid_claimed={mid.get('claimed')} state={mid.get('claim_state')}"
        finally:
            if prev is None:
                os.environ.pop(STRICT_SHA_LEASE_ENV, None)
            else:
                os.environ[STRICT_SHA_LEASE_ENV] = prev

    def t_strict_flag_off_lease_not_added() -> Tuple[bool, str]:
        prev = os.environ.get(STRICT_SHA_LEASE_ENV)
        os.environ[STRICT_SHA_LEASE_ENV] = "0"
        try:
            with tempfile.TemporaryDirectory() as td:
                fx = _write_fixture(Path(td))
                tickets, _snap = load_active_tickets(fx["state"] / "queue.db")
                legacy_ok = all("claimed" not in t and "lease_until" not in t for t in tickets)
            return legacy_ok, f"legacy_ok={legacy_ok}"
        finally:
            if prev is None:
                os.environ.pop(STRICT_SHA_LEASE_ENV, None)
            else:
                os.environ[STRICT_SHA_LEASE_ENV] = prev

    cases_spec = [
        ("pos_bottleneck_boost", t_bottleneck_boost),
        ("pos_cycle_safe", t_cycle_safe),
        ("pos_score_from_fixture_readonly", t_score_from_fixture),
        ("pos_checkpoint_roundtrip", t_checkpoint_roundtrip),
        ("neg_checkpoint_input_sha_mismatch_warning", t_checkpoint_sha_mismatch_warning),
        ("neg_checkpoint_touched_file_changed", t_checkpoint_touched_changed),
        ("pos_prep_kit", t_prep_kit),
        ("neg_empty_resume_step", t_neg_empty_resume_step),
        ("neg_corrupt_checkpoint", t_neg_corrupt_checkpoint),
        ("neg_prep_bad_sha", t_neg_prep_bad_sha),
        ("neg_rollback_env", t_rollback_env),
        ("pos_strict_sha64_short_rejected", t_strict_sha64_and_short_rejected),
        ("neg_strict_flag_off_short_sha_allowed", t_strict_flag_off_short_sha_allowed),
        ("pos_strict_target_sha_compare", t_strict_target_sha_compare),
        ("pos_strict_lease_claim_state", t_strict_lease_claim_state),
        ("neg_strict_flag_off_lease_not_added", t_strict_flag_off_lease_not_added),
    ]
    # 중복 이름 정리: roundtrip 은 한 번만 센다
    seen_cases: Set[str] = set()
    for name, fn in cases_spec:
        if name in seen_cases:
            continue
        seen_cases.add(name)
        check(name, fn)

    passed = sum(1 for c in cases if c["passed"])
    failed = len(cases) - passed
    summary = {
        "ok": failed == 0,
        "module": "bottleneck_relay_kit.py",
        "version": VERSION,
        "rollback_env": ROLLBACK_VALUE,
        "total": len(cases),
        "passed": passed,
        "failed": failed,
        "cases": cases,
    }
    return failed == 0, summary


# ────────────────────────────── CLI ──────────────────────────────

def _emit(obj: Any, out_path: Optional[str] = None) -> None:
    if out_path:
        atomic_write_json(Path(out_path), obj)
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="0원 3종 묶음 — 병목 해제 우선권 · 작업 이어달리기 · 준비물 꾸러미"
    )
    parser.add_argument("--selftest", action="store_true", help="내장 양성/음성 시험 실행")
    parser.add_argument("--meta", action="store_true", help="4개 필수 패치 메타데이터 출력")
    parser.add_argument("--version", action="store_true", help="버전 출력")
    sub = parser.add_subparsers(dest="cmd")

    p_score = sub.add_parser("score", help="11번: queue.db 읽기 전용으로 병목 우선순위 계산")
    p_score.add_argument("--db", default=None, help="queue.db 경로(읽기 전용)")
    p_score.add_argument("--queue-root", default=None, help="백로그_큐 폴더")
    p_score.add_argument("--mesh", default=None, help="dependency_mesh.json 경로")
    p_score.add_argument("--top", type=int, default=5, help="Top N (기본 5)")
    p_score.add_argument("--unblock-weight", type=int, default=10, help="후속 1건당 가산점(기본 10)")
    p_score.add_argument("--out", default=None, help="결과 JSON 저장 경로(선택)")

    p_prep = sub.add_parser("prep", help="29번: 티켓 ID/대상 파일 기준 준비물 꾸러미 조립")
    p_prep.add_argument("--ticket-id", default="", help="티켓 ID")
    p_prep.add_argument("--target-file", default="", help="대상 파일 이름/경로(쉼표 가능)")
    p_prep.add_argument("--state-dir", default=None, help="상태 폴더(기본 ~/.hermes/state)")
    p_prep.add_argument("--queue-root", default=None, help="백로그_큐 폴더")
    p_prep.add_argument("--hermes-home", default=None, help="카탈로그 key 기준 홈(기본 state-dir 상위)")
    p_prep.add_argument("--target-sha", default=None, help="대상 SHA 강제 지정(선택)")
    p_prep.add_argument("--out", default=None, help="꾸러미 JSON 저장 경로(선택)")

    p_cp = sub.add_parser("checkpoint", help="12번: 이어달리기 체크포인트 저장/검증")
    p_cp.add_argument("--action", choices=["save", "load"], required=True)
    p_cp.add_argument("--path", required=True)
    p_cp.add_argument("--task-id", default="")
    p_cp.add_argument("--resume-step", default="")
    p_cp.add_argument("--next-step", default="")
    p_cp.add_argument("--touched-files", default="[]", help='JSON 리스트 또는 쉼표 목록')
    p_cp.add_argument("--verify-status", default="pending", help="pass|fail|pending|partial|blocked")
    p_cp.add_argument("--verify-cmd", default="")
    p_cp.add_argument("--notes", default="")
    p_cp.add_argument("--input", action="append", default=[], help="input_sha 대상 입력 파일(반복 가능)")
    p_cp.add_argument("--input-sha", default="", help="input_sha 직접 지정(선택)")
    p_cp.add_argument("--owner-ai", default="unknown")
    p_cp.add_argument("--rollback-env", default=ROLLBACK_VALUE)
    p_cp.add_argument("--out", default=None, help="결과 JSON 저장 경로(선택)")

    sub.add_parser("status", help="롤백 상태·정본 파일 존재 확인")

    args = parser.parse_args(argv)

    if args.version:
        print(json.dumps({"version": VERSION, "module": "bottleneck_relay_kit.py"}, ensure_ascii=False))
        return 0

    if args.meta:
        print(json.dumps(PATCH_META, ensure_ascii=False, indent=2))
        return 0

    if args.selftest:
        ok, summary = run_selftest()
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0 if ok else 1

    if is_rolled_back():
        print(json.dumps({"ok": True, "skipped": True, "rollback_env": ROLLBACK_VALUE}, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "status":
        _emit(status_report(), getattr(args, "out", None))
        return 0

    if args.cmd == "score":
        try:
            res = score_from_n100(
                db_path=args.db, queue_root=args.queue_root, mesh_path=args.mesh,
                top_n=args.top, unblock_weight=args.unblock_weight,
            )
        except (FileNotFoundError, sqlite3.Error, ValueError) as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
            return 2
        _emit(res, args.out)
        return 0

    if args.cmd == "prep":
        try:
            kit = build_prep_kit(
                ticket_id=args.ticket_id or None,
                target_file=args.target_file or None,
                state_dir=args.state_dir,
                queue_root=args.queue_root,
                hermes_home=args.hermes_home,
                target_sha256=args.target_sha,
                out_path=args.out,
            )
        except ValueError as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
            return 2
        _emit(kit)
        return 0

    if args.cmd == "checkpoint":
        try:
            if args.action == "save":
                env = save_checkpoint(
                    path=args.path,
                    task_id=args.task_id,
                    resume_step=args.resume_step,
                    touched_files=parse_listish(args.touched_files),
                    verify_status=args.verify_status,
                    input_paths=args.input,
                    input_sha=args.input_sha or None,
                    owner_ai=args.owner_ai,
                    rollback_env=args.rollback_env,
                    verify_cmd=args.verify_cmd,
                    notes=args.notes,
                    next_step=args.next_step,
                )
            else:
                env = load_checkpoint(args.path, recheck=True)
        except (ValueError, FileNotFoundError, json.JSONDecodeError) as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
            return 2
        _emit(env, args.out)
        return 0

    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
