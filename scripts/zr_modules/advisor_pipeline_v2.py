#!/usr/bin/env python3
"""advisor_pipeline_v2.py — 자문 3건 핵심 운영 체계 통합 모듈 (zr_modules/ 흡수).

포함 체계:
1. ADVISOR_PIPE_V2 (롤백: ADVISOR_PIPE_V2=0):
   - pending_ask.json 정형 4칸(id, status, hash, reply_url) + 레거시 마크다운 호환 추출
   - role='advisor' 하드 게이트 + 10분 생존핑 디듀프(ticket_id::w{bucket})
   - SHA-256 해시 게이트(무변화 시 rc=0 스킵)
   - Drive gemini_outbox.jsonl 역방향 Pull(event_id 멱등 + 손상 줄 스킵 + 원자적 커서)
   - 단일 정본 system_health.json 원자적 쓰기 + REPLY_ -> ticket_seed.json 동시 생성
2. COMPANY_OPS_V1 (롤백: COMPANY_OPS_V1=0):
   - 마감 보호 락(can_reassign / acquire_finalizing, 600초, until/until_ts 양방향 호환)
   - 반복 불만 자동 티켓 승격(promote_repeated_complaints, 2회 이상 시 중복 없이 1건 생성)
   - 주간 3줄 경영 보고(render_weekly_3line)
3. CONSOLIDATE_43 (롤백/드라이런: CONSOLIDATE_43_ENABLED=0):
   - 3,651건 티켓 무삭제(delete=0) 분류·매니페스트 생성(읽기 전용 SQLite + flock + 원자적 쓰기)
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import sqlite3
import tempfile
import time
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

KST = timezone(timedelta(hours=9))
DEFAULT_WINDOW_SEC = 600
VALID_STATUSES = frozenset({"pending", "done"})
LEGACY_ASK_RE = re.compile(
    r"^#{2,3}\s+(?:\[([^\]]+)\]\s+)?\[?#(\d+)\]?\s*(?:\[([^\]]+)\])?\s*(.+)$",
    re.M,
)

TOP10_KEEP = frozenset({
    "261222-SKILL-WIRE4",
    "261223-CORE-027",
    "261223-18",
    "261223-CORE-049",
    "261222-SHIFT-P2",
    "261222-INVEST-016",
    "261223-STUDY-009",
    "261223-DESIGN-001",
    "261223-WATCH-001",
    "PROP-635",
})

EXACT_DUPLICATE_CLOSE = {
    "261213-999": "DUP_TEST_RULE",
    "261214-103": "DUP_NOTICE_TEST",
    "261217-9950": "DUP_CARD_CHECK",
    "261217-9981": "DUP_CARD_CHECK",
    "261220-1347": "DUP_OF_261220_1344",
    "261223-37": "ABSORBED_CORE_MD",
    "261223-51": "ABSORBED_CORE_MD",
}


def _env_enabled(name: str, default: str = "1") -> bool:
    return os.environ.get(name, default).strip().lower() not in ("0", "false", "off", "no")


def is_advisor_pipe_enabled() -> bool:
    return _env_enabled("ADVISOR_PIPE_V2", "1")


def is_company_ops_enabled() -> bool:
    return _env_enabled("COMPANY_OPS_V1", "1")


def is_consolidate_43_enabled() -> bool:
    return _env_enabled("CONSOLIDATE_43_ENABLED", "0")


@contextmanager
def file_lock(lock_path: Path) -> Iterator[None]:
    """배타 파일 락(fcntl.flock) 컨텍스트 매니저."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "a+", encoding="utf-8") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def atomic_write_text(path: Path, text: str) -> None:
    """임시 파일 + fsync + os.replace 원자적 텍스트 쓰기."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, str(path))
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def atomic_write_json(path: Path, payload: Any) -> None:
    """원자적 JSON 쓰기."""
    atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def read_json_safe(path: Path, default: Any = None) -> Any:
    """손상/미존재 JSON 안전 읽기."""
    if not path.exists():
        return {} if default is None else default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {} if default is None else default


def read_jsonl_safe(path: Path) -> Tuple[List[Dict[str, Any]], int]:
    """손상 JSONL 줄은 건너뛰고 정상 레코드와 스킵 건수를 반환한다."""
    if not path.exists():
        return [], 0
    rows: List[Dict[str, Any]] = []
    skipped = 0
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return [], 1
    for line in lines:
        s = line.strip()
        if not s:
            continue
        try:
            obj = json.loads(s)
            if isinstance(obj, dict):
                rows.append(obj)
            else:
                skipped += 1
        except json.JSONDecodeError:
            skipped += 1
    return rows, skipped


# ============================================================================
# 1. ADVISOR_PIPE_V2: 정형 pending_ask, role 게이트, 생존핑 디듀프, 해시 게이트, Outbox Pull
# ============================================================================
def parse_legacy_mailbox_md(text: str) -> List[Dict[str, str]]:
    """[대기] 태그 누락 여부와 무관하게 #N 자문 항목을 4칸 정형 구조로 추출한다."""
    items: List[Dict[str, str]] = []
    seen = set()
    for m in LEGACY_ASK_RE.finditer(text or ""):
        aid = f"#{m.group(2)}"
        if aid in seen:
            continue
        seen.add(aid)
        tag = (m.group(1) or m.group(3) or "").strip()
        status = "done" if tag in ("완료", "done", "종결") else "pending"
        items.append({
            "id": aid,
            "status": status,
            "hash": hashlib.sha256(m.group(0).encode("utf-8")).hexdigest()[:12],
            "reply_url": "",
        })
    return items


