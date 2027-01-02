#!/usr/bin/env python3
"""core_file_queue — 코어 파일 점유 순서·공정 대기열 (읽기 전용, 무토큰).

2026-12-21 261219-270 단계 착수: queue_board.py 를 진행중 2건
(261220-SPEED1·261221-1302)이 동시에 잡고, 대기 prio0 3건이 순서 없이
기다리는 실측에서 만들었다. 파일 잠금은 "지금 잡았는가"만 막고
"누가 먼저인가"는 정하지 않아, 잠금이 풀리는 순간 먼저 집는 쪽이 이긴다.

공정 순서 규칙(한 파일 기준):
  1) prio 오름차순 (0이 먼저)
  2) ready=true 먼저
  3) created 오름차순 (먼저 발행된 티켓 먼저)
  4) id 사전순 (동률 고정)
선점 가능 = 진행중 점유 0건 AND 대기열 맨 앞(0번)일 때만.
점유자가 대기 맨 앞보다 늦게 발행됐는데 먼저 잡았으면 새치기 의심으로 표시한다.

쓰는 법:
  core_file_queue.py status [파일명] [--json] [--strict]
  core_file_queue.py check <티켓id> [--json]
  core_file_queue.py next <파일명>
  core_file_queue.py selftest
종료코드: --strict 에서 동시점유/새치기가 있으면 1, 아니면 0.
강제 연결(claim 게이트·워커 _prep_gate_block)은 코어 점유 해제 뒤
별도 티켓으로 queue_board.py 에 넣는다. 이 스크립트는 그 판정 정본이다.
"""
import json
import os
import pathlib
import sys
import tempfile
from collections import defaultdict

SCRIPTS = pathlib.Path.home() / ".hermes/scripts"
sys.path.insert(0, str(SCRIPTS))
ROOT = pathlib.Path.home() / ".hermes/local_queue/백로그_큐"


def _load_qb():
    qb = sys.modules.get("queue_board")
    if qb is None:
        m = sys.modules.get("__main__")
        if m is not None and hasattr(m, "_ticket_files") and hasattr(m, "_active_lock_exempt"):
            qb = m
        else:
            import queue_board as qb
    import queue_db as qdb
    return qb, qdb


def _prio(meta):
    for k in ("prio", "priority"):
        v = str(meta.get(k) or "").strip()
        if v.lstrip("-").isdigit():
            return int(v)
    return 50


def fair_key(row):
    """공정 순서 키. row = ticket dict."""
    return (row["prio"], 0 if row["ready"] else 1,
            row["created"] or "9999", row["id"])


def scan(root=ROOT):
    """파일 basename -> {holders:[...], waiters:[...공정순서...]}"""
    qb, qdb = _load_qb()
    root = pathlib.Path(root)
    per_file = defaultdict(lambda: {"holders": [], "waiters": []})
    # 261228 HOT_REPARSE_678 ⑥: 이 scan 은 대기·진행중만 쓰는데 iter_tickets 가 완료 3,748장까지
    #   정렬·stat 하던 것을 폴더 지정으로 건너뛴다. QB_LIST_HOT3_V1=0 이면 옛 순회로 롤백.
    if os.environ.get("QB_LIST_HOT3_V1", "1").strip() != "0":
        _it = qdb.iter_tickets(root, only_folders=("대기", "진행중"))
    else:
        _it = qdb.iter_tickets(root)
    for folder, _status, holder, p in _it:
        if folder not in ("대기", "진행중"):
            continue
        meta, body = qb.parse(p)
        files = qb._ticket_files(meta, body)
        if not files:
            continue
        row = {
            "id": str(meta.get("id") or p.name),
            "owner": str(meta.get("owner") or ""),
            "claimed_by": str(meta.get("claimed_by") or holder or ""),
            "claimed_at": str(meta.get("claimed_at") or ""),
            "prio": _prio(meta),
            "ready": str(meta.get("ready") or "").strip().lower() == "true",
            "claimable": str(meta.get("claimable") or "").strip().lower(),
            "claim_block": str(meta.get("claim_block") or "").strip(),
            "created": str(meta.get("created") or ""),
            "stage": str(meta.get("stage") or ""),
            "folder": folder,
        }
        exempt = folder == "진행중" and qb._active_lock_exempt(
            meta, p, p.parent.name)
        for f in files:
            base = pathlib.Path(str(f)).name
            if folder == "진행중":
                if not exempt:
                    per_file[base]["holders"].append(row)
            else:
                per_file[base]["waiters"].append(row)
    for info in per_file.values():
        # 같은 티켓이 files/target 중복으로 두 번 들어가는 것 제거
        for k in ("holders", "waiters"):
            seen, uniq = set(), []
            for r in info[k]:
                if r["id"] not in seen:
                    seen.add(r["id"])
                    uniq.append(r)
            info[k] = uniq
        info["waiters"].sort(key=fair_key)
        info["holders"].sort(key=lambda r: (r["claimed_at"] or "9999", r["id"]))
    return dict(per_file)


