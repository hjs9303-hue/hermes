#!/usr/bin/env python3
"""대기·보류 티켓 수명주기 정리 — 만료 한도 7일. (2026-12-14 피클4, 지우님 지시)

두 가지를 한다.
  1) 대기 만료: `대기/` 에서 ① `auto_` 로 시작하는 자동 생성 티켓이고 ② 만든 지 7일이
     지났고 ③ 아무도 잡은 적이 없으면(`claimed_by` 없음) → queue_board.py cancel 로 취소.
     파일은 지우지 않고 `취소/` 로 옮긴다. 사람이 쓴 제안·수동 티켓은 절대 건드리지 않는다.
  2) 보류 되돌림: `보류/` 에서 ① `resume_after`(다시 볼 날짜)가 적혀 있고 그 날짜가 지났거나
     ② `resume_after` 가 없고 마지막 수정이 7일을 넘겼으면 → 지우지 않고 `대기/` 로 되돌린다.
     사람이 일부러 보류한 일을 지우는 건 위험하므로 되돌려서 다시 판단받게 한다.

쓰는 법
  python3 ~/.hermes/scripts/expire_stale_tickets.py                  # 미리보기(기본)
  python3 ~/.hermes/scripts/expire_stale_tickets.py --apply          # 실제 실행
  python3 ~/.hermes/scripts/expire_stale_tickets.py --days 7 --limit 20 --apply
  python3 ~/.hermes/scripts/expire_stale_tickets.py --json

규칙
  · 한 번에 각 폴더 20건까지(--limit). 대상이 20건을 넘으면 한도만큼(20건) 처리하고
    나머지는 다음 회차로 넘긴다(deferred). 예전에는 한도를 넘으면 0건 처리 후 종료됐다(261219 306).
  · 파일 삭제 금지.
"""
from __future__ import annotations
import sys as _qdb_sys
if "/home/fred9303/.hermes/scripts" not in _qdb_sys.path:
    _qdb_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import qdb_query

import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys
from datetime import date, datetime, timedelta

SCRIPTS = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

try:  # 정본 도구를 그대로 쓴다(큐 형식·저장소 동기화를 두 벌로 만들지 않는다).
    import queue_board as qb
except Exception as exc:  # noqa: BLE001
    print(json.dumps({"ok": False, "error": f"queue_board 불러오기 실패: {exc}"}, ensure_ascii=False))
    raise SystemExit(1)

QUEUE_DEFAULT = "/home/fred9303/.hermes/local_queue/백로그_큐"
WHO = "expire_stale_tickets"
CANCEL_REASON = "만료: 생성 후 {days}일, 아무도 잡지 않음(지우님 지시 2026-12-14)"
UNHOLD_LINE = "보류 만료: 다시 볼 날짜가 지나 대기로 되돌림(지우님 지시 2026-12-14)"


def _created_day(path: pathlib.Path | None, meta: dict) -> date | None:
    raw = str(meta.get("created") or "").strip().strip('"').strip("'")[:10]
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    try:
        return datetime.fromtimestamp(path.stat().st_mtime).date()
    except Exception:  # noqa: BLE001
        return None


def _resume_day(meta: dict) -> date | None:
    raw = str(meta.get("resume_after") or "").strip().strip('"').strip("'")[:10]
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        return None


def _mtime_day(path: pathlib.Path) -> date | None:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime).date()
    except Exception:  # noqa: BLE001
        return None