class PendingAskStore:
    """정형 4칸(id, status, hash, reply_url) pending_ask.json 원자적 저장소."""

    def __init__(self, json_path: Path, lock_path: Optional[Path] = None) -> None:
        self.json_path = Path(json_path)
        self.lock_path = Path(lock_path) if lock_path else self.json_path.with_suffix(".lock")

    def upsert_items(self, items: List[Dict[str, str]]) -> Dict[str, Any]:
        with file_lock(self.lock_path):
            existing = read_json_safe(self.json_path, default={"schema": "pending_ask_v2", "items": []})
            by_id = {it["id"]: it for it in existing.get("items", []) if isinstance(it, dict) and it.get("id")}
            for it in items:
                aid = str(it.get("id", "")).strip()
                if not aid:
                    continue
                status = it.get("status", "pending")
                if status not in VALID_STATUSES:
                    status = "pending"
                by_id[aid] = {
                    "id": aid,
                    "status": status,
                    "hash": str(it.get("hash", "")),
                    "reply_url": str(it.get("reply_url", "")),
                }
            ordered = [by_id[k] for k in sorted(by_id)]
            payload = {
                "schema": "pending_ask_v2",
                "count": len(ordered),
                "items": ordered,
                "updated_at": datetime.now(KST).isoformat(),
            }
            atomic_write_json(self.json_path, payload)
            return payload


def check_role_assignment(role: str, assignee: str) -> Tuple[bool, str]:
    """role='advisor' 하드 게이트: 비자문 티켓의 gemini_agent 오배정을 차단한다."""
    if not is_advisor_pipe_enabled():
        return True, "disabled"
    norm_role = (role or "").strip().lower()
    norm_assignee = (assignee or "").strip().lower()
    if norm_assignee == "gemini_agent" and norm_role != "advisor":
        return False, f"blocked_non_advisor_role:{norm_role or 'empty'}"
    return True, "ok"