def violations(per_file):
    """동시점유 + 새치기 의심 목록."""
    out = []
    for base, info in sorted(per_file.items()):
        holders, waiters = info["holders"], info["waiters"]
        if len(holders) > 1:
            out.append({"file": base, "kind": "동시점유",
                        "holders": [h["id"] for h in holders]})
        if holders and waiters:
            head = waiters[0]
            for h in holders:
                # 대기 맨 앞이 점유자보다 먼저 발행됐고 우선순위가 높거나 같으면 새치기 의심
                if (head["created"] and h["claimed_at"]
                        and head["created"] < h["claimed_at"]
                        and head["prio"] <= h["prio"]
                        and head["id"] != h["id"]):
                    out.append({"file": base, "kind": "새치기 의심",
                                "holder": h["id"], "holder_prio": h["prio"],
                                "claimed_at": h["claimed_at"],
                                "head": head["id"], "head_prio": head["prio"],
                                "head_created": head["created"]})
    return out


def _waiter_claimable(row, conflict_blocked):
    """앞선 대기 티켓이 지금 실제로 잡힐 수 있는가 (작업판순서차단-1).

    ready=false·담당 지정(owner가 any/빈값이 아님)·다른 파일 점유 충돌이면
    지금은 못 잡는 머리라 뒤 티켓을 묶지 않는다. 잡을 수 있는 앞 티켓이
    하나라도 있으면 공정 순서를 그대로 지킨다.
    """
    owner = str(row.get("owner") or "").strip().lower()
    # 2027-01-02 muse_1 (대표 261231-791): claimable=false/claim_block(결정 대기 등)로
    # 실제로는 못 잡는 머리 티켓이 뒤 티켓을 영구히 막던 어긋남 수리.
    # ready=true여도 claimable=false면 지금은 못 잡는 머리다. 롤백 CFQ_CLAIMABLE_GATE_V1=0.
    if os.environ.get("CFQ_CLAIMABLE_GATE_V1", "1") != "0":
        if row.get("claimable") == "false" or row.get("claim_block"):
            return False
    return (bool(row.get("ready"))
            and owner in ("", "any", "미정", "none", "null")
            and row["id"] not in conflict_blocked)


def check_ticket(per_file, ticket_id):
    """티켓의 파일별 대기 위치와 선점 가능 여부."""
    # 어느 파일에서든 점유자와 겹치는 대기 티켓은 지금 선점 불가다.
    conflict_blocked = set()
    for info in per_file.values():
        if info["holders"]:
            conflict_blocked |= {w["id"] for w in info["waiters"]}
    results = []
    for base, info in sorted(per_file.items()):
        ids = [w["id"] for w in info["waiters"]]
        if ticket_id in ids:
            pos = ids.index(ticket_id)
            ahead_claimable = [w["id"] for w in info["waiters"][:pos]
                               if _waiter_claimable(w, conflict_blocked)]
            results.append({
                "file": base, "position": pos,
                "waiters": ids,
                "holders": [h["id"] for h in info["holders"]],
                "can_claim": not info["holders"] and not ahead_claimable,
                "blocked_by": ([h["id"] for h in info["holders"]]
                               or ahead_claimable),
            })
        elif ticket_id in [h["id"] for h in info["holders"]]:
            results.append({"file": base, "position": -1, "holding": True,
                            "holders": [h["id"] for h in info["holders"]],
                            "can_claim": False, "blocked_by": []})
    return results


def _print_status(per_file, only=None):
    viol = violations(per_file)
    for base in sorted(per_file):
        if only and base != only:
            continue
        info = per_file[base]
        if not info["holders"] and len(info["waiters"]) < 2 and not only:
            continue
        print(f"[{base}] 점유 {len(info['holders'])} · 대기 {len(info['waiters'])}")
        for h in info["holders"]:
            print(f"  점유 {h['id']} prio{h['prio']} {h['claimed_by']}"
                  f" {h['claimed_at']} stage={h['stage']}")
        for i, w in enumerate(info["waiters"]):
            mark = "← 다음 차례" if i == 0 and not info["holders"] else ""
            print(f"  대기{i} {w['id']} prio{w['prio']}"
                  f" ready={w['ready']} owner={w['owner']}"
                  f" created={w['created']} {mark}")
    for v in viol:
        if only and v["file"] != only:
            continue
        print(f"⚠ {v['kind']}: {json.dumps(v, ensure_ascii=False)}")
    return viol


