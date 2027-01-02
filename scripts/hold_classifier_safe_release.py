#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""hold_classifier_safe_release.py — 과제2(P1) 보류 티켓 4분류 + 3조건 충족 안전 해제.

지피티 급한 4종 패치 「과제 2」(hold_release_v1.py)를 N100 실정본에 맞춘 단일 스크립트.
  · 기본은 읽기 전용(--dry-run). 실제 이동은 --apply + --dispatcher-paused 둘 다 있을 때만.
  · 버킷: DEP_WAIT · HUMAN_APPROVAL · EXTERNAL_BLOCK · DUP_OR_STALE · UNCLASSIFIED
  · 해제는 DEP_WAIT 이면서 3조건을 모두 만족한 건만:
      1) 선행 티켓 실제 완료(queue.db status=완료)
      2) 선행 티켓의 검증 영수증(완료 티켓 머리말 verify_level>=2·verify_result 통과 +
         본문 '영수증' 표기 또는 증거/<id> 디렉터리) — 또는 --evidence 의 receipt JSON 계약
      3) 전체 의존 경로에 순환 의존·미해결 다른 차단·근거 없는 노드 0 (DFS)
  · 롤백: HOLD_RELEASE_V1=0

증거 JSON 계약(--evidence, 없으면 실티켓 머리말에서 자동 생성):
  {"version":1,"tickets":{"TID":{"coverage_complete":true,"depends_on":[...],
   "other_blockers":[...],"receipt":"상대경로 또는 null"}}}
  other_blockers: "approval_required" | "external_block" | "duplicate_or_stale"
  receipt(JSON): {"ticket_id":..,"status":"완료","verification":"PASS"}

