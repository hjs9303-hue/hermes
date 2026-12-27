#!/usr/bin/env python3
"""self_improve_daily.py — 0토큰 야간 자가진단·자동 티켓 + 실패 Top 1 면역 루프 (261227).

1) compound_bypass_audit + run_all_gates 결과 점검 → 신규 결함 시 1일 1건 P2 개선 티켓 자동 등록 (중복 방지)
2) local_queue 실패·반납 및 티켓 fail_reason 집계 → 주 1회 최다 막힘 원인 Top 1 자동 면역 티켓 등록 (중복 방지)
"""
from __future__ import annotations

import collections
import datetime
import json
import pathlib
import re
import subprocess
import sys
import time

HOME = pathlib.Path.home()
SCRIPTS = HOME / ".hermes/scripts"
STATE = HOME / ".hermes/state/self_improve_daily.json"
QUEUE_WAIT = HOME / ".hermes/local_queue/백로그_큐/대기"
QUEUE_ING = HOME / ".hermes/local_queue/백로그_큐/진행중"
QUEUE_FAIL = HOME / ".hermes/local_queue/백로그_큐/실패"
QUEUE_HOLD = HOME / ".hermes/local_queue/백로그_큐/보류"


def _active_titles() -> str:
    chunks = []
    for d in (QUEUE_WAIT, QUEUE_ING, QUEUE_HOLD):
        if d.exists():
            for p in d.rglob("*.md"):
                chunks.append(p.name)
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="ignore")[:500])
                except Exception:
                    pass
    return "\n".join(chunks)


def _top_failure_reason() -> tuple[str, int]:
    cnt = collections.Counter()
    rx = re.compile(r"^(?:fail_reason|blocked_reason):\s*(.+)$", re.M)
    for d in (QUEUE_FAIL, QUEUE_HOLD, QUEUE_WAIT):
        if not d.exists():
            continue
        for p in d.rglob("*.md"):
            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")[:2000]
            except Exception:
                continue
            for m in rx.finditer(txt):
                val = m.group(1).strip().strip('"\'')
                if val and val not in ("none", "null", "false"):
                    key = val.split(":")[0][:60]
                    cnt[key] += 1
    if not cnt:
        return ("", 0)
    return cnt.most_common(1)[0]


def _add_ticket(title: str, content: str, dod: str) -> str:
    r = subprocess.run(
        [
            sys.executable, str(SCRIPTS / "queue_board.py"), "add",
            "--title", title,
            "--owner", "any", "--priority", "2", "--source", "자가개선",
            "--file", "scripts/self_improve_daily.py",
            "--recipe", "custom", "--intent-type", "refactor",
            "--verify-cmd", f"python3 {SCRIPTS / 'compound_bypass_audit.py'}",
            "--dod", dod,
            "--content", content,
            "--approved", "--force",
        ],
        capture_output=True, text=True, timeout=30,
    )
    return (r.stdout or r.stderr or "").strip()


def main() -> int:
    dry = "--dry-run" in sys.argv
    today = datetime.date.today().isoformat()
    week = datetime.date.today().strftime("%Y-W%W")
    prev = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}

    # 1) 0토큰 자가진단
    cb = subprocess.run([sys.executable, str(SCRIPTS / "compound_bypass_audit.py")],
                        capture_output=True, text=True, timeout=20)
    cb_info = json.loads(cb.stdout) if cb.returncode == 0 and cb.stdout.strip().startswith("{") else {}

    # 3) 최다 실패/차단 원인 Top 1 집계
    top_reason, top_cnt = _top_failure_reason()
    active_blob = _active_titles()

    created = []
    # 하루 1건 캡: 게이트/자가진단 이슈가 있고 오늘 아직 안 올렸으면 등록
    if not dry and prev.get("last_audit_ticket_date") != today:
        if cb_info.get("total_hits", 0) > 0 and "우회" not in active_blob:
            msg = _add_ticket(
                f"[P2] 자가진단: 코어 우회 잔여 {cb_info.get('total_hits')}건 추가 정리",
                f"compound_bypass_audit 결과 잔여 {cb_info.get('total_hits')}건 탐지: {cb_info.get('counts')}",
                "compound_bypass_audit 잔여 우회 건수 감소",
            )
            created.append({"kind": "audit", "msg": msg})
            prev["last_audit_ticket_date"] = today

    # 주 1회 캡: 최다 막힘 원인 Top 1 (3건 이상 누적 시)
    if not dry and prev.get("last_immunity_week") != week and top_cnt >= 3:
        if top_reason and top_reason[:20] not in active_blob:
            msg = _add_ticket(
                f"[P2] 실패 면역: 최다 막힘 원인 Top 1 ({top_reason[:30]}) 해소",
                f"최근 큐 내 최다 반복 차단/실패 원인 '{top_reason}' ({top_cnt}건) 근본 원인 제거",
                f"'{top_reason[:30]}' 재발 0건 및 관련 대기 티켓 정상 진행",
            )
            created.append({"kind": "immunity", "msg": msg})
            prev["last_immunity_week"] = week

    out = {
        "ts": int(time.time()),
        "today": today,
        "week": week,
        "dry_run": dry,
        "compound_bypass": cb_info,
        "top_failure": {"reason": top_reason, "count": top_cnt},
        "created": created,
        "last_audit_ticket_date": prev.get("last_audit_ticket_date"),
        "last_immunity_week": prev.get("last_immunity_week"),
    }
    STATE.parent.mkdir(parents=True, exist_ok=True)
    if not dry:
        STATE.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