def scan_waiting(root: pathlib.Path, days: int, today: date) -> tuple[list, dict]:
    targets, skipped = [], {}
    for path in qdb_query.list_paths(root, "대기"):
        if path.name.startswith("."):
            continue
        meta, _body = qb.parse(path)

        def skip(reason: str) -> None:
            skipped[reason] = skipped.get(reason, 0) + 1

        if not path.name.startswith("auto_"):
            skip("사람이 만든 티켓(auto_ 아님)")
            continue
        if str(meta.get("claimed_by") or "").strip():
            skip("누가 잡은 적 있음")
            continue
        status = str(meta.get("status") or "").strip()
        if status in ("보류", "취소", "완료"):
            skip(f"상태가 {status}")
            continue
        if str(meta.get("resume_after") or "").strip():
            skip("다시 볼 시간이 적혀 있음")
            continue
        # 보류에서 막 되돌아온 티켓은 새 일감과 같다. 만든 날이 오래됐다는 이유로
        # 곧바로 취소하면 사람이 일부러 보류한 일을 지우는 것과 같아진다.
        unheld = None
        if str(meta.get("unheld_at") or "").strip():
            try:
                unheld = datetime.fromisoformat(str(meta.get("unheld_at")).strip().strip('"')[:10]).date()
            except Exception:  # noqa: BLE001
                unheld = None
            if unheld and (today - unheld).days < days:
                skip("보류에서 막 되돌아옴")
                continue
        made = _created_day(path, meta)
        if made is None:
            skip("만든 날짜를 알 수 없음")
            continue
        age = (today - made).days
        if age < days:
            skip(f"만든 지 {days}일 안 됨")
            continue
        targets.append({"file": path.name, "id": str(meta.get("id") or ""),
                        "title": str(meta.get("title") or path.stem)[:80],
                        "created": made.isoformat(), "age_days": age})
    return targets, skipped


def scan_hold(root: pathlib.Path, days: int, today: date) -> tuple[list, dict]:
    targets, skipped = [], {}
    hold_dir = root / "보류"
    for path in sorted(hold_dir.rglob("*.md")):
        if path.name.startswith("."):
            continue
        meta, _body = qb.parse(path)

        def skip(reason: str) -> None:
            skipped[reason] = skipped.get(reason, 0) + 1

        raw_resume = str(meta.get("resume_after") or "").strip()
        if raw_resume:
            from ticket_bug_scan import parse_resume, resume_due_now
            parsed = parse_resume(raw_resume)
            if parsed is None:
                skip("다시 볼 날짜를 읽을 수 없음")
                continue
            if not resume_due_now(raw_resume, datetime.now()):
                skip("다시 볼 날짜가 아직 안 지남")
                continue
            targets.append({"file": str(path.relative_to(hold_dir)), "id": str(meta.get("id") or ""),
                            "title": str(meta.get("title") or path.stem)[:80],
                            "resume_after": parsed.date().isoformat(), "why": "다시 볼 날짜가 지남"})
            continue
        last = _mtime_day(path)
        if last is None:
            skip("마지막 수정 날짜를 알 수 없음")
            continue
        age = (today - last).days
        if age < days:
            skip(f"마지막 수정이 {days}일 안 됨")
            continue
        targets.append({"file": str(path.relative_to(hold_dir)), "id": str(meta.get("id") or ""),
                        "title": str(meta.get("title") or path.stem)[:80],
                        "last_modified": last.isoformat(), "age_days": age,
                        "why": f"다시 볼 날짜 없이 {days}일 넘음"})
    return targets, skipped


