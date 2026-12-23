#!/usr/bin/env python3
"""명부 엇박자 단독 dry-run 감사 (261220-PAIN2B).

최근 15분 안에 활동(last_seen)했거나 진행중 티켓을 들고 있는데
명부 상태가 못 받는 쪽(human·quiet·cooldown·resting·unavailable·retired)으로
남아 있으면 한 줄로 경고한다. 기본은 dry-run이라 상태 파일을 쓰지 않는다.
retired는 경고만 하고, unavailable 동기화 목록은 --sync-unavailable 를
명시했을 때만 따로 파일에 적는다(명부 자체는 고치지 않는다).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

HOME = Path.home() / ".hermes"
WORKER_STATUS = HOME / "worker_status"
AGENT_STATE = HOME / "state" / "agent_state.json"
DOING = HOME / "local_queue" / "백로그_큐" / "진행중"
SYNC_OUT = HOME / "state" / "worker_drift_sync.json"
UNAVAILABLE = {"human", "quiet", "cooldown", "resting", "unavailable", "retired"}
WINDOW_SEC = 15 * 60


def _parse_ts(raw):
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def find_drifts(workers, active_tickets, now=None):
    """workers: {이름: {status,last_seen,ticket}} / active_tickets: {이름: 티켓}"""
    now = now or datetime.now(timezone.utc)
    drifts = []
    for name, info in sorted(workers.items()):
        status = str(info.get("status") or "").strip().lower()
        if status not in UNAVAILABLE:
            continue
        seen = _parse_ts(info.get("last_seen") or info.get("updated_at"))
        recent = seen is not None and 0 <= (now - seen).total_seconds() <= WINDOW_SEC
        ticket = active_tickets.get(name) or info.get("ticket")
        if recent or ticket:
            drifts.append({"worker": name, "status": status,
                           "recent": bool(recent), "ticket": ticket or "",
                           "warn_only": status == "retired"})
    return drifts


def load_workers():
    workers = {}
    if WORKER_STATUS.is_dir():
        for p in WORKER_STATUS.glob("*.json"):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            name = d.get("worker") or p.stem
            workers[name] = {"status": d.get("status"), "last_seen": d.get("last_seen"),
                             "updated_at": d.get("updated_at"), "ticket": d.get("ticket")}
    return workers


def load_active_tickets():
    active = {}
    if DOING.is_dir():
        for lane in DOING.iterdir():
            if lane.is_dir() and not lane.name.startswith("_"):
                for f in lane.glob("*.md"):
                    active[lane.name] = f.name
    return active


def selftest():
    now = datetime.now(timezone.utc)
    recent = now.isoformat()
    old = "2026-01-01T00:00:00+00:00"
    cases = [
        # 1) 최근 활동인데 human 으로 남음 → 엇박자
        ({"a": {"status": "human", "last_seen": recent}}, {}, 1),
        # 2) 오래됐고 티켓도 없음 → 정상
        ({"b": {"status": "quiet", "last_seen": old}}, {}, 0),
        # 3) retired 인데 진행중 티켓 보유 → 경고만
        ({"c": {"status": "retired", "last_seen": old}}, {"c": "T-1"}, 1),
    ]
    for i, (workers, active, want) in enumerate(cases, 1):
        got = find_drifts(workers, active, now=now)
        assert len(got) == want, (i, got)
        if i == 3:
            assert got[0]["warn_only"] is True
    print("selftest OK: 합성 충돌 3건 통과")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="명부 엇박자 dry-run 감사")
    ap.add_argument("--dry-run", action="store_true", help="기본값. 상태 파일을 쓰지 않는다")
    ap.add_argument("--sync-unavailable", action="store_true",
                    help="unavailable 동기화 목록을 별도 파일에 적는다(명부는 안 고침)")
    ap.add_argument("--selftest", action="store_true", help="합성 충돌 3건 시험")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()
    workers = load_workers()
    drifts = find_drifts(workers, load_active_tickets())
    names = ",".join(f"{d['worker']}({d['status']})" for d in drifts) or "없음"
    print(f"명부 엇박자 {len(drifts)}건 / 명부 {len(workers)}명: {names}")
    if args.sync_unavailable:
        sync = [d for d in drifts if not d["warn_only"]]
        SYNC_OUT.write_text(json.dumps({"drifts": sync}, ensure_ascii=False, indent=1),
                            encoding="utf-8")
        print(f"동기화 목록 {len(sync)}건을 {SYNC_OUT}에 적었다(명부 무수정)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