class PingDeduper:
    """ticket_id::w{bucket} 키 기반 10분(600초) 생존핑 중복 차단기."""

    def __init__(self, state_path: Path, window_sec: int = DEFAULT_WINDOW_SEC) -> None:
        self.state_path = Path(state_path)
        self.lock_path = self.state_path.with_suffix(".lock")
        self.window_sec = max(1, int(window_sec))

    def should_send(self, ticket_id: str, now_ts: Optional[float] = None) -> Tuple[bool, str]:
        if not is_advisor_pipe_enabled():
            return True, "disabled"
        now = float(now_ts if now_ts is not None else time.time())
        bucket = int(now // self.window_sec)
        key = f"{ticket_id}::w{bucket}"
        with file_lock(self.lock_path):
            db = read_json_safe(self.state_path, default={})
            if not isinstance(db, dict):
                db = {}
            if key in db:
                return False, f"deduped:{key}"
            cutoff = bucket - 12
            pruned = {
                k: v for k, v in db.items()
                if "::w" in k and k.rsplit("::w", 1)[-1].isdigit() and int(k.rsplit("::w", 1)[-1]) >= cutoff
            }
            pruned[key] = int(now)
            atomic_write_json(self.state_path, pruned)
            return True, f"allowed:{key}"


def compute_digest_hash(paths: List[Path]) -> str:
    """파일 메타+내용 기반 SHA-256 다이제스트(16자)를 계산한다."""
    h = hashlib.sha256()
    for p in sorted(paths, key=lambda x: str(x)):
        h.update(str(p).encode("utf-8"))
        if p.exists() and p.is_file():
            h.update(p.read_bytes())
        else:
            h.update(b"<missing>")
    return h.hexdigest()[:16]


def run_hash_gate(
    targets: List[Path],
    hash_state_path: Path,
    on_change: Optional[Callable[[str], Any]] = None,
) -> Dict[str, Any]:
    """내용 무변화 시 rc=0으로 즉시 스킵하고, 변화 시에만 콜백을 1회 실행한다."""
    if not is_advisor_pipe_enabled():
        return {"rc": 0, "status": "FLAG_DISABLED_FALLBACK", "changed": False}
    cur_hash = compute_digest_hash(targets)
    prev = read_json_safe(hash_state_path, default={})
    if prev.get("digest_hash") == cur_hash:
        return {"rc": 0, "status": "unchanged_skip", "changed": False, "digest_hash": cur_hash}
    cb_result = on_change(cur_hash) if on_change else None
    atomic_write_json(hash_state_path, {"digest_hash": cur_hash, "updated_at": datetime.now(KST).isoformat()})
    return {"rc": 0, "status": "changed_triggered", "changed": True, "digest_hash": cur_hash, "callback": cb_result}


def pull_outbox_to_events(
    outbox_path: Path,
    cursor_path: Path,
    events_path: Path,
    max_seen: int = 5000,
) -> Dict[str, Any]:
    """Drive gemini_outbox.jsonl 역방향 Pull: event_id 멱등 차단 + 손상 줄 스킵 + 커서 원자적 갱신."""
    if not is_advisor_pipe_enabled():
        return {"rc": 0, "status": "FLAG_DISABLED_FALLBACK", "pulled": 0, "skipped_corrupt": 0}
    rows, skipped_corrupt = read_jsonl_safe(outbox_path)
    lock_path = cursor_path.with_suffix(".lock")
    with file_lock(lock_path):
        cursor = read_json_safe(cursor_path, default={"seen_ids": []})
        seen_list = list(cursor.get("seen_ids", []))
        seen_set = set(seen_list)
        new_events: List[Dict[str, Any]] = []
        for row in rows:
            eid = str(row.get("event_id", "")).strip()
            if not eid or eid in seen_set:
                continue
            seen_set.add(eid)
            seen_list.append(eid)
            new_events.append(row)
        if new_events:
            existing_text = events_path.read_text(encoding="utf-8", errors="replace") if events_path.exists() else ""
            append_block = "".join(json.dumps(ev, ensure_ascii=False) + "\n" for ev in new_events)
            atomic_write_text(events_path, existing_text + append_block)
        cursor_payload = {
            "seen_ids": seen_list[-max_seen:],
            "updated_at": datetime.now(KST).isoformat(),
            "last_pulled": len(new_events),
        }
        atomic_write_json(cursor_path, cursor_payload)
    return {
        "rc": 0,
        "status": "ok",
        "pulled": len(new_events),
        "skipped_corrupt": skipped_corrupt,
        "total_seen": len(cursor_payload["seen_ids"]),
    }


def build_and_write_system_health(
    health_path: Path,
    *,
    load1: float = 0.0,
    cb_open: Optional[List[str]] = None,
    wait_junk: int = 0,
    scripts_bloat: int = 0,
    queue_counts: Optional[Dict[str, int]] = None,
) -> Dict[str, Any]:
    """단일 정본 system_health.json을 원자적으로 생성한다."""
    qc = dict(queue_counts or {"대기": 0, "진행중": 0, "보류": 0, "제안함": 0})
    payload = {
        "schema": "system_health_v2",
        "updated_at": datetime.now(KST).isoformat(),
        "load1": float(load1),
        "cb_open": list(cb_open or []),
        "wait_junk": int(wait_junk),
        "scripts_bloat": int(scripts_bloat),
        "queue": qc,
        "queue_total": sum(int(v) for v in qc.values()),
    }
    atomic_write_json(health_path, payload)
    return payload


def read_system_health_api_view(health_path: Path) -> Dict[str, Any]:
    return read_json_safe(health_path, default={"schema": "system_health_v2", "queue": {}, "queue_total": 0})


def build_ticket_seed(
    ticket_id: str,
    target_files: List[str],
    verify_cmd: str,
    rollback_flag: str,
    role: str = "advisor",
) -> Dict[str, Any]:
    return {
        "ticket_id": ticket_id,
        "target_files": list(target_files),
        "verify_cmd": verify_cmd,
        "rollback_flag": rollback_flag,
        "role": role,
        "created_at": datetime.now(KST).isoformat(),
    }


def save_reply_with_seed(reply_path: Path, reply_text: str, seed_path: Path, seed_payload: Dict[str, Any]) -> None:
    """REPLY_ 저장 시 ticket_seed.json을 동시에 원자적으로 기록한다."""
    atomic_write_text(reply_path, reply_text)
    atomic_write_json(seed_path, seed_payload)


# ============================================================================
# 2. COMPANY_OPS_V1: 마감 보호락, 반복 불만 자동 승격, 주간 3줄 경영 보고
# ============================================================================
def can_reassign(
    ticket_id: str,
    now_ts: Optional[int] = None,
    lease_file: Optional[Path] = None,
) -> Tuple[bool, str]:
    """finalizing 보호락 확인(until / until_ts 양쪽 키 모두 호환)."""
    if not is_company_ops_enabled():
        return True, "disabled"
    now = int(now_ts if now_ts is not None else time.time())
    lp = Path(lease_file) if lease_file else (Path.home() / ".hermes/state/finalizing_leases.json")
    if not lp.exists():
        return True, "no_lease"
    leases = read_json_safe(lp, default=None)
    if not isinstance(leases, dict):
        return True, "lease_read_fallback"
    entry = leases.get(ticket_id)
    if not isinstance(entry, dict):
        return True, "not_finalizing"
    until = int(entry.get("until_ts") or entry.get("until") or 0)
    if now < until:
        return False, f"finalizing_protected_until_{until}"
    return True, "lease_expired"


def acquire_finalizing(
    ticket_id: str,
    owner: str,
    lease_file: Optional[Path] = None,
    grace_sec: Optional[int] = None,
    now_ts: Optional[int] = None,
) -> Dict[str, Any]:
    """완료 검증 진입 시 600초 마감 보호락을 원자적으로 설정한다."""
    lp = Path(lease_file) if lease_file else (Path.home() / ".hermes/state/finalizing_leases.json")
    lock_p = lp.with_suffix(".lock")
    now = int(now_ts if now_ts is not None else time.time())
    grace = int(grace_sec if grace_sec is not None else os.environ.get("FINALIZING_GRACE_SEC", "600"))
    with file_lock(lock_p):
        leases = read_json_safe(lp, default={})
        if not isinstance(leases, dict):
            leases = {}
        leases[ticket_id] = {
            "owner": owner,
            "started_ts": now,
            "until": now + grace,
            "until_ts": now + grace,
        }
        atomic_write_json(lp, leases)
        return leases[ticket_id]


def promote_repeated_complaints(complaint_dir: Path, out_dir: Path, min_count: int = 2) -> List[str]:
    """불만함에서 첫 줄 서명이 min_count 이상 반복되면 중복 없는 개선 티켓을 1건 자동 생성한다."""
    if not is_company_ops_enabled() or not complaint_dir.exists():
        return []
    counter: Counter = Counter()
    evidence: Dict[str, List[str]] = {}
    for md in sorted(complaint_dir.glob("*.md")):
        if md.name.upper().startswith("README") or md.name == "수집요약.md":
            continue
        text = md.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        first_line = lines[0].strip() if lines else ""
        sig = hashlib.sha1(first_line.encode("utf-8")).hexdigest()[:10] if first_line else "empty"
        counter[sig] += 1
        evidence.setdefault(sig, []).append(md.name)
    created: List[str] = []
    out_dir.mkdir(parents=True, exist_ok=True)
    for sig, cnt in counter.items():
        if cnt < min_count:
            continue
        ticket_path = out_dir / f"auto_complaint_{sig}.md"
        if ticket_path.exists():
            continue
        body = (
            f"---\n"
            f"id: auto_complaint_{sig}\n"
            f"source: complaint_box\n"
            f"repeat_count: {cnt}\n"
            f"target_files: 공유/불만함\n"
            f"goal_one_line: 반복 불만({sig}) {cnt}회 누적 원인 제거\n"
            f"verify_cmd: \"true\"\n"
            f"rollback_flag: COMPANY_OPS_V1=0\n"
            f"---\n\n"
            f"# 반복 불만 자동 승격 ({sig}, {cnt}회)\n\n"
            f"- 증거 파일: {', '.join(evidence[sig])}\n"
        )
        atomic_write_text(ticket_path, body)
        created.append(ticket_path.name)
    return created


def render_weekly_3line(done_count: int, top_complaints: List[str], backup_ok: int, backup_total: int) -> str:
    rate = round((backup_ok / backup_total) * 100, 1) if backup_total > 0 else 0.0
    comp_txt = ", ".join(top_complaints[:3]) if top_complaints else "없음"
    return (
        f"1. 주간 완료: {done_count}건\n"
        f"2. 반복 불만 Top 3: {comp_txt}\n"
        f"3. 백업 9종 성공률: {backup_ok}/{backup_total} ({rate}%)\n"
    )


# ============================================================================
# 3. CONSOLIDATE_43: 3,651건 티켓 무삭제(delete=0) 통합 분류 매니페스트
# ============================================================================
def classify_ticket(tid: str, status: str, title: str) -> str:
    if tid in TOP10_KEEP:
        return "KEEP_TOP10"
    if not tid.strip():
        return "CLOSE_BLANK_ID"
    if tid in EXACT_DUPLICATE_CLOSE:
        return f"CLOSE_{EXACT_DUPLICATE_CLOSE[tid]}"
    if "[후속]" in (title or "") and status == "취소":
        return "CLOSE_ABSORBED_BY_FTS5_AUDIT"
    if "[제안자동투입]" in (title or "") and status == "취소":
        return "CLOSE_ABSORBED_BY_261223_18"
    return "REVIEW_BUNDLE"


def consolidate_43_tickets(
    db_path: Path,
    out_manifest: Path,
    lock_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """queue.db를 읽기 전용(?mode=ro)으로 스캔해 무삭제(delete=0) 분류 매니페스트를 원자적으로 기록한다."""
    if not db_path.exists():
        return {"ok": False, "rc": 2, "reason": f"db_not_found:{db_path}"}
    lp = Path(lock_path) if lock_path else out_manifest.with_suffix(".lock")
    lp.parent.mkdir(parents=True, exist_ok=True)
    with open(lp, "w", encoding="utf-8") as lf:
        try:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"ok": False, "rc": 75, "reason": "busy_lock"}
        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=10)
            try:
                rows = conn.execute(
                    "SELECT id, status, title FROM tickets WHERE status IN ('진행중','대기','보류','취소')"
                ).fetchall()
            finally:
                conn.close()
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)

    buckets: Dict[str, List[Dict[str, str]]] = {}
    for tid, status, title in rows:
        tag = classify_ticket(tid or "", status or "", title or "")
        buckets.setdefault(tag, []).append({"id": tid or "", "status": status or "", "title": title or ""})

    manifest = {
        "generated_at_kst": datetime.now(KST).isoformat(),
        "mode": "APPLY_CANDIDATE" if is_consolidate_43_enabled() else "DRY_RUN",
        "delete_count": 0,
        "total_scanned": len(rows),
        "counts": {k: len(v) for k, v in sorted(buckets.items())},
        "buckets": buckets,
    }
    atomic_write_json(out_manifest, manifest)
    return {"ok": True, "rc": 0, "mode": manifest["mode"], "delete_count": 0, "counts": manifest["counts"]}