테스트: python3 hold_classifier_safe_release.py --self-test all
실사용: python3 hold_classifier_safe_release.py --dry-run   (기본 · 쓰기 0)
"""
import argparse
import json
import os
import re
import sqlite3
import tempfile
from collections import Counter
from pathlib import Path

ENV = "HOLD_RELEASE_V1"
ENV_LANE_MIRROR = "HOLD_LANE_MIRROR_V1"
HIDDEN_LANES = ("결정대기", "시간대기", "대기_격리")

DB = Path("/home/fred9303/.hermes/state/queue.db")
QUEUE_ROOT = Path("/home/fred9303/.hermes/local_queue/백로그_큐")

REQUIRED_COLUMNS = set("""
filename id folder status owner claimed_by priority
title stage tier lease_until resume_after updated_at
""".split())

KINDS = {
    "approval_required": "HUMAN_APPROVAL",
    "external_block": "EXTERNAL_BLOCK",
    "duplicate_or_stale": "DUP_OR_STALE",
}

# 실데이터 hold_bucket(4분류 태그) → other_blockers 표현
_BUCKET_TO_BLOCKER = {
    "승인": "approval_required",
    "외부장애": "external_block",
    "중복의심": "duplicate_or_stale",
}
_RE_APPROVE = re.compile(r"승인|결재|결정|재검토|선점금지|사람\s*확인|human", re.I)
_RE_EXT = re.compile(r"외부|장애|다운|타임아웃|timeout|한도|429|네트워크|api|디스크|공간|과부하|불통|offline", re.I)
_RE_DUP = re.compile(r"중복|duplicate|같은\s*제목|동일\s*제목", re.I)


def quote(name):
    return '"' + name.replace('"', '""') + '"'


def parse_meta(text):
    m = re.match(r"^---\n(.*?)\n---\n", text or "", re.S)
    meta, body = {}, text or ""
    if m:
        body = text[m.end():]
        for ln in m.group(1).splitlines():
            if ":" in ln:
                k, v = ln.split(":", 1)
                meta[k.strip()] = v.strip().strip('"').strip("'")
    return meta, body


def _dep_ids(meta):
    raw = str((meta or {}).get("depends_on") or "").strip()
    return [x for x in re.split(r"[\s,;|]+", raw) if x]


def _blockers_of(meta):
    hb = str((meta or {}).get("hold_bucket") or "").strip()
    if hb in _BUCKET_TO_BLOCKER:
        return [_BUCKET_TO_BLOCKER[hb]]
    if hb == "선행":
        return []
    reason = " ".join(str((meta or {}).get(k) or "") for k in ("blocked_reason", "hold_reason", "fail_reason"))
    if _RE_APPROVE.search(reason):
        return ["approval_required"]
    if _RE_EXT.search(reason):
        return ["external_block"]
    if _RE_DUP.search(reason):
        return ["duplicate_or_stale"]
    return []


def open_db(path, apply):
    path = Path(path).resolve(strict=True)
    mode = "rw" if apply else "ro"
    conn = sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True, timeout=5, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=5000")
    if not apply:
        conn.execute("PRAGMA query_only=ON")
    return conn


def find_table(conn):
    matches = []
    for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'"):
        name = row["name"]
        cols = {c["name"] for c in conn.execute(f"PRAGMA table_info({quote(name)})")}
        if REQUIRED_COLUMNS <= cols:
            matches.append(name)
    if len(matches) != 1:
        raise RuntimeError("QUEUE_TABLE_NOT_UNIQUE: " + repr(matches))
    return quote(matches[0])


def load_evidence(path):
    data = json.loads(Path(path).read_text("utf-8"))
    if data.get("version") != 1:
        raise ValueError("EVIDENCE_VERSION_INVALID")
    tickets = data.get("tickets")
    if not isinstance(tickets, dict):
        raise ValueError("EVIDENCE_TICKETS_INVALID")
    return tickets


def _lane_mirror_on():
    return os.getenv(ENV_LANE_MIRROR, "1").strip() != "0"


def index_lane_tickets(root, lanes=HIDDEN_LANES):
    """queue.db 미러 밖 숨은 레인(결정대기·시간대기·대기_격리) 티켓 머리말 색인(읽기 전용)."""
    idx = {}
    for lane in lanes:
        base = Path(root) / lane
        if not base.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if d != "_아카이브"]
            if "_아카이브" in dirpath:
                continue
            for fn in filenames:
                if not fn.endswith(".md"):
                    continue
                p = Path(dirpath) / fn
                try:
                    meta, _body = parse_meta(p.read_text(encoding="utf-8", errors="ignore"))
                except OSError:
                    continue
                tid = str(meta.get("id") or "").strip()
                if not tid:
                    continue
                idx.setdefault(tid.lower(), {
                    "ticket_id": tid,
                    "status": str(meta.get("status") or lane),
                    "filename": os.path.relpath(str(p), str(root)),
                    "meta": meta,
                })
    return idx


def build_evidence(db, root):
    """실 티켓 머리말에서 의존·차단·영수증 증거를 만든다(읽기 전용)."""
    conn = open_db(db, False)
    try:
        table = find_table(conn)
        rows = list(conn.execute(f"SELECT id, status, filename FROM {table}"))
    finally:
        conn.close()
    by_lower = {str(r["id"]).strip().lower(): r for r in rows}
    lane_idx = index_lane_tickets(root) if _lane_mirror_on() else {}
    tickets = {}

    def add(tid):
        key = str(tid).strip().lower()
        if key in tickets:
            return str(tid)
        r = by_lower.get(key)
        if r is None:
            lane = lane_idx.get(key)
            if lane is not None:
                lmeta = lane["meta"]
                ldeps = _dep_ids(lmeta)
                tickets[key] = {
                    "ticket_id": lane["ticket_id"],
                    "coverage_complete": True,
                    "depends_on": ldeps,
                    "other_blockers": [],
                    "receipt": None,
                    "mirror_lane": lane["status"],
                }
                for d in ldeps:
                    add(d)
                return lane["ticket_id"]
            tickets[key] = None
            return str(tid)
        real_id = str(r["id"])
        p = Path(root) / str(r["filename"] or "")
        if not r["filename"] or not p.is_file():
            tickets[key] = None
            return real_id
        try:
            meta, _body = parse_meta(p.read_text(encoding="utf-8", errors="ignore"))
        except OSError:
            tickets[key] = None
            return real_id
        deps = _dep_ids(meta)
        # 차단 신호는 지금 '보류'인 티켓에만 뜻이 있다(대기·완료 티켓의 옛 문구는 무시).
        blockers = _blockers_of(meta) if r["status"] == "보류" else []
        receipt = str(r["filename"]) if r["status"] == "완료" else None
        tickets[key] = {
            "ticket_id": real_id,
            "coverage_complete": True,
            "depends_on": deps,
            "other_blockers": blockers,
            "receipt": receipt,
        }
        for d in deps:
            add(d)
        return real_id

    # 보류 티켓부터 출발해 의존 사슬을 따라간다.
    for r in rows:
        if r["status"] == "보류":
            add(r["id"])
    # deps 참조가 대소문자 다른 경우를 위해 실제 id 로 치환
    for key, item in list(tickets.items()):
        if item and item.get("depends_on"):
            item["depends_on"] = [add(d) for d in item["depends_on"]]
    return tickets


def metadata(evidence, ticket_id):
    item = evidence.get(ticket_id)
    if item is None:
        low = str(ticket_id).strip().lower()
        item = evidence.get(low)
        if item is None:
            for k, v in evidence.items():
                if str(k).strip().lower() == low:
                    item = v
                    break
    if not isinstance(item, dict):
        return None
    if item.get("coverage_complete") is not True:
        return None
    deps = item.get("depends_on")
    blockers = item.get("other_blockers")
    if not isinstance(deps, list) or not isinstance(blockers, list):
        return None
    if any(not isinstance(x, str) or not x.strip() for x in deps + blockers):
        return None
    if len(set(deps)) != len(deps):
        return None
    return item


def classify(ticket_id, evidence):
    item = metadata(evidence, ticket_id)
    if item is None:
        return "UNCLASSIFIED"
    deps = item["depends_on"]
    blockers = item["other_blockers"]
    if any(x not in KINDS for x in blockers):
        return "UNCLASSIFIED"
    buckets = {KINDS[x] for x in blockers}
    if deps:
        buckets.add("DEP_WAIT")
    if len(buckets) != 1:
        return "UNCLASSIFIED"
    return next(iter(buckets))


def dependency_graph(root, evidence):
    visiting, visited, nodes = set(), set(), set()
    root_id = (metadata(evidence, root) or {}).get("ticket_id", root)

    def dfs(node):
        if node in visiting:
            raise ValueError("DEPENDENCY_CYCLE:" + node)
        if node in visited:
            return
        item = metadata(evidence, node)
        if item is None:
            raise ValueError("DEPENDENCY_COVERAGE_UNKNOWN:" + node)
        if item["other_blockers"]:
            raise ValueError("OTHER_UNRESOLVED_BLOCKER:" + node)
        visiting.add(node)
        for dep in item["depends_on"]:
            nodes.add(dep)
            dfs(dep)
        visiting.remove(node)
        visited.add(node)

    dfs(root_id)
    return nodes


def _check_receipt_doc(path, ticket_id):
    """영수증 문서 확인 — JSON 계약 또는 완료 티켓 마크다운."""
    if path.suffix.lower() == ".json":
        doc = json.loads(path.read_text("utf-8"))
        return (
            doc.get("ticket_id") == ticket_id
            and doc.get("status") == "완료"
            and doc.get("verification") == "PASS"
        )
    text = path.read_text("utf-8", errors="ignore")
    meta, body = parse_meta(text)
    if str(meta.get("id") or "") != ticket_id:
        return False
    try:
        vl = int(str(meta.get("verify_level") or "0").strip() or 0)
    except ValueError:
        vl = 0
    vr = str(meta.get("verify_result") or "").strip()
    if not (vl >= 2 and vr in ("통과", "pass", "PASS")):
        return False
    return "영수증" in body or "영수증" in text


def receipt_ok(root, item, ticket_id):
    relative = item.get("receipt")
    if not isinstance(relative, str) or not relative:
        return False
    if Path(relative).is_absolute():
        return False
    try:
        base = Path(root).resolve(strict=True)
        path = (base / relative).resolve(strict=True)
        if not path.is_relative_to(base) or not path.is_file():
            return False
        return bool(_check_receipt_doc(path, ticket_id))
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def eligible(ticket_id, rows, evidence, receipt_root):
    try:
        deps = dependency_graph(ticket_id, evidence)
    except ValueError as exc:
        return False, str(exc)
    if not deps:
        return False, "DEPENDENCY_NOT_IDENTIFIED"
    lower_rows = {str(k).strip().lower(): v for k, v in rows.items()}
    for dep in sorted(deps):
        item = metadata(evidence, dep)
        real = (item or {}).get("ticket_id", dep)
        row = lower_rows.get(str(real).strip().lower())
        if row is None:
            if item and item.get("mirror_lane"):
                return False, "DEPENDENCY_NOT_DONE:" + str(real)
            return False, "DEPENDENCY_NOT_FOUND:" + str(real)
        if row["status"] != "완료":
            return False, "DEPENDENCY_NOT_DONE:" + str(real)
        if not receipt_ok(receipt_root, item, str(real)):
            return False, "RECEIPT_MISSING_OR_INVALID:" + str(real)
    return True, "ALL_THREE_CONDITIONS_PASS"


def process(db, evidence, receipt_root, apply=False):
    if os.getenv(ENV, "1").strip() == "0":
        return {"enabled": False, "updated": 0, "delete": 0}
    conn = open_db(db, apply)
    try:
        conn.execute("BEGIN IMMEDIATE" if apply else "BEGIN")
        table = find_table(conn)
        rows = {}
        for row in conn.execute(f"SELECT id, status FROM {table}"):
            key = str(row["id"])
            if row["id"] is None or key in rows:
                raise RuntimeError("INVALID_OR_DUPLICATE_TICKET_ID:" + key)
            rows[key] = row
        counters = Counter({"DEP_WAIT": 0, "HUMAN_APPROVAL": 0, "EXTERNAL_BLOCK": 0, "DUP_OR_STALE": 0, "UNCLASSIFIED": 0})
        result, updated = [], 0
        for tid, row in rows.items():
            if row["status"] != "보류":
                continue
            bucket = classify(tid, evidence)
            counters[bucket] += 1
            allowed, reason = False, "NON_DEPENDENCY_HOLD"
            if bucket == "DEP_WAIT":
                allowed, reason = eligible(tid, rows, evidence, receipt_root)
            elif bucket == "UNCLASSIFIED":
                reason = "INSUFFICIENT_OR_MIXED_EVIDENCE"
            action = "KEEP"
            if allowed:
                action = "WOULD_MOVE_TO_WAIT"
                if apply:
                    cur = conn.execute(
                        f"UPDATE {table} SET status = ? WHERE CAST(id AS TEXT) = ? AND status = ?",
                        ("대기", tid, "보류"),
                    )
                    if cur.rowcount != 1:
                        raise RuntimeError("STATUS_COMPARE_AND_SWAP_FAILED:" + tid)
                    updated += 1
                    action = "MOVED_TO_WAIT"
            result.append({"id": tid, "bucket": bucket, "reason": reason, "action": action})
        conn.commit()
        return {
            "mode": "apply" if apply else "dry-run",
            "held": len(result),
            "buckets": dict(counters),
            "eligible": sum(1 for r in result if r["action"] != "KEEP"),
            "updated": updated,
            "delete": 0,
            "tickets": result,
        }
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def self_test(case):
    root = Path(tempfile.mkdtemp(prefix="hold-release-test-"))
    db = root / "queue.db"
    conn = sqlite3.connect(db)
    columns = ", ".join(quote(c) + " TEXT" for c in sorted(REQUIRED_COLUMNS))
    conn.execute(f"CREATE TABLE queue ({columns})")
    conn.executemany(
        "INSERT INTO queue(id, status) VALUES(?, ?)",
        [("T_OK", "보류"), ("T_CYCLE", "보류"), ("T_MISSING", "보류"), ("T_HUMAN", "보류"), ("T_UNKNOWN", "보류"),
         ("P_OK", "완료"), ("P_CYCLE", "완료"), ("P_MISSING", "완료")],
    )
    conn.commit()
    conn.close()
    (root / "P_OK.json").write_text(json.dumps({"ticket_id": "P_OK", "status": "완료", "verification": "PASS"}), encoding="utf-8")

    def meta(deps=(), blockers=(), receipt=None):
        return {"coverage_complete": True, "depends_on": list(deps), "other_blockers": list(blockers), "receipt": receipt}

    evidence = {
        "T_OK": meta(["P_OK"]), "P_OK": meta(receipt="P_OK.json"),
        "T_CYCLE": meta(["P_CYCLE"]), "P_CYCLE": meta(["T_CYCLE"]),
        "T_MISSING": meta(["P_MISSING"]), "P_MISSING": meta(receipt="missing.json"),
        "T_HUMAN": meta(blockers=["approval_required"]),
    }
    dry = process(db, evidence, root, apply=False)
    assert dry["updated"] == 0 and dry["eligible"] == 1, dry
    live = process(db, evidence, root, apply=True)
    assert live["updated"] == 1 and live["delete"] == 0, live
    result = {r["id"]: r for r in live["tickets"]}
    with sqlite3.connect(db) as c:
        statuses = dict(c.execute("SELECT id, status FROM queue"))
    assert statuses["T_OK"] == "대기"
    assert statuses["T_CYCLE"] == "보류" and statuses["T_MISSING"] == "보류"
    assert statuses["T_HUMAN"] == "보류" and statuses["T_UNKNOWN"] == "보류"
    assert result["T_CYCLE"]["reason"].startswith("DEPENDENCY_CYCLE:")
    assert result["T_MISSING"]["reason"].startswith("RECEIPT_MISSING_OR_INVALID:")
    if case in ("normal", "all"):
        print("PASS dry_run=0 updated=1 status=대기 delete=0")
    if case in ("negative", "all"):
        print("PASS cycle=BLOCKED missing_receipt=BLOCKED")
        print("PASS approval=KEPT unclassified=KEPT delete=0")
    # 숨은 레인 미러 자체시험 (HOLD_LANE_MIRROR_V1)
    lane_dir = root / "시간대기"
    lane_dir.mkdir(exist_ok=True)
    (lane_dir / "H_LANE.md").write_text("---\nid: H_LANE\nstatus: 대기\ndepends_on: \"\"\n---\nbody\n", encoding="utf-8")
    with sqlite3.connect(db) as c:
        c.execute("INSERT INTO queue(id, status, filename) VALUES(?, ?, ?)", ("T_LANE", "보류", "T_LANE.md"))
    (root / "T_LANE.md").write_text("---\nid: T_LANE\ndepends_on: H_LANE\n---\nbody\n", encoding="utf-8")
    ev_lane = build_evidence(db, root)
    assert ev_lane.get("h_lane") and ev_lane["h_lane"].get("coverage_complete") is True, ev_lane.get("h_lane")
    out_lane = process(db, ev_lane, root, apply=False)
    rows_lane = {r["id"]: r for r in out_lane["tickets"]}
    assert rows_lane["T_LANE"]["bucket"] == "DEP_WAIT" and rows_lane["T_LANE"]["reason"].startswith("DEPENDENCY_NOT_DONE:"), rows_lane.get("T_LANE")
    if case in ("negative", "all"):
        print("PASS lane_mirror hidden_lane=covered reason=DEPENDENCY_NOT_DONE")


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, default=DB)
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--receipt-root", type=Path, default=QUEUE_ROOT)
    parser.add_argument("--queue-root", type=Path, default=QUEUE_ROOT)
    parser.add_argument("--dispatcher-paused", action="store_true")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--dry-run", action="store_true")
    modes.add_argument("--apply", action="store_true")
    parser.add_argument("--self-test", choices=["normal", "negative", "all"])
    args = parser.parse_args(argv)

    if args.self_test:
        self_test(args.self_test)
        return 0
    if os.getenv(ENV, "1").strip() == "0":
        print('{"enabled":false,"updated":0,"delete":0}')
        return 0
    if args.apply and not args.dispatcher_paused:
        parser.error("--apply requires confirmed dispatcher pause")
    evidence = load_evidence(args.evidence) if args.evidence else build_evidence(args.db, args.queue_root)
    out = process(args.db, evidence, args.receipt_root, apply=args.apply)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