def cancel_ticket(root: pathlib.Path, tid: str, days: int) -> tuple[bool, str]:
    cmd = [sys.executable, str(SCRIPTS / "queue_board.py"), "--root", str(root),
           "--no-event", "cancel", "--id", tid, "--who", WHO,
           "--summary", CANCEL_REASON.format(days=days)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {exc}"
    if proc.returncode != 0:
        return False, (proc.stdout or proc.stderr or f"rc={proc.returncode}").strip()[:300]
    return True, (proc.stdout or "").strip()[:300]


def unhold_ticket(root: pathlib.Path, tid: str, path: pathlib.Path) -> tuple[bool, str]:
    """보류 티켓을 대기로 되돌린다(삭제 없음). queue_board 의 정본 함수를 그대로 쓴다."""
    try:
        meta, body = qb.parse(path)
        updates = {"status": "대기", "claimed_by": "", "unheld_at": qb.now_iso(),
                   "unheld_reason": UNHOLD_LINE,
                   # 2026-12-17 공장점검: 보류 흔적을 남기면 _claim_gate_block 이 선점을 막아
                   # 대기 폴더에 못 집히는 티켓이 된다(실측 대기 29건 중 23건이 이 상태).
                   "blocked_reason": "", "decision_owner": "", "hold_reason": "",
                   "gate_reason": "", "return_count": "0"}  # 261218-30 #37673-2
        qb.write_fm(path, {k: v for k, v in meta.items() if k != "resume_after"}, body, updates)
        qb.append_log(path, f"{WHO}: {UNHOLD_LINE}")
        dest = root / "대기" / path.name
        shutil.move(str(path), str(dest))
        try:
            qb._store_sync(meta.get("id") or tid, "대기", WHO, "unhold",
                           meta.get("title") or path.stem)
        except Exception:  # noqa: BLE001
            pass
        return True, str(dest)
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {exc}"


def run(root: pathlib.Path, days: int, limit: int, apply: bool) -> dict:
    today = datetime.now().astimezone().date()
    wait_targets, wait_skipped = scan_waiting(root, days, today)
    hold_targets, hold_skipped = scan_hold(root, days, today)
    out = {
        "ok": True, "dry_run": not apply, "at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "root": str(root), "days": days, "limit": limit,
        "waiting": {"targets": len(wait_targets), "canceled": [], "failed": [], "skipped": wait_skipped,
                    "items": wait_targets[:limit]},
        "hold": {"targets": len(hold_targets), "unheld": [], "failed": [], "skipped": hold_skipped,
                 "items": hold_targets[:limit]},
        "blocked_by_limit": [],
        "deferred": {"waiting": 0, "hold": 0},
    }
    # 261219-306: 한도를 넘어도 아무것도 안 하고 멈추지 않는다 — 한도만큼 처리하고 나머지는 다음 회차로.
    if len(wait_targets) > limit:
        out["blocked_by_limit"].append(f"대기 {len(wait_targets)}건 > 한도 {limit}건")
        out["deferred"]["waiting"] = len(wait_targets) - limit
    if len(hold_targets) > limit:
        out["blocked_by_limit"].append(f"보류 {len(hold_targets)}건 > 한도 {limit}건")
        out["deferred"]["hold"] = len(hold_targets) - limit
    out["processed_limit"] = limit
    if not apply:
        return out

    for item in wait_targets[:limit]:
        ok, msg = cancel_ticket(root, item["id"] or item["file"], days)
        if ok:
            out["waiting"]["canceled"].append(item["id"] or item["file"])
        else:
            out["waiting"]["failed"].append({"id": item["id"], "file": item["file"], "error": msg})
    for item in hold_targets[:limit]:
        path = root / "보류" / item["file"]
        if not path.exists():
            out["hold"]["failed"].append({"id": item["id"], "file": item["file"], "error": "파일 없음"})
            continue
        ok, msg = unhold_ticket(root, item["id"] or item["file"], path)
        if ok:
            out["hold"]["unheld"].append(item["id"] or item["file"])
        else:
            out["hold"]["failed"].append({"id": item["id"], "file": item["file"], "error": msg})
    if out["waiting"]["failed"] or out["hold"]["failed"]:
        out["ok"] = False
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="대기·보류 티켓 만료 정리(7일 한도)")
    parser.add_argument("--root", default=QUEUE_DEFAULT)
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--apply", action="store_true", help="실제로 취소·되돌림(기본은 미리보기)")
    parser.add_argument("--dry-run", action="store_true", help="미리보기(기본값과 같다)")
    parser.add_argument("--json", action="store_true", help="JSON 으로 출력(항상 JSON 이다)")
    args = parser.parse_args()
    if args.days < 1 or args.limit < 1:
        parser.error("--days와 --limit는 1 이상이어야 합니다")
    root = pathlib.Path(args.root)
    if not (root / "대기").is_dir():
        print(json.dumps({"ok": False, "error": f"큐 폴더가 없습니다: {root}"}, ensure_ascii=False))
        return 1
    result = run(root, args.days, args.limit, args.apply and not args.dry_run)
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