def selftest():
    """합성 보드: 동시점유·공정순서·선점판정 3건."""
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        def ticket(folder, sub, tid, prio, created, ready="true",
                   claimed_by="", claimed_at=""):
            d = root / folder / sub if sub else root / folder
            d.mkdir(parents=True, exist_ok=True)
            (d / f"{tid}_t.md").write_text(
                f'---\nid: "{tid}"\ntitle: "t{tid}"\nowner: "any"\n'
                f'prio: {prio}\nready: "{ready}"\ncreated: "{created}"\n'
                f'status: "{folder}"\nclaimed_by: "{claimed_by}"\n'
                f'claimed_at: "{claimed_at}"\n'
                f'target_file: "/x/queue_board.py"\nfiles: "queue_board.py"\n'
                f'---\n본문\n', encoding="utf-8")
        # 대기: prio0 늦은 발행 vs prio0 이른 발행 vs prio1
        ticket("대기", "", "T-LATE", 0, "2026-12-21T10:00:00+09:00")
        ticket("대기", "", "T-EARLY", 0, "2026-12-19T06:00:00+09:00")
        ticket("대기", "", "T-P1", 1, "2026-12-18T06:00:00+09:00")
        pf = scan(root)
        order = [w["id"] for w in pf["queue_board.py"]["waiters"]]
        assert order == ["T-EARLY", "T-LATE", "T-P1"], order
        assert check_ticket(pf, "T-EARLY")[0]["can_claim"] is True
        assert check_ticket(pf, "T-LATE")[0]["can_claim"] is False
        assert check_ticket(pf, "T-LATE")[0]["position"] == 1
        # 점유 2건 + 새치기
        ticket("진행중", "w1", "H-1", 2, "2026-12-21T09:00:00+09:00",
               claimed_by="w1", claimed_at="2026-12-21T17:00:00+09:00")
        ticket("진행중", "w2", "H-2", 1, "2026-12-20T09:00:00+09:00",
               claimed_by="w2", claimed_at="2026-12-21T18:00:00+09:00")
        pf = scan(root)
        kinds = [v["kind"] for v in violations(pf)]
        assert "동시점유" in kinds, kinds
        assert "새치기 의심" in kinds, kinds
        assert check_ticket(pf, "T-EARLY")[0]["can_claim"] is False
    # 작업판순서차단-1 합성 3건: 막힌 머리 뒤 통과 / 잡을수있는 앞 차단 / 점유 차단
    def _row(tid, ready=True, owner="any"):
        return {"id": tid, "owner": owner, "claimed_by": "", "claimed_at": "",
                "prio": 1, "ready": ready, "created": "2026-12-25", "stage": "",
                "folder": "대기"}
    pf = {"queue_board.py": {"holders": [], "waiters": [
        _row("T-HEAD-BLOCKED", ready=False), _row("T-BEHIND")]}}
    assert check_ticket(pf, "T-BEHIND")[0]["can_claim"] is True
    pf = {"queue_board.py": {"holders": [], "waiters": [
        _row("T-HEAD-OWNER", owner="keyring_4"), _row("T-BEHIND")]}}
    assert check_ticket(pf, "T-BEHIND")[0]["can_claim"] is True
    pf = {"queue_board.py": {"holders": [], "waiters": [
        _row("T-HEAD-READY"), _row("T-BEHIND")]}}
    r = check_ticket(pf, "T-BEHIND")[0]
    assert r["can_claim"] is False and r["blocked_by"] == ["T-HEAD-READY"], r
    pf = {"queue_board.py": {"holders": [_row("T-HOLDER")],
                             "waiters": [_row("T-BEHIND")]}}
    assert check_ticket(pf, "T-BEHIND")[0]["can_claim"] is False
    # 다른 파일 점유로 막힌 머리는 뒤를 묶지 않는다
    pf = {"queue_board.py": {"holders": [], "waiters": [
              _row("T-HEAD-CONFLICT"), _row("T-BEHIND")]},
          "policy_gate.py": {"holders": [_row("T-HOLDER")],
                             "waiters": [_row("T-HEAD-CONFLICT")]}}
    assert check_ticket(pf, "T-BEHIND")[0]["can_claim"] is True
    print("selftest OK: 공정순서·선점판정·동시점유/새치기 탐지 3건 + 순서차단 합성 5건 통과")
    return 0


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    flags = {a for a in argv[1:] if a.startswith("--")}
    cmd = args[0] if args else "status"
    if cmd == "selftest":
        return selftest()
    per_file = scan()
    if cmd == "status":
        only = pathlib.Path(args[1]).name if len(args) > 1 else None
        if "--json" in flags:
            data = {k: v for k, v in per_file.items()
                    if not only or k == only}
            print(json.dumps({"files": data,
                              "violations": violations(per_file)},
                             ensure_ascii=False))
            viol = violations(per_file)
        else:
            viol = _print_status(per_file, only)
        return 1 if ("--strict" in flags and viol) else 0
    if cmd == "check" and len(args) > 1:
        res = check_ticket(per_file, args[1])
        print(json.dumps(res, ensure_ascii=False) if "--json" in flags
              else "\n".join(
                  f"{r['file']}: 위치 {r['position']} "
                  f"선점가능={r['can_claim']} 막는것={r['blocked_by']}"
                  for r in res) or "대기/진행중에서 못 찾음")
        return 0 if res else 2
    if cmd == "next" and len(args) > 1:
        info = per_file.get(pathlib.Path(args[1]).name)
        if not info or not info["waiters"]:
            print("대기 없음")
            return 2
        head = info["waiters"][0]
        print(json.dumps({"next": head["id"],
                          "holders": [h["id"] for h in info["holders"]],
                          "can_claim": not info["holders"]},
                         ensure_ascii=False))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
